"""Reconcile final source revisions with delivered translations."""


def rejected_only(event):
    return (event['type'] == 'final' and event.get('reason') == 'correction_rejected'
            and bool(event.get('review_text', '').strip()))


class DeliveryTracker:
    """Track source coverage and outstanding translations without retaining text."""

    def __init__(self):
        self.final_ids = set()
        self.highest_observed_id = 0
        self.unfinished = {}
        self.gaps = {}

    def observe(self, event):
        # Observe forwarded events under the shared dispatch lock, after revision filtering.
        kind = event['type']
        if kind in ('provisional', 'revision', 'final'):
            uid = event['utterance_id']
            self.highest_observed_id = max(self.highest_observed_id, uid)
            interval = {'utterance_id': uid, 'source_revision': event['revision'],
                        'start': event['start'], 'end': event['end']}
            if kind == 'final':
                self.final_ids.add(uid)
                self.unfinished.pop(uid, None)
                if event['text'].strip() or rejected_only(event):
                    self.gaps[uid, event['revision']] = dict(interval, reason='translation_missing')
            elif event['text'].strip() or uid in self.unfinished:
                self.unfinished[uid] = interval
        elif kind in ('translation', 'translation_error'):
            key = event['utterance_id'], event['source_revision']
            if kind == 'translation_error':
                if key in self.gaps:
                    self.gaps[key].update(reason=event['reason'], direction=event['direction'])
            elif event['status'] == 'final':
                self.gaps.pop(key, None)

    def _missing_ranges(self, count):
        # Scan received IDs only. A corrupt total must not dictate memory or runtime.
        if len(self.final_ids) == count and self.highest_observed_id <= count:
            return []
        missing = []
        cursor = 1
        for uid in sorted(self.final_ids):
            if uid > count:
                break
            if cursor < uid:
                missing.append([cursor, uid - 1])
            cursor = uid + 1
        if cursor <= count:
            missing.append([cursor, count])
        return missing

    def finish(self, end, *, require_translations=False):
        end = end.copy()
        incomplete = bool(self.unfinished)
        if 'utterance_count' in end:
            count = end['utterance_count']
            missing = self._missing_ranges(count)
            if missing:
                end['missing_final_ranges'] = missing
                incomplete = True
            if self.highest_observed_id > count:
                end['highest_observed_id'] = self.highest_observed_id
                incomplete = True
        if self.unfinished:
            end['unfinished_utterances'] = list(self.unfinished.values())
        if incomplete and end.get('status') != 'failed':
            end.update(status='failed', error='source_incomplete')
        if self.gaps:
            end['untranslated_finals'] = list(self.gaps.values())
            if require_translations and end.get('status') != 'failed':
                end.update(status='failed', error='translation_incomplete')
        return end
