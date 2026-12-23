"""Paced public replay of the actual local first-pass/review pair; no microphone."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
from lab.datasets.catalog import workspace
import sys

from lab.benchmarks.candidates import validate_text
from lab.metrics.metrics import correction_scores, english_word_counts, error_counts
from lab.validation.provenance import (audio_frontend_fingerprint, finalize_resources, model_fingerprint,
                                       run_measured, scoring_source, sha256, validate_case, wait_for_memory)

CACHE = workspace()


def percentile(values, fraction):
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)] if values else None


def display_text(events):
    """The streaming protocol can split an English token at a native endpoint."""
    return "".join(("" if i == 1 or events[i].get("join_previous") else " ") + events[i]["text"]
                   for i in sorted(events))


def _collect_events(reference, records, samples):
    utterances, finals, endpoints = {}, {}, {}
    lag, final_delay, first_events, changes = [], [], [], []
    previous_wall, previous_received = -1, -1
    for event in records[1:-1]:
        if event["type"] not in ("provisional", "revision", "final"):
            raise ValueError("Unknown live event")
        identity, revision = event["utterance_id"], event["revision"]
        if type(identity) is not int or identity <= 0 or type(revision) is not int or revision <= 0:
            raise ValueError("Invalid live utterance identity")
        wall, received = event["emitted_seconds"], event["received_samples"]
        if not math.isfinite(wall) or wall < previous_wall or not previous_received <= received <= samples:
            raise ValueError("Invalid live event clock")
        previous_wall, previous_received = wall, received
        a, b = event["start"], event["end"]
        if (not all(math.isfinite(x) for x in (a, b)) or not 0 <= a < b <= reference["duration"] + .001
                or b > received / 16000 + .001):
            raise ValueError("Event precedes its audio or has an invalid interval")
        validate_text(event["text"])
        previous = utterances.get(identity)
        if identity in finals or previous and (
                revision <= previous["revision"] or a != previous["start"] or b < previous["end"]):
            raise ValueError("Stale or post-final live revision")
        if previous is None and event["type"] != "provisional":
            raise ValueError("Missing provisional utterance")
        utterances[identity] = event
        if event["type"] == "provisional":
            if identity in endpoints:
                raise ValueError("Provisional changed after endpoint")
            if event["text"]:
                lag.append(wall - b)
                if previous is None or previous["text"] != event["text"]:
                    first_events.append(event)
            if event.get("reason") == "endpoint":
                endpoints[identity] = event
        else:
            if identity not in endpoints or (a, b) != (endpoints[identity]["start"], endpoints[identity]["end"]):
                raise ValueError("Reviewed event lacks its endpoint")
            if event["type"] == "revision":
                if not event["reviewed"]:
                    raise ValueError("Unverified replacement")
            else:
                finals[identity] = event
                final_delay.append(wall - endpoints[identity]["emitted_seconds"])
                original = endpoints[identity]["text"]
                if event["text"] != original:
                    if not event["reviewed"] or event.get("original_text") != original:
                        raise ValueError("Correction did not preserve the original")
                    changes.append({"start": a, "end": b, "original_text": original, "corrected_text": event["text"]})
    if set(finals) != set(utterances) or sorted(finals) != list(range(1, len(finals) + 1)):
        raise ValueError("Missing final utterance")
    return finals, endpoints, lag, final_delay, first_events, changes


def _utterance_timings(reference, first_events, finals, endpoints, paced):
    # Clip/utterance onset is available in these references, but not acoustic
    # first-word completion. Report it separately from compute/input lag.
    onset_latencies, end_latencies = [], []
    endpoint_waits, post_cut_waits, input_waits = [], [], []
    late_before_decode = late_after_cut = 0
    units = reference.get("words", []) if reference.get("text_timing") == "utterance" else []
    for unit in units:
        events = [e for e in first_events if unit["start"] < e["end"] <= unit["end"]]
        if events:
            onset_latencies.append(min(e["emitted_seconds"] for e in events) - unit["start"])
        # Wait for every final overlapping the annotated speech interval.
        # A silent tail can finish before the clip boundary. Empty output
        # cannot demonstrate that a transcript was delivered.
        covering = [e for e in finals.values()
                    if e["start"] < unit["end"] and e["end"] > unit["start"]]
        if any(e["text"].strip() for e in covering):
            cut = max(e["end"] for e in covering)
            # PCM received at the final overlapping endpoint includes lookahead.
            # This measures input required for a cut, even in unpaced replays.
            received = max(endpoints[e["utterance_id"]]["received_samples"] for e in covering)
            input_waits.append(max(0, received / 16000 - unit["end"]))
            delivered = max(e["emitted_seconds"] for e in covering)
            end_latencies.append(max(0, delivered - unit["end"]))
            endpoint_waits.append(max(0, cut - unit["end"]))
            post_cut_waits.append(max(0, delivered - cut))
            if cut > unit["end"] + 2:
                late_before_decode += 1
            elif delivered > unit["end"] + 2:
                late_after_cut += 1
    return {"utterance_onset_to_text_p50_seconds": percentile(onset_latencies, .50) if paced else None,
            "utterance_end_to_final_p50_seconds": percentile(end_latencies, .50) if paced else None,
            "utterance_onset_to_text_p95_seconds": percentile(onset_latencies, .95) if paced else None,
            "utterance_end_to_final_p95_seconds": percentile(end_latencies, .95) if paced else None,
            "endpoint_wait_p95_seconds": percentile(endpoint_waits, .95) if paced else None,
            "post_cut_wait_p95_seconds": percentile(post_cut_waits, .95) if paced else None,
            "ends_late_by_cut": late_before_decode if paced else None,
            "ends_late_after_cut": late_after_cut if paced else None,
            "input_wait_p95_seconds": percentile(input_waits, .95),
            "cuts_within_2s": sum(delay <= 2 for delay in input_waits),
            "reference_units": len(units),
            "ends_without_text": len(units) - len(end_latencies),
            "ends_with_final_within_2s_fraction": (
                sum(delay <= 2 for delay in end_latencies) / len(units) if paced and units else None),
            "onsets_with_output": len(onset_latencies),
            "onsets_without_output": len(units) - len(onset_latencies),
            "onsets_with_change_within_1s_fraction": (
                sum(delay <= 1 for delay in onset_latencies) / len(units) if paced and units else None)}


def score_live(reference, records, *, pcm=None):
    def verify_gap(start, stop):
        # The live engine may skip digital zeroes before opening a stream.
        # Timestamps have millisecond resolution. Never waive a non-silent gap.
        if abs(stop - start) <= .001:
            return
        if stop < start or pcm is None or any(pcm[round(start * 16000):round(stop * 16000)]):
            raise ValueError("Missing or duplicate audio ownership")

    if len(records) < 2 or records[0].get("type") != "run_start" or records[-1].get("type") != "run_end":
        raise ValueError("Incomplete live replay")
    start, end = records[0], records[-1]
    samples = round(reference["duration"] * 16000)
    if pcm is not None and len(pcm) != samples:
        raise ValueError("PCM and reference durations differ")
    if start["sample_rate"] != 16000 or abs(start["duration"] - reference["duration"]) > 1 / 16000:
        raise ValueError("Live replay audio identity differs")
    if (end["received_samples"] != samples or end["pending_review_samples"] != 0
            or not 0 <= end["peak_review_samples"] <= 320000):
        raise ValueError("Incomplete audio or exceeded live review budget")
    finals, endpoints, lag, final_delay, first_events, changes = _collect_events(reference, records, samples)
    cursor = 0
    for identity in sorted(finals):
        event = finals[identity]
        verify_gap(cursor, event["start"])
        cursor = event["end"]
    verify_gap(cursor, reference["duration"])
    initial = " ".join(endpoints[i]["text"] for i in sorted(finals))
    final = " ".join(finals[i]["text"] for i in sorted(finals))
    return {"id": reference["id"], "domain": reference["domain"], "duration": reference["duration"],
            "provisional_cer": error_counts(reference["text"], initial, True),
            "final_cer": error_counts(reference["text"], final, True),
            "provisional_wer": error_counts(reference["text"], initial),
            "final_wer": error_counts(reference["text"], final),
            "provisional_english": english_word_counts(reference["text"], display_text(endpoints)),
            "final_english": english_word_counts(reference["text"], display_text(finals)),
            "corrections": correction_scores(reference, changes), "utterances": len(finals),
            "reviewed": sum(e["reviewed"] for e in finals.values()),
            "final_reasons": dict(Counter(e.get("reason", "") for e in finals.values())),
            "peak_review_seconds": end["peak_review_samples"] / 16000,
            "paced": start["paced"], "elapsed_seconds": end["elapsed_seconds"],
            "input_lag_p95_seconds": percentile(lag, .95) if start["paced"] else None,
            "finalization_p95_seconds": percentile(final_delay, .95) if start["paced"] else None,
            "drain_seconds": max(0, end["elapsed_seconds"] - reference["duration"]) if start["paced"] else None,
            **_utterance_timings(reference, first_events, finals, endpoints, start["paced"])}


def validate_mode(records, model, continuous, unpaced, review, endpoint_ms, *, sentence_endpoints=False):
    if not records:
        raise ValueError("Empty replay")
    start = records[0]
    if (start.get("model") != model or start.get("continuous") != continuous
            or start.get("paced") != (not unpaced) or start.get("review") != review
            or start.get("sentence_endpoints", False) is not sentence_endpoints
            or start.get("endpoint_silence_seconds") != endpoint_ms / 1000):
        raise ValueError("Unexpected streaming backend, endpoint, reviewer or pacing")
    if review == "none" and (start.get("review_model_load_seconds") != 0 or any(
            e["type"] == "revision" or e.get("reviewed") or e.get("review_text")
            or (e["type"] == "final" and e["reason"] not in ("streaming_final", "review_queue_full"))
            for e in records)):
        raise ValueError("Unexpected review in direct streaming mode")


def _replay(case, reference, manifest, binary, model_dir, stream_dir, *, output):
    model = manifest["stream"]
    limits = manifest["resource_limits"]
    destination = output / (case.name + ".jsonl")
    command = [str(binary),
               str(case / "audio.wav"), "--stream-model-dir", str(stream_dir),
               "--endpoint-ms", str(manifest["endpoint_ms"]), "-o", str(destination)]
    if sys.platform == "darwin":
        command = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"] + command
    command += ["-m", str(model_dir)] if model_dir else ["--no-review"]
    if manifest["sentence_endpoints"]:
        command += ["--sentence-endpoints"]
    if manifest["prompt"]:
        command += ["-p", manifest["prompt"]]
    if not manifest["paced"]:
        command += ["--unpaced"]
    if model == "x-asr":
        command.append("--x-asr")
    if manifest["continuous"]:
        command.append("--continuous")
    wait_for_memory()
    with (output / (case.name + ".log")).open("w") as log:
        resources = run_measured(command, log, timeout=math.ceil(reference["duration"] + 900),
                                 max_rss_bytes=limits["max_rss_bytes"], stop_on_memory_pressure=True,
                                 warning_grace_seconds=limits["warning_grace_seconds"])
    return destination, resources


def _development_cases(pattern):
    cases = sorted((CACHE / "cases").glob(pattern))
    if not cases:
        raise ValueError("No public cases selected")
    references = {p.name: json.loads((p / "reference.json").read_text()) for p in cases}
    if any(r["split"] != "dev" for r in references.values()):
        raise ValueError("Live model selection uses development data only")
    return cases, references


def _read_replay(case, destination, manifest):
    import soundfile as sf

    records = [json.loads(line) for line in destination.read_text().splitlines()]
    pcm, rate = sf.read(case / "audio.wav", dtype="float32")
    if rate != 16000 or pcm.ndim != 1:
        raise ValueError("Expected 16 kHz mono replay")
    validate_mode(records, manifest["stream"], manifest["continuous"], not manifest["paced"],
                  manifest["review"], manifest["endpoint_ms"], sentence_endpoints=manifest["sentence_endpoints"])
    return records, pcm


def run(args):
    if Path(args.label).name != args.label or args.label in (".", ".."):
        raise ValueError("Evaluation label must be a single directory name")
    cases, references = _development_cases(args.cases)
    output = getattr(args, "report_root", CACHE / "reports") / args.label
    model = getattr(args, "stream", "zipformer")
    continuous = getattr(args, "continuous", False)
    output.mkdir(parents=True, exist_ok=True)
    review = getattr(args, "review", "whisper")
    sentences = getattr(args, "sentence_endpoints", False)
    endpoint_ms = getattr(args, "endpoint_ms", 1600)
    model_dir = args.model_dir.resolve() if review == "whisper" else None
    stream_dir, binary = args.stream_model_dir.resolve(), args.binary.resolve()
    grace = 15 if args.unpaced else 0
    budget = (4 if args.unpaced else 8) * 1024**3
    manifests = {"resource_limits": dict(warning_grace_seconds=grace, max_rss_bytes=budget),
                 "binary_sha256": sha256(binary), "review_models": model_fingerprint(model_dir) if model_dir else {},
                 "streaming_models": model_fingerprint(stream_dir), "network_denied": sys.platform == "darwin",
                 "stream": model, "continuous": continuous, "review": review, "endpoint_ms": endpoint_ms,
                 "sentence_endpoints": sentences,
                 "paced": not args.unpaced, "prompt": args.prompt,
                 "references": {p.name: validate_case(p, references[p.name]) for p in cases},
                 "audio_frontend": audio_frontend_fingerprint(),
                 "scoring_sources": {name: sha256(scoring_source(name))
                                     for name in ("live_evaluate.py", "metrics.py", "provenance.py")}}
    manifest = output / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text()) != manifests:
        raise ValueError("Live evaluation identity changed; use a new label")
    manifest.write_text(json.dumps(manifests, indent=2) + "\n")
    reports = []
    for case in cases:
        destination, resources = _replay(case, references[case.name], manifests, binary, model_dir,
                                         stream_dir, output=output)
        if (sha256(binary) != manifests["binary_sha256"]
                or (model_dir and model_fingerprint(model_dir) != manifests["review_models"])
                or model_fingerprint(stream_dir) != manifests["streaming_models"]
                or audio_frontend_fingerprint() != manifests["audio_frontend"]):
            raise ValueError("Live runtime or models changed during evaluation")
        validate_case(case, references[case.name], manifests["references"][case.name])
        records, pcm = _read_replay(case, destination, manifests)
        report = score_live(references[case.name], records, pcm=pcm)
        resources = finalize_resources(resources, (output / (case.name + ".log")).read_text())
        if not args.unpaced and (resources["timing_consistent"] is not True or
                                 report["elapsed_seconds"] > resources["elapsed_seconds"] + 1):
            raise ValueError("Replay clocks disagree. Retry paced measurement without host suspension.")
        report.update(audio_sha256=references[case.name]["audio_sha256"],
                      reference_sha256=manifests["references"][case.name])
        report.update(resources=resources, output_sha256=sha256(destination), manifest_sha256=sha256(manifest))
        reports.append(report)
        (output / "report.json").write_text(json.dumps(reports, indent=2) + "\n")
        if getattr(args, "quiet", False):
            print(f"  {len(reports)}/{len(cases)} {case.name}", flush=True)
        else:
            print(json.dumps(report), flush=True)
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--stream-model-dir", type=Path, required=True)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--prompt", default="")
    parser.add_argument("--unpaced", action="store_true")
    run(parser.parse_args())
