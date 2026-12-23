"""Exercise the installed client and server. An optional public WAV enables model tests."""

import argparse
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import wave

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from agent_transports import http_service


def silence():
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", ""))
        wav.writeframes(bytes(32000))
    return out.getvalue()


async def upload(http, data, other):
    meta = dict(name="client.wav", size=len(data), sha256=hashlib.sha256(data).hexdigest())
    response = await http.post("/v1/uploads", json=meta)
    key = response.raise_for_status().json()["recording_id"]
    url = "/v1/uploads/" + key
    assert (await http.get(url, headers=other)).status_code == 404
    assert (await http.post("/v1/uploads", json=dict(meta, size=1 << 35))).status_code == 413

    async def send(offset, block):
        return await http.patch(url, content=block, headers={"Upload-Offset": str(offset)})

    assert (await send(0, bytes(len(data)))).status_code == 422
    assert (await send(0, data[:99])).json()["offset"] == 99
    assert (await send(0, data)).status_code == 409
    resumed = (await http.post("/v1/uploads", json=meta)).json()
    assert resumed["recording_id"] == key and resumed["offset"] == 99
    assert (await send(99, data[99:])).raise_for_status().json()["ready"]
    assert (await http.get("/v1/recordings", headers=other)).json()["recordings"] == []
    return key


async def check_shared_service(http, base, rid):
    assert (await http.get("/v1/health")).raise_for_status().json()["status"] == "ok"
    assert (await http.get("/v1/health", headers={"Authorization": "Bearer wrong"})).status_code == 401
    assert (await http.get("/openapi.json", headers={"Authorization": "Bearer wrong"})).status_code == 401
    spec = (await http.get("/openapi.json")).raise_for_status().json()
    assert spec["security"] == [{"bearer": []}]
    assert spec["openapi"] == "3.1.0" and "post" in spec["paths"]["/v1/audio/transcriptions"]
    assert {"get", "post"} <= spec["paths"]["/v1/tasks"].keys()
    assert spec["paths"]["/v1/uploads/{key}"]["patch"]["parameters"][-1]["name"] == "Upload-Offset"
    request = {"recording_id": rid, "mode": "qwen"}
    headers = {"Idempotency-Key": "submission"}
    first = (await http.post("/v1/tasks", json=request, headers=headers)).raise_for_status().json()
    duplicate = await http.post("/v1/tasks", json=request, headers=headers)
    assert duplicate.raise_for_status().json()["id"] == first["id"]
    changed = await http.post("/v1/tasks", json=dict(request, language="en"), headers=headers)
    assert changed.status_code == 409
    async with streamable_http_client(base + "/mcp", http_client=http) as (reader, writer, _):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            listed = await session.call_tool("list_recordings", {})
            assert listed.structuredContent["recordings"][0]["recording_id"] == rid
            status = await session.call_tool("file_task_status", {"task_id": first["id"]})
            assert status.structuredContent["id"] == first["id"]
    await http.post("/v1/tasks/" + first["id"] + "/cancel")
    assert (await http.delete("/v1/uploads/" + rid)).status_code == 204
    assert (await http.get("/v1/tasks/" + first["id"])).status_code == 404


