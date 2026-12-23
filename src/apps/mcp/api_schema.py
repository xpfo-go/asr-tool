"""OpenAPI description of the upload service, including its authentication mode."""
from starlette.responses import JSONResponse


def schema(routes, submission, *, protected=True):
    paths = {}
    for route in routes:
        if not route.path.startswith("/v1/"):
            continue
        methods = paths.setdefault(route.path, {})
        for method in sorted(route.methods - {"HEAD"}):
            parameters = [dict(name=key, required=True, schema={"type": "string"}, **{"in": "path"})
                          for key in route.param_convertors]
            entry = {"parameters": parameters, "responses": {
                "2XX": {"description": "Success"},
                "401": {"description": "Missing or invalid bearer token"},
                "4XX": {"description": "Invalid request or unavailable recording"}}}
            if not protected:
                del entry["responses"]["401"]
            methods[method.lower()] = entry
            if method == "POST" and route.path == "/v1/audio/transcriptions":
                props = {"file": {"type": "string", "format": "binary"},
                         "model": {"enum": ["auto", "whisper", "whisper-1", "qwen"]},
                         "language": {"enum": ["auto", "zh", "en", "zh-en"]},
                         "response_format": {"enum": ["json", "verbose_json", "text", "srt", "vtt"]},
                         "prompt": {"type": "string", "maxLength": 1024}, "temperature": {"enum": [0]}}
                body = {"type": "object", "required": ["file"], "properties": props}
                entry["requestBody"] = content(body, "multipart/form-data")
                entry["responses"]["2XX"].update(
                    headers={key: {"schema": {"type": "string"}} for key in ("X-Task-Id", "X-Recording-Id")},
                    content={kind: {"schema": {"type": "object" if kind == "application/json" else "string"}}
                             for kind in ("application/json", "text/plain", "text/vtt", "application/x-subrip")})
            elif method == "POST" and route.path == "/v1/tasks":
                entry["requestBody"] = content(submission.model_json_schema())
                parameters.append({"in": "header", "name": "Idempotency-Key", "schema": {"type": "string"}})
            elif method == "POST" and route.path == "/v1/uploads":
                entry["requestBody"] = content({"type": "object", "required": ["name", "size"], "properties": {
                    "name": {"type": "string"}, "size": {"type": "integer"}, "sha256": {"type": "string"}}})
            elif method == "PATCH":
                parameters.append({"in": "header", "name": "Upload-Offset", "required": True,
                                   "schema": {"type": "integer"}})
                entry["requestBody"] = content({"type": "string", "format": "binary"}, "application/octet-stream")
            elif route.path.endswith("/retry"):
                parameters.append({"in": "header", "name": "Idempotency-Key", "schema": {"type": "string"}})
            elif route.path.endswith("/subtitles"):
                parameters.append({"in": "query", "name": "format", "schema": {"enum": ["srt", "vtt"]}})
            elif route.path.endswith(("/result", "/{document_id}")):
                parameters.extend([{"in": "query", "name": "start", "schema": {"type": "integer", "minimum": 0}},
                                   {"in": "query", "name": "query", "schema": {"type": "string"}}])
            elif route.path.endswith("/download"):
                parameters.append({"in": "query", "name": "format", "schema": {"enum": ["txt", "vtt", "srt", "json"]}})
            elif route.path.endswith("/audio"):
                for name, kind in (("recording_id", "string"), ("paragraph_id", "integer"),
                                   ("include_context", "boolean"), ("fact_index", "integer")):
                    parameters.append({"in": "query", "name": name, "schema": {"type": kind},
                                       "required": name in ("recording_id", "paragraph_id")})
    spec = {"openapi": "3.1.0", "info": {"title": "asr-tool HTTP", "version": "1.0.0"}, "paths": paths}
    if protected:
        spec["security"] = [{"bearer": []}]
        spec["components"] = {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}}
    return spec


def content(body, media="application/json"):
    return {"required": True, "content": {media: {"schema": body}}}


def endpoints(routes, tasks, submission, *, protected):
    from starlette.routing import Route

    async def health(_):
        return JSONResponse(dict(status="ok", busy=tasks.slot.locked(), pending=len(tasks.pending),
                                 warm=bool(tasks.session and tasks.session.ready)))

    async def openapi(_):
        return JSONResponse(schema(routes, submission, protected=protected))

    routes += [Route("/v1/health", health), Route("/openapi.json", openapi)]
