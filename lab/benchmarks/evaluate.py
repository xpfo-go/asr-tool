"""Developer-only, local meeting regression set. No production dependency."""

import argparse
from hashlib import sha256 as sha256_bytes
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import uuid

from lab.benchmarks.file_delivery import (qwen_delivery_hypothesis, reject_json_constant, validate_transcript,
                                           verify_delivery_sources)
from lab.datasets.catalog import SOURCES, offline, workspace
from lab.metrics.metrics import (correction_scores, covered_seconds, english_word_counts, error_counts,
                                 speaker_text_scores, summarize)
from lab.validation.provenance import (audio_frontend_fingerprint, scoring_source,
                                       finalize_resources, model_fingerprint, run_measured, sha256, validate_case)

ROOT = Path(__file__).resolve().parents[2]
CACHE = workspace()
MAX_RSS_BYTES = 8 * 1024**3
MLX_ADAPTER = ROOT / "src/adapters/recognition/qwen/qwen_mlx.py"
MLX_CANDIDATES = ("qwen3-mlx", "qwen3-mlx-8bit", "qwen3-mlx-1.7b-8bit")


def source(name, download):
    path = CACHE / "sources" / name
    url, checksum = SOURCES[name]
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and sha256(path) == checksum:
        return path
    if not download or offline():
        raise ValueError(f"Missing or invalid source: {path}; run prepare --download")
    from src.adapters.model_sources.cache import locked
    with locked(path.parent / (name + ".lock")):
        if path.exists() and sha256(path) == checksum:
            return path
        return download_source(path, url, checksum)


def download_source(path, url, checksum):
    partial = path.with_suffix(path.suffix + ".part")
    # A fresh invocation resumes the preserved partial. Curl's automatic retry
    # can truncate an initially empty output after a timed-out first transfer.
    subprocess.run(["curl", "--fail", "--location",
                    "--silent", "--show-error", "--speed-limit", "1024", "--speed-time", "60",
                    "--continue-at", "-", "--max-time", "1800",
                    "--output", str(partial), url], check=True)
    if sha256(partial) != checksum:
        partial.unlink(missing_ok=True)
        raise ValueError(f"Checksum mismatch: {partial}")
    partial.replace(path)
    return path


def prepare(args):
    from lab.datasets import fixtures

    def fetch(name):
        return source(name, args.download)

    if args.corpus == "nonspeech-controls":
        return fixtures.prepare_nonspeech_controls(CACHE)
    if args.corpus == "fleurs-mandarin":
        name = "fleurs-cmn-validation.parquet"
        return fixtures.prepare_fleurs_mandarin(CACHE, fetch(name), *SOURCES[name])
    if args.corpus == "ascend-mixed":
        return fixtures.prepare_ascend_mixed(CACHE, {
            split: (fetch(f"ascend-{split}.parquet"), *SOURCES[f"ascend-{split}.parquet"])
            for split in fixtures.ASCEND_SPLITS})
    if args.corpus == "ali-manual":
        name = "Eval_Ali.tar.gz"
        return fixtures.prepare_alimeeting_manual(CACHE, fetch(name), *SOURCES[name])
    if args.corpus == "ami-expanded":
        return fixtures.prepare_ami_expanded(CACHE, fetch("ami-test-00.parquet"),
                                             fetch("ami-annotations.zip"), SOURCES)
    if args.corpus in ("ami", "ali"):
        parquet = fetch(f"{args.corpus}-test-00.parquet")
        archive = fetch("ami-annotations.zip") if args.corpus == "ami" else None
        return fixtures.prepare_meeting_clips(CACHE, args.corpus, parquet, archive, SOURCES)
    raise ValueError(f"Unknown corpus: {args.corpus}")


def annotation(turns, duration):
    from pyannote.core import Annotation, Segment
    result = Annotation()
    for i, turn in enumerate(turns):
        a, b = turn["start"], turn["end"]
        if not math.isfinite(a) or not math.isfinite(b) or a < 0 or b <= a or b > duration + .02:
            raise ValueError(f"Invalid timeline interval: {turn}")
        # Abstentions are missing speech, never removed from the scoring region.
        if turn["speaker"] is not None:
            result[Segment(a, min(b, duration)), i] = turn["speaker"]
    return result


