# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.26.0"]
# ///

import argparse
import asyncio
import base64
from contextlib import suppress
import hashlib
import math
import os
from pathlib import Path
import signal
import sys
import tempfile
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import AudioContent, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from file_tasks import FileTasks, TASK_ID, TaskStatus


PAGE_SIZE = 20
EXTRACT_PARAGRAPH = Path(__file__).resolve().parents[2] / "scripts" / "extract-paragraph.py"


class Recording(BaseModel):
    model_config = ConfigDict(strict=True)

    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    file_name: str | None = None

    @model_validator(mode="after")
    def validate_file_name(self):
        name = self.file_name
        if name is not None and (name in ("", ".", "..") or "/" in name or "\0" in name):
            raise ValueError("Expected a recording basename")
        return self


class Paragraph(BaseModel):
    model_config = ConfigDict(strict=True)

    id: int
    start_ms: int
    end_ms: int
    speaker: str | None = None
    overlap: bool
    timing: Literal["estimated", "approximate"]
    text: str


class Transcript(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)

    duration: Annotated[float, Field(ge=0)]
    speakers_available: bool = False
    correction_fallback: bool = False
    source: Recording | None = None
    paragraphs: list[Paragraph]

    @model_validator(mode="after")
    def validate_paragraphs(self):
        duration_ms = self.duration * 1000
        if not math.isfinite(duration_ms):
            raise ValueError("Invalid transcript duration")
        limit = math.floor(duration_ms + 0.5)
        for index, paragraph in enumerate(self.paragraphs):
            if (paragraph.id != index or not 0 <= paragraph.start_ms <= paragraph.end_ms <= limit
                    or not paragraph.text.strip()):
                raise ValueError(f"Invalid paragraph at index {index}")
        return self


class TranscriptEntry(BaseModel):
    document_id: str
    name: str
    duration: float
    paragraph_count: int


class TranscriptListing(BaseModel):
    transcripts: list[TranscriptEntry]


class RecordingEntry(BaseModel):
    recording_id: str
    name: str


class RecordingListing(BaseModel):
    recordings: list[RecordingEntry]


class TranscriptPage(BaseModel):
    document_id: str
    source: Recording | None
    speakers_available: bool
    correction_fallback: bool
    paragraphs: list[Paragraph]
    next_paragraph: int | None


class SubtitleDocument(BaseModel):
    format: Literal["srt", "vtt"]
    content: str


def transcript_page(document_id: str, transcript: Transcript, start: int) -> TranscriptPage:
    if not 0 <= start < max(1, len(transcript.paragraphs)):
        raise ToolError("start must be an existing paragraph ID, or 0 for an empty transcript.")
    end = start + PAGE_SIZE
    return TranscriptPage(document_id=document_id, source=transcript.source,
                          speakers_available=transcript.speakers_available,
                          correction_fallback=transcript.correction_fallback,
                          paragraphs=transcript.paragraphs[start:end],
                          next_paragraph=end if end < len(transcript.paragraphs) else None)

async def paragraph_audio(raw: bytes, recording: Path, paragraph_id: int) -> AudioContent:
    with tempfile.TemporaryDirectory(prefix="asr-paragraph-") as directory:
        work = Path(directory)
        transcript, excerpt = work / "transcript.json", work / "excerpt.wav"
        transcript.write_bytes(raw)
        worker = await asyncio.create_subprocess_exec(
            sys.executable, EXTRACT_PARAGRAPH, transcript, recording, str(paragraph_id), excerpt,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE, start_new_session=True,
        )
        try:
            _, error = await asyncio.wait_for(worker.communicate(), timeout=60)
        except asyncio.TimeoutError as timeout:
            raise ToolError("Excerpt extraction timed out.") from timeout
        finally:
            if worker.returncode is None:
                # The extractor may be waiting on FFmpeg or FFprobe.
                with suppress(ProcessLookupError):
                    os.killpg(worker.pid, signal.SIGKILL)
                await worker.wait()
        if worker.returncode:
            diagnostic = error.decode(errors="replace").strip().removeprefix("extract-paragraph: ")
            raise ToolError(diagnostic or "Could not extract the paragraph.")
        return AudioContent(type="audio", mimeType="audio/wav",
                            data=base64.b64encode(excerpt.read_bytes()).decode("ascii"))


