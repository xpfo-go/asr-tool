"""HTTP endpoints for an upload-only service and complete transcript exports."""

import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path

from mcp.server.fastmcp.exceptions import ToolError
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartParser, MultiPartException
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .file_tasks import MEDIA, TaskStatus


def suffix(name):
    extension = Path(name).suffix.lower() if isinstance(name, str) else ""
    if extension not in MEDIA:
        raise HTTPException(400, "Expected a supported media extension.")
    return extension


def text_from(result):
    return result.get("text") or "\n".join(p["text"] for p in result["paragraphs"])


async def export(tasks, tid, fmt):
    if tid not in tasks.task_ids:
        raise HTTPException(404, "Unknown task.")
    try:
        if fmt in ("srt", "vtt"):
            data = await tasks.call("result", tid, "-f", fmt)
            return Response(data, media_type="text/vtt" if fmt == "vtt" else "application/x-subrip")
        if fmt not in ("json", "txt", "text", "openai", "verbose_json"):
            raise HTTPException(400, "Unsupported response format.")
        raw = await tasks.call("result", tid)
    except ToolError:
        raise HTTPException(409, "Task has no published result.") from None
    if fmt == "json":
        return Response(raw, media_type="application/json")
    result = json.loads(raw)
    text = text_from(result)
    if fmt in ("txt", "text"):
        return Response(text, media_type="text/plain")
    if fmt == "openai":
        return JSONResponse({"text": text})
    segments = [dict(id=p["id"], text=p["text"], start=p["start_ms"]/1000, end=p["end_ms"]/1000)
                for p in result["paragraphs"]]
    return JSONResponse(dict(task="transcribe", text=text, duration=result["duration"],
                             language=result.get("language") or result.get("settings", {}).get("language", "auto"),
                             segments=segments))


def download_route(tasks):
    async def download(request):
        fmt = request.query_params.get("format", "json")
        if fmt not in ("json", "txt", "srt", "vtt"):
            raise HTTPException(400, "Expected json, txt, srt or vtt.")
        return await export(tasks, request.path_params["task_id"], fmt)
    return Route("/v1/tasks/{task_id}/download", download)


@asynccontextmanager
async def multipart(request, limit):
    async def bounded():
        total = 0
        async for part in request.stream():
            total += len(part)
            if total > limit + 65536:
                raise MultiPartException("Request too large.")
            yield part
    if request.headers.get("content-type", "").split(";")[0] != "multipart/form-data":
        raise HTTPException(415, "Expected multipart/form-data.")
    try:
        form = await MultiPartParser(request.headers, bounded(), max_files=1, max_fields=10,
                                     max_part_size=4096).parse()
    except (MultiPartException, ValueError) as error:
        if str(error) == "Request too large.":
            raise HTTPException(413, str(error)) from None
        raise HTTPException(400, "Invalid multipart body.") from None

    try:
        yield form
    finally:
        await form.close()


async def receive_form(request, tasks):
    uploads = tasks.uploads
    async with multipart(request, uploads.limits.file_bytes) as form:
        allowed = {"file", "model", "language", "response_format", "prompt", "temperature"}
        file = form.get("file")
        if (set(form) - allowed or not isinstance(file, UploadFile)
                or len(form) != len(form.multi_items()) or form.get("temperature", "0") not in ("0", "0.0")):
            raise HTTPException(400, "Expected a single file and supported transcription options.")
        model = form.get("model", "auto")
        fmt = form.get("response_format", "json")
        if model not in ("auto", "whisper-1", "whisper", "qwen") or fmt not in (
                "text", "json", "verbose_json", "srt", "vtt"):
            raise HTTPException(400, "Unsupported model or response format.")
        if (form.get("language") not in (None, "zh", "en", "auto", "zh-en")
                or len(form.get("prompt", "")) > 1024):
            raise HTTPException(400, "Invalid language or prompt.")
        options = dict(prompt=form.get("prompt", ""), language=form.get("language"), speakers=False)
        if model != "auto":
            options["qwen"] = model == "qwen"
        key = uploads.create(file.size, suffix=suffix(file.filename))

        async def blocks():
            while block := await file.read(1024**2):
                yield block
        try:
            await uploads.append(key, 0, blocks())
        except BaseException:
            uploads.remove(key)
            raise
        return key, options, fmt


def upload_routes(tasks, server):
    uploads = tasks.uploads
    forms = asyncio.Semaphore(2)

    async def create(request):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > 4096:
                raise HTTPException(413, "Upload metadata too large.")
            data.extend(chunk)
        try:
            item = json.loads(data)
            if not isinstance(item, dict) or set(item) - {"size", "sha256", "name"}:
                raise ValueError
            key = uploads.create(item["size"], item.get("sha256"), suffix(item["name"]))
        except (ValueError, KeyError):
            raise HTTPException(400, "Expected name, size and optional sha256.") from None
        return JSONResponse(uploads.status(key), 201)

    async def upload(request):
        key = request.path_params["key"]
        if request.method == "DELETE":
            tasks.discard(key)
            return Response(status_code=204)
        if request.method == "PATCH":
            try:
                offset = int(request.headers["upload-offset"])
            except (KeyError, ValueError):
                raise HTTPException(400, "Expected Upload-Offset.") from None
            return JSONResponse(await uploads.append(key, offset, request.stream()))
        return JSONResponse(uploads.status(key))

    async def transcribe(request):
        async with forms:
            key, options, fmt = await receive_form(request, tasks)
        try:
            _, task = await server.call_tool("submit_file_task", dict(recording_id=key, **options))
        except ToolError as error:
            tasks.discard(key)
            raise HTTPException(400, str(error)) from None
        tid = task["id"]
        if worker := tasks.pending.get(tid):
            await asyncio.shield(asyncio.gather(worker, return_exceptions=True))
        job = tasks.jobs.get(tid)
        if not job:
            raise HTTPException(410, "Recording removed.")
        if job["state"] != "succeeded":
            error = {"message": job.get("error_code") or job["state"], "task_id": tid}
            if job.get("reason"):
                error.update(reason=job["reason"], hint=job["hint"])
            return JSONResponse(dict(error=error), 422,
                                headers={"X-Task-Id": tid, "X-Recording-Id": key})
        response = await export(tasks, tid, "openai" if fmt == "json" else fmt)
        response.headers["X-Task-Id"] = tid
        response.headers["X-Recording-Id"] = key
        return response

    async def listing(request):
        rows = [TaskStatus.model_validate(job).model_dump(exclude_none=True)
                for job in reversed(list(tasks.jobs.values()))]
        return JSONResponse({"tasks": rows})

    async def limits(request):
        return JSONResponse(vars(uploads.limits))

    return [Route("/v1/limits", limits), Route("/v1/uploads", create, methods=["POST"]),
            Route("/v1/uploads/{key}", upload, methods=["GET", "PATCH", "DELETE"]),
            Route("/v1/tasks", listing),
            Route("/v1/audio/transcriptions", transcribe, methods=["POST"])]
