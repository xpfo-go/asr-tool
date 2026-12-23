"""One durable recording and native task store per upload. Share an inference slot."""

import asyncio
from contextlib import asynccontextmanager, nullcontext, suppress
import hashlib
import json
import os
import re
import secrets
import time

from mcp.server.fastmcp.exceptions import ToolError
from starlette.exceptions import HTTPException

from adapters.remote.storage import Uploads, save
from .file_tasks import FileTasks, TaskStatus

ACTIVE = {"queued", "running"}


class HostedTasks(FileTasks):
    def __init__(self, binary, root, limits, slot):
        super().__init__(binary, [], [])
        self.uploads = Uploads(root, limits)
        self.slot = slot
        self.session = None
        self.quality = "auto"
        self.jobs = {}
        self.pending = {}
        self.stopping = False
        for key in self.uploads.items:
            for path in (root / key).glob("job-*.json"):
                job = json.loads(path.read_bytes())
                self.jobs[job["id"]] = job
                self.task_ids.add(job["id"])
                if job["state"] in ACTIVE:
                    self.finish(job, "failed", "interrupted")

    @property
    def accepts_recordings(self):
        return True

    @property
    def recordings(self):
        return {key: self.uploads.file(key) for key, item in self.uploads.items.items() if item["ready"]}

    def persist(self, job):
        folder = self.uploads.root / job["recording"]
        save(folder / ("job-" + job["id"] + ".json"), job)

    def finish(self, job, state, error=None):
        job.update(state=state, error_code=error, progress=None)
        self.persist(job)
        key = job["recording"]
        item = self.uploads.items[key]
        item["updated"] = time.time()
        save(self.uploads.root / key / "upload.json", item)

    def environment(self, job):
        folder = self.uploads.root / job["recording"] / "tasks"
        return dict(os.environ, ASR_TASK_DIRECTORY=str(folder))

    def discard(self, key):
        ids = [tid for tid, job in self.jobs.items() if job["recording"] == key]
        if any(tid in self.pending for tid in ids):
            raise HTTPException(409, "Wait for active tasks or cancel them first.")
        self.uploads.remove(key)
        for tid in ids:
            self.task_ids.discard(tid)
            del self.jobs[tid]

    def expire(self):
        cutoff = time.time() - self.uploads.limits.ttl
        for key, item in list(self.uploads.items.items()):
            if item["updated"] < cutoff:
                with suppress(HTTPException, OSError):
                    self.discard(key)

    async def cleanup(self):
        while True:
            await asyncio.sleep(min(60, self.uploads.limits.ttl))
            self.expire()

    @asynccontextmanager
    async def lifespan(self, _server):
        self.expire()
        cleaner = asyncio.create_task(self.cleanup())
        try:
            yield
        finally:
            self.stopping = True
            workers = [cleaner, *self.pending.values()]
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    def submit(self, recording, options, previous, request_id):
        signature = hashlib.sha256(json.dumps([recording, options, previous]).encode()).hexdigest()
        if request_id is not None:
            if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", request_id):
                raise ToolError("Invalid request ID.")
            for job in self.jobs.values():
                if request_id == job["request_id"]:
                    if signature != job["signature"]:
                        raise ToolError("Request ID already used for different arguments.")
                    return TaskStatus.model_validate(job)
        if len(self.pending) >= self.uploads.limits.pending or len(self.jobs) >= 4096:
            raise ToolError("Task queue full.")
        tid = secrets.token_hex(16)
        job = dict(id=tid, recording=recording, state="queued", options=options, previous_id=previous,
                   attempt=self.jobs[previous]["attempt"] + 1 if previous else 1, request_id=request_id,
                   signature=signature, native=None)
        self.persist(job)
        self.task_ids.add(tid)
        self.jobs[tid] = job
        future = asyncio.create_task(self.run(job))
        self.pending[tid] = future
        future.add_done_callback(lambda _: self.pending.pop(tid, None))
        return TaskStatus.model_validate(job)

    async def start(self, operation, value, *options, request_id=None):
        if operation == "retry":
            self.authorized(value)
            original = self.jobs[value]
            if original["state"] in ACTIVE:
                raise ToolError("Wait for task completion before retrying.")
            return self.submit(original["recording"], original["options"], value, request_id)
        key = next((k for k, path in self.recordings.items() if str(path) == value), None)
        if key is None:
            raise ToolError("Unknown recording.")
        options = list(options)
        if self.quality != "auto" and not any(k in options for k in ("--qwen-meeting", "--check-facts", "zh-en")):
            options += ["--quality", self.quality]
        return self.submit(key, options, None, request_id)

    async def run(self, job):
        try:
            async with self.slot:
                job["state"] = "running"
                self.persist(job)
                env = self.environment(job)
                with self.session.job(env) if self.session else nullcontext(env) as scoped:
                    await self.recognize(job, scoped)
        except asyncio.CancelledError:
            if self.stopping:
                self.finish(job, "failed", "interrupted")
            else:
                self.finish(job, "cancelled")
        except (OSError, ValueError, ToolError):
            self.finish(job, "failed", "worker_error")

    async def recognize(self, job, env):
        parent = self.jobs.get(job["previous_id"])
        args = ["run", self.uploads.file(job["recording"]), *job["options"]]
        if parent and parent["native"]:
            args = ["retry", parent["native"]]
        process = await asyncio.create_subprocess_exec(
            self.binary, "task", *args, "--progress", env=env,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        last = None
        try:
            async for line in process.stdout:
                last = self.status(line)
                if job["native"] is None:
                    job["native"] = last.id
                    self.persist(job)
                job["progress"] = last.progress.model_dump() if last.progress else None
            code = await process.wait()
        finally:
            await self.stop(process)
        if last and last.state == "succeeded" and not code:
            self.finish(job, "succeeded")
        else:
            if last and last.reason:
                job.update(reason=last.reason, hint=last.hint)
            self.finish(job, "failed", (last and last.error_code) or "worker_error")

    async def call(self, operation, task_id, *options):
        self.authorized(task_id)
        job = self.jobs[task_id]
        if operation == "cancel" and job["state"] in ACTIVE:
            worker = self.pending[task_id]
            if not worker.cancelling():
                worker.cancel()
            await asyncio.shield(asyncio.gather(worker, return_exceptions=True))
            if job["state"] in ACTIVE:
                self.finish(job, "cancelled")
        if operation in ("status", "cancel"):
            return TaskStatus.model_validate(job).model_dump_json().encode()
        if operation != "result" or job["state"] != "succeeded":
            raise ToolError("No published result.")
        process = await asyncio.create_subprocess_exec(
            self.binary, "task", "result", job["native"], *options, env=self.environment(job),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            data, _ = await asyncio.wait_for(process.communicate(), 60)
        finally:
            await self.stop(process)
        if process.returncode:
            raise ToolError("Cannot read task result.")
        return data
