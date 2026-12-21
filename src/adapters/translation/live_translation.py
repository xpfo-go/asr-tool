#!/usr/bin/env python3
"""Add experimental local translation candidates to an ASR live JSONL stream."""

import argparse
from collections import OrderedDict
import json
import multiprocessing as mp
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time

from domains.translation.delivery import DeliveryTracker, rejected_only
from domains.translation.quality import (
        translation_complete, translation_repeats, unmatched_english_phrases, unmatched_years,
    )


def validate_model_direction(direction, source, target):
    expected = {'en-zh': ('eng', 'zho'), 'zh-en': ('zho', 'eng')}
    if expected.get(direction) != (source, target):
        raise ValueError('Model language direction does not match the request')


def model_worker(connection, direction, model_dir, cpu_threads=4):
    try:
        import torch
        from transformers import MarianMTModel, MarianTokenizer

        torch.set_num_threads(cpu_threads)
        tokenizer = MarianTokenizer.from_pretrained(model_dir, local_files_only=True)
        validate_model_direction(direction, tokenizer.source_lang, tokenizer.target_lang)
        model = MarianMTModel.from_pretrained(model_dir, local_files_only=True).eval()
        prefix = '>>cmn_Hans<< ' if direction == 'en-zh' else ''
        if prefix and tokenizer.convert_tokens_to_ids(prefix.strip()) == tokenizer.unk_token_id:
            raise ValueError('Model does not support the Chinese target token')
        connection.send(('ready',))
        while True:
            request = connection.recv()
            if request is None:
                break
            job, text = request
            try:
                tokens = tokenizer(prefix + text, return_tensors='pt')
                max_new_tokens = 128
                with torch.inference_mode():
                    ids = model.generate(**tokens, max_new_tokens=max_new_tokens)[0].tolist()
                if not translation_complete(ids, tokenizer.eos_token_id, max_new_tokens):
                    connection.send(('error', job, 'translation_incomplete'))
                    continue
                translation = tokenizer.decode(ids, skip_special_tokens=True).strip()
                if not translation:
                    connection.send(('error', job, 'translation_empty'))
                elif translation_repeats(text, translation):
                    connection.send(('error', job, 'translation_repetition'))
                else:
                    connection.send(('result', job, translation))
            except Exception:
                connection.send(('error', job, 'translation_failed'))
    except Exception as error:
        print(f"[translation] model initialization failed: {error}", file=sys.stderr, flush=True)
        try:
            connection.send(('unavailable',))
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        connection.close()


class SourceState:
    def __init__(self):
        self.lock = threading.RLock()
        self.latest = {}