def add_task_tools(server: FastMCP, tasks: FileTasks, read_only: ToolAnnotations,
                   correction_helper: Path | None):
    write_local = ToolAnnotations(readOnlyHint=False, openWorldHint=False)
    if tasks.recordings:
        @server.tool(annotations=read_only)
        def list_recordings() -> RecordingListing:
            """List explicitly authorized source recordings available for a new file task."""
            return RecordingListing(recordings=[RecordingEntry(recording_id=key, name=path.name)
                                                for key, path in tasks.recordings.items()])

        @server.tool(annotations=write_local)
        async def submit_file_task(
            recording_id: str, speakers: bool = True, prompt: str = "", language: str = "auto"
        ) -> TaskStatus:
            """Start transcription. Supply terminology or a known language code such as en or zh when needed."""
            path = tasks.recording(recording_id)
            options = ["-p", prompt] if prompt else []
            if not speakers:
                options.append("--no-speakers")
            if language != "auto":
                options.extend(["-l", language])
            return await tasks.start("run", str(path), *options)

        @server.tool(annotations=read_only, structured_output=False)
        async def read_file_task_audio(task_id: str, recording_id: str, paragraph_id: int) -> list[AudioContent]:
            """Read the verified original audio for one paragraph of a completed task."""
            recording = tasks.recording(recording_id)
            transcript = await tasks.call("result", task_id)
            return [await paragraph_audio(transcript, recording, paragraph_id)]

    @server.tool(annotations=read_only)
    async def file_task_status(task_id: str) -> TaskStatus:
        """Check the current state of an authorized file task."""
        return tasks.status(await tasks.call("status", task_id))

    @server.tool(annotations=write_local)
    async def cancel_file_task(task_id: str) -> TaskStatus:
        """Cancel an authorized file task. Published results stay available."""
        return tasks.status(await tasks.call("cancel", task_id))

    @server.tool(annotations=write_local)
    async def retry_file_task(task_id: str) -> TaskStatus:
        """Retry an authorized terminal or abandoned queued task and return the new ID."""
        tasks.authorized(task_id)
        return await tasks.start("retry", task_id)

    @server.tool(annotations=read_only)
    async def read_file_task(task_id: str, start: int = 0) -> TranscriptPage:
        """Read a published result and its source references, up to 20 paragraphs per call."""
        raw = await tasks.call("result", task_id)
        try:
            transcript = Transcript.model_validate_json(raw)
        except ValidationError as error:
            raise ToolError("The native task result is not a readable transcript.") from error
        return transcript_page(hashlib.sha256(raw).hexdigest(), transcript, start)

    @server.tool(annotations=read_only)
    async def read_file_task_subtitles(task_id: str, format: Literal["srt", "vtt"] = "srt") -> SubtitleDocument:
        """Read SRT or WebVTT subtitles from an authorized completed task."""
        raw = await tasks.call("result", task_id, "-f", format)
        return SubtitleDocument(format=format, content=raw.decode("utf-8"))

    if correction_helper:
        @server.tool(annotations=read_only)
        async def correct_file_task(task_id: str) -> Transcript:
            """Return a separate draft with optional local text correction. Use read_file_task for the raw result."""
            raw = await tasks.call("result", task_id)
            process = await asyncio.create_subprocess_exec(
                correction_helper, "--correct-transcript", stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                output, _ = await asyncio.wait_for(process.communicate(raw), timeout=120)
            except asyncio.TimeoutError as error:
                raise ToolError("Local correction timed out. The original is available via read_file_task.") from error
            finally:
                if process.returncode is None:
                    with suppress(ProcessLookupError):
                        process.kill()
                    await process.wait()
            if process.returncode:
                raise ToolError("Local correction failed. The original is available via read_file_task.")
            try:
                return Transcript.model_validate_json(output)
            except ValidationError as error:
                raise ToolError("Local correction returned an invalid transcript.") from error


def main():
    parser = argparse.ArgumentParser(description="Share authorized ASR transcripts and file tasks over MCP stdio.")
    parser.add_argument("transcript", type=Path, nargs="*", help="CLI JSON or desktop .asr.json")
    parser.add_argument("--asr", type=Path, help="path to the macOS asr-tool executable for tasks")
    parser.add_argument("--audio", type=Path, action="append", default=[], help="authorize a recording for submission")
    parser.add_argument("--task", action="append", default=[], help="authorize an existing task and its retries")
    parser.add_argument("--correction-helper", type=Path, help="path to the macOS ASRDictation executable for local correction")
    args = parser.parse_args()
    if not (args.transcript or args.audio or args.task):
        parser.error("Supply a transcript, authorized recording, or task ID.")
    tasks = None
    if args.audio or args.task:
        if not args.asr or not args.asr.is_file() or not os.access(args.asr, os.X_OK):
            parser.error("Task tools require --asr with a macOS asr-tool executable.")
        if not all(path.is_file() for path in args.audio):
            parser.error("--audio requires a regular local file.")
        if not all(TASK_ID.fullmatch(task_id) for task_id in args.task):
            parser.error("--task requires a native file task ID.")
        tasks = FileTasks(args.asr.resolve(), list(dict.fromkeys(path.resolve() for path in args.audio)), args.task)
    correction_helper = args.correction_helper
    if correction_helper is not None:
        if tasks is None or not correction_helper.is_file() or not os.access(correction_helper, os.X_OK):
            parser.error("--correction-helper requires file tasks and an executable ASRDictation binary.")
        correction_helper = correction_helper.resolve()
    documents: dict[str, tuple[TranscriptEntry, Transcript]] = {}
    for path in args.transcript:
        try:
            if not path.is_file():
                parser.error(f"Expected a regular transcript file: {path}")
            raw = path.read_bytes()
        except OSError as error:
            parser.error(f"Cannot read transcript: {error}")
        try:
            transcript = Transcript.model_validate_json(raw)
        except ValidationError:
            parser.error(f"Invalid transcript: {path}. Supply current CLI JSON or desktop .asr.json.")
        document_id = hashlib.sha256(raw).hexdigest()
        documents.setdefault(document_id, (
            TranscriptEntry(document_id=document_id, name=path.name, duration=transcript.duration,
                            paragraph_count=len(transcript.paragraphs)), transcript,
        ))

    server = FastMCP("asr-tool", lifespan=tasks.lifespan if tasks else None)
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    @server.tool(annotations=read_only)
    def list_transcripts() -> TranscriptListing:
        """List authorized transcript snapshots and their document IDs."""
        return TranscriptListing(transcripts=[entry for entry, _ in documents.values()])

    @server.tool(annotations=read_only)
    def read_transcript(document_id: str, start: int = 0) -> TranscriptPage:
        """Read up to 20 paragraphs from a document ID, starting at the specified paragraph ID.

        A reference consists of the document ID, paragraph ID, millisecond interval and source SHA-256.
        A missing source or a zero-length interval cannot be used for audio playback.
        Continue with next_paragraph when it is present.
        """
        if document_id not in documents:
            raise ToolError("Unknown transcript. Use list_transcripts for authorized document IDs.")
        _, transcript = documents[document_id]
        return transcript_page(document_id, transcript, start)

    if tasks:
        add_task_tools(server, tasks, read_only, correction_helper)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
