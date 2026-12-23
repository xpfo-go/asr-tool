"""Offline smoke test on a machine with local Qwen weights and the MCP dependencies."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
from adapters.remote.sdk import Client
from agent_transports import http_service


async def check_retry(binary, audio, folder, env):
    options = ("--uploads", folder / "shared", "--quality", "fast")
    env = {k: v for k, v in env.items() if k not in (
        "ASR_EXTRA_TOKENS", "ASR_QWEN_HOME", "ASR_QWEN_LIVE_HOME", "ASR_SERVER")}
    empty = dict(env, HF_HUB_CACHE=str(folder / "empty-hub"), XDG_CACHE_HOME=str(folder / "empty-cache"))
    async with http_service(binary, empty, *options, token="") as (_, base):
        async with Client(base) as client:
            job = await client.submit(audio, {"mode": "qwen", "language": "auto"})
            failure = await client.wait(job["id"], interval=.1)
            assert failure["reason"] == "offline_cache_miss" and failure["hint"], failure
    async with http_service(binary, env, *options, token="") as (_, base):
        async with Client(base) as client:
            saved = await client.task("status", job["id"])
            assert saved["reason"] == failure["reason"]
            retry = await client.task("retry", job["id"])
            result = await client.wait(retry["id"], interval=.1)
            assert result["state"] == "succeeded" and result["previous_id"] == job["id"], result
            assert not result.get("reason") and (await client.download(retry["id"], "txt")).strip()
    print("Shared service retained the failure and recovered after restoring cached weights.")


async def test(binary, audio, folder):
    env = dict(os.environ, ASR_OFFLINE="1", UV_OFFLINE="1", HF_HUB_OFFLINE="1")
    await check_retry(binary, audio, folder, env)
    async with http_service(binary, env, "--uploads", folder / "uploads", "--quality", "fast",
                            "--keep-alive", "4s", "--prewarm") as (http, base):
        async with Client(base, http.headers["authorization"].split()[1]) as client:
            assert (await client.health())["warm"]
            output = []
            for _ in range(2):
                start = time.monotonic()
                result = await client.transcribe(audio, model="qwen", language="auto", response_format="verbose_json")
                print("Seconds", round(time.monotonic() - start, 3))
                assert result["segments"] and result["duration"] > 0
                output.append(result["text"])
            assert output[0] == output[1] and output[0]
            for fmt in ("json", "text", "vtt", "srt"):
                value = await client.transcribe(audio, model="qwen", language="auto", response_format=fmt)
                if fmt in ("srt", "vtt"):
                    assert "-->" in value
                else:
                    assert (value["text"] if fmt == "json" else value) == output[0]
            job = await client.submit(audio, {"mode": "qwen", "language": "auto"})
            assert (await client.wait(job["id"], interval=.1))["state"] == "succeeded"
            assert b"-->" in await client.download(job["id"], "srt")
            assert (await client.health())["warm"]
            await asyncio.sleep(5)
            assert not (await client.health())["warm"]
            print("Prewarm, two synchronous uploads, resumable task, SRT and idle release passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(test(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(temp)))