class LiveTranslation:
    """Serialize source updates and publish candidates only for current revisions."""

    def __init__(self, direction, model_dir, sink, *, worker=model_worker,
                 worker_args=(), context=None, pending_limit=32, source=None):
        if direction not in ('en-zh', 'zh-en') or pending_limit < 1:
            raise ValueError('Invalid translation configuration')
        self.direction = direction
        self.sink = sink
        self.pending_limit = pending_limit
        source = source or SourceState()
        self.lock = source.lock
        self.changed = threading.Condition(self.lock)
        self.pending = OrderedDict()
        self.latest = source.latest
        self.translations = OrderedDict()
        self.active = None
        self.dispatched_at = None
        self.last_duration = 0
        self.next_job = 1
        self.ready = False
        self.request_timeout = 2.5
        self.failed = False
        self.closed = False
        self.context = context or mp.get_context('spawn')
        self.worker = worker
        self.worker_args = (direction, model_dir, *worker_args)
        self._start_worker()
        self.reader = threading.Thread(target=self._read_worker, daemon=True)
        self.reader.start()

    def _start_worker(self):
        connection, child = self.context.Pipe()
        process = self.context.Process(target=self.worker, args=(child, *self.worker_args), daemon=True)
        try:
            process.start()
        except Exception:
            connection.close()
            raise
        finally:
            child.close()
        self.connection = connection
        self.process = process
        self.ready = False
        self.started_at = time.monotonic()

    def _error(self, event, reason):
        self.sink({'type': 'translation_error', 'utterance_id': event['utterance_id'],
                   'source_revision': event['revision'], 'start': event['start'],
                   'end': event['end'], 'direction': self.direction, 'reason': reason,
                   'latency_seconds': time.monotonic() - event['_received_at']})

    def _current(self, event):
        return self.latest.get(event['utterance_id'], (0, False))[0] == event['revision']

    def _expire_pending(self, now):
        for utterance, event in list(self.pending.items()):
            if now - event['_received_at'] >= self.request_timeout:
                del self.pending[utterance]
                if self._current(event):
                    self._error(event, 'translation_deadline')
        self.changed.notify_all()

    def _send_next(self):
        now = time.monotonic()
        self._expire_pending(now)
        if not self.ready or self.failed or self.active or not self.pending:
            return
        # Keep FIFO among finals with enough time for a run like the last one.
        # Leave skipped items queued: a faster reply may still free up time.
        finals = [e for e in self.pending.values() if e['type'] == 'final']
        candidates = finals or list(self.pending.values())
        event = next((e for e in candidates
                      if now - e['_received_at'] + self.last_duration < self.request_timeout),
                     candidates[-1])
        del self.pending[event['utterance_id']]
        self.dispatched_at = now
        job = self.next_job
        self.next_job += 1
        self.active = (job, event)
        try:
            self.connection.send((job, event['text']))
        except (BrokenPipeError, EOFError, OSError):
            self._worker_failed()

    def _worker_failed(self, reason='translation_unavailable'):
        if self.failed or self.closed:
            return
        self.failed = True
        if self.active:
            _, event = self.active
            if event is not None and self._current(event):
                self._error(event, reason)
            self.active = None
        for event in self.pending.values():
            if self._current(event):
                self._error(event, 'translation_unavailable')
        self.pending.clear()
        self.changed.notify_all()

    def _read_worker(self):
        connection = self.connection
        try:
            while True:
                if not connection.poll(0.1):
                    with self.changed:
                        if self.closed or connection is not self.connection:
                            return
                        now = time.monotonic()
                        self._expire_pending(now)
                        # Expire delivery once. Queue time is not worker execution time.
                        timed_out = self.active and now - self.dispatched_at >= self.request_timeout
                        if self.active:
                            job, event = self.active
                            if event is not None and (timed_out or
                                    now - event['_received_at'] >= self.request_timeout):
                                if self._current(event):
                                    self._error(event, 'translation_timeout')
                                self.active = (job, None)
                                self.changed.notify_all()
                        startup_timed_out = not self.ready and now - self.started_at >= 30
                        if timed_out or startup_timed_out:
                            if startup_timed_out:
                                self._worker_failed('translation_timeout')
                            else:
                                self.active = None
                            self.process.terminate()
                            if startup_timed_out:
                                return
                            self.process.join(timeout=1)
                            if self.process.is_alive():
                                self.process.kill()
                                self.process.join()
                            self.connection.close()
                            try:
                                self._start_worker()
                            except (OSError, RuntimeError) as error:
                                print(f'[translation] model restart failed: {error}', file=sys.stderr, flush=True)
                                self._worker_failed()
                                return
                            connection = self.connection
                    continue
                response = connection.recv()
                with self.changed:
                    if self.closed or connection is not self.connection:
                        return
                    if not isinstance(response, tuple) or not response:
                        self._worker_failed()
                        return
                    kind = response[0]
                    if kind == 'ready' and len(response) == 1 and not self.ready:
                        self.ready = True
                        self._send_next()
                    elif (kind in ('result', 'error') and len(response) == 3 and
                          isinstance(response[2], str) and response[2] and self.active and
                          response[1] == self.active[0]):
                        _, event = self.active
                        self.active = None
                        self.last_duration = time.monotonic() - self.dispatched_at
                        if event is not None and self._current(event):
                            if time.monotonic() - event['_received_at'] >= self.request_timeout:
                                self._error(event, 'translation_timeout')
                            elif kind == 'result':
                                if event['type'] != 'final':
                                    self.translations[event['utterance_id']] = (event['text'], response[2])
                                    while len(self.translations) > self.pending_limit:
                                        self.translations.popitem(last=False)
                                self._publish(event, response[2])
                            else:
                                self._error(event, response[2])
                        self._send_next()
                        self.changed.notify_all()
                    else:
                        self._worker_failed()
                        return
        except (EOFError, OSError):
            with self.changed:
                if connection is self.connection:
                    self._worker_failed()

    def _restart_failed_worker(self):
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=1)
            if self.process.is_alive():
                self.process.kill()
        self.process.join()
        self.connection.close()
        try:
            self._start_worker()
        except (OSError, RuntimeError) as error:
            print(f'[translation] model restart failed: {error}', file=sys.stderr, flush=True)
            return
        self.failed = False
        self.reader = threading.Thread(target=self._read_worker, daemon=True)
        self.reader.start()

    def accept(self, event):
        with self.changed:
            if self.closed:
                raise RuntimeError('Translation stream is closed')
            dispatch(event, [self], self.sink)

    def _publish(self, event, translation):
        result = {'type': 'translation', 'utterance_id': event['utterance_id'],
                  'source_revision': event['revision'], 'start': event['start'], 'end': event['end'],
                  'direction': self.direction, 'status': 'final' if event['type'] == 'final' else 'candidate',
                  'text': translation, 'latency_seconds': time.monotonic() - event['_received_at']}
        if years := unmatched_years(event['text'], translation):
            result['year_review'] = years
        if self.direction == 'zh-en':
            if phrases := unmatched_english_phrases(event['text'], translation):
                result['english_review'] = phrases
        self.sink(result)

    def _enqueue(self, event, cached):
        utterance, revision = event['utterance_id'], event['revision']
        if cached and cached[0] == event['text']:
            self._publish(event, cached[1])
            if event['type'] != 'final':
                self.translations[utterance] = cached
            return
        if not event['text'].strip():
            if rejected_only(event):
                self._error(event, 'translation_source_unavailable')
            return
        if len(event['text'].encode('utf-8')) > 4096:
            self._error(event, 'translation_input_too_long')
        else:
            if self.active:
                job, active_event = self.active
                if (active_event is not None and active_event['utterance_id'] == utterance and
                        active_event['text'] == event['text']):
                    self.active = (job, event)
                    return
            if self.failed:
                self._restart_failed_worker()
            if self.failed:
                self._error(event, 'translation_unavailable')
                return
            if len(self.pending) >= self.pending_limit:
                self._expire_pending(time.monotonic())
            if len(self.pending) >= self.pending_limit and event['type'] == 'final':
                preview = next((key for key, pending in self.pending.items()
                                if pending['type'] != 'final'), None)
                if preview is not None:
                    self._error(self.pending.pop(preview), 'translation_queue_full')
            if len(self.pending) >= self.pending_limit:
                self._error(event, 'translation_queue_full')
            else:
                self.pending[utterance] = event
                self._send_next()

    def close(self, timeout=2.5):
        with self.changed:
            if self.closed:
                return
            deadline = time.monotonic() + max(0, timeout)
            while (self.pending or (self.active and self.active[1] is not None)) and not self.failed:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.changed.wait(remaining)
            if self.active:
                _, event = self.active
                if event is not None and self._current(event):
                    self._error(event, 'translation_deadline')
            for event in self.pending.values():
                if self._current(event):
                    self._error(event, 'translation_deadline')
            self.closed = True
            self.pending.clear()
            self.translations.clear()
            self.active = None
            self.changed.notify_all()
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=1)
            if self.process.is_alive():
                self.process.kill()
        self.process.join()
        self.connection.close()
        self.reader.join(timeout=1)

    def worker_alive(self):
        return self.process.is_alive()


