"""Mac integration check using a configured Qwen installation and a short public Mandarin or mixed clip."""

import asyncio
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import wave

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parents[2] / "src/agent.py"


async def _check_exports(tool, client, cli, key, raw, page, *, facts, phases, meeting):
    if facts:
        assert "checking_facts" in phases, phases
        assert page["fact_review"] == raw["fact_review"]
        assert page["fact_paragraph_ids"] == [p["id"] for p in raw["paragraphs"] if p.get("fact_checks")]
        for index in page["fact_paragraph_ids"]:
            flagged = await tool("read_file_task", task_id=key, start=index)
            assert flagged["paragraphs"][0] == raw["paragraphs"][index]
            clip = await client.call_tool("read_file_task_audio",
                dict(task_id=key, recording_id="1", paragraph_id=index))
            assert not clip.isError and clip.content[0].mimeType == "audio/wav"
        assert raw["fact_review"]["count"] == sum(len(p.get("fact_checks", [])) for p in raw["paragraphs"])
    if meeting:
        assert raw["speaker_turns"] and any(p["speaker"] for p in raw["paragraphs"])
    for fmt in ("vtt", "srt"):
        exported = cli("result", key, "-f", fmt)
        assert b"-->" in exported
        if fmt == "vtt":
            assert exported.startswith(b"WEBVTT")
        subtitles = await tool("read_file_task_subtitles", task_id=key, format=fmt)
        assert subtitles["format"] == fmt and subtitles["content"].encode() == exported
    audio = await client.call_tool("read_file_task_audio",
        dict(task_id=key, recording_id="1", paragraph_id=page["paragraphs"][-1]["id"]))
    assert not audio.isError and audio.content[0].mimeType == "audio/wav", audio.isError


async def _check_transcript(cli, tool, key, digest, recording, options, *, meeting, bilingual):
    saved = cli("result", key)
    raw = json.loads(saved)
    assert raw["model"].startswith("mlx-community/Qwen3-ASR-")
    assert raw["settings"]["language"] == ("zh-en" if bilingual else "Chinese")
    assert raw["speakers_available"] == meeting
    if bilingual:
        assert raw["primary_text"] and not raw.get("warnings")
        assert any(c["replaced"] for c in raw["language_checks"])
        assert raw["primary_text"] != raw["text"]
    assert raw["source"]["sha256"] == digest == hashlib.sha256(recording.read_bytes()).hexdigest()
    page = await tool("read_file_task", task_id=key)
    assert page["document_id"] == hashlib.sha256(saved).hexdigest()
    assert page["qwen_language_mode"] == options["language"]
    assert page["paragraphs"] == raw["paragraphs"][:20] and page["paragraphs"]
    assert page["speakers_available"] == meeting and not page["warnings"]
    if bilingual:
        for check in raw["language_checks"]:
            if not check["replaced"]:
                continue
            start, end = (math.floor(check[k] * 1000 + 0.5) for k in ("start", "end"))
            ids = [p["id"] for p in raw["paragraphs"]
                   if max(p["start_ms"], start) < min(p["end_ms"], end)]
            assert ids
            changed = await tool("read_file_task", task_id=key, start=ids[-1])
            assert dict(start_ms=start, end_ms=end, paragraph_ids=ids,
                        previous_text=check["original"]["result"]["text"]) in changed["language_replacements"]
    else:
        assert "language_replacements" not in page
    return raw, page


async def _cancel_and_retry(tool, client, cli, options, meeting):
    for bad in (dict(options, speakers=not meeting), dict(options, prompt="ignored"),
                dict(options, language="de"), dict(options, qwen=True, qwen_meeting=True)):
        rejected = await client.call_tool("submit_file_task", bad)
        assert rejected.isError, rejected.content
    first = await tool("submit_file_task", **options)
    task_id = first["id"]
    for _ in range(100):
        state = await tool("file_task_status", task_id=task_id)
        if state.get("progress"):
            break
        await asyncio.sleep(.05)
    assert state.get("progress"), state
    assert json.loads(cli("cancel", task_id))["state"] == "cancelled"
    cli("result", task_id, ok=False)
    for _ in range(100):
        response = await client.call_tool("retry_file_task", {"task_id": task_id})
        if not response.isError:
            break
        assert "already executing" in response.content[0].text, response.content
        await asyncio.sleep(.1)
    assert not response.isError, response.content
    retry = response.structuredContent
    assert retry["previous_id"] == task_id
    key = retry["id"]
    phases = set()
    for _ in range(600):
        state = await tool("file_task_status", task_id=key)
        if state.get("progress"):
            phases.add(state["progress"]["phase"])
        if state["state"] not in ("queued", "running"):
            break
        await asyncio.sleep(.2)
    assert state["state"] == "succeeded", state
    return key, phases


async def _check_recording_and_failures(tool, client, recording, failures):
    # Check the shipped MCP adapter, not just the native task binary.
    entry = {"recording_id": "1", "name": recording.name}
    assert (await tool("list_recordings"))["recordings"] == [entry]
    listed = await tool("list_recordings", include_sha256=True)
    digest = hashlib.sha256(recording.read_bytes()).hexdigest()
    assert listed["recordings"] == [dict(entry, sha256=digest)]

    for task_id in failures:
        status = await tool("file_task_status", task_id=task_id)
        assert status["state"] == "failed" and status["error_code"] == "incomplete_audio"
        rejected = await client.call_tool("read_file_task", {"task_id": task_id})
        assert rejected.isError, rejected.content
    return digest


