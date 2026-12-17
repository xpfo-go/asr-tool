import json
import multiprocessing as mp
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'adapters' / 'translation'))
from live_translation import LiveTranslation, translation_complete, translation_repeats, validate_model_direction


def controlled_worker(connection, direction, model_dir, started, release, requests):
    connection.send(('ready',))
    while True:
        request = connection.recv()
        if request is None:
            return
        job, text = request
        with requests.get_lock():
            requests.value += 1
        if text == 'old':
            started.set()
            release.wait(5)
        if text == 'error':
            connection.send(('error', job, 'model_failed'))
        else:
            connection.send(('result', job, 'translated ' + text))


def malformed_worker(connection, direction, model_dir):
    connection.send(('ready',))
    job, _ = connection.recv()
    connection.send(('result', job))


def crashed_worker(connection, direction, model_dir):
    connection.send(('ready',))
    connection.recv()
    os._exit(1)


def slow_worker(connection, direction, model_dir):
    connection.send(('ready',))
    while True:
        job, text = connection.recv()
        time.sleep(0.25)
        connection.send(('result', job, 'translated ' + text))


def slow_start_worker(connection, direction, model_dir):
    time.sleep(0.6)
    connection.send(('ready',))
    while True:
        job, text = connection.recv()
        connection.send(('result', job, 'translated ' + text))

def recoverable_worker(connection, direction, model_dir, failed_once, fail_on_start):
    if fail_on_start and not failed_once.is_set():
        failed_once.set()
        connection.send(('unavailable',))
        return
    connection.send(('ready',))
    while True:
        job, text = connection.recv()
        if not failed_once.is_set():
            failed_once.set()
            os._exit(1)
        connection.send(('result', job, 'translated ' + text))


def signal_test_worker(connection, direction, model_dir):
    Path(model_dir).write_text(str(os.getpid()))
    connection.send(('ready',))
    while True:
        time.sleep(1)


def signal_drain_worker(connection, direction, model_dir):
    Path(model_dir).write_text('ready')
    connection.send(('ready',))
    while True:
        job, text = connection.recv()
        connection.send(('result', job, 'translated ' + text))


def event(revision, text, kind='provisional', reason='endpoint'):
    return {'type': kind, 'utterance_id': 1, 'revision': revision,
            'start': 0.0, 'end': 1.0, 'text': text, 'reason': reason}


class ModelDirectionTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'posix', 'requires a pseudo-terminal')
    def test_sigint_stops_translation_with_interactive_input(self):
        import pty
        with tempfile.TemporaryDirectory() as directory:
            ready_path = Path(directory) / 'ready'
            master, slave = pty.openpty()
            process = subprocess.Popen(
                [sys.executable, __file__, '--signal-drain-test', str(ready_path)],
                stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=True)
            os.close(slave)
            try:
                deadline = time.monotonic() + 5
                while not ready_path.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(ready_path.exists(), 'Worker did not start')
                os.killpg(process.pid, signal.SIGINT)
                process.communicate(timeout=5)
                self.assertNotEqual(process.returncode, 0)
            finally:
                if process.poll() is None:
                    process.kill()
                process.communicate()
                os.close(master)

    def test_sigint_keeps_translation_pipe_open_for_final_source(self):
        with tempfile.TemporaryDirectory() as directory:
            ready_path = Path(directory) / 'ready'
            process = subprocess.Popen(
                [sys.executable, __file__, '--signal-drain-test', str(ready_path)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, start_new_session=True)
            try:
                deadline = time.monotonic() + 5
                while not ready_path.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(ready_path.exists(), 'Worker did not start')
                os.killpg(process.pid, signal.SIGINT)
                time.sleep(0.1)
                self.assertIsNone(process.poll(), 'Translation pipe exited before the source finished')
                source = event(1, 'last sentence', 'final')
                output, errors = process.communicate(
                    json.dumps(source) + '\n' + json.dumps({'type': 'run_end'}) + '\n', timeout=5)
                self.assertEqual(process.returncode, 0, errors)
                events = [json.loads(line) for line in output.splitlines()]
                self.assertEqual(events[0], source)
                self.assertEqual([(item['text'], item['status']) for item in events
                                  if item['type'] == 'translation'], [('translated last sentence', 'final')])
                self.assertEqual(events[-1]['type'], 'run_end')
            finally:
                if process.poll() is None:
                    process.kill()
                process.communicate()

    def test_source_eof_preserves_last_translation_and_reports_failed_end(self):
        source = event(1, 'last sentence', 'final')
        with tempfile.TemporaryDirectory() as directory:
            completed = subprocess.run(
                [sys.executable, __file__, '--signal-drain-test', str(Path(directory) / 'ready')],
                input=json.dumps(source) + '\n', capture_output=True, text=True, timeout=8)
        events = [json.loads(line) for line in completed.stdout.splitlines()]
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(events[0], source)
        self.assertEqual([(item['text'], item['status']) for item in events if item['type'] == 'translation'],
                         [('translated last sentence', 'final')])
        self.assertEqual(events[-1], {'type': 'run_end', 'status': 'failed', 'error': 'source_interrupted'})

    def test_failed_source_run_end_retains_error_and_fails_pipe(self):
        run_end = {'type': 'run_end', 'status': 'failed', 'error': 'capture_failed', 'received_samples': 16000}
        with tempfile.TemporaryDirectory() as directory:
            completed = subprocess.run(
                [sys.executable, __file__, '--signal-drain-test', str(Path(directory) / 'ready')],
                input=json.dumps(run_end) + '\n', capture_output=True, text=True, timeout=8)
        self.assertEqual(completed.returncode, 1)
        self.assertEqual([json.loads(line) for line in completed.stdout.splitlines()], [run_end])

    def test_broken_source_line_drains_accepted_text_and_reports_failed_end(self):
        source = event(1, 'last sentence', 'final')
        for line, reason in (('{"type":', 'source_interrupted'),
                             ('{"type":\n', 'source_invalid_event')):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as directory:
                completed = subprocess.run(
                    [sys.executable, __file__, '--signal-drain-test', str(Path(directory) / 'ready')],
                    input=json.dumps(source) + '\n' + line, capture_output=True, text=True, timeout=8)
                events = [json.loads(output) for output in completed.stdout.splitlines()]
                self.assertEqual(completed.returncode, 1)
                self.assertEqual([item['type'] for item in events], ['final', 'translation', 'run_end'])
                self.assertEqual(events[0], source)
                self.assertEqual(events[1]['text'], 'translated last sentence')
                self.assertEqual(events[-1], {'type': 'run_end', 'status': 'failed', 'error': reason})

    def test_generation_at_token_limit_is_incomplete_even_with_eos(self):
        self.assertTrue(translation_complete([0, 4, 2], eos_token_id=2, max_new_tokens=3))
        self.assertFalse(translation_complete([0, 4, 4, 2], eos_token_id=2, max_new_tokens=3))
        self.assertFalse(translation_complete([0, 4, 4], eos_token_id=2, max_new_tokens=3))

    def test_repeated_chinese_output_is_flagged_unless_present_in_source(self):
        self.assertTrue(translation_repeats('FOOD TAKES DILE AND DIAMONDS', '食物 食 食 食 食 食 食 食 食'))
        self.assertFalse(translation_repeats('食食食食食食', '食 食 食 食 食 食'))
        self.assertFalse(translation_repeats('Thank you', '谢谢谢谢'))
        self.assertFalse(translation_repeats('A large number', '111111'))

    def test_model_direction_must_match_the_requested_direction(self):
        validate_model_direction('en-zh', 'eng', 'zho')
        validate_model_direction('zh-en', 'zho', 'eng')
        with self.assertRaises(ValueError):
            validate_model_direction('zh-en', 'eng', 'zho')
        with self.assertRaises(ValueError):
            validate_model_direction('en-zh', None, None)

    def test_sigterm_stops_the_model_process(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_path = Path(directory) / 'worker.pid'
            process = subprocess.Popen(
                [sys.executable, __file__, '--signal-test', str(pid_path)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            worker_pid = None
            try:
                deadline = time.monotonic() + 5
                while (not pid_path.exists() or not pid_path.stat().st_size) and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(pid_path.exists(), 'Worker did not start')
                worker_pid = int(pid_path.read_text())
                process.stdin.write(b'{"type":"heartbeat"}\n')
                process.stdin.flush()
                self.assertIn(b'heartbeat', process.stdout.readline())
                process.terminate()
                process.wait(timeout=5)
                with self.assertRaises(ProcessLookupError):
                    os.kill(worker_pid, 0)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                if worker_pid is not None:
                    try:
                        os.kill(worker_pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                process.communicate()


class LiveTranslationTests(unittest.TestCase):
    def setUp(self):
        self.context = mp.get_context('spawn')
        self.started = self.context.Event()
        self.release = self.context.Event()
        self.requests = self.context.Value('i', 0)
        self.events = []
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)
        def sink(value):
            with self.changed:
                self.events.append(value)
                self.changed.notify_all()
        self.service = LiveTranslation('en-zh', '/unused', sink, worker=controlled_worker,
                                       worker_args=(self.started, self.release, self.requests), context=self.context)

    def tearDown(self):
        self.service.close(timeout=0)

    def wait_for(self, predicate):
        with self.changed:
            return self.changed.wait_for(lambda: predicate(self.events), timeout=3)

    def test_old_result_cannot_replace_new_source_and_final_is_identified(self):
        self.service.accept(event(1, 'old'))
        self.assertTrue(self.started.wait(3))
        self.service.accept(event(2, 'new', 'final'))
        self.release.set()
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated new' for x in xs)))
        self.service.close(timeout=1)
        translations = [x for x in self.events if x['type'] == 'translation']
        self.assertEqual([(x['source_revision'], x['text'], x['status']) for x in translations],
                         [(2, 'translated new', 'final')])
        self.assertGreaterEqual(translations[0]['latency_seconds'], 0)
        originals = [x['text'] for x in self.events if x['type'] in ('provisional', 'final')]
        self.assertEqual(originals, ['old', 'new'])

    def test_unchanged_final_reuses_inflight_translation(self):
        self.service.accept(event(1, 'old'))
        self.assertTrue(self.started.wait(3))
        self.service.accept(event(2, 'old', 'final'))
        self.release.set()
        self.assertTrue(self.wait_for(lambda xs: any(x['type'] == 'translation' for x in xs)))
        self.service.close(timeout=1)
        translations = [x for x in self.events if x['type'] == 'translation']
        self.assertEqual([(x['source_revision'], x['text'], x['status']) for x in translations],
                         [(2, 'translated old', 'final')])
        self.assertEqual(self.requests.value, 1)

    def test_unchanged_queued_final_reuses_pending_slot(self):
        self.service.accept(event(1, 'old'))
        self.assertTrue(self.started.wait(3))
        self.service.accept(dict(event(1, 'queued'), utterance_id=2))
        self.service.accept(dict(event(2, 'queued', 'final'), utterance_id=2))
        self.release.set()
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated queued' for x in xs)))
        self.service.close(timeout=1)
        translated = [x for x in self.events if x.get('text') == 'translated queued']
        self.assertEqual([x['source_revision'] for x in translated], [2])
        self.assertEqual(self.requests.value, 2)

    def test_unchanged_final_after_result_reuses_translation(self):
        self.service.accept(event(1, 'hello'))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated hello' for x in xs)))
        self.service.accept(event(2, 'hello', 'final'))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('type') == 'translation' and
                                                    x.get('source_revision') == 2 for x in xs)))
        self.service.close(timeout=1)
        self.assertEqual(self.requests.value, 1)
        translations = [x for x in self.events if x['type'] == 'translation']
        self.assertEqual([(x['source_revision'], x['status']) for x in translations],
                         [(1, 'candidate'), (2, 'final')])

    def test_final_translation_is_not_replaced_by_a_late_source(self):
        self.service.accept(event(1, 'hello', 'final'))
        self.assertTrue(self.wait_for(lambda xs: any(x['type'] == 'translation' for x in xs)))
        self.service.accept(event(2, 'late'))
        self.service.close(timeout=1)
        translations = [x for x in self.events if x['type'] == 'translation']
        self.assertEqual([(x['source_revision'], x['status']) for x in translations], [(1, 'final')])
        self.assertEqual(self.requests.value, 1)
        sources = [x for x in self.events if x['type'] in ('provisional', 'revision', 'final')]
        self.assertEqual([(x['revision'], x['text']) for x in sources], [(1, 'hello')])

    def test_duplicate_and_older_source_versions_are_not_forwarded(self):
        self.service.accept(event(2, 'current'))
        self.service.accept(event(2, 'duplicate'))
        self.service.accept(event(1, 'older'))
        self.service.accept(event(3, 'current', 'final'))
        self.service.close(timeout=1)
        sources = [x for x in self.events if x['type'] in ('provisional', 'revision', 'final')]
        self.assertEqual([(x['revision'], x['text']) for x in sources],
                         [(2, 'current'), (3, 'current')])

    def test_unfinalized_translation_cache_is_bounded_and_eviction_recovers(self):
        self.service.pending_limit = 2
        for utterance in range(1, 5):
            self.service.accept(dict(event(1, f'text {utterance}'), utterance_id=utterance))
            self.assertTrue(self.wait_for(lambda xs: sum(x['type'] == 'translation' for x in xs) >= utterance))
        self.assertLessEqual(len(self.service.translations), 2)
        self.service.accept(dict(event(2, 'text 1', 'final'), utterance_id=1))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('type') == 'translation' and
                                                    x.get('utterance_id') == 1 and
                                                    x.get('source_revision') == 2 for x in xs)))
        self.assertEqual(self.requests.value, 5)

    def test_model_failure_keeps_original_and_identifies_interval(self):
        self.service.accept(event(1, 'error', 'final'))
        self.assertTrue(self.wait_for(lambda xs: any(x['type'] == 'translation_error' for x in xs)))
        error = next(x for x in self.events if x['type'] == 'translation_error')
        self.assertEqual((error['utterance_id'], error['source_revision'], error['start'], error['end'], error['reason']),
                         (1, 1, 0.0, 1.0, 'model_failed'))
        self.assertEqual(self.events[0]['text'], 'error')

    def test_rejected_review_with_empty_source_is_reported(self):
        source = dict(event(1, '', 'final', 'correction_rejected'),
                      review_text='Words detected in the audio')
        self.service.accept(source)
        self.service.close(timeout=1)
        errors = [x for x in self.events if x['type'] == 'translation_error']
        self.assertEqual([(x['utterance_id'], x['source_revision'], x['reason']) for x in errors],
                         [(1, 1, 'translation_source_unavailable')])
        self.assertEqual(self.events[0], source)

    def test_empty_silence_without_review_text_is_not_a_translation_failure(self):
        self.service.accept(event(1, '', 'final', 'local_audio_review'))
        self.service.close(timeout=1)
        self.assertFalse(any(x['type'] == 'translation_error' for x in self.events))

    def test_late_revision_cannot_replace_a_published_final(self):
        self.service.accept(event(2, 'new', 'final'))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated new' for x in xs)))
        self.service.accept(event(1, 'old'))
        self.release.set()
        self.service.close(timeout=1)
        translations = [x for x in self.events if x['type'] == 'translation']
        self.assertEqual([x['source_revision'] for x in translations], [2])

    def test_final_source_cannot_be_replaced_by_a_later_revision(self):
        self.service.accept(event(2, 'new', 'final'))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated new' for x in xs)))
        self.service.accept(event(3, 'later'))
        self.service.close(timeout=1)
        translations = [x for x in self.events if x['type'] == 'translation']
        self.assertEqual([x['source_revision'] for x in translations], [2])

    def test_stalled_model_is_reported_during_session(self):
        self.service.request_timeout = 0.1
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('reason') == 'translation_timeout' for x in xs)))
        self.assertFalse(any(x['type'] == 'translation' for x in self.events))

    def test_session_recovers_after_a_timed_out_translation(self):
        self.service.request_timeout = 0.2
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('reason') == 'translation_timeout' for x in xs)))
        self.service.accept(dict(event(1, 'next', 'final'), utterance_id=2))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated next' for x in xs)))
        errors = [x for x in self.events if x['type'] == 'translation_error']
        self.assertEqual([(x['utterance_id'], x['reason']) for x in errors], [(1, 'translation_timeout')])

    def test_timeout_reports_queued_work_and_restarts_only_after_old_worker_exits(self):
        self.service.request_timeout = 0.2
        old_process = self.service.process
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        self.service.accept(dict(event(1, 'queued', 'final'), utterance_id=2))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('reason') == 'translation_timeout' for x in xs)))
        self.service.accept(dict(event(1, 'recovered', 'final'), utterance_id=3))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated recovered' for x in xs)))
        errors = [x for x in self.events if x['type'] == 'translation_error']
        reasons = {x['utterance_id']: x['reason'] for x in errors}
        self.assertEqual(reasons[1], 'translation_timeout')
        queued_outcomes = [x for x in self.events if x.get('utterance_id') == 2 and
                           x['type'] in ('translation', 'translation_error')]
        self.assertEqual(len(queued_outcomes), 1)
        if queued_outcomes[0]['type'] == 'translation_error':
            self.assertEqual(queued_outcomes[0]['reason'], 'translation_deadline')
        self.assertFalse(old_process.is_alive())

    def test_timeout_preserves_queued_work_with_time_remaining(self):
        self.service.request_timeout = 1.2
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        time.sleep(0.8)
        self.service.accept(dict(event(1, 'queued', 'final'), utterance_id=2))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated queued' for x in xs)))
        outcomes = [x for x in self.events if x['type'] in ('translation', 'translation_error')]
        self.assertEqual([(x['utterance_id'], x.get('reason', x['type'])) for x in outcomes],
                         [(1, 'translation_timeout'), (2, 'translation')])

    def test_malformed_worker_response_reports_failure(self):
        self.service.close(timeout=0)
        self.service = LiveTranslation('en-zh', '/unused', self.events.append,
                                       worker=malformed_worker, context=self.context)
        self.service.accept(event(1, 'first', 'final'))
        limit = time.monotonic() + 3
        while not any(x.get('reason') == 'translation_unavailable' for x in self.events):
            if time.monotonic() >= limit:
                self.fail('Malformed worker response was not reported')
            time.sleep(0.01)

    def test_worker_exit_reports_failure_and_future_text_remains_available(self):
        self.service.close(timeout=0)
        self.service = LiveTranslation('en-zh', '/unused', self.events.append,
                                       worker=crashed_worker, context=self.context)
        self.service.accept(event(1, 'first', 'final'))
        limit = time.monotonic() + 3
        while not any(x.get('reason') == 'translation_unavailable' for x in self.events):
            if time.monotonic() >= limit:
                self.fail('Worker failure was not reported')
            time.sleep(0.01)
        self.service.accept(dict(event(1, 'second', 'final'), utterance_id=2))
        limit = time.monotonic() + 3
        while len([x for x in self.events if x.get('reason') == 'translation_unavailable']) < 2:
            if time.monotonic() >= limit:
                self.fail('Repeated worker failure was not reported')
            time.sleep(0.01)
        errors = [x for x in self.events if x.get('reason') == 'translation_unavailable']
        self.assertEqual([x['utterance_id'] for x in errors], [1, 2])
        self.assertIn('second', [x.get('text') for x in self.events])

    def test_recovers_after_worker_exit_or_initialization_failure(self):
        for fail_on_start in (False, True):
            with self.subTest(fail_on_start=fail_on_start):
                self.service.close(timeout=0)
                self.events.clear()
                failed_once = self.context.Event()
                self.service = LiveTranslation('en-zh', '/unused', self.events.append,
                    worker=recoverable_worker, worker_args=(failed_once, fail_on_start), context=self.context)
                self.service.accept(event(1, 'first', 'final'))
                deadline = time.monotonic() + 3
                while not any(x.get('reason') == 'translation_unavailable' for x in self.events):
                    if time.monotonic() >= deadline:
                        self.fail('Initial failure was not reported')
                    time.sleep(0.01)
                old_process = self.service.process
                self.service.accept(dict(event(1, 'second', 'final'), utterance_id=2))
                deadline = time.monotonic() + 3
                while not any(x.get('text') == 'translated second' for x in self.events):
                    if time.monotonic() >= deadline:
                        self.fail('Translation did not recover')
                    time.sleep(0.01)
                self.assertFalse(old_process.is_alive())
                self.assertEqual([x['utterance_id'] for x in self.events if x['type'] == 'translation_error'], [1])

    def test_oversized_input_is_reported_without_sending_it_to_worker(self):
        self.service.accept(event(1, 'x' * 20000, 'final'))
        errors = [x for x in self.events if x['type'] == 'translation_error']
        self.assertEqual([x['reason'] for x in errors], ['translation_input_too_long'])

    def test_queue_full_is_visible_for_affected_source(self):
        self.service.pending_limit = 1
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        second = dict(event(1, 'second', 'final'), utterance_id=2)
        third = dict(event(1, 'third', 'final'), utterance_id=3)
        self.service.accept(second)
        self.service.accept(third)
        errors = [x for x in self.events if x['type'] == 'translation_error']
        self.assertEqual([(x['utterance_id'], x['reason']) for x in errors], [(3, 'translation_queue_full')])
        self.release.set()
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated second' for x in xs)))

    def test_full_queue_keeps_final_and_reports_displaced_candidate(self):
        self.service.pending_limit = 2
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        earlier_final = dict(event(1, 'earlier final', 'final'), utterance_id=2)
        waiting_candidate = dict(event(1, 'waiting candidate'), utterance_id=3)
        incoming_final = dict(event(1, 'incoming final', 'final'), utterance_id=4)
        for source in (earlier_final, waiting_candidate, incoming_final):
            self.service.accept(source)

        errors = [x for x in self.events if x['type'] == 'translation_error']
        self.assertEqual([(x['utterance_id'], x['source_revision'], x['reason']) for x in errors],
                         [(3, 1, 'translation_queue_full')])
        self.assertIn(waiting_candidate, self.events)
        self.assertIn(incoming_final, self.events)
        self.release.set()
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated incoming final' for x in xs)))
        translations = [x for x in self.events if x['type'] == 'translation']
        self.assertEqual([(x['utterance_id'], x['status']) for x in translations],
                         [(1, 'final'), (2, 'final'), (4, 'final')])
        self.service.accept(dict(event(2, 'waiting candidate', 'final'), utterance_id=3))
        self.assertTrue(self.wait_for(lambda xs: any(x['type'] == 'translation' and
                                                    x['utterance_id'] == 3 and
                                                    x['source_revision'] == 2 and
                                                    x['status'] == 'final' for x in xs)))

    def test_queue_time_counts_toward_translation_deadline(self):
        self.service.close(timeout=0)
        self.events.clear()
        self.service = LiveTranslation('en-zh', '/unused', self.events.append,
                                       worker=slow_worker, context=self.context)
        self.service.request_timeout = 0.4
        for utterance in (1, 2, 3):
            self.service.accept(dict(event(1, str(utterance), 'final'), utterance_id=utterance))
        deadline = time.monotonic() + 3
        while not any(x.get('utterance_id') == 3 and x['type'] == 'translation_error' for x in self.events):
            if time.monotonic() >= deadline:
                self.fail('Queued translation exceeded its deadline without an error')
            time.sleep(0.01)
        self.service.close(timeout=1)
        self.assertFalse(any(x['type'] == 'translation' and x['utterance_id'] == 3 for x in self.events))
        self.assertEqual(len([x for x in self.events if x['type'] == 'final']), 3)

    def test_startup_delay_expires_queued_text_and_allows_later_text(self):
        self.service.close(timeout=0)
        self.events.clear()
        self.service = LiveTranslation('en-zh', '/unused', self.events.append,
                                       worker=slow_start_worker, context=self.context)
        self.service.request_timeout = 0.3
        self.service.accept(event(1, 'first', 'final'))
        deadline = time.monotonic() + 3
        while not any(x.get('reason') == 'translation_deadline' for x in self.events):
            if time.monotonic() >= deadline:
                self.fail('Startup delay did not expire queued text')
            time.sleep(0.01)
        with self.service.changed:
            self.assertTrue(self.service.changed.wait_for(lambda: self.service.ready, timeout=3))
        self.service.accept(dict(event(1, 'second', 'final'), utterance_id=2))
        deadline = time.monotonic() + 3
        while not any(x.get('text') == 'translated second' for x in self.events):
            if time.monotonic() >= deadline:
                self.fail('Ready worker did not translate subsequent text')
            time.sleep(0.01)
        self.assertFalse(any(x.get('text') == 'translated first' for x in self.events))

    def test_shutdown_discards_stalled_work_and_finishes(self):
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        before = time.monotonic()
        self.service.close(timeout=0.1)
        self.assertLess(time.monotonic() - before, 2)
        self.assertTrue(any(x.get('reason') == 'translation_deadline' for x in self.events))
        self.assertFalse(self.service.worker_alive())


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] in ('--signal-test', '--signal-drain-test'):
        import live_translation
        worker = signal_test_worker if sys.argv[1] == '--signal-test' else signal_drain_worker
        live_translation.LiveTranslation.__init__.__kwdefaults__['worker'] = worker
        sys.argv = [sys.argv[0], '--direction', 'en-zh', '--model-dir', sys.argv[2]]
        live_translation.main()
    else:
        unittest.main()
