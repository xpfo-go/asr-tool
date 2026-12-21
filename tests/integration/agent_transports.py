"""Exercise the built Mac CLI with the MCP SDK and an isolated task store."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import secrets
import socket
import tempfile

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


@asynccontextmanager
async def http_service(binary, env, *args):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    token = secrets.token_hex(32)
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
            assert response.status_code == 401
            assert (await http.post("/mcp", headers={"Authorization": "Bearer invalid"})).status_code == 401
            http.headers["Authorization"] = f"Bearer {token}"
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


async def verify(binary, recording, folder):
    env = dict(os.environ, ASR_OFFLINE="1", ASR_TASK_DIRECTORY=str(folder / "tasks"))
    env.pop("ASR_HTTP_TOKEN", None)
    transcript = folder / "test 稿件.json"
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
    inbox = folder / "inbox"
    inbox.mkdir()
    async with http_service(binary, env, "--inbox", inbox) as (http, base):
        async def listing_ids():
            response = (await http.get("/v1/recordings")).raise_for_status()
            return {item["name"]: item["recording_id"] for item in response.json()["recordings"]}

        assert not await listing_ids()
        (inbox / "hidden.wav").symlink_to(transcript)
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
    if not recording:
        return
    async with http_service(binary, env, "--audio", recording) as (http, base):
        item = (await http.get("/v1/recordings")).json()["recordings"][0]
        assert item["name"] == recording.name
        assert (await http.post("/v1/tasks", json={"recording_id": "2"})).status_code == 404
        assert (await http.post("/v1/tasks", json={"recording_id": "1", "path": str(transcript)})).status_code == 400
        assert (await http.get("/v1/tasks/unknown")).status_code == 404
        assert not (folder / "tasks").exists()
        for transport in ("REST", "MCP"):
            if transport == "REST":
                response = await http.post("/v1/tasks", json={"recording_id": item["recording_id"]})
                assert response.status_code == 202, response.text
                task_id = response.json()["id"]
            else:
                async with streamable_http_client(base + "/mcp", http_client=http) as (reader, writer, _):
                    async with ClientSession(reader, writer) as client:
                        await client.initialize()
                        submitted = await client.call_tool("submit_file_task", dict(
                            recording_id=item["recording_id"]))
                        assert not submitted.isError, submitted.content
                        task_id = submitted.structuredContent["id"]
            # A task submitted over MCP must survive closing that HTTP client.
            path = f"/v1/tasks/{task_id}"
            async with asyncio.timeout(180):
                while True:
                    status = (await http.get(path)).raise_for_status().json()
                    if status["state"] not in ("queued", "running"):
                        break
                    await asyncio.sleep(0.5)
            assert status["state"] == "succeeded", status
            page = (await http.get(path + "/result")).raise_for_status().json()
            assert page["paragraphs"]
            assert page["qwen_language_mode"] == "zh" and not page["speakers_available"]
            if transport == "REST":
                reference = page["paragraphs"]
            else:
                assert page["paragraphs"] == reference
            print(f"{transport} submitted, HTTP retrieved {len(page['paragraphs'])} paragraphs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--audio", type=Path, help="Optional short speech sample for two real offline Qwen tasks")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as root:
        asyncio.run(verify(options.binary.resolve(), options.audio, Path(root)))
