"""Exercise the built CLI with the MCP SDK and an isolated task store."""

import argparse
import asyncio
import base64
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


@asynccontextmanager
async def http_service(binary, env, *args, token=None):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    token = secrets.token_hex(32) if token is None else token
    process = await asyncio.create_subprocess_exec(
        binary, "serve", "--port", str(port), *args, env=dict(env, ASR_HTTP_TOKEN=token))
    try:
        async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=35) as http:
            for _ in range(200):
                if process.returncode is not None:
                    raise RuntimeError("HTTP server exited during startup")
                try:
                    response = await http.get("/v1/transcripts")
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.1)
            else:
                raise RuntimeError("HTTP startup timed out")
            access = token or next(iter(env.get("ASR_EXTRA_TOKENS", "").split()), "")
            if access:
                assert response.status_code == 401
                assert (await http.post("/mcp", headers={"Authorization": "Bearer invalid"})).status_code == 401
                http.headers["Authorization"] = f"Bearer {access}"
            else:
                assert response.status_code == 200
            yield http, base
    finally:
        if process.returncode is None:
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=10)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise


async def _check_pages(http, base, task_id, raw, clip, wav, *, check_speakers):
    paragraphs = raw["paragraphs"]
    flagged = [p["id"] for p in paragraphs if p.get("fact_checks")]
    path = f"/v1/tasks/{task_id}"
    start = 0
    async with streamable_http_client(base + "/mcp", http_client=http) as (reader, writer, _):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            audio = await client.call_tool("read_file_task_audio", dict(clip, task_id=task_id))
            assert not audio.isError and base64.b64decode(audio.content[0].data) == wav.content
            while start is not None:
                page = (await http.get(path + "/result", params={"start": start})).raise_for_status().json()
                result = await client.call_tool("read_file_task", dict(task_id=task_id, start=start))
                assert not result.isError and result.structuredContent == page
                assert page["qwen_language_mode"] == "zh" and page["speakers_available"] == check_speakers
                if check_speakers:
                    assert page["speaker_check_model"] == raw["speaker_check_model"]
                    ids = [p["id"] for p in paragraphs if p.get("speaker_checks")]
                    assert page.get("speaker_check_paragraph_ids", []) == ids
                assert page["fact_review"] == raw.get("fact_review")
                assert page["fact_paragraph_ids"] == flagged
                stop = start + len(page["paragraphs"])
                assert stop > start and page["paragraphs"] == paragraphs[start:stop]
                start = page["next_paragraph"]
                assert start == (stop if stop < len(paragraphs) else None)
    return flagged


async def _check_result(binary, env, http, task_id, item, check_facts):
    # A task submitted over MCP must survive closing that HTTP client.
    path = f"/v1/tasks/{task_id}"
    async with asyncio.timeout(180):
        while True:
            status = (await http.get(path)).raise_for_status().json()
            if status["state"] not in ("queued", "running"):
                break
            await asyncio.sleep(0.5)
    assert status["state"] == "succeeded", status
    raw = json.loads(subprocess.check_output([binary, "task", "result", task_id, "-f", "json"], env=env))
    paragraphs = raw["paragraphs"]
    assert paragraphs
    flagged = [p["id"] for p in paragraphs if p.get("fact_checks")]
    if check_facts:
        review = raw["fact_review"]
        assert review and review["model"], review
        assert review["count"] == sum(len(p.get("fact_checks") or []) for p in paragraphs)
    for fmt in ("srt", "vtt"):
        subtitle = await http.get(path + "/subtitles", params={"format": fmt})
        expected = subprocess.check_output([binary, "task", "result", task_id, "-f", fmt], env=env)
        assert subtitle.raise_for_status().content == expected
    assert (await http.get(path + "/subtitles?format=json")).status_code == 400
    clip = dict(recording_id=item["recording_id"], paragraph_id=paragraphs[0]["id"])
    assert (await http.get(path + "/audio", params=dict(clip, recording_id="2"))).status_code == 409
    invalid = dict(clip, include_context="true", fact_index=0)
    assert (await http.get(path + "/audio", params=invalid)).status_code == 400
    wav = (await http.get(path + "/audio", params=clip)).raise_for_status()
    assert wav.content[:4] == b"RIFF" and wav.headers["cache-control"] == "no-store"
    if flagged:
        fact = dict(clip, paragraph_id=flagged[0], fact_index=0)
        assert (await http.get(path + "/audio", params=fact)).raise_for_status().content[:4] == b"RIFF"
    return raw, clip, wav


