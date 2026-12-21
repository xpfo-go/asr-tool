"""Offline dev diagnostic: re-decode the audio around each Qwen window boundary.

Keep both originals. Score proposed edits on normalized text only. The MLX
process never loads references and the scorer never needs the model.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import time
import wave

from research.recognition.mlx_qwen_candidate import LARGE_ID, validate_generation

RATE = 16000
RADIUS = 4 * RATE
BUDGET = 320


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_pcm(path):
    import numpy as np
    with wave.open(str(path), "rb") as stream:
        frames = stream.getnframes()
        if stream.getparams()[:3] != (1, 2, RATE) or frames < 1:
            raise ValueError("Expected mono PCM16 at 16 kHz")
        pcm = np.frombuffer(stream.readframes(frames), dtype="<i2")
        if len(pcm) != frames:
            raise ValueError("Truncated input")
        return pcm.astype("<f4") / 32768


def ranges(draft, pcm):
    if draft["model"] != LARGE_ID or draft["settings"]["language"] not in ("auto", "Chinese"):
        raise ValueError("Expected 1.7B 8-bit Qwen draft")
    cursor = 0
    cuts = []
    for window in draft["windows"]:
        n = window["samples"]
        end = cursor + n
        if (type(n) is not int or n <= 0 or end > len(pcm)
                or (window["start"], window["end"]) != (cursor/RATE, end/RATE)):
            raise ValueError("Invalid window coverage")
        if "pcm" in window:
            if hashlib.sha256(pcm[cursor:end].tobytes()).hexdigest() != window["pcm"]:
                raise ValueError("Wrong window PCM")
            tokens, limit = window["result"]["generation_tokens"], draft["settings"]["max_tokens"]
        else:
            tokens, limit = window["generation_tokens"], window["token_budget"]
        if not 0 <= tokens < limit:
            raise ValueError("Incomplete draft generation")
        if cursor:
            cuts.append((max(0, cursor-RADIUS), cursor, min(len(pcm), cursor+RADIUS)))
        cursor = end
    if cursor != len(pcm) or not cursor:
        raise ValueError("Missing audio")
    return cuts


def identity(audio, draft):
    return dict(audio_sha256=digest(audio), draft_sha256=digest(draft), model=LARGE_ID,
                language=json.loads(draft.read_text())["settings"]["language"], budget=BUDGET)


def decode(model, mx, audio, draft_path):
    meta = identity(audio, draft_path)
    language = None if meta["language"] == "auto" else meta["language"]
    pcm = read_pcm(audio)
    clips = []
    for a, cut, b in ranges(json.loads(draft_path.read_text()), pcm):
        start = time.perf_counter()
        result = model.generate(mx.array(pcm[a:b]), language=language, temperature=0.,
                                verbose=False, max_tokens=BUDGET)
        validate_generation(result, BUDGET)
        clips.append(dict(start=a, cut=cut, end=b, text=result.text, tokens=result.generation_tokens,
                          seconds=time.perf_counter()-start))
    return dict(meta=meta, clips=clips)


def unique_position(text, anchor):
    i = text.find(anchor)
    return i if i >= 0 and text.rfind(anchor) == i else None


def bridge(left, right, review):
    """Find the closest unique three-character anchors on opposite sides."""
    left, right = left[-10:], right[:10]
    local = left + right

    def locate(part, from_left):
        for skip in range(len(part)-2):
            i = len(part)-skip-3 if from_left else skip
            anchor = part[i:i+3]
            if unique_position(local, anchor) is None:
                continue
            pos = unique_position(review, anchor)
            if pos is not None:
                return skip, pos + 3 if from_left else pos
        return None

    a, b = locate(left, True), locate(right, False)
    if a is None or b is None:
        return None
    remove_left, start = a
    remove_right, end = b
    if not 0 <= end-start <= 12 or remove_left+remove_right > 12:
        return None
    return remove_left, remove_right, review[start:end]


def compare(parts, reviews):
    """Never let a proposed edit overlap the anchors of an adjacent edit."""
    if len(parts) != len(reviews)+1:
        raise ValueError("Missing boundary review")
    original = "".join(parts)
    edits = []
    cursor = anchored = 0
    for i, review in enumerate(reviews):
        cursor += len(parts[i])
        match = bridge(parts[i], parts[i+1], review)
        if match is None:
            continue
        anchored += 1
        left, right, replacement = match
        start, end = cursor-left, cursor+right
        if original[start:end] != replacement:
            edits.append(dict(index=i, start=start, end=end, before=original[start:end], after=replacement))
    conflicts = set()
    for a, b in zip(edits, edits[1:]):
        if a["end"]+6 > b["start"]:
            conflicts.update((a["index"], b["index"]))
    accepted = [e for e in edits if e["index"] not in conflicts]
    return apply_edits(original, accepted), dict(anchored=anchored, conflicts=sorted(conflicts), edits=accepted)


def apply_edits(original, edits, *, keep_length=False):
    for edit in reversed(edits):
        if keep_length and len(edit["after"]) < len(edit["before"]):
            continue
        original = original[:edit["start"]] + edit["after"] + original[edit["end"]:]
    return original


def score(ref, audio, draft_path, review_path):
    from evaluation.benchmarks.candidates import validate_text
    from evaluation.metrics.metrics import error_counts, normalize
    from research.meetings.overlap_errors import diagnose

    def compact(text):
        validate_text(text)
        return normalize(text).replace(" ", "")

    draft = json.loads(draft_path.read_text())
    result = json.loads(review_path.read_text())
    clips = result["clips"]
    expected = ranges(draft, read_pcm(audio))
    if result["meta"] != identity(audio, draft_path):
        raise ValueError("Wrong audio, draft or review settings")
    if [(w["start"], w["cut"], w["end"]) for w in clips] != expected:
        raise ValueError("Review coverage mismatch")
    if any(not 0 <= w["tokens"] < BUDGET for w in clips):
        raise ValueError("Incomplete boundary generation")
    parts = [compact(w["result"]["text"]) for w in draft["windows"]]
    candidate, report = compare(parts, [compact(w["text"]) for w in clips])
    original = "".join(parts)
    guarded = apply_edits(original, report["edits"], keep_length=True)
    for name, text in [("original", original), ("candidate", candidate), ("nonshortening", guarded)]:
        report[name] = error_counts(ref["text"], text, True)
        if ref.get("speaker_scoring_applicable", True):
            report[name]["overlap"] = diagnose(ref, text)["groups"]
    for e in report["edits"]:
        e["cut_seconds"] = clips[e["index"]]["cut"]/RATE
        single = original[:e["start"]] + e["after"] + original[e["end"]:]
        e["isolated_error_delta"] = error_counts(ref["text"], single, True)["errors"] - report["original"]["errors"]
    return dict(id=ref["id"], boundaries=len(clips), review_sha256=digest(review_path),
                decode_seconds=sum(w["seconds"] for w in clips), **report)


def score_dev(reviews, audio, drafts, full):
    """Use the pinned six development starts and the two complete 60 s-window runs."""
    from evaluation.benchmarks.continuous_replay import KEYS, OTHER_KEYS, verified_input
    excerpts = []
    for key in KEYS + OTHER_KEYS:
        ref, wav, _, _ = verified_input(audio, key)
        draft = drafts / (key + "-large.json")
        excerpts.append(score(ref, wav, draft, reviews / draft.name))
    meetings = score_report(reviews, full, "ali-manual", (KEYS[0], KEYS[2]))
    return dict(excerpts=excerpts, meetings=meetings)


def score_report(reviews, folder, corpus, expected_ids=None):
    """Validate the unmodified baseline and keep single-window controls."""
    from evaluation.benchmarks.live_evaluate import CACHE
    from evaluation.validation.provenance import validate_case

    report = json.loads((folder / "report.json").read_text())
    if corpus not in ("ali-manual", "fleurs-mandarin", "ascend"):
        raise ValueError("Unsupported development corpus")
    pinned = json.loads((CACHE / (corpus + "-selection.json")).read_text())["reference_checksums"]
    expected = expected_ids if expected_ids is not None else [k for k in pinned if k.endswith("-dev")]
    if not report or sorted(r["id"] for r in report) != sorted(expected):
        raise ValueError("Unexpected development recording set")
    rows = []
    for row in report:
        key = row["id"]
        case = CACHE / "cases" / key
        ref = json.loads((case / "reference.json").read_text())
        draft = folder / (key + ".json")
        validate_case(case, ref, pinned[key])
        if (row["split"] != "dev" or ref["split"] != "dev" or row["reference_sha256"] != pinned[key]
                or row["audio_sha256"] != ref["audio_sha256"] or row["output_sha256"] != digest(draft)):
            raise ValueError("Expected verified development draft")
        measured = score(ref, case / "audio.wav", draft, reviews / draft.name)
        if measured["original"]["errors"] != row["character_errors"]:
            raise ValueError("Baseline score mismatch")
        rows.append(measured)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", type=Path, nargs=2, action="append", required=True, metavar=("WAV", "DRAFT"))
    args = parser.parse_args()
    if not LARGE_ID.endswith("#" + digest(args.model / "model.safetensors")):
        parser.error("Expected verified 1.7B 8-bit weights")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import mlx.core as mx
    from mlx_audio.stt.utils import load_model
    model = load_model(str(args.model.resolve()))
    mx.eval(model.parameters())
    args.output.mkdir()
    for audio, draft in args.pair:
        data = decode(model, mx, audio, draft)
        with (args.output / draft.name).open("x") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
        print(draft.name, len(data["clips"]), flush=True)


if __name__ == "__main__":
    main()