def diarization_scores(reference, turns, duration):
    ref, hyp = annotation(reference, duration), annotation(turns, duration)
    from pyannote.core import Segment, Timeline
    from pyannote.metrics.diarization import DiarizationErrorRate, JaccardErrorRate
    uem = Timeline([Segment(0, duration)])
    exact = DiarizationErrorRate(collar=0.0, skip_overlap=False)(ref, hyp, uem=uem, detailed=True)
    forgiving = DiarizationErrorRate(collar=.25, skip_overlap=False)(ref, hyp, uem=uem)
    return {"der": exact["diarization error rate"], "der_collar_250ms": forgiving,
            "jer": JaccardErrorRate(collar=0.0, skip_overlap=False)(ref, hyp, uem=uem) if ref.labels() else None,
            "reference_speaker_seconds": exact["total"],
            "missed_seconds": exact["missed detection"],
            "false_alarm_seconds": exact["false alarm"],
            "confusion_seconds": exact["confusion"],
            "hypothesis_speakers": len(hyp.labels())}


def _paragraph_scores(reference, hypothesis, speakers):
    """Validate delivered paragraph IDs and times independently of segment scoring."""
    paragraphs = hypothesis["paragraphs"]
    source_end = math.floor(hypothesis["duration"] * 1000 + 0.5)
    paragraph_turns = []
    for index, paragraph in enumerate(paragraphs):
        start, end = paragraph["start_ms"], paragraph["end_ms"]
        if type(start) is not int or type(end) is not int or not 0 <= start <= end <= source_end:
            raise ValueError(f"Invalid paragraph interval at index {index}")
        if type(paragraph["id"]) is not int or paragraph["id"] != index:
            raise ValueError(f"Invalid paragraph ID at index {index}")
        if start < end:
            paragraph_turns.append({"start": start / 1000, "end": end / 1000,
                                    "speaker": paragraph.get("speaker")})
    result = {"paragraph_count": len(paragraphs)}
    if speakers:
        result["paragraph_timeline"] = diarization_scores(reference["turns"], paragraph_turns, reference["duration"])
    if reference["text"] is not None:
        text = " ".join(paragraph["text"] for paragraph in paragraphs)
        words = error_counts(reference["text"], text)
        characters = error_counts(reference["text"], text, characters=True)
        result.update(paragraph_wer=words["error_rate"], paragraph_word_errors=words["errors"],
                      paragraph_cer=characters["error_rate"],
                      paragraph_character_errors=characters["errors"])
    return result


def score(reference, hypothesis, speakers=True):
    duration = reference["duration"]
    if abs(hypothesis["duration"] - duration) > .05:
        raise ValueError("Reference and hypothesis durations differ")
    if not math.isfinite(duration) or duration <= 0 or not math.isfinite(hypothesis["duration"]):
        raise ValueError("Invalid reference or hypothesis duration")
    if speakers and "untimed_tokens" in reference:
        raise ValueError("Untimed reference cannot establish diarization accuracy")
    if "words" in reference:
        annotation(reference["words"], duration)
    segments = hypothesis["segments"]
    if "".join(s["text"] for s in segments) != hypothesis["text"]:
        raise ValueError("Segment text does not reconstruct full text")
    result = {"id": reference["id"], "split": reference["split"],
              "duration": duration,
              "domain": reference.get("domain") or "meeting-" + (
                  reference.get("language") or hypothesis["language"] or "unknown"),
              "segment_count": len(segments), "speaker_scoring_applicable": speakers,
              "review_reasons": {}, "language": hypothesis["language"]}
    if speakers:
        result["attributed_timeline"] = diarization_scores(reference["turns"], segments, duration)
    if "paragraphs" in hypothesis:
        result.update(_paragraph_scores(reference, hypothesis, speakers))
    result["review_seconds"] = covered_seconds(segments, lambda s: s.get("needs_review", False))
    result["unattributed_seconds"] = covered_seconds(segments, lambda s: s["speaker"] is None)
    result["overlap_seconds"] = (None if "untimed_tokens" in reference else
                                 annotation(reference["turns"], duration).get_overlap().duration())
    result["corrections"] = correction_scores(reference, hypothesis.get("corrections", []))
    for segment in segments:
        for reason in segment.get("review_reasons", []):
            result["review_reasons"][reason] = result["review_reasons"].get(reason, 0) + 1
    if speakers and "speaker_turns" in hypothesis:
        result["raw_diarization"] = diarization_scores(reference["turns"], hypothesis["speaker_turns"], duration)
    if reference["text"] is not None:
        words = error_counts(reference["text"], hypothesis["text"])
        chars = error_counts(reference["text"], hypothesis["text"], characters=True)
        english = english_word_counts(reference["text"], hypothesis["text"])
        result.update(english_wer=english["error_rate"], english_word_errors=english["errors"],
                      reference_english_words=english["length"],
                      english_insertions=english["insertions"], english_deletions=english["deletions"],
                      english_substitutions=english["substitutions"])
        result.update(chronological_wer=words["error_rate"], cer=chars["error_rate"],
                      reference_words=words["length"], word_errors=words["errors"],
                      reference_characters=chars["length"], character_errors=chars["errors"],
                      character_insertions=chars["insertions"], character_deletions=chars["deletions"],
                      character_substitutions=chars["substitutions"])
        if speakers and "words" in reference:
            result["speaker_text"] = speaker_text_scores(reference["words"], segments)
    return result


