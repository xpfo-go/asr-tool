"""Compare whole-file Whisper with risk-selected clips on one mono dev recording."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import wave

from lab.validation.provenance import sha256

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src/adapters/recognition/qwen"))
try:
    from fact_review import compare, playback_hints
finally:
    sys.path.pop(0)


def regions(draft):
    spans = []
    for p in draft["paragraphs"]:
        if not re.search(r"\d|[年月日元亿万%％不没未无否勿]|如果|必须|只有|除非|[A-Z]{2,}", p["text"]):
            continue
        a = max(0, p["start_ms"] - 2000)
        b = min(round(draft["duration"] * 1000), p["end_ms"] + 2000)
        if spans and a <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    return spans


def trial(binary, recording, transcript, output):
    draft = json.loads(transcript.read_bytes())
    if draft["source"]["sha256"] != sha256(recording) or draft["source"].get("audio_start_ms", 0):
        raise ValueError("Expected matching zero-based recording")
    output.mkdir(parents=True, exist_ok=False)
    spans = regions(draft)

    def recognize(source, name):
        target = output / name
        subprocess.run([binary, source, "--whisper", "--no-speakers", "-o", target],
                       check=True, stdout=subprocess.DEVNULL)
        return json.loads(target.read_bytes())["paragraphs"]

    times, counts = {}, {}
    for mode in ("full", "selected"):
        start = time.perf_counter()
        if mode == "full":
            other = recognize(recording, "full.json")
        else:
            other = []
            with wave.open(str(recording)) as audio, tempfile.TemporaryDirectory(dir=output) as tmp:
                if audio.getparams()[:3] != (1, 2, 16000):
                    raise ValueError("Expected 16 kHz mono PCM16")
                clip = Path(tmp) / "clip.wav"
                for index, (a, b) in enumerate(spans):
                    with wave.open(str(clip), "wb") as writer:
                        writer.setparams(audio.getparams())
                        audio.setpos(a * 16)
                        writer.writeframes(audio.readframes((b - a) * 16))
                    for p in recognize(clip, f"{index}.json"):
                        other.append(dict(p, start_ms=p["start_ms"] + a, end_ms=p["end_ms"] + a))
        times[mode] = time.perf_counter() - start
        items = compare(draft["paragraphs"], other, hints=playback_hints(draft),
                        limit_ms=round(draft["duration"] * 1000))
        counts[mode] = Counter((i, k) for i, c in items for k in c["kinds"])
    return dict(draft=sha256(transcript), binary=sha256(binary), seconds=times,
                clips=len(spans), selected_ms=sum(b - a for a, b in spans),
                total_ms=round(draft["duration"] * 1000),
                common=(counts["full"] & counts["selected"]).total(),
                cues={k: c.total() for k, c in counts.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "recording", "transcript", "output"):
        parser.add_argument(name, type=Path)
    print(json.dumps(trial(**vars(parser.parse_args()))))
