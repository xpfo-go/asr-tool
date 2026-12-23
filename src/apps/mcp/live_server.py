"""Bidirectional PCM transport. The native recognizer lives only for the session."""

import asyncio
from contextlib import suppress

from starlette.websockets import WebSocket, WebSocketDisconnect

from .file_tasks import FileTasks


async def feed(socket, child, started):
    await started.wait()
    while True:
        message = await asyncio.wait_for(socket.receive(), 30)
        if message["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        if message.get("text") == "end":
            child.stdin.close()
            return
        block = message.get("bytes")
        if not block or len(block) % 2:
            raise ValueError("Send PCM16LE or end.")
        child.stdin.write(block)
        await asyncio.wait_for(child.stdin.drain(), 15)


async def events(socket, child, started):
    async for line in child.stdout:
        await asyncio.wait_for(socket.send_text(line.decode("utf-8").strip()), 15)
        started.set()
    if await child.wait() or not started.is_set():
        raise ValueError("Failed to transcribe stream.")


async def session(scope, receive, send, binary, slot):
    socket = WebSocket(scope, receive, send)
    if socket.url.path != "/v1/audio/stream" or socket.headers.get("origin"):
        return await socket.close(1008)
    await socket.accept()
    if slot.locked():
        return await socket.close(1013, "Inference busy")
    async with slot:
        child = await asyncio.create_subprocess_exec(
            binary, "task", "_live-pcm", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        try:
            async with asyncio.timeout(4 * 3600):
                async with asyncio.TaskGroup() as group:
                    started = asyncio.Event()
                    group.create_task(feed(socket, child, started))
                    group.create_task(events(socket, child, started))
                    await asyncio.wait_for(started.wait(), 120)
            await socket.close()
        except (ExceptionGroup, TimeoutError, WebSocketDisconnect):
            with suppress(WebSocketDisconnect, RuntimeError, OSError):
                await socket.close(1011, "Stream interrupted or model unavailable")
        finally:
            await FileTasks.stop(child)