def meeting_paragraph_scores(reference, paragraphs):
    """Score the labels visible in the delivered draft, never window or hint labels."""
    if not reference.get("speaker_scoring_applicable", True) or "untimed_tokens" in reference:
        return {"speaker_scoring_applicable": False}
    turns = reference["turns"]
    if not turns or any(not t["speaker"] for t in turns):
        raise ValueError("Expected a labeled reference timeline for meeting scoring")
    # Published paragraphs are individually stripped. Restore a boundary
    # between English words without introducing extra characters in cpCER.
    delivered = [dict(start=p["start_ms"] / 1000, end=p["end_ms"] / 1000,
                      speaker=p.get("speaker"), text=" " + p["text"]) for p in paragraphs]
    result = dict(speaker_scoring_applicable=True,
                  paragraph_timeline=diarization_scores(turns, delivered, reference["duration"]),
                  paragraph_unattributed_seconds=covered_seconds(delivered, lambda p: p["speaker"] is None))
    words = reference.get("words", [])
    known = [w for w in words if w["speaker"]]
    result["unlabeled_reference_items"] = len(words) - len(known)
    if known:
        # Keep partial-reference diagnostics out of the full cpCER aggregate.
        key = "speaker_text" if len(known) == len(words) else "speaker_text_known_reference"
        result[key] = speaker_text_scores(known, delivered)
    return result


def score_delivery(reference_path, directory):
    reference_bytes = reference_path.read_bytes()
    report_bytes = (directory / "report.json").read_bytes()
    transcript_bytes = (directory / "transcript.json").read_bytes()
    report = json.loads(report_bytes)
    transcript_hash = sha256_bytes(transcript_bytes).hexdigest()
    if report["transcript_sha256"] != transcript_hash:
        raise ValueError("Transcript checksum does not match the file-delivery report")
    reference = json.loads(reference_bytes)
    audio_hash = report["audio_sha256"]
    if reference["audio_sha256"] != audio_hash:
        raise ValueError("Reference audio does not match the file-delivery report")
    reference_hash = sha256_bytes(reference_bytes).hexdigest()
    verify_delivery_sources(directory, report, reference, reference_hash)
    transcript = json.loads(transcript_bytes.decode("utf-8"), parse_constant=reject_json_constant)
    validate_transcript(transcript, audio_hash, report["input_duration_seconds"], report.get("audio_start_ms", 0))
    speakers = reference.get("speaker_scoring_applicable", True)
    meeting = report.get("qwen_meeting", False)
    if type(meeting) is not bool or (meeting and "qwen_language" not in report):
        raise ValueError("Invalid Qwen meeting mode")
    if "qwen_language" in report:
        if (report["model"] != transcript["model"] or report["decoding_settings"] != transcript["decoding_settings"]
                or report["window_count"] != len(transcript["windows"])):
            raise ValueError("Qwen transcript and delivery report disagree")
        if meeting and (report["speakers_available"] is not transcript["speakers_available"]
                        or report["speaker_model"] != transcript.get("speaker_model")
                        or report["warnings"] != transcript.get("warnings", [])):
            raise ValueError("Qwen meeting report and transcript disagree")
        transcript = qwen_delivery_hypothesis(transcript, report["qwen_language"], meeting=meeting)
        # Raw Qwen windows never provide speaker assignments.
        speakers = False
    result = score(reference, transcript, speakers=speakers)
    if meeting:
        result.update(meeting_paragraph_scores(reference, transcript["paragraphs"]))
        result.update(qwen_meeting=True, speakers_available=report["speakers_available"],
                      speaker_model=report["speaker_model"], warnings=report["warnings"])
        result["window_unattributed_seconds"] = result.pop("unattributed_seconds")
    result.update(audio_sha256=audio_hash, transcript_sha256=transcript_hash,
                  reference_sha256=reference_hash,
                  delivery_report_sha256=sha256_bytes(report_bytes).hexdigest())
    if "sources_sha256" in report:
        result["sources_sha256"] = report["sources_sha256"]
    return result


