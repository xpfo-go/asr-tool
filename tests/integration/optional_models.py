"""Exercise the managed, offline model resolver with selected cached weights missing."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def verify(binary, audio, work):
    resources = binary.parent / "asr-resources"
    sys.path.insert(0, str(resources))
    from adapters.model_sources.cache import lookup
    from domains.models.catalog import MODELS
    from modelctl import mlx_runtime_path

    # Give the copied CLI a private development root. No shared view or cache is edited.
    (work / "tools").mkdir()
    (work / "tools/dev").touch()
    (work / ".venv").symlink_to(mlx_runtime_path().parent)
    target = work / "build/asr-tool"
    shutil.copytree(resources, target.parent / "asr-resources")
    shutil.copy2(binary, target)
    env = dict(os.environ, HOME=str(work), ASR_TASK_DIRECTORY=str(work / "tasks"),
               XDG_CACHE_HOME=str(work / "cache"), HF_HUB_CACHE=str(work / "empty"),
               ASR_OFFLINE="1", UV_OFFLINE="1")
    for name in ("ASR_QWEN_HOME", "ASR_NATIVE_HOME"):
        env.pop(name, None)

    def use(key):
        model = MODELS[key]
        for name, (_, digest) in model["files"].items():
            source = lookup(model, name)
            assert source, f"Prepare {key} before running this test."
            link = work / "cache/asr-tool/models" / digest / name
            link.parent.mkdir(parents=True, exist_ok=True)
            # The recognizer and aligner share some byte-identical tokenizer files.
            if not link.exists():
                link.symlink_to(source.resolve())

    def run(*options):
        process = subprocess.run([target, "task", "run", audio, *options], env=env,
                                 capture_output=True, timeout=180)
        state = json.loads(process.stdout.splitlines()[-1])
        if state["state"] == "failed":
            assert process.returncode != 0 and state["error_code"] == "qwen_unavailable", process
            assert state["reason"] == "offline_cache_miss" and state["hint"]
            return None
        assert process.returncode == 0 and state["state"] == "succeeded", process.stderr
        return json.loads(subprocess.check_output([target, "task", "result", state["id"]], env=env))

    assert run() is None
    use("qwen")
    raw = run("--meeting", "--review")
    assert raw["text"] and raw["paragraphs"] and not raw["speakers_available"]
    assert raw["playback"]["status"] == "unavailable"
    assert set(raw["warnings"]) == {"alignment_unavailable", "speaker_analysis_unavailable",
                                    "speaker_check_unavailable", "fact_review_unavailable"}
    print("Core model required. Qwen alone retained the draft with four explicit warnings.")
    for key in ("aligner", "segments", "speaker"):
        use(key)
    meeting = run("--meeting", "--review")
    assert meeting["speakers_available"] and meeting["playback"]["status"] == "available"
    assert set(meeting["warnings"]) == {"overlap_review_unavailable", "speaker_check_unavailable",
                                        "fact_review_unavailable"}
    for field in ("text", "windows", "source"):
        assert raw[field] == meeting[field], field
    print("Acoustic speakers and alignment retained without MOSS or Whisper. Raw windows unchanged.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("audio", type=Path, help="Short Chinese meeting with detectable speakers")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as root:
        verify(args.binary.resolve(), args.audio.resolve(), Path(root).resolve())
