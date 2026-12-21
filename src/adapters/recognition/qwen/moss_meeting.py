#!/usr/bin/env python3
"""Make a speaker-labelled local draft of a short meeting on Apple Silicon."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from draft_archive import fingerprint, milliseconds, playback_end
from qwen_mlx import SAMPLE_RATE, publish

MODEL = "OpenMOSS-Team/MOSS-Transcribe-Diarize@10304d926740cf5a5cee05a268086e3265197910"
MAX_SECONDS = 300
MAX_TOKENS = 5120
PROMPT = ("请将音频转写为文本，每一段需以起始时间戳和说话人编号（[S01]、[S02]、[S03]…）开头，"
          "正文为对应的语音内容，并在段末标注结束时间戳，以清晰标明该段语音范围。")
# Expose just the pinned data files to the loader, even with a full upstream checkout.
FILES = {
    "added_tokens.json": "c0284b582e14987fbd3d5a2cb2bd139084371ed9acbae488829a1c900833c680",
    "chat_template.jinja": "8641466a16b184ebaf7c4903391e607cfd532ab937e81a64120628ab79d827f4",
    "config.json": "2b2b7a6e61334152bdd7ecf8a4da3073b4940a097e193d1d2b22093e77535234",
    "generation_config.json": "e53a4b3ce4f944230cf1ca8fed0c42f4ff0d8c1443eaf98b5315d987334dd9e4",
    "merges.txt": "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5",
    "model-00000-of-00001.safetensors": "9a0ceb4ab7330357db3ff583dba8d83625d5b733b00e1d55d6970e11b07026c4",
    "model.safetensors.index.json": "0345ac5d8f360abe4e9adadb5fecd38e7730052b75f64bb58182818b1544cc36",
    "preprocessor_config.json": "ba2e601484abc80f4cded977f9a4fd4a53175b7d35c2f2511f0cfc3a32ad2499",
    "processor_config.json": "a978c2dd54a65b576c3dae4b654fe9bcbac1184c6db2df0afb2c90fcdc872ae7",
    "special_tokens_map.json": "76862e765266b85aa9459767e33cbaf13970f327a0e88d1c65846c2ddd3a1ecd",
    "tokenizer.json": "bcf03774334462d6e34b5005cb11120a62275f146ee2953e68731ecdbce84fbb",
    "tokenizer_config.json": "61d04c96104177240688396655ae3f7cf38ce2ea036db867a1d2b6883e27c3d5",
    "vocab.json": "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
}

STAMP = r"\[([0-9]{1,3}(?:\.[0-9]{1,3})?)\]"
SEGMENT = re.compile(STAMP + r"\[S([0-9]{1,3})\]([^\[\]]+)" + STAMP)


def paragraphs(raw, limit_ms):
    """Require a complete parse. The library's best-effort parser can skip broken turns."""
    parts = []
    pos = 0
    while pos < len(raw):
        match = SEGMENT.match(raw, pos)
        if not match:
            raise ValueError("Unrecognized output or incomplete speaker segment")
        left, who, text, right = match.groups()
        start, end = milliseconds(float(left)), milliseconds(float(right))
        # Timestamps are estimates on a centisecond grid. Never seek beyond the media.
        if not 0 <= start < min(end, limit_ms) or end > limit_ms + 20:
            raise ValueError("Invalid speaker interval")
        if not text.strip() or not int(who) or (parts and start < parts[-1]["start_ms"]):
            raise ValueError("Empty, unlabelled or out-of-order speech")
        part = dict(id=len(parts), start_ms=start, end_ms=min(end, limit_ms),
                    speaker=f"speaker_{int(who)}", overlap=False, timing="estimated", text=text.strip())
        # A long utterance may contain several interruptions, including nested ones.
        for prior in parts:
            if prior["end_ms"] > start and prior["speaker"] != part["speaker"]:
                part["overlap"] = prior["overlap"] = True
        parts.append(part)
        pos = match.end()
        while pos < len(raw) and raw[pos].isspace():
            pos += 1
    if not parts:
        raise ValueError("No speaker segments returned")
    return parts


def read_audio(recording):
    import numpy as np

    options = ["-v", "error", "-protocol_whitelist", "file,pipe"]
    info = subprocess.run(["ffprobe", *options, "-select_streams", "a", "-show_entries",
                           "stream=start_time,channels:format=start_time", "-of", "json", str(recording)],
                          check=True, stdout=subprocess.PIPE, timeout=15)
    meta = json.loads(info.stdout)
    tracks = meta["streams"]
    if len(tracks) != 1 or tracks[0]["channels"] not in (1, 2):
        raise ValueError("Expected one mono or stereo audio track")
    if any(not abs(float(t.get("start_time", 0))) < .001 for t in (tracks[0], meta.get("format", {}))):
        raise ValueError("Expected a zero-based audio timeline for playback")
    # Decode one extra second to detect long inputs without loading the whole recording.
    result = subprocess.run(["ffmpeg", "-nostdin", "-xerror", *options, "-i", str(recording),
                             "-t", str(MAX_SECONDS + 1), "-map", "0:a:0", "-ac", "1",
                             "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1"],
                            check=True, stdout=subprocess.PIPE, timeout=90)
    audio = np.frombuffer(result.stdout, dtype="<f4")
    if len(audio) > MAX_SECONDS * SAMPLE_RATE:
        raise ValueError("This single-pass trial supports up to five minutes. Use --qwen-meeting for longer files.")
    if not np.isfinite(audio).all() or not audio.any():
        raise ValueError("Empty, silent or invalid audio")
    return audio


def verify_model(folder):
    for name, expected in FILES.items():
        path = folder / name
        if not path.is_file() or fingerprint(path) != expected:
            raise ValueError(f"Missing or unverified file for {MODEL}: {name}")


@contextmanager
def local_model(folder):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from mlx_audio.stt import load

    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "moss_transcribe_diarize"
        root.mkdir()
        verify_model(folder)
        for name in FILES:
            (root / name).symlink_to((folder / name).resolve())
        yield load(str(root))


def recognize(folder, audio):
    with local_model(folder) as model:
        return model.generate(audio, temperature=0., prompt=PROMPT, max_tokens=MAX_TOKENS)


def transcribe(recording, model, output):
    if os.path.lexists(output):
        raise FileExistsError("Output already exists. Choose a new file.")
    if not recording.is_file() or not model.is_dir():
        raise ValueError("Expected a local recording and a local model directory")
    original = fingerprint(recording)
    audio = read_audio(recording.absolute())
    duration = len(audio) / SAMPLE_RATE
    limit = playback_end(recording, duration)
    result = recognize(model, audio)
    if result.generation_tokens >= MAX_TOKENS:
        raise ValueError("Generation limit reached. No partial transcript saved.")
    parts = paragraphs(result.text.strip(), limit)
    doc = dict(model=MODEL, source=dict(file_name=recording.name, sha256=original),
               duration=duration, speakers_available=True, paragraphs=parts,
               text="\n".join(p["text"] for p in parts), raw_output=result.text,
               generation_tokens=result.generation_tokens)
    if fingerprint(recording) != original:
        raise ValueError("Recording changed during recognition")
    publish(output, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("-m", "--model-dir", type=Path, required=True)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        transcribe(args.recording, args.model_dir, args.output)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Cannot create meeting draft: {error}\n")


if __name__ == "__main__":
    main()
