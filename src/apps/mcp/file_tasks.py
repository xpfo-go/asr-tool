"""Map MCP file task operations to the native task commands."""

import asyncio
from contextlib import asynccontextmanager, suppress
from hashlib import sha256
from pathlib import Path
import re
from typing import Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field, ValidationError


MEDIA = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".caf",
         ".aiff", ".aif", ".mp4", ".mov", ".mkv", ".webm", ".m4v"}
TASK_ID = re.compile(r"[0-9a-f]{32}\Z")


def authorized_recording(recordings: dict[str, Path], recording_id: str) -> Path:
    path = recordings.get(recording_id)
    if path is None or not path.is_file() or path.resolve() != path:
        raise ToolError("Unknown or unavailable authorized recording ID.")
    return path


class TaskProgress(BaseModel):
    phase: Literal["preparing", "analyzing_speakers", "transcribing", "reviewing", "checking_facts"]
    completed: int = Field(ge=0)
    total: int = Field(gt=0)


class TaskStatus(BaseModel):
    id: str
    state: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    attempt: int
    previous_id: str | None = None
    error_code: str | None = None
    reason: str | None = None
    hint: str | None = None
    progress: TaskProgress | None = None


class FileTasks:
    def __init__(self, binary: Path, recordings: list[Path], task_ids: list[str], inbox: Path | None = None):
        self.binary = binary
        self.inbox = inbox
        self.files = {str(index): path for index, path in enumerate(recordings, start=1)}
        self.task_ids = set(task_ids)
        self.submissions: dict[str, tuple[bytes, str]] = {}
        self.submitting = asyncio.Lock()
        self.workers: dict[str, tuple[asyncio.subprocess.Process, asyncio.Task]] = {}

    @property
    def accepts_recordings(self):
        return bool(self.files) or self.inbox is not None

    @property
    def recordings(self) -> dict[str, Path]:
        # Refresh on demand. Adding or removing a file must never renumber another recording.
        if self.inbox is None:
            return self.files
        result = self.files.copy()
        try:
            if self.inbox.resolve() != self.inbox:
                return result
            entries = sorted(self.inbox.iterdir())
        except (OSError, RuntimeError):
            return result
        for path in entries:
            if path.name.startswith(".") or path.suffix.lower() not in MEDIA:
                continue
            try:
                if path.is_symlink() or not path.is_file() or path in self.files.values():
                    continue
                info = path.stat()
            except OSError:
                continue
            identity = (path.name, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            key = sha256(repr(identity).encode()).hexdigest()[:24]
            result["inbox-" + key] = path
        return result

    def authorized(self, task_id: str):
        if task_id not in self.task_ids:
            raise ToolError("Unknown or unauthorized task ID.")

    def recording(self, recording_id: str) -> Path:
        return authorized_recording(self.recordings, recording_id)

    async def call(self, operation: str, task_id: str, *options: str) -> bytes:
        self.authorized(task_id)
        process = await asyncio.create_subprocess_exec(
            self.binary, "task", operation, task_id, *options, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(process.communicate(), timeout=10)
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if process.returncode:
            raise ToolError(err.decode(errors="replace").strip() or "File task command failed.")
        # The native store marks cancellation before the worker releases its lease.
        # Wait only for this server's own worker, never for a different task.
        if operation == "cancel" and (worker := self.workers.get(task_id)):
            await asyncio.wait([worker[1]], timeout=5)
        return out

    @staticmethod
    def status(raw: bytes) -> TaskStatus:
        try:
            return TaskStatus.model_validate_json(raw)
        except ValidationError as error:
            raise ToolError("The native task command returned an invalid status.") from error

    async def reuse(self, recording: Path, options: list[str]) -> TaskStatus | None:
        """A matching recording alone never grants access to an existing task."""
        if not self.task_ids:
            return None
        process = await asyncio.create_subprocess_exec(
            self.binary, "task", "match", str(recording), *options,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            out, _ = await asyncio.wait_for(process.communicate(), timeout=60)
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if process.returncode:
            raise ToolError("Could not verify the recording for reuse.")
        if out:
            match = self.status(out)
            if match.state == "succeeded" and match.id in self.task_ids:
                return match
        return None

    async def start(self, *arguments: str, request_id: str | None = None) -> TaskStatus:
        """Deduplicate lost submit/retry responses only within this authorization scope."""
        if request_id is None:
            return await self._launch(*arguments)
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", request_id):
            raise ToolError("Use 1-128 letters, digits or ._:- for request_id.")
        identity = ()
        if arguments[0] == "run":
            try:
                info = Path(arguments[1]).stat()
            except OSError as error:
                raise ToolError("Recording no longer available.") from error
            identity = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
        signature = sha256(repr((arguments, identity)).encode()).digest()
        async with self.submitting:
            previous = self.submissions.get(request_id)
            if previous:
                if previous[0] != signature:
                    raise ToolError("This request_id already identifies a different request.")
                return self.status(await self.call("status", previous[1]))
            task = await self._launch(*arguments)
            self.submissions[request_id] = signature, task.id
            if len(self.submissions) > 1024:
                self.submissions.pop(next(iter(self.submissions)))
            return task

    async def _launch(self, *arguments: str) -> TaskStatus:
        process = await asyncio.create_subprocess_exec(
            self.binary, "task", *arguments, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
        stderr = asyncio.create_task(self.drain_diagnostics(process))
        try:
            line = await asyncio.wait_for(process.stdout.readline(), timeout=30)
            if not line:
                await self.stop(process)
                raise ToolError(await stderr or "The native task command did not return a task ID.")
            task = self.status(line)
        except BaseException:
            await self.stop(process)
            await stderr
            raise
        self.task_ids.add(task.id)
        self.workers[task.id] = (process, asyncio.create_task(self.collect(task.id, process, stderr)))
        return task

    @staticmethod
    async def drain_diagnostics(process: asyncio.subprocess.Process) -> str:
        tail = b""
        while block := await process.stderr.read(4096):
            tail = (tail + block)[-4096:]
        return tail.decode(errors="replace").strip()

    async def collect(self, task_id: str, process: asyncio.subprocess.Process, stderr: asyncio.Task):
        try:
            await process.stdout.read()
            await process.wait()
            await stderr
        finally:
            self.workers.pop(task_id, None)

    @staticmethod
    async def stop(process: asyncio.subprocess.Process):
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.terminate()
            try:
                # The native controller allows its transcription worker three seconds to exit.
                await asyncio.wait_for(process.wait(), timeout=5)
            except asyncio.TimeoutError:
                with suppress(ProcessLookupError):
                    process.kill()
        await process.wait()

    @asynccontextmanager
    async def lifespan(self, _server):
        try:
            yield
        finally:
            workers = list(self.workers.values())
            await asyncio.gather(*(self.stop(process) for process, _ in workers))
            await asyncio.gather(*(collector for _, collector in workers))