async def _submit_twice(transport, http, base, request, check_speakers, check_facts):
    if transport == "REST":
        body = dict(request, mode="qwen-meeting") if check_speakers else request
        headers = {"Idempotency-Key": "rest-1"}
        response, duplicate = await asyncio.gather(*(
            http.post("/v1/tasks", json=body, headers=headers) for _ in range(2)))
        assert duplicate.status_code == 202, duplicate.text
        assert duplicate.json()["id"] == response.json()["id"]
        changed = dict(body, check_facts=not check_facts)
        assert (await http.post("/v1/tasks", json=changed, headers=headers)).status_code == 409
        assert response.status_code == 202, response.text
        task_id = response.json()["id"]
    else:
        async with streamable_http_client(base + "/mcp", http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                options = dict(request, qwen_meeting=True) if check_speakers else request
                options = dict(options, request_id="mcp-1")
                submitted = await client.call_tool("submit_file_task", options)
                assert not submitted.isError, submitted.content
                task_id = submitted.structuredContent["id"]
                duplicate = await client.call_tool("submit_file_task", options)
                assert duplicate.structuredContent["id"] == task_id
    return task_id


async def _check_inbox(binary, env, folder, transcript):
    inbox = folder / "inbox"
    inbox.mkdir()
    async with http_service(binary, env, "--inbox", inbox) as (http, base):
        async def listing_ids():
            response = (await http.get("/v1/recordings")).raise_for_status()
            return {item["name"]: item["recording_id"] for item in response.json()["recordings"]}

        assert not await listing_ids()
        try:
            (inbox / "hidden.wav").symlink_to(transcript)
        except OSError as error:
            if getattr(error, "winerror", None) != 1314:
                raise
            print("Symlink fixture requires Windows Developer Mode or symlink privilege.")
        (inbox / "sub").mkdir()
        (inbox / "sub/nested.wav").touch()
        (inbox / "notes.md").touch()
        (inbox / "b.wav").touch()
        first = await listing_ids()
        assert list(first) == ["b.wav"]
        (inbox / "a.wav").touch()
        assert (await listing_ids())["b.wav"] == first["b.wav"]
        (inbox / "b.wav").unlink()
        assert (await http.post("/v1/tasks", json={"recording_id": first["b.wav"]})).status_code == 404
    assert not (folder / "tasks").exists()
    print("Inbox refresh, stable IDs, removal, subdirectory and symlink exclusion passed.")


async def _check_read_only(binary, env, folder, transcript):
    transcript.write_text(json.dumps(dict(duration=1, paragraphs=[
        dict(id=0, start_ms=0, end_ms=1000, text="hello", overlap=False, timing="estimated",
             speaker_checks=[dict(start_ms=100, end_ms=400, candidate="speaker_2")])
    ])))
    params = StdioServerParameters(command=str(binary), args=["mcp", "--read-only", str(transcript)], env=env)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {tool.name for tool in (await client.list_tools()).tools}
        assert "submit_file_task" not in tools
        listing = (await client.call_tool("list_transcripts", {})).structuredContent
        doc = listing["transcripts"][0]["document_id"]
        page = (await client.call_tool("read_transcript", {"document_id": doc})).structuredContent
        assert page["speaker_check_paragraph_ids"] == [0]
        assert page["paragraphs"][0].get("speaker") is None
        assert page["paragraphs"][0]["speaker_checks"][0]["candidate"] == "speaker_2"
    async with http_service(binary, env, "--read-only", transcript) as (http, base):
        assert (await http.get("/v1/transcripts")).json() == listing
        assert (await http.get(f"/v1/transcripts/{doc}")).json() == page
        assert (await http.get(f"/v1/transcripts/{doc}?query=hello")).json()["paragraphs"][0]["text"] == "hello"
        assert (await http.get(f"/v1/transcripts/{doc}?start=-1")).status_code == 400
        assert (await http.post("/v1/tasks", json={})).status_code == 404
        async with streamable_http_client(base + "/mcp", http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                assert (await client.call_tool("list_transcripts", {})).structuredContent == listing
                assert (await client.call_tool("read_transcript", {"document_id": doc})).structuredContent == page
    assert not (folder / "tasks").exists()
    print("Read-only stdio, HTTP MCP and REST passed without creating a task store.")


async def verify(binary, recording, folder, check_facts=False, check_speakers=False):
    env = dict(os.environ, ASR_OFFLINE="1", ASR_TASK_DIRECTORY=str(folder / "tasks"))
    env.pop("ASR_HTTP_TOKEN", None)
    transcript = folder / "test 稿件.json"
    await _check_read_only(binary, env, folder, transcript)
    await _check_inbox(binary, env, folder, transcript)
    if not recording:
        return
    async with http_service(binary, env, "--audio", recording) as (http, base):
        assert (await http.get("/v1/transcripts/unknown/audio")).status_code == 404
        item = (await http.get("/v1/recordings")).json()["recordings"][0]
        assert item["name"] == recording.name
        assert (await http.post("/v1/tasks", json={"recording_id": "2"})).status_code == 404
        assert (await http.post("/v1/tasks", json={"recording_id": "1", "path": str(transcript)})).status_code == 400
        assert (await http.get("/v1/tasks/unknown")).status_code == 404
        assert not (folder / "tasks").exists()
        request = {"recording_id": item["recording_id"]}
        if check_facts:
            request["check_facts"] = True
        if check_speakers:
            assert (await http.post("/v1/tasks", json=dict(request, check_speakers=True))).status_code == 409
            request["check_speakers"] = True
        reference = None
        for transport in ("REST", "MCP"):
            task_id = await _submit_twice(transport, http, base, request, check_speakers, check_facts)
            raw, clip, wav = await _check_result(binary, env, http, task_id, item, check_facts)
            flagged = await _check_pages(http, base, task_id, raw, clip, wav, check_speakers=check_speakers)
            paragraphs = raw["paragraphs"]
            if transport == "REST":
                reference = paragraphs, raw.get("fact_review")
            else:
                assert (paragraphs, raw.get("fact_review")) == reference
            print(f"{transport} submitted, CLI, REST and MCP matched {len(paragraphs)} paragraphs, "
                  f"{len(flagged)} flagged.")

    path = f"/v1/tasks/{task_id}"
    transcript.write_text(json.dumps(raw))
    async with http_service(binary, env, "--read-only", "--audio", recording, transcript) as (http, _):
        doc = (await http.get("/v1/transcripts")).json()["transcripts"][0]["document_id"]
        saved = await http.get(f"/v1/transcripts/{doc}/audio", params=clip)
        assert saved.raise_for_status().content == wav.content
        assert (await http.get(path)).status_code == 404
        assert (await http.post(path + "/retry")).status_code == 404
    async with http_service(binary, env, "--task", task_id) as (http, _):
        assert (await http.get(path)).raise_for_status().json()["state"] == "succeeded"
        assert (await http.get(path + "/audio", params=clip)).status_code == 404
        headers = {"Idempotency-Key": "retry-1"}
        retry = (await http.post(path + "/retry", headers=headers)).raise_for_status().json()
        assert retry["previous_id"] == task_id and retry["id"] != task_id
        assert (await http.post(path + "/retry", headers=headers)).json()["id"] == retry["id"]
        cancel = (await http.post("/v1/tasks/" + retry["id"] + "/cancel")).raise_for_status()
        assert cancel.json()["state"] == "cancelled"
    print("Request replay, subtitles, original audio, restart authorization, retry and cancel passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--audio", type=Path, help="Optional short speech sample for two real offline Qwen tasks")
    parser.add_argument("--check-facts", action="store_true",
        help="Compare local Whisper fact checks on both transports")
    parser.add_argument("--check-speakers", action="store_true", help="Run Chinese Qwen meetings with MOSS review")
    options = parser.parse_args()
    if (options.check_facts or options.check_speakers) and not options.audio:
        parser.error("Review requires --audio")
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(verify(options.binary.resolve(), options.audio, Path(root),
            options.check_facts, options.check_speakers))
