"""Isolate an HTTP/MCP application, jobs and upload directory per access token."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
import hashlib
from hmac import compare_digest
import os
import re
from pathlib import Path
import time

from starlette.applications import Starlette
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from adapters.remote.storage import Limits, Uploads, acquire_store, private
from .hosted_tasks import HostedTasks
from .http_api import create_app


def default_root():
    from modelctl import development_root
    if root := development_root():
        return root / "build/user-data/uploads"
    base = os.getenv("XDG_DATA_HOME") or os.getenv("LOCALAPPDATA") or Path.home() / ".local/share"
    return Path(base) / "asr-tool/uploads"


def hosted_app(args, token, build):
    tokens = ([token] if token else []) + os.environ.pop("ASR_EXTRA_TOKENS", "").split()
    if len(set(tokens)) != len(tokens) or any(
            not t.isascii() or not t.isprintable() or " " in t or len(t) < 32 for t in tokens):
        raise ValueError("Provide distinct access tokens of at least 32 printable ASCII characters.")
    root = private(args.uploads or default_root())
    lease = acquire_store(root)
    slot = asyncio.Lock()
    limits = Limits(args.max_upload_mib * 1024**2, args.quota_mib * 1024**2, args.ttl, args.queue_limit)
    from adapters.recognition.qwen.resident import Session
    session = Session(args.keep_alive)
    apps = {}
    active = set()
    # The empty string has its own store and participates in the same expiry policy.
    for value in tokens or [""]:
        folder = root / hashlib.sha256(value.encode()).hexdigest()
        active.add(folder.name)
        tasks = HostedTasks(args.asr.resolve(), folder, limits, slot)
        tasks.session = session
        tasks.quality = args.quality
        server = build(args, [], tasks, {}, None)
        key = b"Bearer " + value.encode() if value else None
        apps[key] = create_app(server, tasks, None, True, False, protected=bool(tokens))

    async def retired():
        # A rotated key no longer authenticates, but its files still need to expire.
        while True:
            for folder in root.iterdir():
                if folder.name in active or not re.fullmatch("[a-f0-9]{64}", folder.name):
                    continue
                uploads = Uploads(folder, limits)
                for key, item in list(uploads.items.items()):
                    if item["updated"] < time.time() - limits.ttl:
                        await asyncio.to_thread(uploads.remove, key)
            await asyncio.sleep(min(limits.ttl, 60))

    @asynccontextmanager
    async def lifespan(_):
        async with AsyncExitStack() as stack:
            stack.enter_context(lease)
            stack.callback(session.close)
            if args.prewarm:
                await asyncio.to_thread(session.prewarm, args.asr.resolve(), args.quality)
            for app in apps.values():
                await stack.enter_async_context(app.router.lifespan_context(app))
            cleaner = asyncio.create_task(retired())
            try:
                yield
            finally:
                cleaner.cancel()
                await asyncio.gather(cleaner, return_exceptions=True)

    lifecycle = Starlette(lifespan=lifespan)

    async def dispatch(scope, receive, send):
        if scope["type"] == "lifespan":
            return await lifecycle(scope, receive, send)
        app = apps.get(None)
        if app is None:
            auth = Headers(scope=scope).getlist("authorization")
            if len(auth) == 1:
                provided = auth[0].encode("latin1")
                app = next((v for k, v in apps.items() if compare_digest(k, provided)), None)
        if app is not None:
            if scope["type"] == "websocket":
                from .live_server import session
                return await session(scope, receive, send, args.asr, slot)

            async def no_store(message):
                if message["type"] == "http.response.start":
                    MutableHeaders(scope=message)["Cache-Control"] = "no-store"
                await send(message)
            return await app(scope, receive, no_store)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        response = JSONResponse({"error": "Bearer token required"}, 401, headers={"WWW-Authenticate": "Bearer"})
        return await response(scope, receive, send)
    return dispatch
