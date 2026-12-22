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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from live_translation import (BidirectionalTranslation, DeliveryTracker, LiveTranslation, translation_complete,
                              translation_repeats, unmatched_english_phrases, unmatched_years,
                              validate_model_direction)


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


def signal_test_worker(connection, direction, model_dir, cpu_threads):
    assert cpu_threads == 4
    Path(model_dir).write_text(str(os.getpid()))
    connection.send(('ready',))
    while True:
        time.sleep(1)


def signal_drain_worker(connection, direction, model_dir, cpu_threads):
    assert cpu_threads == 4
    Path(model_dir).write_text('ready')
    connection.send(('ready',))
    while True:
        job, text = connection.recv()
        connection.send(('result', job, 'translated ' + text))


def event(revision, text, kind='provisional', reason='endpoint'):
    return {'type': kind, 'utterance_id': 1, 'revision': revision,
            'start': 0.0, 'end': 1.0, 'text': text, 'reason': reason}


def thread_probe_worker(connection, direction, model_dir, cpu_threads):
    connection.send(('ready',))
    while True:
        job, _ = connection.recv()
        connection.send(('result', job, f'{direction} {cpu_threads}'))


class ModelDirectionTests(unittest.TestCase):
    def test_only_matching_final_translation_resolves_delivery(self):
        tracker = DeliveryTracker()
        end = {'type': 'run_end', 'status': 'completed'}
        tracker.observe(event(1, 'hello'))
        tracker.observe(dict(type='translation_error', utterance_id=1, source_revision=1,
                             reason='translation_timeout', direction='en-zh'))
        tracker.observe(event(2, 'hello', 'final'))
        reply = dict(type='translation', utterance_id=1, source_revision=2, status='final')
        tracker.observe(dict(reply, source_revision=1))
        tracker.observe(dict(reply, status='candidate'))
        tracker.observe(dict(reply, utterance_id=2))
        pending = tracker.finish(end, require_translations=True)
        self.assertEqual(pending['error'], 'translation_incomplete')
        self.assertEqual(pending['untranslated_finals'], [
            dict(utterance_id=1, source_revision=2, start=0.0, end=1.0, reason='translation_missing')])
        tracker.observe(reply)
        self.assertEqual(tracker.finish(end, require_translations=True), end)

    def test_delivery_gaps_do_not_override_source_failures(self):
        tracker = DeliveryTracker()
        tracker.observe(event(1, 'hello'))
        tracker.observe(dict(event(1, 'missing', 'final'), utterance_id=2))
        tracker.observe(dict(event(1, '  ', 'final'), utterance_id=3))
        tracker.observe(dict(event(1, 'also missing', 'final'), utterance_id=4))
        for uid in (4, 2):
            tracker.observe(dict(type='translation_error', utterance_id=uid, source_revision=1,
                                 reason='translation_deadline', direction='en-zh'))
        for end, expected in (({'type': 'run_end'}, 'source_incomplete'),
                              ({'type': 'run_end', 'status': 'failed', 'error': 'capture_failed'}, 'capture_failed')):
            report = tracker.finish(end, require_translations=True)
            self.assertEqual(report['error'], expected)
            self.assertEqual([x['utterance_id'] for x in report['unfinished_utterances']], [1])
            self.assertEqual([x['utterance_id'] for x in report['untranslated_finals']], [2, 4])

    def test_translation_gaps_are_reported_and_optionally_fail_the_pipeline(self):
        end = dict(type='run_end', status='completed', received_samples=64000)
        records = [event(1, '2025', 'final'),
                   dict(event(2, '', 'final', 'correction_rejected'), review_text='待复核', utterance_id=2),
                   dict(event(1, 'hello', 'final'), utterance_id=3),
                   dict(event(1, ' ', 'final'), utterance_id=4), end]
        gaps = [dict(utterance_id=1, source_revision=1, start=0.0, end=1.0,
                     direction='undetermined', reason='translation_direction_uncertain'),
                dict(utterance_id=2, source_revision=2, start=0.0, end=1.0,
                     direction='undetermined', reason='translation_source_unavailable')]
        for strict in (False, True):
            flags = ['--require-final-translations'] if strict else []
            completed = subprocess.run(
                [sys.executable, __file__, '--thread-probe', '--direction', 'both',
                 '--model-dir', '/unused', *flags],
                input=''.join(json.dumps(x) + '\n' for x in records),
                capture_output=True, text=True, timeout=8)
            self.assertEqual(completed.returncode, int(strict), completed.stderr)
            rows = list(map(json.loads, completed.stdout.splitlines()))
            self.assertEqual([r for r in rows if r['type'] == 'final'], records[:-1])
            self.assertEqual([r['utterance_id'] for r in rows if r['type'] == 'translation'], [3])
            expected = dict(end, untranslated_finals=gaps)
            if strict:
                expected.update(status='failed', error='translation_incomplete')
            self.assertEqual(rows[-1], expected)

    def test_thread_budget_reaches_each_direction_and_preserves_default(self):
        for mode, flags, expected in (
                ('both', [], ['en-zh 4', 'zh-en 4']),
                ('both', ['--cpu-threads', '2'], ['en-zh 2', 'zh-en 2']),
                ('en-zh', ['--cpu-threads', '2', '--require-final-translations'], ['en-zh 2'])):
            with self.subTest(mode=mode, flags=flags):
                rows = [event(1, 'tomorrow', 'final')]
                if mode == 'both':
                    rows.append(dict(event(1, '明天', 'final'), utterance_id=2))
                rows.append({'type': 'run_end', 'status': 'completed'})
                completed = subprocess.run(
                    [sys.executable, __file__, '--thread-probe', '--direction', mode,
                     '--model-dir', '/unused', *flags],
                    input=''.join(json.dumps(x) + '\n' for x in rows),
                    capture_output=True, text=True, timeout=8)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                events = list(map(json.loads, completed.stdout.splitlines()))
                self.assertEqual([x for x in events if x['type'] != 'translation'], rows)
                self.assertEqual(sorted(x['text'] for x in events if x['type'] == 'translation'), expected)

    def test_unsupported_thread_count_stops_before_loading_models(self):
        result = subprocess.run(
            [sys.executable, ROOT / 'src/live_translation.py',
             '--direction', 'both', '--model-dir', '/unused', '--cpu-threads', '0'],
            input='', capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertIn('--cpu-threads', result.stderr)
        self.assertEqual(result.stdout, '')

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

    @unittest.skipUnless(os.name == 'posix', 'requires POSIX process-group signals')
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

    def replay_source(self, *records):
        with tempfile.TemporaryDirectory() as directory:
            completed = subprocess.run(
                [sys.executable, __file__, '--signal-drain-test', str(Path(directory) / 'ready')],
                input=''.join(json.dumps(row) + '\n' for row in records),
                capture_output=True, text=True, timeout=8)
        return completed.returncode, [json.loads(line) for line in completed.stdout.splitlines()]

    def test_missing_finals_cannot_report_success_or_promote_a_candidate(self):
        first = event(1, 'preview', reason='streaming')
        replacement = dict(event(3, 'latest', 'revision'), end=1.5)
        second = dict(event(1, 'next', reason='streaming'), utterance_id=2, start=1.5, end=2.0)
        code, events = self.replay_source(
            first, replacement, second, event(2, 'obsolete', 'final'),
            {'type': 'run_end', 'status': 'completed', 'received_samples': 32000})
        self.assertEqual(code, 1)
        self.assertEqual(events[-1], {
            'type': 'run_end', 'status': 'failed', 'error': 'source_incomplete', 'received_samples': 32000,
            'unfinished_utterances': [
                {'utterance_id': 1, 'source_revision': 3, 'start': 0.0, 'end': 1.5},
                {'utterance_id': 2, 'source_revision': 1, 'start': 1.5, 'end': 2.0},
            ]})
        self.assertEqual([e for e in events if e['type'] != 'translation'][:-1], [first, replacement, second])
        self.assertEqual([e['status'] for e in events if e['type'] == 'translation'], ['candidate'])

    def test_source_count_detects_entire_missing_turns_and_keeps_valid_translations(self):
        end = dict(type='run_end', status='completed', utterance_count=7)
        first = dict(event(1, 'received', 'final'), utterance_id=3)
        silent = dict(event(1, '', 'final'), utterance_id=6)
        code, rows = self.replay_source(silent, first, first, end)
        self.assertEqual(code, 1)
        self.assertEqual(rows[-1], dict(end, status='failed', error='source_incomplete',
                                        missing_final_ranges=[[1, 2], [4, 5], [7, 7]]))
        self.assertEqual([r['text'] for r in rows if r['type'] == 'translation'], ['translated received'])

    def test_source_count_accepts_empty_and_reordered_finals_but_not_out_of_range_ids(self):
        end = dict(type='run_end', status='completed', utterance_count=0)
        tracker = DeliveryTracker()
        self.assertEqual(tracker.finish(end), end)
        tracker.observe(dict(event(1, ' ', 'final'), utterance_id=2))
        tracker.observe(event(1, '', 'final'))
        self.assertEqual(tracker.finish(dict(end, utterance_count=2)), dict(end, utterance_count=2))
        self.assertEqual(tracker.finish(dict(end, utterance_count=1)),
                         dict(end, utterance_count=1, status='failed', error='source_incomplete',
                              highest_observed_id=2))

    def test_source_count_never_expands_declared_total_or_masks_the_first_error(self):
        tracker = DeliveryTracker()
        tracker.observe(event(1, 'untranslated', 'final'))
        end = dict(type='run_end', status='completed', utterance_count=2**64-1)
        report = tracker.finish(end, require_translations=True)
        self.assertEqual(report['error'], 'source_incomplete')
        self.assertEqual(report['missing_final_ranges'], [[2, 2**64-1]])
        self.assertEqual(report['untranslated_finals'][0]['utterance_id'], 1)
        failure = dict(end, status='failed', error='capture_failed')
        self.assertEqual(tracker.finish(failure, require_translations=True), dict(report, error='capture_failed'))

    def test_source_count_distinguishes_missing_turns_from_unfinished_previews(self):
        end = dict(type='run_end', status='completed', utterance_count=4)
        code, rows = self.replay_source(event(1, '', 'final'),
                                        dict(event(2, 'pending', reason='streaming'), utterance_id=2),
                                        dict(event(1, 'stale', 'final'), utterance_id=2),
                                        dict(event(1, '', 'final'), utterance_id=4), end)
        self.assertEqual(code, 1)
        self.assertEqual(rows[-1], dict(end, status='failed', error='source_incomplete',
                                        missing_final_ranges=[[2, 3]], unfinished_utterances=[
                                            dict(utterance_id=2, source_revision=2, start=0.0, end=1.0)]))

    def test_unfinished_source_preserves_upstream_failure_or_interruption(self):
        for tail, reason in (([], 'source_interrupted'),
                             ([{'type': 'run_end', 'status': 'failed', 'error': 'capture_failed'}], 'capture_failed'),
                             ([{'type': 'final'}], 'source_invalid_event')):
            with self.subTest(reason=reason):
                code, events = self.replay_source(event(1, 'partial', reason='streaming'), *tail)
                self.assertEqual(code, 1)
                self.assertEqual(events[-1], {
                    'type': 'run_end', 'status': 'failed', 'error': reason,
                    'unfinished_utterances': [{'utterance_id': 1, 'source_revision': 1, 'start': 0.0, 'end': 1.0}]})

    def test_finalized_turn_and_empty_silence_leave_clean_end(self):
        end = {'type': 'run_end'}
        code, events = self.replay_source(
            event(1, 'hello'), event(2, 'hello', 'final'), event(3, 'late'),
            dict(event(1, '  '), utterance_id=2), end)
        self.assertEqual(code, 0)
        self.assertEqual(events[-1], end)
        self.assertEqual([e['text'] for e in events if e.get('status') == 'final'], ['translated hello'])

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

    def test_invalid_source_fields_never_drop_the_termination_event(self):
        valid = event(1, 'last sentence', 'final')
        invalid = [None, {'type': 'final'}, dict(valid, revision=True), dict(valid, start=2),
                   dict(valid, text=None), dict(valid, end=float('nan')), dict(valid, text='\ud800'),
                   {'type': 'run_end', 'status': 'unexpected'}, {'type': 'run_end', 'untranslated_finals': []},
                   {'type': 'translation', 'utterance_id': 1, 'source_revision': 1, 'status': 'final'},
                   {'type': 'translation_error'}]
        invalid.extend(dict(type='run_end', utterance_count=n) for n in (None, True, -1, 1.5, 2**64))
        invalid.extend({'type': 'run_end', key: []} for key in
                       ('missing_final_ranges', 'highest_observed_id', 'unfinished_utterances'))
        with tempfile.TemporaryDirectory() as directory:
            for line in [json.dumps(item).encode() for item in invalid] + [b'"\xff"']:
                with self.subTest(line=line):
                    completed = subprocess.run(
                        [sys.executable, __file__, '--signal-drain-test', str(Path(directory) / 'ready')],
                        input=json.dumps(valid).encode() + b'\n' + line + b'\n', capture_output=True, timeout=8)
                    events = [json.loads(output) for output in completed.stdout.splitlines()]
                    self.assertEqual(completed.returncode, 1)
                    self.assertEqual([item['type'] for item in events], ['final', 'translation', 'run_end'])
                    self.assertEqual(events[-1], {'type': 'run_end', 'status': 'failed',
                        'error': 'source_invalid_event'})
                    self.assertNotIn(b'Traceback', completed.stderr)

    def test_generation_at_token_limit_is_incomplete_even_with_eos(self):
        self.assertTrue(translation_complete([0, 4, 2], eos_token_id=2, max_new_tokens=3))
        self.assertFalse(translation_complete([0, 4, 4, 2], eos_token_id=2, max_new_tokens=3))
        self.assertFalse(translation_complete([0, 4, 4], eos_token_id=2, max_new_tokens=3))

    def test_repeated_chinese_output_is_flagged_unless_present_in_source(self):
        self.assertTrue(translation_repeats('FOOD TAKES DILE AND DIAMONDS', '食物 食 食 食 食 食 食 食 食'))
        self.assertFalse(translation_repeats('食食食食食食', '食 食 食 食 食 食'))
        self.assertFalse(translation_repeats('Thank you', '谢谢谢谢'))
        self.assertFalse(translation_repeats('A large number', '111111'))

    def test_flags_repeated_punctuation_and_phrases_without_hiding_source_repetition(self):
        phrase = 'check the date, '
        self.assertTrue(translation_repeats('确认日期', phrase * 4))
        self.assertTrue(translation_repeats('Please send the invoice.', '请寄 . . . . . . . .'))
        self.assertFalse(translation_repeats('......', '等一下......'))
        self.assertFalse(translation_repeats(phrase * 4, phrase * 4))
        self.assertFalse(translation_repeats('确认日期', phrase * 2))

    def test_year_review_is_bidirectional_and_keeps_digit_boundaries(self):
        self.assertEqual(unmatched_years('二〇二五年', 'in 2025'), [])
        self.assertEqual(unmatched_years('2024 and 2026', '２０２６年和二零二四年'), [])
        self.assertEqual(unmatched_years('二零二五年', 'in 12025'), ['2025'])
        self.assertEqual(unmatched_years('in 2025', '二零二四年'), ['2024'])
        self.assertEqual(unmatched_years('预算三千元', '3000'), [])

    def test_missing_english_phrases_are_literal_original_spans(self):
        self.assertEqual(unmatched_english_phrases(
            "请确认 Design Review 和 New York 的 Design Review 时间",
            "Please confirm the time."), ["Design Review", "New York"])
        self.assertEqual(unmatched_english_phrases(
            "明天开 weekly  project meeting", "Tomorrow's weekly call."), ["project meeting"])
        self.assertEqual(unmatched_english_phrases(
            "我们 don’t approve 这项", "We don't accept it."), [])
        self.assertEqual(unmatched_english_phrases("请核实 C P U 型号", "Check the CPU model."), [])
        self.assertEqual(unmatched_english_phrases("项目 New York", "Newark is a city."), ["New York"])

    def test_never_join_missing_words_across_boundaries(self):
        for source in ("New York", "今天 meeting", "预订 New，York", "订 New 到 York", "核对 Q2 plan",
                       "核对 new and old", "请确认 Plan A"):
            with self.subTest(source=source):
                self.assertEqual(unmatched_english_phrases(source, "Check and confirm PLAN."), [])

    def test_model_direction_must_match_the_requested_direction(self):
        validate_model_direction('en-zh', 'eng', 'zho')
        validate_model_direction('zh-en', 'zho', 'eng')
        with self.assertRaises(ValueError):
            validate_model_direction('zh-en', 'eng', 'zho')
        with self.assertRaises(ValueError):
            validate_model_direction('en-zh', None, None)

    @unittest.skipUnless(os.name == 'posix', 'requires catchable SIGTERM and POSIX process probing')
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


class BidirectionalTests(unittest.TestCase):
    def setUp(self):
        context = mp.get_context('spawn')
        self.started = context.Event()
        self.release = context.Event()
        self.requests = context.Value('i', 0)
        self.events = []
        self.service = BidirectionalTranslation(
            '/unused', self.events.append, worker=controlled_worker,
            worker_args=(self.started, self.release, self.requests), context=context)

    def tearDown(self):
        self.service.close(timeout=0)
        self.assertTrue(all(not s.worker_alive() for s in self.service.services))

    def test_alternating_turns_and_unknown_direction(self):
        rows = [dict(event(1, text, 'final'), utterance_id=i)
                for i, text in enumerate(['Start', '开始', '项目 status', '2026', '', 'Done'], 1)]
        for row in rows:
            self.service.accept(row)
        self.service.close()
        self.assertEqual([e for e in self.events if e['type'] == 'final'], rows)
        translated = [e for e in self.events if e['type'] == 'translation']
        self.assertEqual(sorted((e['utterance_id'], e['direction']) for e in translated),
                         [(1, 'en-zh'), (2, 'zh-en'), (6, 'en-zh')])
        errors = [e for e in self.events if e['type'] == 'translation_error']
        self.assertEqual([e['utterance_id'] for e in errors], [3, 4])
        self.assertTrue(all(e['direction'] == 'undetermined' and
                            e['reason'] == 'translation_direction_uncertain' for e in errors))

    def test_cross_language_revision_invalidates_pending_and_active_work(self):
        self.service.accept(event(1, 'old'))
        self.assertTrue(self.started.wait(3))
        self.service.accept(dict(event(1, 'pending'), utterance_id=2))
        self.service.accept(event(2, '请核对', 'final'))
        self.service.accept(dict(event(2, '金额', 'final'), utterance_id=2))
        self.service.accept(event(3, 'late', 'final'))
        self.release.set()
        self.service.close()
        self.assertEqual(self.requests.value, 3)
        outputs = [e for e in self.events if e['type'] in ('translation', 'translation_error')]
        self.assertEqual([(e['direction'], e['source_revision'], e['text']) for e in outputs],
                         [('zh-en', 2, 'translated 请核对'), ('zh-en', 2, 'translated 金额')])
        self.assertNotIn('late', [e.get('text') for e in self.events])

    def test_stalled_direction_does_not_block_the_other(self):
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        self.service.accept(dict(event(1, '明天', 'final'), utterance_id=2))
        deadline = time.monotonic() + 2
        while not any(e.get('text') == 'translated 明天' for e in self.events) and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(self.events[-1].get('text'), 'translated 明天')
        self.service.close(timeout=.1)
        self.assertEqual(self.events[-1]['reason'], 'translation_deadline')
        self.assertEqual(self.events[-1]['direction'], 'en-zh')

    def test_explicit_mixed_language_only_applies_to_mixed_turns(self):
        self.service.mixed_source = 'zh'
        self.service.accept(event(1, '项目 meeting', 'final'))
        self.service.accept(dict(event(1, 'Monday', 'final'), utterance_id=2))
        self.service.accept(dict(event(1, '300', 'final'), utterance_id=3))
        self.service.close()
        self.assertEqual(sorted((e['utterance_id'], e['direction']) for e in self.events if 'direction' in e),
                         [(1, 'zh-en'), (2, 'en-zh'), (3, 'undetermined')])

    def test_cached_mixed_translation_rechecks_only_the_current_source(self):
        english, chinese = self.service.services
        self.service.mixed_source = 'zh'
        source = '二零二五年开 annual meeting'
        chinese.translations[1] = (source, 'In 2024.')
        self.service.accept(event(1, source))
        self.service.accept(event(2, source, 'final'))
        replies = [e for e in self.events if e['type'] == 'translation']
        self.assertEqual([(e['source_revision'], e['status']) for e in replies],
                         [(1, 'candidate'), (2, 'final')])
        for reply in replies:
            self.assertEqual(reply['english_review'], ['annual meeting'])
            self.assertEqual(reply['year_review'], ['2025'])
            self.assertEqual(reply['text'], 'In 2024.')
        self.service.mixed_source = 'en'
        english.translations[2] = (source, '年度会议')
        self.service.accept(dict(event(1, source, 'final'), utterance_id=2))
        self.assertEqual(self.events[-1]['direction'], 'en-zh')
        self.assertNotIn('english_review', self.events[-1])
        self.assertFalse(any('english_review' in e for e in self.events if e['type'] != 'translation'))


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

    def test_cached_translation_keeps_year_warning_for_new_revision(self):
        self.service.translations[1] = ('二零二四年', 'in 2025')
        self.service.accept(event(2, '二零二四年', 'final'))
        self.assertEqual(self.events[-1]['year_review'], ['2024'])
        self.assertEqual(self.events[-1]['source_revision'], 2)
        self.assertEqual(self.events[-1]['text'], 'in 2025')
        self.assertEqual(self.events[0]['text'], '二零二四年')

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
        self.assertEqual((error['utterance_id'], error['source_revision'], error['start'],
            error['end'], error['reason']),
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

    def test_delivery_timeout_discards_late_reply_and_keeps_healthy_worker(self):
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        process = self.service.process
        with self.service.changed:
            # Simulate time spent queued before dispatch without sleeping for the deadline.
            self.service.active[1]['_received_at'] -= self.service.request_timeout
        self.assertTrue(self.wait_for(lambda xs: any(x.get('reason') == 'translation_timeout' for x in xs)))
        self.service.accept(dict(event(1, 'next', 'final'), utterance_id=2))
        with self.service.changed:
            self.assertIs(self.service.process, process)
            self.release.set()
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated next' for x in xs)))
        self.assertIs(self.service.process, process)
        self.assertEqual([(x['utterance_id'], x['type']) for x in self.events
                          if x['type'] in ('translation_error', 'translation')],
                         [(1, 'translation_error'), (2, 'translation')])

    def test_backlog_favors_earliest_feasible_final_without_dropping_others(self):
        self.service.accept(event(1, 'old', 'final'))
        self.assertTrue(self.started.wait(3))
        with self.service.changed:
            for i in range(2, 6):
                kind = 'provisional' if i == 3 else 'final'
                self.service.accept(dict(event(1, str(i), kind), utterance_id=i))
            self.service.pending[2]['_received_at'] -= 1.7
            self.service.dispatched_at -= 1.0
            self.release.set()
        self.assertTrue(self.wait_for(lambda xs: len([x for x in xs if x['type'] == 'translation']) == 5))
        self.assertEqual([x['utterance_id'] for x in self.events if x['type'] == 'translation'],
                         [1, 4, 2, 5, 3])

    def test_unchanged_final_does_not_restart_stalled_worker_clock(self):
        self.service.accept(event(1, 'old'))
        self.assertTrue(self.started.wait(3))
        process = self.service.process
        with self.service.changed:
            self.service.dispatched_at -= self.service.request_timeout
            self.service.accept(event(2, 'old', 'final'))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('reason') == 'translation_timeout' for x in xs)))
        self.service.accept(dict(event(1, 'next', 'final'), utterance_id=2))
        self.assertTrue(self.wait_for(lambda xs: any(x.get('text') == 'translated next' for x in xs)))
        self.assertFalse(process.is_alive())
        self.assertEqual([x['source_revision'] for x in self.events if x['type'] == 'translation_error'], [2])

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
    if sys.argv[1:2] == ['--thread-probe']:
        import live_translation
        live_translation.LiveTranslation.__init__.__kwdefaults__['worker'] = thread_probe_worker
        del sys.argv[1]
        live_translation.main()
    elif len(sys.argv) == 3 and sys.argv[1] in ('--signal-test', '--signal-drain-test'):
        import live_translation
        worker = signal_test_worker if sys.argv[1] == '--signal-test' else signal_drain_worker
        live_translation.LiveTranslation.__init__.__kwdefaults__['worker'] = worker
        sys.argv = [sys.argv[0], '--direction', 'en-zh', '--model-dir', sys.argv[2]]
        live_translation.main()
    else:
        unittest.main()
