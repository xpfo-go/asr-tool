"""Reference-timed headset controls for public AliMeeting development excerpts."""

import argparse
import json
from pathlib import Path
import shutil
import tarfile
import tempfile

from evaluation.benchmarks.continuous_replay import KEYS, OTHER_KEYS, reference_for, score
from evaluation.benchmarks.live_evaluate import CACHE
from evaluation.validation.provenance import sha256
from research.microphone_array.spatial_meeting import CASES, OTHER_CASES, reference, RATE


def extract(folder):
    archive = CACHE / "sources" / "Eval_Ali.tar.gz"
    refs = [reference(CACHE, k) for k in CASES+OTHER_CASES]
    if {r["source_sha256"] for r in refs} != {sha256(archive)}:
        raise ValueError("Wrong AliMeeting release")
    paths = {}
    for ref in refs:
        for speaker in {w["speaker"] for w in ref["words"]}:
            name = ref["recording"].rsplit("_", 1)[0] + "_" + speaker
            for part, suffix in [("audio", ".wav"), ("textgrid", ".TextGrid")]:
                paths[f"Eval_Ali/Eval_Ali_near/{part}_dir/{name}{suffix}"] = name + suffix
    folder.mkdir()
    hashes = {}
    with tempfile.TemporaryDirectory(dir=folder) as tmp, tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            if member.name not in paths:
                continue
            filename = paths[member.name]
            if not member.isfile() or filename in hashes:
                raise ValueError("Invalid or duplicate headset member")
            path = Path(tmp)/filename
            with tar.extractfile(member) as src, path.open("xb") as dest:
                shutil.copyfileobj(src, dest)
            hashes[filename] = sha256(path)
        if len(hashes) != len(paths):
            raise ValueError("Incomplete headset set")
        for filename in hashes:
            (Path(tmp)/filename).rename(folder/filename)
    (folder/"hashes.json").write_text(json.dumps(hashes, indent=2))


