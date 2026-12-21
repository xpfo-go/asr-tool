"""Measure a conservative incremental display against original paced events."""

from os.path import commonprefix


def display_events(records, *, policy="agreement"):
    """Simulate display changes without modifying the underlying event stream."""
    if policy not in ("agreement", "large_edits", "bounded"):
        raise ValueError("Unsupported display policy")
    previous = {}
    deferred = set()
    timers = {}
    shown = {}
    for event in records:
        if event["type"] not in ("provisional", "revision", "final"):
            yield event
            continue
        for identity, waiting in sorted(timers.items(), key=lambda item: item[1]["emitted_seconds"]):
            if waiting["emitted_seconds"] >= event["emitted_seconds"]:
                break
            shown[identity] = waiting["text"]
            del timers[identity]
            yield waiting
        key = event["utterance_id"]
        timers.pop(key, None)
        current = event["text"]
        if event["type"] != "provisional" or event.get("reason") == "endpoint":
            deferred.discard(key)
            previous.pop(key, None)
            shown.pop(key, None)
            yield event
            continue
        before = previous.get(key, "")
        previous[key] = current
        existing = shown.get(key, "")
        # Do not keep a stale disagreement indefinitely. After two matching
        # updates, replace the previous preview with the agreed prefix.
        agreed = commonprefix([before, current])
        if policy in ("large_edits", "bounded"):
            removed = len(existing) - len(commonprefix([existing, current]))
            if removed >= 4 and key not in deferred:
                deferred.add(key)
                if policy == "bounded":
                    timers[key] = dict(event, emitted_seconds=event["emitted_seconds"] + .55)
                continue
            deferred.discard(key)
            proposal = current
        elif not existing:
            proposal = current
        elif agreed and (not existing.startswith(agreed) or current == agreed):
            proposal = agreed
        else:
            proposal = existing
        if proposal != existing:
            shown[key] = proposal
            yield dict(event, text=proposal)


def stable_character_delays(records):
    """First time each final character and its entire prefix remain unchanged."""
    from evaluation.metrics.metrics import normalize
    grouped = {}
    times = []
    for event in records:
        if event["type"] not in ("provisional", "revision", "final"):
            continue
        key = event["utterance_id"]
        updates = grouped.setdefault(key, [])
        text = normalize(event["text"]).replace(" ", "")
        updates.append((event["emitted_seconds"], text))
        if event["type"] == "final":
            stamps = [event["emitted_seconds"]] * len(text)
            for wall, preview in reversed(updates[:-1]):
                text = commonprefix([text, preview])
                if not text:
                    break
                stamps[:len(text)] = [wall] * len(text)
            times.extend(stamps)
            del grouped[key]
    if grouped:
        raise ValueError("Missing finals")
    return times


def compare_display(records, *, policy="agreement"):
    from evaluation.benchmarks.live_evaluate import percentile
    from evaluation.metrics.score_prefix import revisions
    candidate = list(display_events(records, policy=policy))
    for kind in ("revision", "final"):
        if [e for e in records if e["type"] == kind] != [e for e in candidate if e["type"] == kind]:
            raise ValueError("Display changed the transcript")
    raw = stable_character_delays(records)
    visible = stable_character_delays(candidate)
    differences = [b - a for a, b in zip(raw, visible, strict=True)]
    return {"before": revisions(records), "after": revisions(candidate),
            "delay_p50": percentile(differences, .5), "delay_p95": percentile(differences, .95),
            "delay_max": max(differences, default=None),
            "over_one_second": sum(delta > 1 for delta in differences)}


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--policy", choices=("agreement", "large_edits", "bounded"), default="agreement")
    args = parser.parse_args()
    for path in args.files:
        records = [json.loads(line) for line in path.read_text().splitlines()]
        if not records or records[-1].get("type") != "run_end":
            raise ValueError("Incomplete replay")
        print(json.dumps({"id": path.stem, **compare_display(records, policy=args.policy)}))
