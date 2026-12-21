"""Verify the MCP task tools against a built macOS CLI and a public speech sample."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


SERVER = Path(__file__).resolve().parents[2] / "src/agent.py"


async def verify(binary, recording):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        env = dict(ASR_TASK_DIRECTORY=str(work / "tasks"), PATH=os.environ["PATH"])
        args = [str(SERVER), "--asr", str(binary), "--audio", str(recording)]
        params = StdioServerParameters(command=sys.executable, args=args, env=env)

        async def cli(*args, raw=False):
            process = await asyncio.create_subprocess_exec(
                binary, "task", *args, env=dict(os.environ, **env),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(process.communicate(), timeout=30)
            assert process.returncode == 0, err.decode()
            return out if raw else json.loads(out)

        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def tool(name, args=None, error=False):
                result = await client.call_tool(name, args)
                assert result.isError == error, (name, result.content)
                return result.structuredContent

            recordings = await tool("list_recordings")
            assert len(recordings["recordings"]) == 1
            item = recordings["recordings"][0]
            assert item["name"] == recording.name
            await tool("submit_file_task", {"recording_id": str(recording)}, error=True)
            first = await tool("submit_file_task", {"recording_id": item["recording_id"],
                                                    "speakers": False, "prompt": "赛轮 SAP"})
            task_id = first["id"]
            await cli("cancel", task_id)
            assert (await tool("file_task_status", {"task_id": task_id}))["state"] == "cancelled"
            await tool("read_file_task", {"task_id": task_id}, error=True)
            deadline = time.monotonic() + 12
            while True:
                retry = await client.call_tool("retry_file_task", {"task_id": task_id})
                if not retry.isError:
                    retry_id = retry.structuredContent["id"]
                    break
                assert "already executing" in retry.content[0].text and time.monotonic() < deadline
                await asyncio.sleep(.1)
            assert retry_id != task_id
            with sqlite3.connect(work / "tasks" / "tasks.sqlite3") as database:
                options = database.execute(
                    "SELECT options_json FROM file_tasks WHERE id IN (?, ?) ORDER BY attempt",
                    (task_id, retry_id),
                ).fetchall()
            assert len(options) == 2
            assert all(json.loads(row[0])["prompt"] == "赛轮 SAP" for row in options)
            assert all(json.loads(row[0])["speakers"] is False for row in options)
            deadline = time.monotonic() + 30
            while (await cli("status", retry_id))["state"] in {"queued", "running"}:
                assert time.monotonic() < deadline, "retry did not finish"
                await asyncio.sleep(.1)
            expected = await cli("result", retry_id)
            result = await tool("read_file_task", {"task_id": retry_id})
            assert result["paragraphs"] == [dict(p, speaker=p.get("speaker")) for p in expected["paragraphs"]]
            assert result["source"]["sha256"] == hashlib.sha256(recording.read_bytes()).hexdigest()
            assert result["document_id"] == hashlib.sha256(await cli("result", retry_id, raw=True)).hexdigest()
            assert (await tool("cancel_file_task", {"task_id": retry_id}))["state"] == "succeeded"

        abandoned_id = "a" * 32
        with sqlite3.connect(work / "tasks" / "tasks.sqlite3") as database:
            database.execute(
                "INSERT INTO file_tasks (id, source_path, source_sha256, options_json) "
                "SELECT ?, source_path, source_sha256, options_json FROM file_tasks WHERE id = ?",
                (abandoned_id, task_id),
            )
        params = StdioServerParameters(command=sys.executable,
            args=[str(SERVER), "--asr", str(binary), "--task", abandoned_id], env=env)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            response = await client.call_tool("retry_file_task", {"task_id": abandoned_id})
            assert not response.isError, response.content
            resumed_id = response.structuredContent["id"]
            assert resumed_id != abandoned_id
            deadline = time.monotonic() + 30
            while (await cli("status", resumed_id))["state"] in {"queued", "running"}:
                assert time.monotonic() < deadline
                await asyncio.sleep(.1)
            assert (await cli("status", abandoned_id))["state"] == "cancelled"
            assert (await cli("status", resumed_id))["state"] == "succeeded"
            response = await client.call_tool("read_file_task", {"task_id": resumed_id})
            assert not response.isError
            assert response.structuredContent["source"]["sha256"] == hashlib.sha256(recording.read_bytes()).hexdigest()
            with sqlite3.connect(work / "tasks" / "tasks.sqlite3") as database:
                original, resumed = database.execute(
                    "SELECT options_json FROM file_tasks WHERE id IN (?, ?) ORDER BY attempt",
                    (abandoned_id, resumed_id),
                ).fetchall()
            assert json.loads(original[0]) == json.loads(resumed[0])

        params = StdioServerParameters(command=sys.executable,
            args=[str(SERVER), "--asr", str(binary), "--task", retry_id], env=env)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            response = await client.call_tool("read_file_task", {"task_id": retry_id})
            assert response.structuredContent == result
            for operation in ("file_task_status", "cancel_file_task", "retry_file_task", "read_file_task"):
                denied = await client.call_tool(operation, {"task_id": task_id})
                assert denied.isError

        shim = work / "ffmpeg"
        marker = work / "ffmpeg.pid"
        shim.write_text("""#!/bin/sh
if [ "$1" = "-version" ]; then echo 'ffmpeg version test'; exit 0; fi
printf '%s\n' "$$" > "$ASR_TEST_FFMPEG_PID"
exec /bin/sleep 30
""")
        shim.chmod(0o700)
        params = StdioServerParameters(command=sys.executable, args=args,
            env=dict(env, PATH=f"{work}:{env['PATH']}", ASR_TEST_FFMPEG_PID=str(marker)))
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            response = await client.call_tool("submit_file_task", {"recording_id": "1", "qwen": False, "speakers": False})
            disconnect_id = response.structuredContent["id"]
            deadline = time.monotonic() + 20
            while not marker.exists():
                assert time.monotonic() < deadline, "worker did not reach FFmpeg before disconnect"
                await asyncio.sleep(.05)
        assert (await cli("status", disconnect_id))["state"] == "cancelled"
        try:
            os.kill(int(marker.read_text()), 0)
        except ProcessLookupError:
            pass
        else:
            raise AssertionError("MCP disconnect left FFmpeg running")
        print("MCP and CLI shared task cancellation, retry, publication and authorized transcript reads")
        print("Disconnect cancelled the MCP task and released FFmpeg")


if __name__ == "__main__":
    asyncio.run(verify(*(Path(arg).resolve(strict=True) for arg in sys.argv[1:])))