def direction_map(words, scores, after):
    """Diagnostic speaker permutation from isolated blocks after the tested audio."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    from research.microphone_array.spatial_filter import BLOCK
    names = sorted({w["speaker"] for w in words})
    if len(names) != scores.shape[1] or not np.isfinite(scores).all():
        raise ValueError("Need one direction per participant")
    times = np.arange(len(scores))*BLOCK/RATE
    active = np.zeros_like(scores, dtype=bool)
    for w in words:
        active[(times < w["end"]) & (times+BLOCK/RATE > w["start"]), names.index(w["speaker"])] = True
    solo = (times >= after) & (active.sum(axis=1) == 1)
    counts = active[solo].sum(axis=0)
    if np.any(counts < 8):
        raise ValueError("Too few isolated blocks outside selected excerpt")
    strength = active[solo].T @ scores[solo] / counts[:, None]
    rows, cols = linear_sum_assignment(strength, maximize=True)
    if not np.array_equal(cols, strength.argmax(axis=1)):
        raise ValueError("Ambiguous speaker and direction association")
    return {names[i]: int(j) for i, j in zip(rows, cols, strict=True)}


def selected(key, ref, logs):
    from evaluation.validation.onset_audit import chars, openings
    from research.recognition.mlx_qwen_candidate import Q8_ID
    events = list(map(json.loads, (logs/(key+".jsonl")).read_text().splitlines()))
    required = dict(model=Q8_ID, history_preview=False, max_seconds=1.6, history=3,
                    history_tokens=32, language="Chinese", final_language="Chinese", paced=True,
                    adaptive=True, quiet_frames=4, pause_deadline=True)
    if not events or any(events[0].get(k) != v for k, v in required.items()):
        raise ValueError("Expected unconditioned previews and 1.6 s cap")
    finals = [e for e in events if e["type"] == "final"]
    words = [w for w in ref["words"] if chars(w["text"])]
    for i, (word, status) in enumerate(zip(words, openings(words, events), strict=True)):
        if not status["overlap_at_start"] or status["status"] != "missing_or_changed":
            continue
        text = "".join(chars(e["text"]) for e in finals
                       if e["start"] < word["end"] and word["start"] < e["end"])
        if status["opening"] not in text:
            yield i, word


def prepare(headsets, audio, logs, folder):
    import numpy as np
    import soundfile as sf
    from evaluation.benchmarks.continuous_replay import verified_input
    from evaluation.datasets.fixtures import alimeeting_textgrid
    from research.microphone_array.spatial_filter import templates, separate

    hashes = json.loads((headsets/"hashes.json").read_text())
    scores = score(audio, logs, keys=KEYS+OTHER_KEYS)
    folder.mkdir()
    items = []
    for key, name, row in zip(KEYS+OTHER_KEYS, CASES+OTHER_CASES, scores, strict=True):
        ref, _, pcm, _ = verified_input(audio, key)
        full = reference(CACHE, name)
        if full["id"] != key:
            raise ValueError("Inconsistent development recording order")
        src = CACHE/"spatial-dev"
        array = (src if name in CASES else src/"others")/(name+".wav")
        if sha256(array) != full["source_audio_sha256"]:
            raise ValueError("Wrong multichannel audio")
        grids = src/("energy" if name in CASES else "energy-more")
        grid = grids/(name+".npy")
        if sha256(grid) != json.loads((grids/"manifest.json").read_text())[grid.name]:
            raise ValueError("Wrong direction scores")
        directions = np.load(grid)
        mapping = direction_map(full["words"], directions, ref["duration"])
        cov = templates(array, directions)
        far, rate = sf.read(array, frames=len(pcm), dtype="float32")
        if rate != RATE or not np.array_equal(far[:, 0], pcm):
            raise ValueError("Channel zero differs from replay")
        beams = separate(far, cov)
        near = {}
        for speaker in mapping:
            stem = name.rsplit("_", 1)[0] + "_" + speaker
            wav, tg = (headsets/(stem+ext) for ext in (".wav", ".TextGrid"))
            if any(sha256(p) != hashes[p.name] for p in (wav, tg)):
                raise ValueError("Headset source changed")
            labels = alimeeting_textgrid(tg, sf.info(wav).duration)
            if [dict(w, speaker=speaker) for w in labels] != [w for w in full["words"] if w["speaker"] == speaker]:
                raise ValueError("Headset timestamps or text differ")
            near[speaker], rate = sf.read(wav, frames=len(pcm), dtype="float32")
            if rate != RATE or near[speaker].shape != pcm.shape:
                raise ValueError("Unexpected headset format")
        for i, w in selected(key, ref, logs):
            a = max(0, round(w["start"]*RATE)-2560)
            b = min(len(pcm), round(w["end"]*RATE)+2560)
            direction = mapping[w["speaker"]]
            item = dict(id=key, index=i, start=a, end=b, direction=direction, files={},
                        log_sha256=row["output_sha256"], grid_sha256=sha256(grid))
            for mode, track in [("mono", pcm), ("near", near[w["speaker"]]), ("beam", beams[direction])]:
                dest = folder/f"{len(items):03d}-{mode}.wav"
                sf.write(dest, track[a:b], RATE, subtype="FLOAT")
                item["files"][mode] = dict(path=dest.name, sha256=sha256(dest))
            items.append(item)
        print(name, mapping, len(items), flush=True)
    (folder/"inputs.json").write_text(json.dumps(items, indent=2))


def summarize(rows):
    """Score each intended phrase once. Other voices can count as insertions."""
    from collections import Counter
    from evaluation.metrics.metrics import error_counts
    from evaluation.validation.onset_audit import chars
    totals = {}
    for mode in ("mono", "beam", "near"):
        counts = Counter()
        for row in rows:
            source = chars(row["reference"])
            text = chars(row[mode])
            err = error_counts(source, text, True)
            counts.update({k: v for k, v in err.items() if k != "error_rate"})
            counts.update(phrases=1, opening=int(text.startswith(source[:2])),
                          anywhere=int(source[:2] in text), exact=int(source == text),
                          contained=int(source in text), empty=int(not text))
        totals[mode] = counts
    return totals


def evaluate(folder, logs, audio, results, model):
    from evaluation.benchmarks.candidates import validate_text
    import soundfile as sf

    expected = []
    for row in score(audio, logs, keys=KEYS+OTHER_KEYS):
        key = row["id"]
        ref, _ = reference_for(key)
        for i, word in selected(key, ref, logs):
            expected.append((key, i, word, row["output_sha256"], round(ref["duration"] * RATE)))
    items = json.loads((folder/"inputs.json").read_text())
    decoded = list(map(json.loads, results.read_text().splitlines()))
    by_name = {r["path"]:r for r in decoded}
    if len(decoded) != len(by_name) or not expected:
        raise ValueError("Duplicate results or empty selection")
    rows = []
    for j, (item, (key, index, word, log_hash, n)) in enumerate(zip(items, expected, strict=True)):
        a = max(0, round(word["start"]*RATE)-2560)
        b = min(n, round(word["end"]*RATE)+2560)
        if (item["id"], item["index"], item["start"], item["end"], item["log_sha256"]) != (
                key, index, a, b, log_hash):
            raise ValueError("Mismatched headset control interval")
        row = dict(id=key, index=index, start=word["start"], end=word["end"], reference=word["text"])
        for mode in ("mono", "near", "beam"):
            filename = f"{j:03d}-{mode}.wav"
            entry = item["files"][mode]
            path = folder/filename
            info = sf.info(path)
            result = by_name.pop(filename, None)
            if (not result or result["model"] != model or result["samples"] != b-a or
                    (info.samplerate, info.channels, info.frames) != (RATE, 1, b-a) or
                    entry["path"] != filename or sha256(path) != entry["sha256"] or
                    result["sha256"] != entry["sha256"]):
                raise ValueError("Unexpected control, decoder or recording")
            validate_text(result["text"])
            row[mode] = result["text"]
        rows.append(row)
    if by_name:
        raise ValueError("Unscored results")
    from evaluation.validation.onset_audit import chars
    return dict(model=model, sha256=sha256(results), all=summarize(rows),
                long=summarize([r for r in rows if len(chars(r["reference"])) >= 4]), rows=rows)


if __name__ == "__main__":
    from research.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("extract", "prepare", "small", "large"))
    parser.add_argument("headsets", type=Path)
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--logs", type=Path)
    args = parser.parse_args()
    if args.action == "extract":
        extract(args.headsets)
    elif not all((args.folder, args.audio, args.logs)):
        parser.error("Expected --folder, --audio and --logs")
    elif args.action == "prepare":
        prepare(args.headsets, args.audio, args.logs, args.folder)
    else:
        print(json.dumps(evaluate(args.folder, args.logs, args.audio, args.folder/(args.action+".jsonl"),
                                  Q8_ID if args.action == "small" else LARGE_ID), ensure_ascii=False, indent=2))