def source_direction(text, mixed_source=None):
    """In a Mandarin/English conversation, only route mixed turns with an explicit hint."""
    han = bool(re.search(r'[一-鿿]', text))
    latin = bool(re.search(r'[A-Za-z]', text))
    if han and latin:
        return {'zh': 'zh-en', 'en': 'en-zh'}.get(mixed_source)
    if not han and not latin:
        return None
    return 'zh-en' if han else 'en-zh'


def dispatch(event, services, sink, mixed_source=None):
    """Called under the shared lock. Invalidate old work in both directions before publication."""
    if event.get('type') not in ('provisional', 'revision', 'final'):
        sink(event)
        return
    utterance, revision = event['utterance_id'], event['revision']
    previous, finalized = services[0].latest.get(utterance, (0, False))
    if finalized or revision <= previous:
        return
    received = time.monotonic()
    final = event['type'] == 'final'
    eligible = final or event.get('reason') == 'endpoint'
    direction = services[0].direction
    if len(services) > 1 and eligible:
        direction = source_direction(event['text'], mixed_source)
    services[0].latest[utterance] = (revision, final)
    selected = cached = None
    for service in services:
        service.pending.pop(utterance, None)
        old = service.translations.pop(utterance, None)
        if service.direction == direction:
            selected, cached = service, old
    sink(event)
    if not eligible:
        return
    if selected is None:
        reason = 'translation_direction_uncertain'
        if not event['text'].strip():
            if not rejected_only(event):
                return
            reason = 'translation_source_unavailable'
        sink({'type': 'translation_error', 'utterance_id': utterance, 'source_revision': revision,
              'start': event['start'], 'end': event['end'], 'direction': 'undetermined',
              'reason': reason, 'latency_seconds': time.monotonic() - received})
        return
    selected._enqueue(dict(event, _received_at=received), cached)


class BidirectionalTranslation:
    """Keep both local models warm, with independent deadlines and one source revision history."""

    def __init__(self, model_dir, sink, *, mixed_source=None, **options):
        self.mixed_source = mixed_source
        source = SourceState()
        self.lock = source.lock
        self.sink = sink
        self.services = []
        try:
            for direction in ('en-zh', 'zh-en'):
                self.services.append(LiveTranslation(direction, str(Path(model_dir) / direction), sink,
                                                     source=source, **options))
        except BaseException:
            self.close(timeout=0)
            raise

    def accept(self, event):
        with self.lock:
            if any(service.closed for service in self.services):
                raise RuntimeError('Translation stream is closed')
            dispatch(event, self.services, self.sink, self.mixed_source)

    def close(self, timeout=2.5):
        deadline = time.monotonic() + timeout
        for service in self.services:
            service.close(timeout=max(0, deadline - time.monotonic()))


