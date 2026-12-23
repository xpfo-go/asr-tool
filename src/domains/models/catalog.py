"""Feature requirements. Registry files contain hashes, never weights."""

import json
from pathlib import Path

MODELS = json.loads((Path(__file__).with_name("registry") / "models.json").read_text())
PROFILES = {
    "bench-cohere": ("cohere-2-q8",),
    "portable-small": ("qwen-0.6b",),
    "portable-large": ("qwen-1.7b",),
    "fast": ("live-qwen",),
    "transcription": ("qwen", "aligner"),
    "meeting": ("qwen", "aligner", "speaker", "segments", "overlap"),
    "native": ("whisper", "vad"),
    "native-meeting": ("whisper", "vad", "speaker", "segments"),
    "dictation": ("whisper", "vad", "stream"),
    "english": ("live-qwen", "english-stream"),
    "native-english": ("whisper", "vad", "english-stream"),
    "bilingual": ("live-qwen", "stream"),
    "translation": ("opus-en-zh", "opus-zh-en"),
    "basic": ("whisper", "vad", "speaker", "segments", "stream"),
}
LOCATIONS = {"qwen-0.6b": "qwen-0.6b", "qwen-1.7b": "qwen-1.7b",
             "cohere-2-q8": "cohere-2-q8/model",
             "opus-en-zh": "translation", "opus-zh-en": "translation",
             "x-asr": "x-asr", "qwen": "qwen/model", "aligner": "qwen/aligner",
             "overlap": "qwen/overlap-model", "live-qwen": "qwen-live/model"}


def required(profiles):
    result = []
    for name in profiles:
        for key in PROFILES.get(name, (name,)):
            if key not in MODELS:
                raise ValueError(f"Unknown model or profile: {name}")
            if key not in result:
                result.append(key)
    return result