async def cli(binary, env, *args, data=b"", success=True):
    child = await asyncio.create_subprocess_exec(
        binary, *args, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    out, _ = await asyncio.wait_for(child.communicate(data), 240)
    assert (child.returncode == 0) == success, (args, child.returncode)
    return out


async def check_proxy(binary, base, env, audio, success):
    params = StdioServerParameters(command=str(binary), args=["mcp", "--server", base, "--audio", str(audio)], env=env)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def call(tool, **kw):
            result = await session.call_tool(tool, kw)
            assert not result.isError, result.content
            return result.structuredContent

        files = (await call("list_recordings"))["recordings"]
        assert len(files) == 1 and files[0]["name"] == audio.name
        rid = files[0]["recording_id"]
        assert (await session.call_tool("submit_file_task", {"recording_id": "unlisted"})).isError
        task = await call("submit_file_task", recording_id=rid, qwen=True)
        tid = task["id"]
        async with asyncio.timeout(180):
            while task["state"] in ("running", "queued"):
                await asyncio.sleep(.2)
                task = await call("file_task_status", task_id=tid)
        assert task["state"] == ("succeeded" if success else "failed"), task
        if success:
            assert (await call("read_file_task", task_id=tid))["paragraphs"]
            clip = await session.call_tool("read_file_task_audio", dict(task_id=tid, recording_id=rid, paragraph_id=0))
            assert not clip.isError and clip.content[0].type == "audio", clip.content


async def check_open_service(binary, env, store, source, protected_id):
    resources = binary.parent / "asr-resources"
    if not resources.is_dir():
        # Multi-config CMake builds put the executable in Release/ below the resource root.
        resources = binary.parent.parent / "asr-resources"
    sys.path.insert(0, str(resources))
    from adapters.remote.sdk import Client

    env = dict(env, HF_HUB_CACHE=str(store.parent / "empty-hub"),
               XDG_CACHE_HOME=str(store.parent / "empty-cache"))
    for key in ("ASR_TOKEN", "ASR_HTTP_TOKEN", "ASR_EXTRA_TOKENS", "ASR_SERVER", "ASR_NATIVE_HOME"):
        env.pop(key, None)
    async with http_service(binary, env, "--uploads", store, token="") as (http, base):
        assert (await http.get(f"/v1/tasks/{protected_id}")).status_code == 404
        spec = (await http.get("/openapi.json")).raise_for_status().json()
        assert "security" not in spec and "401" not in spec["paths"]["/v1/tasks"]["get"]["responses"]
        async with Client(base) as sdk:
            assert not sdk.auth and (await sdk.health())["status"] == "ok"
            task = await sdk.submit(source, {"mode": "native"})
            result = await sdk.wait(task["id"], timeout=60, interval=.2)
            assert result["error_code"] == "model_unavailable" and result["reason"] == "offline_cache_miss", result
        response = await http.post("/v1/audio/transcriptions", files={"file": ("a.wav", source.read_bytes())},
                                   data={"model": "whisper-1"})
        assert response.status_code == 422 and response.headers["cache-control"] == "no-store"
        error = response.json()["error"]
        assert error["reason"] == result["reason"] and error["hint"] and str(store) not in response.text
        async with streamable_http_client(base + "/mcp", http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                status = await session.call_tool("file_task_status", {"task_id": error["task_id"]})
                assert status.structuredContent["reason"] == error["reason"]
        out = await cli(binary, env, "task", "status", task["id"], "--server", base)
        assert json.loads(out)["reason"] == result["reason"]
        await check_proxy(binary, base, env, source, False)
    async with http_service(binary, env, "--audio", source, token="") as (http, _):
        assert (await http.get("/v1/recordings")).raise_for_status().json()["recordings"]
        assert (await http.post("/v1/uploads", json={})).status_code == 404
    env["ASR_EXTRA_TOKENS"] = secrets.token_hex(32)
    async with http_service(binary, env, "--uploads", store, token="") as (http, _):
        assert (await http.get("/v1/tasks")).raise_for_status().json()["tasks"] == []


async def exercise(binary, audio, folder):
    second = secrets.token_hex(32)
    env = dict(os.environ, ASR_OFFLINE="1", UV_OFFLINE="1", ASR_EXTRA_TOKENS=second)
    store = folder / "uploads"
    source = folder / "local.wav"
    source.write_bytes(audio.read_bytes() if audio else silence())
    if not audio:
        env.update(ASR_QWEN_RUNTIME="transformers", ASR_QWEN_SIZE="invalid", HF_HOME=str(folder / "empty"))
    async with http_service(binary, env, "--uploads", store) as (http, base):
        other = {"Authorization": "Bearer " + second}
        rid = await upload(http, source.read_bytes(), other)
        await check_shared_service(http, base, rid)
        client = dict(env, ASR_SERVER=base, ASR_TOKEN=http.headers["authorization"].split()[1],
                      HF_HOME=str(folder / "client"), ASR_QWEN_SIZE="invalid")
        client.pop("ASR_EXTRA_TOKENS")
        out = await cli(binary, client, "task", "run", source, "--qwen", "--progress", success=bool(audio))
        result = json.loads(out.splitlines()[-1])
        tid = result["id"]
        assert result["state"] == ("succeeded" if audio else "failed"), result
        assert (await http.get("/v1/tasks", headers=other)).json()["tasks"] == []
        assert (await http.get(f"/v1/tasks/{tid}/download", headers=other)).status_code == 404
        assert json.loads(await cli(binary, client, "task", "status", tid))["state"] == result["state"]
        client.pop("ASR_SERVER")
        if audio:
            await real_transcription(binary, http, base, client, source, folder, tid)
        else:
            retry = (await http.post(f"/v1/tasks/{tid}/retry")).raise_for_status().json()
            assert retry["previous_id"] == tid
            await http.post(f"/v1/tasks/{retry['id']}/cancel")
        await check_proxy(binary, base, client, source, bool(audio))

    async with http_service(binary, env, "--uploads", store, token=client["ASR_TOKEN"]) as (http, _):
        assert (await http.get(f"/v1/tasks/{tid}")).raise_for_status().json()["state"] == result["state"]
        if audio:
            response = await http.get(f"/v1/tasks/{tid}/download")
            assert response.raise_for_status().json()["paragraphs"]
            assert response.headers["cache-control"] == "no-store"

    if not audio:
        await check_open_service(binary, env, store, source, tid)

    async with http_service(binary, env, "--uploads", store, "--ttl", "1") as (http, _):
        # The previous primary token was rotated. It must not grant access to existing tasks.
        assert (await http.get("/v1/tasks")).json()["tasks"] == []
        old = {"Authorization": "Bearer " + client["ASR_TOKEN"]}
        assert (await http.get("/v1/tasks", headers=old)).status_code == 401
        result = await http.post("/v1/uploads", json=dict(name="a.wav", size=12))
        path = "/v1/uploads/" + result.json()["recording_id"]
        assert (await http.delete(path)).status_code == 204
        result = await http.post("/v1/uploads", json=dict(name="a.wav", size=12))
        await asyncio.sleep(2.2)
        assert (await http.get("/v1/uploads/" + result.json()["recording_id"])).status_code == 404
        assert not list(store.glob("*/*/upload.json"))
    async with http_service(binary, env, "--audio", source) as (http, _):
        assert (await http.post("/v1/uploads", json={})).status_code == 404


async def real_transcription(binary, http, base, env, source, folder, tid):
    output = folder / "out.json"
    await cli(binary, env, source, "--server", base, "--qwen", "-o", output)
    data = json.loads(output.read_bytes())
    assert data["paragraphs"] and data["source"]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    for fmt in ("txt", "srt", "vtt", "json"):
        assert await cli(binary, env, "task", "result", tid, "--server", base, "-f", fmt)
    result = await http.post("/v1/audio/transcriptions", files={"file": ("sample.wav", source.read_bytes())},
                             data={"model": "qwen", "response_format": "verbose_json"}, timeout=180)
    assert result.raise_for_status().json()["segments"]
    rid = result.headers["X-Recording-Id"]
    request = {"recording_id": rid, "mode": "qwen"}
    first, second = await asyncio.gather(*(http.post("/v1/tasks", json=request) for _ in range(2)))
    ids = [item.raise_for_status().json()["id"] for item in (first, second)]
    assert (await http.delete("/v1/uploads/" + rid)).status_code == 409
    states = [(await http.get("/v1/tasks/" + tid)).json()["state"] for tid in ids]
    assert sorted(states) == ["queued", "running"], states
    for state in ("queued", "running"):
        cancelled = await http.post(f"/v1/tasks/{ids[states.index(state)]}/cancel")
        assert cancelled.raise_for_status().json()["state"] == "cancelled"
    assert (await http.delete("/v1/uploads/" + rid)).status_code == 204
    with wave.open(str(source)) as wav:
        assert wav.getparams()[:3] == (1, 2, 16000)
        pcm = wav.readframes(wav.getnframes())
    raw = await cli(binary, env, "--live", "--pcm-stdin", "--server", base, data=pcm)
    kinds = [json.loads(row)["type"] for row in raw.splitlines()]
    assert kinds[0] == "run_start" and "final" in kinds and kinds[-1] == "run_end", kinds


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--audio", type=Path, help="public 16 kHz mono PCM16 WAV, with cached Qwen and X-ASR")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(exercise(args.binary.resolve(), args.audio, Path(temp)))
    print("Remote transcription passed.")
