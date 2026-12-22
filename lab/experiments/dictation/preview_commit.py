"""Counterfactual early commitment. Measure conflicts, never rewrite a final."""

from collections import defaultdict
from os.path import commonprefix

from lab.metrics.metrics import normalize


def commit_screen(records, confirmations, reserve):
    """Commit only a growing prefix witnessed by consecutive observed revisions."""
    if confirmations < 2 or reserve < 0:
        raise ValueError("Expected at least two confirmations and a nonnegative reserve")
    history = defaultdict(list)
    commitments = defaultdict(list)
    conflicts, output_times = [], []
    for event in records:
        if event["type"] not in ("provisional", "revision", "final"):
            continue
        key = event["utterance_id"]
        text = normalize(event["text"]).replace(" ", "")
        wall = event["emitted_seconds"]
        if event["type"] == "final":
            stamps = [wall] * len(text)
            for prefix, when in commitments.pop(key, []):
                if not text.startswith(prefix):
                    conflicts.append(dict(id=key, length=len(prefix), common=len(commonprefix([prefix, text]))))
                    break
                stamps[:len(prefix)] = [min(t, when) for t in stamps[:len(prefix)]]
            output_times.extend(stamps)
            history.pop(key, None)
            continue
        if event.get("reason") == "endpoint":
            continue
        recent = history[key]
        recent.append(text)
        if len(recent) < confirmations:
            continue
        shared = commonprefix(recent[-confirmations:])
        proposed = shared[:max(0, len(shared) - reserve)]
        committed = commitments[key][-1][0] if commitments[key] else ""
        if len(proposed) > len(committed) and proposed.startswith(committed):
            commitments[key].append((proposed, wall))
    if history or commitments:
        raise ValueError("Incomplete preview stream")
    return output_times, conflicts


if __name__ == "__main__":
    import argparse
    import hashlib
    import json
    from pathlib import Path
    from lab.benchmarks.continuous_replay import reference_for, deadline_counts, score
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("folder", type=Path, help="Verified input WAV directory")
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()
    for row in score(args.folder, args.logs, legacy=args.legacy):
        key = row["id"]
        ref, _ = reference_for(key)
        raw = (args.logs / (key + ".jsonl")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["output_sha256"]:
            raise ValueError("Log changed since validation")
        records = [json.loads(line) for line in raw.splitlines()]
        finals = [e for e in records if e["type"] == "final"]
        for n, reserve in [(2, 0), (2, 2), (3, 2), (3, 4)]:
            times, conflicts = commit_screen(records, n, reserve)
            counts = deadline_counts(ref["words"], finals, stable_times=times)
            print(json.dumps(dict(id=key, pcm_bound=row["pcm_bound"], confirmations=n,
                reserve=reserve, conflicts=conflicts,
                                  projected_matching=counts["retrospectively_stable_within_2s"])))
