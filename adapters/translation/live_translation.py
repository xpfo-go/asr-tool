#!/usr/bin/env python3
"""Add experimental local translation candidates to an ASR live JSONL stream."""

import argparse
from collections import OrderedDict
import json
import multiprocessing as mp
import re
import signal
import sys
import threading
import time


def validate_model_direction(direction, source, target):
    expected = {'en-zh': ('eng', 'zho'), 'zh-en': ('zho', 'eng')}
    if expected.get(direction) != (source, target):
        raise ValueError('Model language direction does not match the request')


def translation_complete(ids, eos_token_id, max_new_tokens):
    return len(ids) - 1 < max_new_tokens and ids[-1] == eos_token_id


def translation_repeats(source, translation):
    source = ''.join(char for char in source if char.isalnum())
    translation = ''.join(char for char in translation if char.isalnum())
    return any(match.group(0) not in source
               for match in re.finditer(r'([\u4e00-\u9fff])\1{5,}', translation))


def model_worker(connection, direction, model_dir):
    try:
        import torch
        from transformers import MarianMTModel, MarianTokenizer

        torch.set_num_threads(4)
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


class LiveTranslation:
    """Serialize source updates and publish candidates only for current revisions."""

    def __init__(self, direction, model_dir, sink, *, worker=model_worker,
                 worker_args=(), context=None, pending_limit=32):
        if direction not in ('en-zh', 'zh-en') or pending_limit < 1:
            raise ValueError('Invalid translation configuration')
        self.direction = direction
        self.sink = sink
        self.pending_limit = pending_limit
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.pending = OrderedDict()
        self.latest = {}
        self.translations = OrderedDict()
        self.active = None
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
        self._expire_pending(time.monotonic())
        if not self.ready or self.failed or self.active or not self.pending:
            return
        _, event = self.pending.popitem(last=False)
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
            if self._current(event):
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
                        timed_out = self.active and now - self.active[1]['_received_at'] >= self.request_timeout
                        startup_timed_out = not self.ready and now - self.started_at >= 30
                        if timed_out or startup_timed_out:
                            if startup_timed_out:
                                self._worker_failed('translation_timeout')
                            else:
                                _, event = self.active
                                if self._current(event):
                                    self._error(event, 'translation_timeout')
                                self.active = None
                                self.changed.notify_all()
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
                        if self._current(event):
                            if time.monotonic() - event['_received_at'] >= self.request_timeout:
                                self._error(event, 'translation_timeout')
                            elif kind == 'result':
                                if event['type'] != 'final':
                                    self.translations[event['utterance_id']] = (event['text'], response[2])
                                    while len(self.translations) > self.pending_limit:
                                        self.translations.popitem(last=False)
                                self.sink({'type': 'translation', 'utterance_id': event['utterance_id'],
                                           'source_revision': event['revision'], 'start': event['start'],
                                           'end': event['end'], 'direction': self.direction,
                                           'status': 'final' if event['type'] == 'final' else 'candidate',
                                           'text': response[2],
                                           'latency_seconds': time.monotonic() - event['_received_at']})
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
            if event.get('type') not in ('provisional', 'revision', 'final'):
                self.sink(event)
                return
            utterance = event['utterance_id']
            revision = event['revision']
            previous_revision, is_final = self.latest.get(utterance, (0, False))
            if is_final or revision <= previous_revision:
                return
            self.latest[utterance] = (revision, event['type'] == 'final')
            self.sink(event)
            self.pending.pop(utterance, None)
            cached = self.translations.pop(utterance, None)
            if event['type'] != 'final' and event.get('reason') != 'endpoint':
                return
            event = dict(event, _received_at=time.monotonic())
            if cached and cached[0] == event['text']:
                self.sink({'type': 'translation', 'utterance_id': utterance,
                           'source_revision': revision, 'start': event['start'], 'end': event['end'],
                           'direction': self.direction,
                           'status': 'final' if event['type'] == 'final' else 'candidate',
                           'text': cached[1],
                           'latency_seconds': time.monotonic() - event['_received_at']})
                if event['type'] != 'final':
                    self.translations[utterance] = cached
                return
            if not event['text'].strip():
                if event['type'] == 'final' and event.get('reason') == 'correction_rejected' and event.get('review_text', '').strip():
                    self._error(event, 'translation_source_unavailable')
                return
            if len(event['text'].encode('utf-8')) > 4096:
                self._error(event, 'translation_input_too_long')
            else:
                if self.active:
                    job, active_event = self.active
                    if (active_event['utterance_id'] == utterance and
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
            while (self.active or self.pending) and not self.failed:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.changed.wait(remaining)
            if self.active:
                _, event = self.active
                if self._current(event):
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


def main():
    parser = argparse.ArgumentParser(description='Add experimental local translation candidates to live ASR JSONL')
    parser.add_argument('--direction', choices=('en-zh', 'zh-en'), required=True)
    parser.add_argument('--model-dir', required=True, help='Prepared local Marian model directory')
    args = parser.parse_args()

    def output(event):
        print(json.dumps(event, ensure_ascii=False, allow_nan=False), flush=True)

    # The upstream live process handles Ctrl-C and sends its final events on stdin.
    previous_sigint = None
    if not sys.stdin.isatty():
        previous_sigint = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        translator = LiveTranslation(args.direction, args.model_dir, output)
        def terminate(signum, frame):
            raise SystemExit(128 + signum)

        previous_sigterm = signal.signal(signal.SIGTERM, terminate)
        try:
            end = {'type': 'run_end', 'status': 'failed', 'error': 'source_interrupted'}
            for line in sys.stdin:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    if line.endswith('\n'):
                        end['error'] = 'source_invalid_event'
                    break
                if event.get('type') == 'run_end':
                    end = event
                    break
                translator.accept(event)
        finally:
            translator.close()
            signal.signal(signal.SIGTERM, previous_sigterm)
        output(end)
        if end.get('status') == 'failed':
            raise SystemExit(1)
    finally:
        if previous_sigint is not None:
            signal.signal(signal.SIGINT, previous_sigint)


if __name__ == '__main__':
    main()