def read_source(line):
    """Validate one complete ASR event before publishing or changing revision state."""
    event = json.loads(line.decode('utf-8'))
    if not isinstance(event, dict) or not isinstance(event.get('type'), str) or not event['type']:
        raise ValueError('Invalid source event')
    if event['type'] in ('translation', 'translation_error'):
        raise ValueError('Expected ASR input without translation results')
    # Also reject non-finite numbers and unmatched surrogate escapes in optional fields.
    json.dumps(event, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if event['type'] == 'run_end':
        if any(field in event for field in ('unfinished_utterances', 'missing_final_ranges',
                                            'highest_observed_id', 'untranslated_finals')):
            raise ValueError('Unexpected delivery report in source event')
        count = event.get('utterance_count', 0)
        if type(count) is not int or not 0 <= count < 2**64:
            raise ValueError('Invalid utterance count')
        if event.get('status', 'completed') not in ('completed', 'failed'):
            raise ValueError('Invalid run status')
    elif event['type'] in ('provisional', 'revision', 'final'):
        if not all(type(event.get(k)) is int and event[k] > 0 for k in ('utterance_id', 'revision')):
            raise ValueError('Invalid source revision')
        if (not all(type(event.get(k)) in (float, int) for k in ('start', 'end'))
                or not 0 <= event['start'] <= event['end']):
            raise ValueError('Invalid source interval')
        if not isinstance(event.get('text'), str) or not isinstance(event.get('review_text', ''), str):
            raise ValueError('Invalid source text')
    return event


def main():
    parser = argparse.ArgumentParser(description='Add experimental local translation candidates to live ASR JSONL')
    parser.add_argument('--direction', choices=('en-zh', 'zh-en', 'both'), required=True)
    parser.add_argument('--model-dir', help='Override shared Marian cache with a prepared directory')
    parser.add_argument('--mixed-source', choices=('zh', 'en'),
                        help='In both mode only, specify the source language of mixed-script turns')
    parser.add_argument('--require-final-translations', action='store_true',
                        help='Exit with failure if any non-silent final lacks a final translation')
    parser.add_argument('--cpu-threads', type=int, choices=(2, 4), default=4,
                        help='PyTorch intra-op threads per translation direction (default: 4). '
                             'Use 2 to reduce CPU use at the risk of more timeouts under load.')
    args = parser.parse_args()
    if args.mixed_source and args.direction != 'both':
        parser.error('--mixed-source requires --direction both')

    if args.model_dir is None:
        import modelctl
        profile = 'translation' if args.direction == 'both' else 'opus-' + args.direction
        result = subprocess.run([sys.executable, '-E', '-s', '-B', modelctl.__file__, 'ensure', profile],
                                stdin=subprocess.DEVNULL, stdout=sys.stderr)
        if result.returncode:
            parser.error('Unable to prepare translation models. Check the model cache or pass --model-dir.')
        directory = modelctl.resource_view() / 'translation'
        args.model_dir = str(directory if args.direction == 'both' else directory / args.direction)

    delivery = DeliveryTracker()

    def output(event):
        delivery.observe(event)
        print(json.dumps(event, ensure_ascii=False, allow_nan=False), flush=True)

    # The upstream live process handles Ctrl-C and sends its final events on stdin.
    previous_sigint = None
    if not sys.stdin.isatty():
        previous_sigint = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        worker_args = (args.cpu_threads,)
        translator = (BidirectionalTranslation(args.model_dir, output, mixed_source=args.mixed_source,
                                               worker_args=worker_args)
                      if args.direction == 'both'
                      else LiveTranslation(args.direction, args.model_dir, output, worker_args=worker_args))
        def terminate(signum, frame):
            raise SystemExit(128 + signum)

        previous_sigterm = signal.signal(signal.SIGTERM, terminate)
        try:
            end = {'type': 'run_end', 'status': 'failed', 'error': 'source_interrupted'}
            for line in sys.stdin.buffer:
                try:
                    event = read_source(line)
                except (ValueError, RecursionError):
                    if line.endswith(b'\n'):
                        end['error'] = 'source_invalid_event'
                    break
                if event.get('type') == 'run_end':
                    end = event
                    break
                translator.accept(event)
        finally:
            translator.close()
            signal.signal(signal.SIGTERM, previous_sigterm)
        end = delivery.finish(end, require_translations=args.require_final_translations)
        output(end)
        if end.get('status') == 'failed':
            raise SystemExit(1)
    finally:
        if previous_sigint is not None:
            signal.signal(signal.SIGINT, previous_sigint)


if __name__ == '__main__':
    main()
