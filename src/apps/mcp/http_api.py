"""Loopback Streamable HTTP MCP and JSON access to the same authorized tools."""

from contextlib import asynccontextmanager, nullcontext
from hmac import compare_digest
from typing import Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    recording_id: str = Field(min_length=1, max_length=32)
    mode: Literal["qwen", "qwen-meeting", "native", "native-meeting"] | None = None
    language: Literal["zh", "en", "zh-en", "auto"] | None = None
    check_facts: bool = False

    def arguments(self):
        if self.mode is None:
            return dict(recording_id=self.recording_id, language=self.language, check_facts=self.check_facts)
        return dict(recording_id=self.recording_id, speakers=self.mode.endswith("-meeting"),
                    qwen=self.mode == "qwen", qwen_meeting=self.mode == "qwen-meeting",
                    language=self.language, check_facts=self.check_facts)


class BearerAuth:
    def __init__(self, app, token):
        self.app = app
        self.expected = ("Bearer " + token).encode("ascii")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = Headers(scope=scope)
            if not compare_digest(headers.get("authorization", "").encode("latin1"), self.expected):
                response = JSONResponse({"error": "Bearer token required"}, 401,
                                        headers={"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)
        await self.app(scope, receive, send)


def create_app(server, tasks, token, has_recordings):
    # The server owns the workers. A stateless MCP request ends before its ASR task does.
    mcp_app = server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app):
        async with tasks.lifespan(server) if tasks else nullcontext():
            async with server.session_manager.run():
                yield

    async def call(name, arguments, status=200):
        try:
            _, result = await server.call_tool(name, arguments)
        except ToolError as error:
            return JSONResponse({"error": str(error)}, 409)
        return JSONResponse(result, status, headers={"Cache-Control": "no-store"})

    async def submit(request):
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return JSONResponse({"error": "Expected application/json"}, 415)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 4096:
                return JSONResponse({"error": "Submission too large"}, 413)
            raw.extend(chunk)
        try:
            submission = Submission.model_validate_json(raw)
        except ValidationError:
            return JSONResponse({"error": "Expected recording_id and optional mode, language, check_facts"}, 400)
        if submission.recording_id not in tasks.recordings:
            return JSONResponse({"error": "Unknown recording_id"}, 404)
        return await call("submit_file_task", submission.arguments(), 202)

    def endpoint(tool, *, paged=False):
        async def handle(request):
            arguments = dict(request.path_params)
            if "task_id" in arguments and arguments["task_id"] not in tasks.task_ids:
                return JSONResponse({"error": "Unknown task_id"}, 404)
            if paged:
                try:
                    start = int(request.query_params.get("start", "0"))
                    if start < 0:
                        raise ValueError
                except ValueError:
                    return JSONResponse({"error": "Expected nonnegative start"}, 400)
                arguments.update(start=start, query=request.query_params.get("query"))
            return await call(tool, arguments)
        return handle

    routes = [
        Route("/v1/transcripts", endpoint("list_transcripts")),
        Route("/v1/transcripts/{document_id}", endpoint("read_transcript", paged=True)),
    ]
    if has_recordings:
        routes.append(Route("/v1/recordings", endpoint("list_recordings")))
    if tasks:
        if tasks.accepts_recordings:
            routes.append(Route("/v1/tasks", submit, methods=["POST"]))
        routes.extend([
            Route("/v1/tasks/{task_id}", endpoint("file_task_status")),
            Route("/v1/tasks/{task_id}/result", endpoint("read_file_task", paged=True)),
            Route("/v1/tasks/{task_id}/cancel", endpoint("cancel_file_task"), methods=["POST"]),
        ])
    routes.append(Mount("/", app=mcp_app))
    app = Starlette(routes=routes, lifespan=lifespan)
    app.add_middleware(BearerAuth, token=token)
    return app