def score_diarization(reference, hypothesis):
    duration = hypothesis["duration"]
    if not math.isfinite(duration) or duration <= 0 or abs(duration - reference["duration"]) > .05:
        raise ValueError("Invalid diarization hypothesis duration")
    if reference.get("speaker_scoring_applicable") is False:
        raise ValueError("Fixture cannot establish diarization accuracy")
    return {"id": reference["id"], "split": reference["split"], "duration": reference["duration"],
            "domain": reference["domain"], "speaker_scoring_applicable": True,
            "raw_diarization": diarization_scores(reference["turns"], hypothesis["speaker_turns"],
                                                 reference["duration"])}


def row_checksum(row):
    data = {k: v for k, v in row.items() if k != "row_sha256"}
    return sha256_bytes(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def write_summary(output, reports):
    temporary = output / "summary.json.tmp"
    temporary.write_text(json.dumps(summarize(reports), indent=2) + "\n")
    temporary.replace(output / "summary.json")


def completed_rows(output, cases, manifest_checksum):
    path = output / "report.json"
    if not path.exists():
        return []
    rows = json.loads(path.read_text())
    if [r["id"] for r in rows] != [c.name for c in cases[:len(rows)]]:
        raise ValueError("Unexpected completed case order")
    for case, row in zip(cases, rows):
        if (row.get("row_sha256") != row_checksum(row) or
                row["manifest_sha256"] != manifest_checksum or
                row["output_sha256"] != sha256(output / (case.name + ".json")) or
                row["log_sha256"] != sha256(output / (case.name + ".log"))):
            raise ValueError(f"Completed case identity changed: {case.name}")
    return rows


def checked_cases(pattern, requested_split, no_speakers):
    from lab.validation.split_guard import group
    cases = sorted((CACHE / "cases").glob(pattern))
    if not cases:
        raise ValueError("No cases prepared")
    references = {}
    identities = {}
    for case in cases:
        reference = json.loads((case / "reference.json").read_text())
        if group(reference["split"]) != requested_split:
            raise ValueError("Keep acceptance separate. Select --validation or --acceptance for reserved cases")
        if reference.get("speaker_scoring_applicable") is False and not no_speakers:
            raise ValueError("Synthetic clip replay cannot establish diarization accuracy; use --no-speakers")
        expected_checksum = None
        if "-full-" in case.name or reference["corpus"] in ("ascend", "fleurs", "earnings21", "speechio"):
            selection_name = {"ami": "ami-expanded-selection.json", "ali": "ali-manual-selection.json",
                              "ascend": "ascend-selection.json",
                              "speechio": "speechio-selection.json",
                              "earnings21": "earnings21-selection.json",
                              "fleurs": "fleurs-mandarin-selection.json"}[reference["corpus"]]
            selection = json.loads((CACHE / selection_name).read_text())
            expected_checksum = selection["reference_checksums"][case.name]
        identities[case.name] = validate_case(case, reference, expected_checksum)
        references[case.name] = reference
    return cases, references, identities


def _requested_settings(args):
    prompt = getattr(args, "prompt", "")
    pause_aware = getattr(args, "pause_aware", False)
    longest_pause = getattr(args, "longest_pause", False)
    window_seconds = getattr(args, "window_seconds", None)
    language = getattr(args, "mlx_language", "auto")
    token_limit = getattr(args, "mlx_max_tokens", None)
    if token_limit is not None and args.candidate not in MLX_CANDIDATES:
        raise ValueError("Token limit requires a Qwen3 MLX candidate")
    if language != "auto" and args.candidate not in MLX_CANDIDATES:
        raise ValueError("Language hint requires a Qwen3 MLX candidate")
    if (pause_aware or longest_pause or window_seconds is not None) and args.candidate not in MLX_CANDIDATES:
        raise ValueError("Window options require a Qwen3 MLX candidate")
    if args.candidate in ("diarization", "sortformer") and (args.no_speakers or prompt):
        raise ValueError("Diarization-only evaluation requires speakers and no text prompt")
    if args.candidate not in ("whisper", "diarization", "sortformer") and not args.no_speakers:
        raise ValueError("Native candidates have no verified acoustic timestamps; use --no-speakers")
    settings = dict(candidate=args.candidate, language=language, prompt=prompt, speakers=not args.no_speakers)
    if token_limit is not None:
        settings["max_tokens"] = token_limit
    if longest_pause:
        settings["longest_pause"] = True
    if pause_aware:
        settings["pause_aware"] = True
    if window_seconds is not None:
        settings["window_seconds"] = window_seconds
    return settings


def _prepare_run(args, settings, binary, model_dir, backend):
    """Freeze the inputs and split checks before any inference or resume."""
    from lab.validation.split_guard import check_splits, exposed, group, record, validate_prior
    requested_split = ("validation" if getattr(args, "validation", False) else
                       "acceptance" if args.acceptance else "dev")
    ledger = getattr(args, "prior_sources", None)
    if requested_split != "dev" and not ledger:
        raise ValueError("Independent runs require --prior-sources with the frozen earlier source inventory")
    if ledger:
        ledger_bytes = ledger.read_bytes()
        prior = json.loads(ledger_bytes)
        if requested_split != "dev":
            validate_prior(prior, requested_split)
        elif not any(group(entry["split"]) == "dev" for entry in prior):
            raise ValueError("Incomplete prior source inventory")
    binary_checksum = sha256(binary)
    models = model_fingerprint(model_dir)
    if Path(args.label).name != args.label or args.label in (".", ".."):
        raise ValueError("Evaluation label must be a single directory name")
    if args.deny_network and sys.platform != "darwin":
        raise ValueError("This network-denied runner requires macOS sandbox-exec")
    output = getattr(args, "report_root", CACHE / "reports") / args.label
    output.mkdir(parents=True, exist_ok=True)
    cases, references, identities = checked_cases(args.cases, requested_split, args.no_speakers)
    if ledger:
        check_splits(exposed() + prior + [record(case) for case in cases])
    manifest = {"binary_sha256": binary_checksum, "models": models,
                "audio_frontend": audio_frontend_fingerprint(),
                "resource_limits": {"max_rss_bytes": MAX_RSS_BYTES, "timeout_seconds": 3600,
                                    "stop_on_macos_memory_pressure": True},
                "references": identities, "network_denied": args.deny_network,
                "requested_settings": settings,
                "platform": platform.platform(),
                "scoring_packages": {name: importlib.metadata.version(name)
                                     for name in ("jiwer", "meeteval", "pyannote.metrics", "praatio", "psutil")},
                "scoring_sources": {name: sha256(scoring_source(name))
                                    for name in ("evaluate.py", "metrics.py",
                                                 "provenance.py", "candidates.py", "fixtures.py",
                                                 "split_guard.py", "exposed_sources.json", "frozen_development.json")}}
    if backend:
        manifest["backend"] = backend.identity()
    grace = 15 if getattr(args, "quality_only", False) else 0
    if grace:
        manifest["resource_limits"].update(warning_grace_seconds=grace, max_rss_bytes=min(MAX_RSS_BYTES, 4 * 1024**3))
    if ledger:
        manifest["prior_sources_sha256"] = sha256_bytes(ledger_bytes).hexdigest()
    if args.candidate in MLX_CANDIDATES:
        manifest["adapter_sha256"] = sha256(MLX_ADAPTER)
    manifest_path = output / "manifest.json"
    if manifest_path.exists() and json.loads(manifest_path.read_text()) != manifest:
        raise ValueError("Evaluation identity changed; use a new label for a complete run")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return output, cases, references, manifest, sha256(manifest_path)


def _recognize(case, destination, binary, model_dir, backend, manifest):
    settings = manifest["requested_settings"]
    limits = manifest["resource_limits"]
    output = destination.parent
    target = destination
    if backend or "adapter_sha256" in manifest:
        target = output / (case.name + "-" + uuid.uuid4().hex + ".json")
    command = [str(binary), str(case / "audio.wav"), "-m", str(model_dir),
               "-f", "json", "-o", str(target)]
    for key, flag in (("window_seconds", "--window-seconds"), ("language", "--language"),
                      ("max_tokens", "--max-tokens")):
        if key in settings and not (key == "language" and settings[key] == "auto"):
            command += [flag, str(settings[key])]
    if settings.get("longest_pause"):
        command += ["--longest-pause"]
    if settings.get("pause_aware"):
        command += ["--pause-aware"]
    if settings["prompt"]:
        command += ["-p", settings["prompt"]]
    if not settings["speakers"]:
        command += ["--no-speakers"]
    if backend:
        command = backend.command(command)
    if manifest["network_denied"]:
        command = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"] + command
    log_path = output / (case.name + ".log")
    if backend:
        from lab.validation.provenance import wait_for_memory
        wait_for_memory()
    grace = limits.get("warning_grace_seconds", 0)
    with log_path.open("w") as log:
        resources = run_measured(command, log, timeout=limits["timeout_seconds"], max_rss_bytes=limits["max_rss_bytes"],
                                 stop_on_memory_pressure=limits["stop_on_macos_memory_pressure"],
                                 warning_grace_seconds=grace, env=backend.environment() if backend else None)
    if grace:
        resources["quality_only"] = True
    if "adapter_sha256" in manifest:
        if sha256(MLX_ADAPTER) != manifest["adapter_sha256"]:
            raise ValueError("MLX adapter changed during evaluation")
    if target != destination:
        target.replace(destination)
    if backend and manifest["backend"] != backend.identity():
        raise ValueError("Benchmark backend changed during evaluation")
    if sha256(binary) != manifest["binary_sha256"]:
        raise ValueError("Binary changed during evaluation; rebuild first and rerun the complete set")
    if model_fingerprint(model_dir) != manifest["models"]:
        raise ValueError("Model files changed during evaluation; rerun with a new label")
    if audio_frontend_fingerprint() != manifest["audio_frontend"]:
        raise ValueError("FFmpeg changed during evaluation; rerun with a new label")
    return resources, log_path


def _read_hypothesis(destination, log_path, backend, settings):
    candidate = settings["candidate"]
    token_limit = settings.get("max_tokens")
    hypothesis = json.loads(destination.read_text(), parse_constant=reject_json_constant)
    if backend:
        backend.validate(hypothesis)
        if backend.candidate == "whisper":
            backend.validate_device_log(hypothesis["decoding_settings"], log_path.read_text())
    if candidate == "standard":
        if not backend:
            raise ValueError("Missing standard ASR backend")
    elif candidate not in ("whisper", "diarization", "sortformer"):
        from lab.benchmarks.candidates import (native_hypothesis, validate_firered_aed_log,
                                               validate_nano_log, validate_qwen_log)
        if candidate == "qwen":
            validate_qwen_log(log_path.read_text())
        elif candidate == "funasr-nano":
            hypothesis["settings"]["model_context_capacity"] = validate_nano_log(log_path.read_text(), hypothesis)
        elif candidate in ("firered-aed", "firered-aed-fp32"):
            hypothesis["settings"]["decoder_max_len"] = validate_firered_aed_log(log_path.read_text(), hypothesis)
        if candidate in MLX_CANDIDATES and hypothesis["settings"].get("language") != settings["language"]:
            raise ValueError("Decoder language differs from requested language")
        if candidate in MLX_CANDIDATES and settings["prompt"]:
            from lab.experiments.recognition.mlx_qwen_candidate import vocabulary
            expected = sha256_bytes(", ".join(vocabulary(settings["prompt"])).encode()).hexdigest()
            if hypothesis["settings"].get("vocabulary_sha256") != expected:
                raise ValueError("MLX vocabulary differs from requested terms")
        if token_limit is not None and hypothesis["settings"].get("max_tokens") != token_limit:
            raise ValueError("Decoder token limit differs from requested limit")
        hypothesis = native_hypothesis(hypothesis, candidate)
    return hypothesis


def run(args):
    settings = _requested_settings(args)
    binary, model_dir = args.binary.resolve(), args.model_dir.resolve()
    backend = getattr(args, "backend", None)
    output, cases, references, manifest, manifest_checksum = _prepare_run(args, settings, binary, model_dir, backend)
    identities = manifest["references"]
    reports = completed_rows(output, cases, manifest_checksum) if getattr(args, "resume", False) else []
    if reports:
        write_summary(output, reports)
    for case in cases[len(reports):]:
        reference = references[case.name]
        validate_case(case, reference, identities[case.name])
        destination = output / (case.name + ".json")
        resources, log_path = _recognize(case, destination, binary, model_dir, backend, manifest)
        validate_case(case, reference, identities[case.name])
        hypothesis = _read_hypothesis(destination, log_path, backend, settings)
        if args.candidate in ("diarization", "sortformer"):
            report = score_diarization(reference, hypothesis)
            hypothesis["decoding_settings"] = hypothesis["settings"]
        else:
            report = score(reference, hypothesis, speakers=not args.no_speakers)
        resources = finalize_resources(resources, log_path.read_text())
        report.update(elapsed_seconds=resources["elapsed_seconds"], resources=resources,
                      binary_sha256=manifest["binary_sha256"], manifest_sha256=manifest_checksum,
                      network_denied=args.deny_network, audio_sha256=reference["audio_sha256"],
                      reference_sha256=identities[case.name], output_sha256=sha256(destination),
                      log_sha256=sha256(log_path), model=hypothesis.get("model"),
                      decoding_settings=hypothesis.get("decoding_settings"))
        if backend:
            report["model_weight_bytes"] = backend.weight_bytes(manifest["models"])
            report["execution"] = backend.execution(report["decoding_settings"] or {})
        report["row_sha256"] = row_checksum(report)
        reports.append(report)
        progress_file = output / "report.json.tmp"
        progress_file.write_text(json.dumps(reports, indent=2) + "\n")
        progress_file.replace(output / "report.json")
        write_summary(output, reports)
        if backend:
            print(f"  {len(reports)}/{len(cases)} {case.name} {report['elapsed_seconds']:.2f}s", flush=True)
        if not getattr(args, "quiet", False):
            print(json.dumps(report), flush=True)
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--corpus", choices=["ami", "ami-expanded", "ali", "ali-manual", "ascend-mixed",
                                          "fleurs-mandarin", "nonspeech-controls"], default="ami")
    prep.add_argument("--download", action="store_true")
    prep.set_defaults(action=prepare)
    runner = commands.add_parser("run")
    runner.add_argument("--binary", type=Path, required=True)
    runner.add_argument("--model-dir", type=Path, default=Path.home() / ".cache/whisper")
    runner.add_argument("--prompt", default="")
    runner.add_argument("--resume", action="store_true", help="Verify and reuse completed cases of this run")
    runner.add_argument("--window-seconds", type=int, choices=(20, 60, 120))
    runner.add_argument("--mlx-max-tokens", type=int, choices=(640, 8192))
    runner.add_argument("--mlx-language", choices=("auto", "Chinese", "English"), default="auto")
    pauses = runner.add_mutually_exclusive_group()
    pauses.add_argument("--longest-pause", action="store_true", help="Try the longest pause in the last 8 s")
    pauses.add_argument("--pause-aware", action="store_true", help="Try quiet window cuts for Qwen3 MLX")
    runner.add_argument("--no-speakers", action="store_true")
    runner.add_argument("--candidate", choices=["whisper", "qwen", *MLX_CANDIDATES, "sensevoice", "funasr-nano",
                                               "firered-ctc", "firered-aed", "firered-aed-fp32",
                                               "diarization", "sortformer"], default="whisper")
    split = runner.add_mutually_exclusive_group()
    split.add_argument("--acceptance", action="store_true")
    split.add_argument("--validation", action="store_true")
    runner.add_argument("--prior-sources", type=Path, help="Frozen split_guard.py ledger of earlier sources")
    runner.add_argument("--label", required=True)
    runner.add_argument("--cases", default="*")
    runner.add_argument("--deny-network", action="store_true")
    runner.set_defaults(action=run)
    delivery = commands.add_parser("score-delivery", help="Score an existing file-delivery benchmark")
    delivery.add_argument("reference", type=Path, help="Human reference JSON")
    delivery.add_argument("directory", type=Path, help="File-delivery benchmark output directory")
    args = parser.parse_args()
    if args.command == "score-delivery":
        try:
            result = json.dumps(score_delivery(args.reference, args.directory), indent=2, allow_nan=False)
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.error(str(error))
        print(result)
    else:
        args.action(args)


if __name__ == "__main__":
    main()
