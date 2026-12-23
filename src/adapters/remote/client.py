"""Transport shared by file CLI and stdio MCP. A remote request never selects a local model."""

import asyncio
import hashlib
import ipaddress
from pathlib import Path
import re
import secrets
from urllib.parse import urlsplit

import httpx


def endpoint(url):
    parts = urlsplit(url)
    if not parts.hostname or parts.username is not None or parts.query or parts.fragment or "\\" in url:
        raise ValueError("Expected an ASR server URL without credentials or query.")
    try:
        local = ipaddress.ip_address(parts.hostname).is_loopback
    except ValueError:
        local = parts.hostname == "localhost"
    if parts.scheme != "https" and not (local and parts.scheme == "http"):
        raise ValueError("Use HTTPS or a loopback URL through an SSH tunnel.")
    return url.rstrip("/")


def submission(options):
    """Translate native task arguments selected by MCP to JSON, preserving auto mode."""
    args = iter(options)
    data = {}
    for arg in args:
        if arg in ("-l", "-p"):
            data["language" if arg == "-l" else "prompt"] = next(args)
        elif arg in ("--check-facts", "--check-speakers"):
            data[arg[2:].replace("-", "_")] = True
        elif arg == "--whisper":
            data["mode"] = "native" if "--no-speakers" in options else "native-meeting"
        elif arg in ("--qwen", "--qwen-meeting"):
            data["mode"] = arg[2:]
        elif arg == "--no-speakers":
            data["no_speakers"] = True
        else:
            raise ValueError("Unsupported remote task option.")
    return data


class Remote:
    def __init__(self, server, token=""):
        self.server = endpoint(server)
        if token and (not token.isascii() or not token.isprintable() or " " in token or len(token) < 32):
            raise ValueError("Use at least 32 printable ASCII characters without spaces for the token.")
        self.auth = {"Authorization": "Bearer " + token} if token else {}

    async def __aenter__(self):
        self.http = httpx.AsyncClient(base_url=self.server + "/v1/", headers=self.auth,
                                      follow_redirects=False, trust_env=False, timeout=90)
        return self

    async def __aexit__(self, *_):
        await self.http.aclose()

    async def request(self, method, path, **kwargs):
        response = await self.http.request(method, path, **kwargs)
        if not response.is_success:
            message = response.text[:300] if response.status_code < 500 else "Service unavailable"
            raise ValueError(f"ASR server HTTP {response.status_code}: {message}")
        return response

    async def upload(self, path):
        with Path(path).open("rb") as audio:
            checksum = await asyncio.to_thread(hashlib.file_digest, audio, "sha256")
            size = audio.seek(0, 2)
            meta = dict(name="recording" + Path(path).suffix.lower(), size=size, sha256=checksum.hexdigest())
            state = (await self.request("POST", "uploads", json=meta)).json()
            key = state["recording_id"]
            if not re.fullmatch("[0-9a-f]{32}", key):
                raise ValueError("Invalid recording ID.")
            route = "uploads/" + key
            failures = 0
            while not state["ready"]:
                offset = state["offset"]
                if not 0 <= offset < size:
                    raise ValueError("Invalid server offset.")
                audio.seek(offset)
                block = await asyncio.to_thread(audio.read, 4 * 1024**2)
                if not block:
                    raise ValueError("Recording changed during upload.")
                try:
                    reply = await self.request("PATCH", route, content=block,
                                               headers={"Upload-Offset": str(offset)})
                    state = reply.json()
                    if state["offset"] != offset + len(block):
                        raise ValueError("Server did not acknowledge the complete chunk.")
                except httpx.TransportError:
                    failures += 1
                    if failures > 2:
                        raise
                    state = (await self.request("GET", route)).json()
            if state["sha256"] != checksum.hexdigest() or state["size"] != size:
                raise ValueError("Uploaded recording differs from source.")
            return key

    async def submit(self, path, options, request_id=None):
        key = await self.upload(path)
        return await self.start("tasks", dict(recording_id=key, **options), request_id)

    async def start(self, path, payload, request_id):
        headers = {"Idempotency-Key": request_id if request_id is not None else secrets.token_hex(16)}
        for attempt in range(2):
            try:
                return (await self.request("POST", path, json=payload, headers=headers)).json()
            except httpx.TransportError:
                if attempt:
                    raise

    async def task(self, operation, tid, fmt="json", request_id=None):
        if not re.fullmatch("[a-f0-9]{32}", tid):
            raise ValueError("Invalid task ID.")
        route = "tasks/" + tid
        if operation in ("retry", "resume"):
            return await self.start(route + "/retry", None, request_id)
        if operation == "result":
            return (await self.request("GET", route + "/download", params={"format": fmt})).content
        if operation == "cancel":
            return (await self.request("POST", route + "/cancel")).json()
        if operation == "status":
            return (await self.request("GET", route)).json()
        raise ValueError("Unsupported task operation.")
