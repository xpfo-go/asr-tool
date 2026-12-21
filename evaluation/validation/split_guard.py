"""Check source identities across development, validation and final acceptance."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re


def group(split):
    if split in {"dev", "dev-control", "dev-regression"}:
        return "dev"
    if split in {"validation", "acceptance"}:
        return split
    raise ValueError(f"Unknown evaluation split: {split}")


def identities(ref):
    corpus = ref["corpus"]
    if not isinstance(corpus, str) or not corpus.strip():
        raise ValueError("No source corpus")
    sources = ref.get("source_recordings", [])
    if not isinstance(sources, list) or (not sources and not ref.get("recording") and not ref.get("source_clips")):
        raise ValueError("Missing original recording or source clips")
    if ref.get("recording"):
        sources = [*sources, ref["recording"]]
    for source in sources:
        if not isinstance(source, str) or not source.strip():
            raise ValueError("Missing source identity")
        if corpus == "ali":
            match = re.match(r"^(R\d+_M\d+)(?:_|$)", source)
            if match:
                source = match[1]
        yield ("recording", corpus, source)
    for clip in ref.get("source_clips", []):
        if clip.get("path"):
            yield ("clip", corpus, Path(clip["path"]).name)
        elif not clip.get("sha256"):
            raise ValueError("Untraceable replay clip")
        if clip.get("sha256"):
            yield ("audio", clip["sha256"])
        if corpus == "fleurs" and "id" in clip:
            yield ("prompt", corpus, str(clip["id"]))
    for key in ("source_audio_sha256", "audio_sha256", "pcm_sha256"):
        if ref.get(key):
            yield ("audio", ref[key])


def source_keys(ref, speakers=True):
    keys = set(identities(ref))
    if speakers:
        keys.update(("speaker", ref["corpus"], turn["speaker"])
                    for turn in ref.get("turns", []) if turn.get("speaker") is not None)
    return keys


def source_digest(ref):
    """Fingerprint the identities used for leakage checks, independent of order."""
    rows = sorted(json.dumps(key, separators=(",", ":")) for key in source_keys(ref))
    return sha256("\n".join(rows).encode()).hexdigest()


def frozen_development():
    expected = json.loads(Path(__file__).with_name("frozen_development.json").read_text())
    if not isinstance(expected, dict) or not expected:
        raise ValueError("Missing frozen development identities")
    return expected


def validate_prior(prior, stage):
    """Require every frozen development source, even in a larger cumulative ledger."""
    required = {"dev", "validation"} if stage == "acceptance" else {"dev"}
    if not required.issubset({group(entry["split"]) for entry in prior}):
        raise ValueError("Incomplete prior source inventory")
    expected = frozen_development()
    covered = set()
    for entry in prior:
        name = entry.get("id")
        if name in expected and group(entry["split"]) == "dev" and source_digest(entry) == expected[name]:
            covered.add(name)
    missing = sorted(expected.keys() - covered)
    if missing:
        raise ValueError(f"Incomplete frozen development inventory: {len(missing)} missing or changed, "
                         f"including {missing[0]}")
    check_splits(exposed() + prior)


def check_splits(refs, speakers=True):
    seen = {}
    for ref in refs:
        split = group(ref["split"])
        if split != "dev" and ref.get("used_for_tuning"):
            raise ValueError("Exposed recording is development only")
        for key in source_keys(ref, speakers):
            if seen.setdefault(key, split) != split:
                raise ValueError(f"Cross-split {key[0]} leakage: {key[1:]}")
    return len(seen)


def exposed():
    return json.loads(Path(__file__).with_name("exposed_sources.json").read_text())


def record(case):
    """Keep source metadata only. Hash decoded audio separately from WAV headers."""
    import soundfile as sf
    from evaluation.validation.provenance import validate_case
    ref = json.loads((case / "reference.json").read_text())
    validate_case(case, ref)
    pcm = sha256()
    with sf.SoundFile(case / "audio.wav") as audio:
        if audio.channels != 1 or audio.samplerate != 16000:
            raise ValueError("Expected canonical 16 kHz mono audio")
        for block in audio.blocks(blocksize=65536, dtype="float32"):
            pcm.update(block.astype("<f4", copy=False).tobytes())
    return source_entry(ref, pcm.hexdigest())


def source_entry(ref, pcm_sha256):
    """Share the same source identities for canonical fixtures and original media."""
    entry = {k: ref[k] for k in ("id", "split", "corpus", "recording", "source_recordings",
                                 "source_audio_sha256", "source_clips", "audio_sha256", "used_for_tuning")
             if k in ref}
    entry["pcm_sha256"] = pcm_sha256
    entry["turns"] = [{"speaker": name} for name in sorted({t["speaker"] for t in ref["turns"]
                                                           if t["speaker"] is not None})]
    return entry


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path, nargs="*")
    parser.add_argument("--prior", type=Path, action="append", default=[])
    parser.add_argument("--stage", choices=("validation", "acceptance"),
                        help="Check earlier sources before reading any new cases. Omit cases for a ledger-only check.")
    args = parser.parse_args()
    if not args.cases and not args.stage:
        parser.error("Supply cases or specify --stage to check an earlier source ledger")
    entries = [e for p in args.prior for e in json.loads(p.read_text())]
    if args.stage:
        validate_prior(entries, args.stage)
        if not args.cases:
            print(f"Prior sources verified for {args.stage}: {len(entries)} entries")
            raise SystemExit(0)
    checked = {args.stage} if args.stage else set()
    for case in args.cases:
        split = group(json.loads((case / "reference.json").read_text())["split"])
        if args.stage and split != args.stage:
            parser.error("Case split does not match --stage")
        if split != "dev" and split not in checked:
            validate_prior(entries, split)
            checked.add(split)
        entries.append(record(case))
    check_splits(exposed() + entries)
    print(json.dumps(entries, indent=2))
