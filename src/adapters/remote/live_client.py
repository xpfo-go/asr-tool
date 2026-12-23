"""Send PCM16LE to a remote X-ASR worker and print the usual live JSONL."""

import asyncio
import json
import os
import signal
import sys

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException


async def capture(args):
    if args.pcm_stdin:
        return None
    if sys.platform == "darwin":
        device = ["-f", "avfoundation", "-i", ":" + (args.input_device or "default")]
    elif os.name == "nt":
        if not args.input_device:
            raise ValueError("Pass --input-device with the DirectShow microphone name.")
        device = ["-f", "dshow", "-i", "audio=" + args.input_device]
    else:
        device = ["-f", "pulse", "-i", args.input_device or "default"]
    return await asyncio.create_subprocess_exec(
        "ffmpeg", "-nostdin", "-loglevel", "error", *device, "-ac", "1", "-ar", "16000",
        "-f", "s16le", "pipe:1", stdout=asyncio.subprocess.PIPE)


async def send_audio(ws, args):
    child = await capture(args)
    loop = asyncio.get_running_loop()
    if child and os.name != "nt":
        loop.add_signal_handler(signal.SIGINT, child.terminate)
    try:
        while True:
            data = await child.stdout.read(3200) if child else await asyncio.to_thread(sys.stdin.buffer.read, 3200)
            if not data:
                break
            await ws.send(data)
        if child and await child.wait() not in (0, 255, -signal.SIGTERM):
            raise ValueError("Microphone capture failed.")
    finally:
        if child and os.name != "nt":
            loop.remove_signal_handler(signal.SIGINT)
        if child and child.returncode is None:
            child.kill()
            await child.wait()
    await ws.send("end")


async def receive(ws):
    async for line in ws:
        print(line, flush=True)
        if json.loads(line)["type"] == "run_end":
            return
    raise ValueError("Missing end of stream.")


async def stream(remote, args):
    uri = "ws" + remote.server[4:] + "/v1/audio/stream"
    try:
        async with connect(uri, additional_headers=remote.auth, proxy=None) as ws:
            start = await asyncio.wait_for(ws.recv(), 120)
            if json.loads(start)["type"] != "run_start":
                raise ValueError("Missing stream start.")
            print(start, flush=True)
            sender = asyncio.create_task(send_audio(ws, args))
            receiver = asyncio.create_task(receive(ws))
            try:
                await asyncio.gather(sender, receiver)
                return 0
            finally:
                sender.cancel()
                receiver.cancel()
                await asyncio.gather(sender, receiver, return_exceptions=True)
    except WebSocketException as error:
        raise ValueError(f"Live connection failed: {error}") from None
