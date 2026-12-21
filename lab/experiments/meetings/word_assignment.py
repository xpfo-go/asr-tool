"""Replay anonymous word assignment on saved, single-channel development drafts."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from unittest.mock import patch

import jiwer

from lab.benchmarks.evaluate import meeting_paragraph_scores
from lab.metrics.metrics import error_counts, normalize
from lab.validation.provenance import sha256

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src/adapters/recognition/qwen"))
try:
    import speaker_draft
finally:
    sys.path.pop(0)


def dominant(spans, turns, *, original=speaker_draft.labels):
    """WhisperX-style word vote. Keep abstention for overlap, ties and invalid turns."""
    for a, b, text, speaker, overlap in original(spans, turns):
        if not speaker and not overlap:
            support = defaultdict(float)
            for turn in turns:
                if turn["start"] * 1000 >= b:
                    break
                if turn["speaker"] and (turn["confidence"] >= 0 or turn["confidence"] == -2):
                    millis = min(b, turn["end"] * 1000) - max(a, turn["start"] * 1000)
                    if millis > 0:
                        support[turn["speaker"]] += millis
            winners = [s for s, duration in support.items() if duration == max(support.values())]
            if len(winners) == 1:
                speaker = winners[0]
        yield a, b, text, speaker, overlap


def joint_vote(folder, draft):
    """Align equal characters to MOSS segments, then bind local IDs by mutual majority."""
    turns = draft["speaker_turns"]
    aligned = []
    initial = draft.get("initial_speaker_turns")
    for window, entry in zip(draft["windows"], draft["playback"]["windows"], strict=True):
        spans = speaker_draft.token_spans(window, entry)
        warnings = list(speaker_draft.labels(spans, initial)) if initial else []
        for i, row in enumerate(speaker_draft.labels(spans, turns)):
            a, b, text, who, overlap = row
            aligned.append((a, b, compact(text), who, overlap or (bool(warnings) and warnings[i][4])))
    other = []
    cursor = 0
    for index, path in enumerate(sorted((folder.parent.parent / "joint").glob(folder.name + ".*.json"))):
        record = json.loads(path.read_bytes())
        if (record["audio"] != draft["source"]["sha256"] or record["start"] != cursor
                or record["model"] != "9a0ceb4ab7330357db3ff583dba8d83625d5b733b00e1d55d6970e11b07026c4"):
            raise ValueError("Mismatched joint draft")
        for seg in record["segments"]:
            other.append((cursor / 16 + 1000 * seg["start"], cursor / 16 + 1000 * seg["end"],
                          compact(seg["text"]), (index, seg["speaker_id"])))
        cursor = record["end"]
    if cursor != round(draft["duration"] * 16000):
        raise ValueError("Missing joint windows")

    first = [row for row in aligned for _ in row[2]]
    second = [row for row in other for _ in row[2]]
    votes, totals, reverse = Counter(), Counter(), Counter()
    evidence = defaultdict(list)
    left = "".join(r[2] for r in aligned)
    right = "".join(r[2] for r in other)
    for op in jiwer.process_characters(left, right).alignments[0]:
        if op.type != "equal":
            continue
        for pos in range(op.ref_start_idx, op.ref_end_idx):
            a, b, _, who, overlap = first[pos]
            c, d, _, key = second[op.hyp_start_idx + pos - op.ref_start_idx]
            if overlap or b <= c or d <= a:
                continue
            if who:
                votes[key, who] += 1
                totals[key] += 1
                reverse[key[0], who] += 1
            evidence[a, b].append(key)
    mapping = {key: who for (key, who), count in votes.items()
               if count * 2 > max(totals[key], reverse[key[0], who])}
    original = speaker_draft.labels

    def labels(spans, track):
        for a, b, text, who, overlap in original(spans, track):
            support = evidence[a, b]
            if (track is turns and not overlap and support and len(set(support)) == 1
                    and len(support) == len(compact(text))):
                who = mapping.get(support[0], who)
            yield a, b, text, who, overlap
    return labels


def compact(text):
    return normalize(text).replace(" ", "")


def diagnostic(ref, parts, mapping):
    """Use a fixed baseline permutation for matched-character error diagnostics."""
    units = ref["words"]
    source = "".join(compact(w["text"]) for w in units)
    target = "".join(compact(p["text"]) for p in parts)
    if source != compact(ref["text"]):
        raise ValueError("Reference chronology differs")
    rows = [i for i, w in enumerate(units) for _ in compact(w["text"])]
    owners = [p for p in parts for _ in compact(p["text"])]
    overlap = {i for i, w in enumerate(units) if w["speaker"] and any(
        t["speaker"] and w["speaker"] != t["speaker"] and w["start"] < t["end"]
        and t["start"] < w["end"] for t in units)}
    stats = Counter(chars=len(owners), paragraphs=len(parts),
                    unknown=sum(p["speaker"] is None for p in owners))
    speakers = defaultdict(set)
    for op in jiwer.process_characters(source, target).alignments[0]:
        for pos in range(op.ref_start_idx, op.ref_end_idx):
            i = rows[pos]
            w = units[i]
            if i in overlap:
                stats["overlapping_chars"] += 1
                stats["overlapping_deletions"] += int(op.type == "delete")
            if op.type != "equal" or not w["speaker"]:
                continue
            p = owners[op.hyp_start_idx + pos - op.ref_start_idx]
            if w["start"] * 1000 >= p["end_ms"] or w["end"] * 1000 <= p["start_ms"]:
                continue
            speakers[p["id"]].add(w["speaker"])
            state = ("unknown_match" if not p["speaker"] else
                     "correct" if mapping.get(p["speaker"]) == w["speaker"] else "wrong")
            stats[state] += 1
            if len(compact(w["text"])) <= 4:
                stats["short_" + state] += 1
    stats["mixed"] = sum(len(s) > 1 for s in speakers.values())
    return stats


def replay(folder):
    draft_path, ref_path = folder / "transcript.json", folder / "reference.json"
    ref = json.loads(ref_path.read_bytes())
    draft = json.loads(draft_path.read_bytes())
    if (ref["split"] != "dev" or ref["audio_sha256"] != draft["source"]["sha256"]
            or ref["duration"] != draft["duration"] or draft["settings"]["window_seconds"] != 60
            or draft["settings"]["language"] != "Chinese"):
        raise ValueError("Expected matching development data and Chinese 60 s windows")
    out = dict(id=ref["id"], reference=sha256(ref_path), draft=sha256(draft_path),
               text=error_counts(ref["text"], draft["text"], characters=True))
    for name, method in (("baseline", speaker_draft.labels), ("dominant", dominant),
                         ("joint", joint_vote(folder, draft))):
        trial = draft.copy()
        with patch.object(speaker_draft, "labels", method):
            speaker_draft.attach_speakers(trial, draft["speaker_turns"], draft["speaker_model"],
                                          initial_turns=draft.get("initial_speaker_turns"))
        parts = trial["paragraphs"]
        if name == "baseline" and parts != [{k: v for k, v in p.items() if k != "speaker_hint"}
                                            for p in draft["paragraphs"]]:
            raise ValueError(f"Cannot reproduce original paragraphs for {folder.name}")
        if compact("".join(p["text"] for p in parts)) != compact(draft["text"]):
            raise ValueError("Attribution changed ASR")
        result = meeting_paragraph_scores(ref, parts)
        cp = result.get("speaker_text") or result["speaker_text_known_reference"]
        if name == "baseline":
            mapping = {h: r for r, h in cp["cer"]["assignment"]}
        out[name] = dict(timing=result["paragraph_timeline"], cp=cp["cer"],
                         diagnostics=diagnostic(ref, parts, mapping))
    return out


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(json.dumps(replay(Path(path))), flush=True)
