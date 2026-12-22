"""Opt-in end-to-end check with a prepared native or Qwen model and a speech recording."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import concurrent.futures
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, ProxyHandler, Request


def _check_stdio_draft(binary, env, retry, page):
    # A fresh stdio session receives only the explicit completed task.
    messages = [
        dict(id=1, method="initialize", params=dict(protocolVersion="2025-06-18",
             capabilities={}, clientInfo=dict(name="asr-roundtrip", version="1"))),
        dict(method="notifications/initialized"),
        dict(id=2, method="tools/call", params=dict(name="read_file_task", arguments={"task_id": retry})),
    ]
    with subprocess.Popen([binary, "mcp", "--task", retry], env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, bufsize=0) as mcp:
        try:
            for msg in messages:
                mcp.stdin.write((json.dumps(dict(jsonrpc="2.0", **msg)) + "\n").encode())
                if "id" not in msg:
                    continue
                with concurrent.futures.ThreadPoolExecutor(1) as reader:
                    line = reader.submit(mcp.stdout.readline)
                    try:
                        reply = json.loads(line.result(timeout=30))
                    except concurrent.futures.TimeoutError:
                        mcp.kill()
                        raise
                if reply.get("id") != msg["id"] or "result" not in reply:
                    raise AssertionError("Unexpected MCP response")
            if reply["result"]["structuredContent"]["document_id"] != page["document_id"]:
                raise AssertionError("HTTP and MCP returned different drafts")
        finally:
            mcp.stdin.close()
            try:
                mcp.wait(timeout=10)
            except subprocess.TimeoutExpired:
                mcp.kill()
    if mcp.returncode != 0:
        raise RuntimeError("MCP did not exit cleanly")


def _http_client(port, token):
    client = build_opener(ProxyHandler({}))

    def call(path, payload=None, *, authorized=True, expected=200):
        headers = {"Content-Type": "application/json"}
        if authorized:
            headers["Authorization"] = "Bearer " + token
        request = Request(f"http://127.0.0.1:{port}/v1/" + path,
                          None if payload is None else json.dumps(payload).encode(), headers)
        try:
            response = client.open(request, timeout=40)
        except HTTPError as error:
            response = error
        with response:
            if response.status != expected:
                raise AssertionError((path, response.status, response.read()[:300]))
            return json.load(response)
    return call


def verify(binary, audio, directory, mode="native"):
    token = secrets.token_hex(32)
    env = dict(os.environ, ASR_TASK_DIRECTORY=str(directory / "tasks"),
               ASR_OFFLINE="1", ASR_HTTP_TOKEN=token)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    call = _http_client(port, token)

    def wait_for_task(task_id):
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            state = call("tasks/" + task_id)
            if state["state"] not in ("running", "queued"):
                return state
            time.sleep(.5)
        raise TimeoutError("Task did not finish")

    server = subprocess.Popen([binary, "serve", "--port", str(port), "--audio", audio], env=env)
    try:
        for _ in range(200):
            if server.poll() is not None:
                raise RuntimeError("Server stopped during startup")
            try:
                call("recordings", authorized=False, expected=401)
                break
            except URLError:
                time.sleep(.1)
        else:
            raise TimeoutError("Server startup")
        recording, = call("recordings")["recordings"]
        call("tasks", {"recording_id": "unknown"}, expected=404)
        payload = {"recording_id": recording["recording_id"], "mode": mode}
        first = call("tasks", payload, expected=202)["id"]
        call(f"tasks/{first}/cancel", {})
        if wait_for_task(first)["state"] != "cancelled":
            raise AssertionError("Expected a cancellable recording of several seconds")
        retry = call(f"tasks/{first}/retry", {}, expected=202)["id"]
        completed = wait_for_task(retry)
        if completed["state"] != "succeeded" or completed["previous_id"] != first:
            raise AssertionError(completed)
        page = call(f"tasks/{retry}/result")
        if mode == "qwen" and page["qwen_language_mode"] != "zh":
            raise AssertionError("Missing Mandarin Qwen metadata")
        with audio.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if page["source"]["sha256"] != digest or not page["paragraphs"]:
            raise AssertionError("Missing source identity or speech")
        status = subprocess.check_output([binary, "task", "status", retry], env=env)
        if json.loads(status)["state"] != "succeeded":
            raise AssertionError("CLI and HTTP disagree")
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()

    _check_stdio_draft(binary, env, retry, page)
    print("Authorized recording, cancel, retry, fingerprint, CLI, HTTP and stdio MCP passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve(strict=True), Path(tmp),
               sys.argv[3] if len(sys.argv) > 3 else "native")
