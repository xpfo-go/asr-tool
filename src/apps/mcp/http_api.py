"""Loopback Streamable HTTP MCP and JSON access to the same authorized tools."""

import base64
from contextlib import asynccontextmanager, nullcontext
from hmac import compare_digest
from typing import Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    recording_id: str = Field(min_length=1, max_length=32)
    mode: Literal["qwen", "qwen-meeting", "native", "native-meeting"] | None = None
    language: Literal["zh", "en", "zh-en", "auto"] | None = None
    no_speakers: bool = False
    prompt: str = Field(default="", max_length=1024)
    check_facts: bool = False
    check_speakers: bool = False

    def arguments(self):
        options = self.model_dump(exclude={"mode", "no_speakers"})
        if self.no_speakers:
            options["speakers"] = False
        if self.mode is not None:
            options.update(speakers=self.mode.endswith("-meeting"), qwen=self.mode == "qwen",
                           qwen_meeting=self.mode == "qwen-meeting")
        return options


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


def _submission_handler(call, tasks):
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
            message = "Expected recording_id and optional mode, language, check_facts, check_speakers"
            return JSONResponse({"error": message}, 400)
        if submission.no_speakers and submission.mode in ("native-meeting", "qwen-meeting"):
            return JSONResponse({"error": "Conflicting speaker options"}, 400)
        if submission.recording_id not in tasks.recordings:
            return JSONResponse({"error": "Unknown recording_id"}, 404)
        return await call("submit_file_task", dict(submission.arguments(),
                          request_id=request.headers.get("idempotency-key")), 202)
    return submit


def _endpoint(call, tasks, tool, *, paged=False):
    async def handle(request):
        arguments = dict(request.path_params)
        if "task_id" in arguments and arguments["task_id"] not in tasks.task_ids:
            return JSONResponse({"error": "Unknown task_id"}, 404)
        if tool == "retry_file_task":
            arguments["request_id"] = request.headers.get("idempotency-key")
            return await call(tool, arguments, 202)
        if tool == "read_file_task_subtitles":
            fmt = request.query_params.get("format", "srt")
            if (fmt not in ("vtt", "srt") or set(request.query_params) - {"format"}
                    or len(request.query_params.multi_items()) > 1):
                return JSONResponse({"error": "Expected srt or vtt"}, 400)
            arguments["format"] = fmt
        if tool in {"read_file_task_audio", "read_transcript_audio"}:
            query = request.query_params
            context = query.get("include_context", "false")
            try:
                if (not query.get("recording_id") or len(query) != len(query.multi_items())
                        or set(query) - {"recording_id", "paragraph_id", "include_context", "fact_index"}):
                    raise ValueError
                paragraph = int(query["paragraph_id"])
                fact = int(query["fact_index"]) if "fact_index" in query else None
                if (paragraph < 0 or context not in ("true", "false")
                        or (fact is not None and (fact < 0 or context == "true"))):
                    raise ValueError
                arguments.update(recording_id=query["recording_id"], paragraph_id=paragraph,
                                 include_context=context == "true", fact_index=fact)
            except (KeyError, ValueError):
                return JSONResponse({"error": "Invalid recording, paragraph or context options"}, 400)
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


def create_app(server, tasks, token, has_recordings, has_documents, *, protected=False):
    # The server owns the workers. A stateless MCP request ends before its ASR task does.
    mcp_app = server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app):
        async with tasks.lifespan(server) if tasks else nullcontext():
            async with server.session_manager.run():
                yield

    async def call(name, arguments, status=200):
        headers = {"Cache-Control": "no-store"}
        try:
            response = await server.call_tool(name, arguments)
            if name in {"read_file_task_audio", "read_transcript_audio"}:
                return Response(base64.b64decode(response[0].data, validate=True),
                                media_type="audio/wav", headers=headers)
            _, result = response
            if name == "read_file_task_subtitles":
                mime = "text/vtt" if result["format"] == "vtt" else "application/x-subrip"
                return Response(result["content"], media_type=mime, headers=headers)
        except ToolError as error:
            return JSONResponse({"error": str(error)}, 409, headers=headers)
        return JSONResponse(result, status, headers=headers)

    def endpoint(tool, *, paged=False):
        return _endpoint(call, tasks, tool, paged=paged)

    routes = [
        Route("/v1/transcripts", endpoint("list_transcripts")),
        Route("/v1/transcripts/{document_id}", endpoint("read_transcript", paged=True)),
    ]
    if has_recordings:
        routes.append(Route("/v1/recordings", endpoint("list_recordings")))
    if has_recordings and has_documents:
        routes.append(Route("/v1/transcripts/{document_id}/audio", endpoint("read_transcript_audio")))
    if tasks:
        from .remote_api import download_route, upload_routes
        if hasattr(tasks, "uploads"):
            routes.extend(upload_routes(tasks, server))
            routes.append(download_route(tasks))
        if tasks.accepts_recordings:
            routes.append(Route("/v1/tasks", _submission_handler(call, tasks), methods=["POST"]))
            routes.append(Route("/v1/tasks/{task_id}/audio", endpoint("read_file_task_audio")))
        routes.extend([
            Route("/v1/tasks/{task_id}", endpoint("file_task_status")),
            Route("/v1/tasks/{task_id}/result", endpoint("read_file_task", paged=True)),
            Route("/v1/tasks/{task_id}/retry", endpoint("retry_file_task"), methods=["POST"]),
            Route("/v1/tasks/{task_id}/subtitles", endpoint("read_file_task_subtitles")),
            Route("/v1/tasks/{task_id}/cancel", endpoint("cancel_file_task"), methods=["POST"]),
        ])
    if tasks and hasattr(tasks, "uploads"):
        from .api_schema import endpoints
        endpoints(routes, tasks, Submission, protected=protected or bool(token))
    routes.append(Mount("/", app=mcp_app))
    app = Starlette(routes=routes, lifespan=lifespan)
    if token:
        app.add_middleware(BearerAuth, token=token)
    return app
