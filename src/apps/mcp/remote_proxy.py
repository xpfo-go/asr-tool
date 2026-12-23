"""Local MCP permissions and playback, remote inference and task storage."""

import json
from contextlib import asynccontextmanager
import httpx
from mcp.server.fastmcp.exceptions import ToolError

from adapters.remote.client import Remote, submission
from .file_tasks import FileTasks, TaskStatus


class RemoteTasks(FileTasks):
    def __init__(self, binary, paths, ids, inbox, url, token):
        super().__init__(binary, paths, ids, inbox)
        self.remote = Remote(url, token)

    @asynccontextmanager
    async def lifespan(self, _server):
        async with self.remote:
            yield

    async def start(self, operation, value, *options, request_id=None):
        try:
            if operation == "retry":
                self.authorized(value)
                data = await self.remote.task("retry", value, request_id=request_id)
            else:
                data = await self.remote.submit(value, submission(options), request_id)
            status = TaskStatus.model_validate(data)
            self.task_ids.add(status.id)
            return status
        except (OSError, ValueError, httpx.HTTPError) as error:
            raise ToolError(f"Remote transcription failed: {error}") from error

    async def call(self, operation, task_id, *options):
        self.authorized(task_id)
        try:
            result = await self.remote.task(operation, task_id, options[-1] if options else "json")
            return result if isinstance(result, bytes) else json.dumps(result).encode()
        except (OSError, ValueError, httpx.HTTPError) as error:
            raise ToolError(f"Cannot read remote task: {error}") from error
