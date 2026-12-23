"""Async Python client for the asr-tool HTTP upload service."""
import asyncio
from pathlib import Path

from .client import Remote


class Client(Remote):
    async def health(self):
        return (await self.request("GET", "health")).json()

    async def transcribe(self, path, *, model="auto", language=None, response_format="json", prompt="", timeout=3600):
        """OpenAI-style single request. Use submit and wait for resumable uploads."""
        with Path(path).open("rb") as audio:
            fields = dict(model=model, response_format=response_format, prompt=prompt)
            if language:
                fields["language"] = language
            reply = await self.request("POST", "audio/transcriptions", data=fields,
                                       files={"file": (Path(path).name, audio)}, timeout=timeout)
        return reply.json() if response_format in ("json", "verbose_json") else reply.text

    async def wait(self, task_id, *, timeout=3600, interval=1):
        if interval <= 0 or timeout <= 0:
            raise ValueError("Use a positive timeout and polling interval")
        async with asyncio.timeout(timeout):
            while True:
                job = await self.task("status", task_id)
                if job["state"] not in ("queued", "running"):
                    return job
                await asyncio.sleep(interval)

    async def download(self, task_id, fmt="json"):
        return await self.task("result", task_id, fmt)