def _check_invalid_inputs(cli, recording, work, args):
    cli("run", recording, "--whisper", "--check-facts", ok=False)
    cli("run", recording, "--qwen", "-p", "ignored", ok=False)
    cli("run", recording, "--qwen", "-l", "de", ok=False)
    cli("run", recording, "--whisper", "-l", "zh-en", ok=False)
    cli("run", recording, "--qwen-meeting", "-l", "zh-en", ok=False)
    cli("run", recording, "--qwen-meeting", "--no-speakers", ok=False)
    cli("run", recording, "--qwen-meeting", "--qwen", ok=False)
    # A resampler may accept the available prefix. Never publish it as a
    # completed transcript, even if the media probe reports a shorter file.
    partial = work / "partial.wav"
    with wave.open(str(partial), "wb") as writer:
        writer.setparams((2, 2, 48000, 0, "NONE", ""))
        writer.writeframes(bytes(48000 * 4))
    files = [partial]
    for suffix, codec in [(".caf", "pcm_s16le"), (".flac", "flac")]:
        encoded = partial.with_suffix(suffix)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", partial,
                        "-c:a", codec, encoded], check=True, timeout=10)
        files.append(encoded)
    failures = []
    for path in files:
        # Remove whole packets so a decoder need not report a corrupt
        # last packet. FLAC metadata alone can dwarf the silent audio.
        packets = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
            "packet=pos", "-of", "json", path], timeout=10))["packets"]
        assert len(packets) > 1
        cut = int(packets[len(packets) // 2]["pos"])
        path.write_bytes(path.read_bytes()[:cut])
        events = cli("run", path, "--qwen", "--progress", ok=False).splitlines()
        failed = json.loads(events[-1])
        assert failed["state"] == "failed" and failed["error_code"] == "incomplete_audio", failed
        assert not cli("result", failed["id"], ok=False)
        failures.append(failed["id"])
        args.extend(["--task", failed["id"]])
    return failures


async def verify(binary, recording, *, meeting=False, bilingual=False, facts=False, local_trial=False):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        env = dict(os.environ, ASR_TASK_DIRECTORY=str(work / "tasks"))
        if local_trial:
            # Exercise the shipped entry point with no developer model paths or shell setup.
            env = {k: env[k] for k in ("HOME", "TMPDIR", "USER", "ASR_TASK_DIRECTORY") if k in env}
            env["PATH"] = "/usr/bin:/bin"
            command = str(binary)
            args = ["mcp", "--audio", str(recording)]
        else:
            command = sys.executable
            args = [str(SERVER), "--asr", str(binary), "--audio", str(recording)]
        options = dict(recording_id="1", speakers=False, language="zh", qwen=True)

        if bilingual:
            options["language"] = "zh-en"
        if meeting:
            options = dict(recording_id="1", language="zh", qwen_meeting=True)

        if facts:
            options["check_facts"] = True

        def cli(*args, ok=True):
            proc = subprocess.run([binary, "task", *args], env=env, capture_output=True, timeout=120)
            assert (proc.returncode == 0) == ok, proc.stderr.decode(errors="replace")
            return proc.stdout

        failures = _check_invalid_inputs(cli, recording, work, args)
        if bilingual:
            for count, data in [(0, b""), (960001, b""), (2, bytes(4)), (1, bytes(8)),
                                (1, struct.pack("<f", float("nan")))]:
                child = subprocess.run([binary, "task", "_bilingual-preview", str(count)], env=env,
                                       input=data, capture_output=True, timeout=5)
                assert child.returncode == 1 and not child.stdout
        params = StdioServerParameters(command=command, args=args, env=env)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def tool(name, **kwargs):
                result = await client.call_tool(name, kwargs)
                assert not result.isError, result.content
                return result.structuredContent

            digest = await _check_recording_and_failures(tool, client, recording, failures)

            key, phases = await _cancel_and_retry(tool, client, cli, options, meeting)
            raw, page = await _check_transcript(cli, tool, key, digest, recording, options,
                meeting=meeting, bilingual=bilingual)
            await _check_exports(tool, client, cli, key, raw, page,
                facts=facts, phases=phases, meeting=meeting)
            print("Qwen task cancellation, retry, CLI/MCP transcript, subtitles and verified audio passed")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--meeting", action="store_true")
    group.add_argument("--bilingual", action="store_true")
    parser.add_argument("--check-facts", action="store_true")
    parser.add_argument("--local-trial", action="store_true",
                        help="Use the trial's asr-file launcher for both CLI and MCP.")
    parser.add_argument("binary", type=Path)
    parser.add_argument("recording", type=Path)
    args = parser.parse_args()
    asyncio.run(verify(args.binary.resolve(strict=True), args.recording.resolve(strict=True),
                       meeting=args.meeting, bilingual=args.bilingual, facts=args.check_facts,
                       local_trial=args.local_trial))
