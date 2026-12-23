import argparse
import asyncio
from contextlib import suppress
import hashlib
from itertools import islice
import math
import os
from pathlib import Path
import plistlib
from typing import Annotated, Literal
from xml.parsers.expat import ExpatError

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import AudioContent, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from domains.transcripts.search import search_paragraphs, search_text
from .playback import ParagraphPlayback, fingerprint
from .file_tasks import FileTasks, TASK_ID, TaskStatus, authorized_recording


PAGE_SIZE = 20
QwenLanguageMode = Literal["auto", "zh", "en", "zh-en"]


class Recording(BaseModel):
    model_config = ConfigDict(strict=True)

    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    file_name: str | None = None
    audio_start_ms: int | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def validate_file_name(self):
        name = self.file_name
        if name is not None and (name in ("", ".", "..") or "/" in name or "\0" in name):
            raise ValueError("Expected a recording basename")
        return self


class FactClip(BaseModel):
    model_config = ConfigDict(strict=True)
    start_ms: int
    end_ms: int


class FactCheck(BaseModel):
    kinds: list[Literal["number", "negation", "language"]]
    primary: str
    alternate: str
    compared_document_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$",
                                             exclude_if=lambda v: v is None)
    clip: FactClip | None = Field(default=None, exclude_if=lambda v: v is None)


class SpeakerCheck(BaseModel):
    model_config = ConfigDict(strict=True)
    start_ms: int
    end_ms: int
    candidate: str = Field(pattern=r"^speaker_[1-9][0-9]*$",
                           description="Unverified listening cue. Never use as attribution.")


class Paragraph(BaseModel):
    model_config = ConfigDict(strict=True)

    id: int
    start_ms: int
    end_ms: int
    speaker: str | None = None
    speaker_hint: str | None = Field(default=None, pattern=r"^speaker_[1-9][0-9]*$",
                                     description="Unverified playback cue only. Never use as attribution.",
                                     exclude_if=lambda v: v is None)
    overlap: bool
    timing: Literal["estimated", "approximate"]
    text: str
    speaker_checks: list[SpeakerCheck] | None = Field(default=None, exclude_if=lambda v: v is None)
    fact_checks: list[FactCheck] | None = Field(default=None, exclude_if=lambda v: v is None)


class WindowText(BaseModel):
    text: str


class OriginalWindow(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    start: float
    end: float
    result: WindowText


class LanguageCheck(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)
    start: float
    end: float
    replaced: bool
    original: OriginalWindow | None = None


class LanguageReplacement(BaseModel):
    start_ms: int
    end_ms: int
    paragraph_ids: list[int]
    previous_text: str = Field(description="Unverified auto draft for the entire window. Never cite as a paragraph.")


class Transcript(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)

    duration: Annotated[float, Field(ge=0)]
    # Non-Qwen and older archives may use other shapes. Never forward raw
    # decoder metadata, which may contain prompts and local paths.
    model: object = Field(default=None, exclude=True)
    decoding_settings: object = Field(default=None, exclude=True)
    speakers_available: bool = False
    correction_fallback: bool = False
    warnings: list[str] = Field(default_factory=list)
    fact_review: dict[str, str | int] | None = None
    speaker_check_model: str | None = Field(default=None, exclude_if=lambda value: value is None)
    language_checks: list[LanguageCheck] = Field(default_factory=list)
    source: Recording | None = None
    paragraphs: list[Paragraph]

    @model_validator(mode="after")
    def validate_paragraphs(self):
        duration_ms = self.duration * 1000
        if not math.isfinite(duration_ms):
            raise ValueError("Invalid transcript duration")
        limit = math.floor(duration_ms + 0.5)
        offset = (self.source.audio_start_ms or 0) if self.source else 0
        previous_end = offset / 1000
        for check in self.language_checks:
            if not previous_end <= check.start < check.end <= self.duration:
                raise ValueError("Invalid language check interval")
            original = check.original
            if check.replaced and (not original or original.start != check.start
                                   or original.end != check.end or not original.result.text.strip()):
                raise ValueError("Missing or mismatched original language window")
            previous_end = check.end
        for index, paragraph in enumerate(self.paragraphs):
            if (paragraph.id != index or not offset <= paragraph.start_ms <= paragraph.end_ms <= limit
                    or not paragraph.text.strip()):
                raise ValueError(f"Invalid paragraph at index {index}")
            if paragraph.speaker_hint is not None and (not paragraph.overlap or paragraph.speaker is not None):
                raise ValueError(f"Invalid overlap hint at index {index}")
            previous = paragraph.start_ms
            for cue in paragraph.speaker_checks or []:
                if (paragraph.overlap or cue.candidate == paragraph.speaker
                        or not previous <= cue.start_ms < cue.end_ms <= paragraph.end_ms):
                    raise ValueError(f"Invalid speaker check at index {index}")
                previous = cue.end_ms
            for check in paragraph.fact_checks or []:
                clip = check.clip
                if clip and not (offset <= clip.start_ms < clip.end_ms <= limit
                                 and clip.end_ms - clip.start_ms <= 20000
                                 and clip.start_ms < paragraph.end_ms and clip.end_ms > paragraph.start_ms):
                    raise ValueError(f"Invalid fact clip at index {index}")
        return self

    def qwen_language_mode(self) -> QwenLanguageMode | None:
        settings = self.decoding_settings
        if not (isinstance(self.model, str) and isinstance(settings, dict) and (
                (self.model.startswith("mlx-community/Qwen3-ASR-") and settings.get("backend") == "mlx") or
                (self.model.startswith("Qwen/Qwen3-ASR-") and settings.get("backend") == "transformers"))):
            return None
        language = settings.get("language")
        if isinstance(language, str):
            return {"Chinese": "zh", "English": "en", "auto": "auto", "zh-en": "zh-en"}.get(language)
        return None

    def replacements_for(self, visible: list[Paragraph]) -> list[LanguageReplacement]:
        # A replacement applies to a decoding window, not individual words or speakers.
        replacements = []
        for check in self.language_checks:
            if not check.replaced:
                continue
            left, right = (math.floor(t * 1000 + 0.5) for t in (check.start, check.end))
            if not any(max(p.start_ms, left) < min(p.end_ms, right) for p in visible):
                continue
            ids = [p.id for p in self.paragraphs if max(p.start_ms, left) < min(p.end_ms, right)]
            replacements.append(LanguageReplacement(start_ms=left, end_ms=right, paragraph_ids=ids,
                                                    previous_text=check.original.result.text))
        return replacements


def partial_tails(windows, playback):
    """Keep the original recording clock and discard the optional token index after loading."""
    if not isinstance(windows, list) or not isinstance(playback, dict) or playback.get("status") != "available":
        return {}
    entries = playback.get("windows")
    if not isinstance(entries, list) or len(entries) != len(windows):
        return {}
    tails = {}
    for i, (window, entry) in enumerate(zip(windows, entries)):
        if not isinstance(window, dict) or not isinstance(entry, dict):
            continue
        if entry.get("status") != "partial" or type(entry.get("window")) is not int or entry["window"] != i:
            continue
        end = window.get("end")
        suffix = entry.get("untimed_suffix")
        if type(end) in (float, int) and 0 < end < 2**53 and isinstance(suffix, str):
            tails[math.floor(end * 1000 + 0.5)] = "".join(c for c in suffix.lower() if c.isalnum())
    return tails


class IndexedTranscript(Transcript):
    tails: dict[int, str] = Field(exclude=True)

    @model_validator(mode="before")
    @classmethod
    def extract_tails(cls, data):
        if isinstance(data, dict):
            return dict(data, tails=partial_tails(data.get("windows"), data.get("playback")))
        return data

    def partial_timing_ids(self):
        return [p.id for p in self.paragraphs
                if p.end_ms > p.start_ms and (suffix := self.tails.get(p.end_ms))
                and "".join(c for c in p.text.lower() if c.isalnum()).endswith(suffix)]


class CorrectedTranscript(Transcript):
    original_document_id: str = Field(
        description="SHA-256 of the raw task JSON. Append # and the paragraph ID to locate the "
                    "original on Mac. Verify quotes in read_file_task before citing.")
    changed_paragraph_ids: list[int] = Field(
        description="Paragraphs whose delivered text differs from the raw task, including punctuation. "
                    "Unchanged text alone does not indicate a failed correction.")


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
    sha256: str | None = Field(default=None, exclude_if=lambda value: value is None)
    fingerprint_unavailable: bool = Field(default=False, exclude_if=lambda value: not value)


class RecordingListing(BaseModel):
    recordings: list[RecordingEntry]


class TranscriptPage(BaseModel):
    document_id: str = Field(description="SHA-256 of this JSON snapshot. For Mac desktop navigation, "
                                        "append # and the paragraph id, e.g. <document_id>#0. "
                                        "Requires the byte-identical JSON. Keep time and source in citations.")
    source: Recording | None
    qwen_language_mode: QwenLanguageMode | None = Field(
        default=None, exclude_if=lambda value: value is None,
        description="Recorded Qwen decoder setting, not detected speech. Auto can render Mandarin as English, "
                    "zh can render long English passages as Mandarin. Verify language switches against audio.")
    speakers_available: bool
    correction_fallback: bool
    warnings: list[str]
    fact_review: dict[str, str | int] | None
    fact_paragraph_ids: list[int]
    overlap_paragraph_ids: list[int]
    speaker_check_model: str | None = Field(default=None, exclude_if=lambda value: value is None)
    speaker_check_paragraph_ids: list[int] = Field(
        default_factory=list, exclude_if=lambda ids: not ids,
        description="All paragraphs with disputed or missing speaker assignments to verify against audio.")
    partial_timing_paragraph_ids: list[int] = Field(
        default_factory=list, exclude_if=lambda ids: not ids,
        description="Across all pages, paragraphs ending in an untimed word. Listen with include_context=true. "
                    "This is a timing limitation, not a diagnosis of incorrect text.")
    language_replacements: list[LanguageReplacement] = Field(default_factory=list, exclude_if=lambda rows: not rows)
    paragraphs: list[Paragraph]
    next_paragraph: int | None
    continuations: list[Paragraph] = Field(
        default_factory=list, exclude_if=lambda items: not items,
        description="Possible query continuation from ID minus one. Verify both clips and speakers separately.")


class SubtitleDocument(BaseModel):
    format: Literal["srt", "vtt"]
    content: str


def transcript_page(document_id: str, transcript: IndexedTranscript, start: int,
                    query: str | None = None) -> TranscriptPage:
    if not 0 <= start < max(1, len(transcript.paragraphs)):
        raise ToolError("start must be an existing paragraph ID, or 0 for an empty transcript.")
    if query is None:
        rows = ((p, None) for p in islice(transcript.paragraphs, start, None))
    else:
        needle = search_text(query)
        if not needle:
            raise ToolError("query must contain non-whitespace text.")
        rows = search_paragraphs(transcript.paragraphs, start, needle)
    # A cursor always names the next actual paragraph, even for sparse matches.
    page = list(islice(rows, PAGE_SIZE))
    following = next(rows, None)
    visible = [p for p, _ in page]
    continuations = [q for _, q in page if q]
    return TranscriptPage(document_id=document_id, source=transcript.source,
                          qwen_language_mode=transcript.qwen_language_mode(),
                          speakers_available=transcript.speakers_available,
                          correction_fallback=transcript.correction_fallback, warnings=transcript.warnings,
                          fact_review=transcript.fact_review,
                          fact_paragraph_ids=[p.id for p in transcript.paragraphs if p.fact_checks],
                          overlap_paragraph_ids=[p.id for p in transcript.paragraphs if p.overlap],
                          speaker_check_model=transcript.speaker_check_model,
                          speaker_check_paragraph_ids=[p.id for p in transcript.paragraphs if p.speaker_checks],
                          partial_timing_paragraph_ids=transcript.partial_timing_ids(),
                          language_replacements=transcript.replacements_for(visible + continuations),
                          paragraphs=visible, continuations=continuations,
                          next_paragraph=following[0].id if following else None)


def _add_submission_tool(server, tasks, write_local):
    @server.tool(annotations=write_local)
    async def submit_file_task(
        recording_id: str, *, speakers: bool | None = None, prompt: str = "", language: str | None = None,
        qwen: bool | None = None, qwen_meeting: bool = False, check_facts: bool = False,
        check_speakers: bool = False, request_id: str | None = None, reuse: bool = False
    ) -> TaskStatus:
        """Pass recording_id to use the host default. Qwen drafts omit speaker labels.
        Set reuse=true to prefer an authorized matching local transcript.
        Reuse request_id for the same submission after a lost response in this session.
        Use qwen=true for Qwen on macOS, Windows or Linux.
        Use qwen_meeting=true for Qwen speaker labels on Apple Silicon.
        A prompt, speakers=true alone or qwen=false selects Whisper (speakers on by default).
        Explicit Qwen modes require an empty prompt and support auto/zh/en.
        If a Qwen task omits language, it defaults to zh for Mandarin-led office recordings.
        Pass language=auto explicitly for English-led or unknown speech. Auto can translate Mandarin
        in mixed audio. Avoid zh for long English turns.
        With qwen only, zh-en checks English windows for lost Mandarin (slower, experimental).
        On Apple Silicon, optional check_facts adds a second local ASR for number, unit, limit, negation and
        Chinese/English phrase disagreements.
        Optional check_speakers adds a full MOSS review for Chinese Qwen meetings only.
        Treat speaker_checks as unverified listening cues. Check warnings for skipped stages.
        Review flagged paragraphs against audio. Neither version is verified.
        Check speakers_available and verify uncertain claims against paragraph audio.
        """
        path = tasks.recording(recording_id)
        options = ["-p", prompt] if prompt else []
        if qwen_meeting:
            if qwen or speakers is False or prompt or language not in (None, "auto", "en", "zh"):
                raise ToolError("Qwen meeting requires speakers, no prompt and auto, zh or en.")
            options.append("--qwen-meeting")
        elif qwen:
            if speakers or prompt or language not in (None, "auto", "en", "zh", "zh-en"):
                raise ToolError("Qwen requires no speakers, an empty prompt and auto, zh, en or zh-en.")
            options.append("--qwen")
        elif qwen is False or speakers is True:
            options.append("--whisper")
        if check_facts:
            if "--whisper" in options or prompt:
                raise ToolError("check_facts requires a Qwen file task.")
            options.append("--check-facts")
        if check_speakers:
            if not qwen_meeting or language not in (None, "zh"):
                raise ToolError("check_speakers requires qwen_meeting with language zh.")
            options.append("--check-speakers")
        if speakers is False:
            options.append("--no-speakers")
        if language is not None:
            options.extend(["-l", language])
        if reuse:
            if type(tasks) is not FileTasks:
                raise ToolError("Transcript reuse requires local MCP.")
            if request_id is not None:
                raise ToolError("Choose reuse or request_id, not both.")
            if existing := await tasks.reuse(path, options):
                return existing
        return await tasks.start("run", str(path), *options, request_id=request_id)


def _add_task_audio(server, tasks, read_only, playback):
    @server.tool(annotations=read_only, structured_output=False)
    async def read_file_task_audio(task_id: str, recording_id: str, paragraph_id: int,
                                   include_context: bool = False, fact_index: int | None = None) -> list[AudioContent]:
        """Read verified paragraph audio. Optionally include up to 1.5 s on each side
        for listening only. Or pass a zero-based fact_index within this paragraph's
        fact_checks when the item has a clip. It already includes context and may
        contain other voices. Omit fact_index to hear the entire paragraph.
        """
        recording = tasks.recording(recording_id)
        transcript = await tasks.call("result", task_id)
        return [await playback.read(transcript, recording, paragraph_id, include_context, fact_index)]


def _add_correction_tool(server, tasks, read_only, correction_helper):
    @server.tool(annotations=read_only)
    async def correct_file_task(task_id: str) -> CorrectedTranscript:
        """Return a separate draft with optional local text correction. Use read_file_task for the raw result."""
        raw = await tasks.call("result", task_id)
        try:
            original = Transcript.model_validate_json(raw)
        except ValidationError as error:
            raise ToolError("The native task result is not a readable transcript.") from error
        if original.source is None:
            raise ToolError("Missing recording fingerprint. Use read_file_task for the original.")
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
            draft = Transcript.model_validate_json(output)
        except ValidationError as error:
            raise ToolError("Invalid correction. Use read_file_task for the original.") from error
        # The helper may edit text, never the source, attribution, playback or review evidence.
        editable = {"correction_fallback": True, "paragraphs": {"__all__": {"text"}}}
        if original.model_dump(exclude=editable) != draft.model_dump(exclude=editable):
            raise ToolError("Correction changed transcript metadata. Use read_file_task for the original.")
        changed = [p.id for p, q in zip(original.paragraphs, draft.paragraphs, strict=True)
                   if p.text != q.text]
        return CorrectedTranscript(**draft.model_dump(), original_document_id=hashlib.sha256(raw).hexdigest(),
                                   changed_paragraph_ids=changed)


def add_task_tools(server: FastMCP, tasks: FileTasks, read_only: ToolAnnotations,
                   correction_helper: Path | None, playback: ParagraphPlayback):
    write_local = ToolAnnotations(readOnlyHint=False, openWorldHint=hasattr(tasks, "remote"))
    if tasks.accepts_recordings:
        _add_submission_tool(server, tasks, write_local)
        _add_task_audio(server, tasks, read_only, playback)

    @server.tool(annotations=read_only)
    async def file_task_status(task_id: str) -> TaskStatus:
        """Check task state. On model failure, inspect reason and hint before retrying."""
        return tasks.status(await tasks.call("status", task_id))

    @server.tool(annotations=write_local)
    async def cancel_file_task(task_id: str) -> TaskStatus:
        """Cancel an authorized file task. Published results stay available."""
        return tasks.status(await tasks.call("cancel", task_id))

    @server.tool(annotations=write_local)
    async def retry_file_task(task_id: str, request_id: str | None = None) -> TaskStatus:
        """Retry an authorized terminal or abandoned queued task. Reuse request_id only for the same retry."""
        tasks.authorized(task_id)
        return await tasks.start("retry", task_id, request_id=request_id)

    # Keep one parsed document per server. Always ask the authorized task
    # store for the current bytes, including on subsequent pages.
    last_document: tuple[str, IndexedTranscript] | None = None

    @server.tool(annotations=read_only)
    async def read_file_task(task_id: str, start: int = 0, query: str | None = None) -> TranscriptPage:
        """Read up to 20 paragraphs. Across all pages, fact_paragraph_ids lists disagreements
        and overlap_paragraph_ids lists possible simultaneous speech, which can be missed.
        Optional query finds case-insensitive substrings in raw text. Spaces between English
        letters and nonnumeric Han characters are optional. A continuation completes
        a possible match from ID minus one. Check both clips. Never infer shared attribution.
        Keep query and pass next_paragraph as start for more hits. No hit cannot rule out speech.
        Pass a flagged ID as start or use read_file_task_audio. Alternatives are unverified.
        language_replacements shows previous automatic text for whole windows on this page.
        Cite only delivered paragraphs.
        speaker_hint and speaker_checks are listening cues only. Never use candidates as attribution.
        """
        nonlocal last_document
        raw = await tasks.call("result", task_id)
        document_id = hashlib.sha256(raw).hexdigest()
        if last_document is None or last_document[0] != document_id:
            try:
                last_document = (document_id, IndexedTranscript.model_validate_json(raw))
            except ValidationError as error:
                raise ToolError("The native task result is not a readable transcript.") from error
        return transcript_page(document_id, last_document[1], start, query)

    @server.tool(annotations=read_only)
    async def read_file_task_subtitles(task_id: str, format: Literal["srt", "vtt"] = "srt") -> SubtitleDocument:
        """Read SRT or WebVTT subtitles from an authorized completed task."""
        raw = await tasks.call("result", task_id, "-f", format)
        return SubtitleDocument(format=format, content=raw.decode("utf-8"))

    if correction_helper:
        _add_correction_tool(server, tasks, read_only, correction_helper)


def _parse_options():
    entry = os.environ.pop("ASR_AGENT_ENTRY", "")
    command = f"asr-tool {entry}" if entry in ("mcp", "serve") else None
    parser = argparse.ArgumentParser(
        prog=command,
        description="Use --server URL for remote MCP. Bare serve accepts uploads. Local grants disable uploads.",
        epilog=("Manage clients with asr-tool mcp install codex|claude [--audio FILE | --inbox DIR | --task ID], "
                "asr-tool mcp status, or asr-tool mcp remove codex|claude." if entry == "mcp" else
                f"Example: {command} --audio meeting.m4a" if command else None),
    )
    parser.add_argument("transcript", type=Path, nargs="*", help="CLI JSON or desktop .asr.json")
    parser.add_argument("--http", action="store_true",
                        help=argparse.SUPPRESS if command else "serve MCP at /mcp and JSON at /v1 on loopback")
    parser.add_argument("--port", type=int,
                        help=argparse.SUPPRESS if entry == "mcp" else
                        "HTTP port (default 8765). ASR_HTTP_TOKEN is optional")
    parser.add_argument("--read-only", action="store_true", help="only read saved transcripts and matching audio")
    parser.add_argument("--asr", type=Path,
                        help=argparse.SUPPRESS if command else "path to the asr-tool executable for tasks")
    parser.add_argument("--audio", type=Path, action="append", default=[],
                        help="authorize a recording for playback and optional task submission")
    parser.add_argument("--inbox", type=Path, help="authorize current and future media files directly in this folder")
    parser.add_argument("--task", action="append", default=[], help="authorize an existing task and its retries")
    parser.add_argument("--correction-helper", type=Path,
                        help="path to the macOS ASRDictation executable for local correction")
    parser.add_argument("--server", help="send selected local recordings to this ASR server (stdio only)")
    parser.add_argument("--uploads", type=Path, help="private upload directory for an HTTP service")
    parser.add_argument("--ttl", type=int, default=86400, help="seconds to keep uploaded recordings and results")
    parser.add_argument("--max-upload-mib", type=int, default=2048)
    parser.add_argument("--quota-mib", type=int, default=8192, help="recording storage per workspace")
    from adapters.recognition.qwen.resident import duration
    parser.add_argument("--prewarm", action="store_true", help="load Qwen before accepting uploads")
    parser.add_argument("--init-token", action="store_true", help="print a new token and exit")
    parser.add_argument("--keep-alive", type=duration, default=0, help="keep a Qwen worker warm between uploads, e.g. 10m")
    parser.add_argument("--quality", choices=("auto", "fast", "accurate"), default="auto")
    parser.add_argument("--queue-limit", type=int, default=32)
    args = parser.parse_args()
    if args.init_token:
        if not args.http:
            parser.error("--init-token requires serve")
        import secrets
        print(secrets.token_hex(32))
        parser.exit()
    if args.prewarm and not args.keep_alive:
        parser.error("--prewarm requires a positive --keep-alive duration.")
    args.hosted = args.http and not (args.transcript or args.audio or args.task or args.inbox or args.read_only)
    if (args.keep_alive or args.quality != "auto") and not args.hosted:
        parser.error("Use --keep-alive and --quality with the upload server.")
    if args.uploads and not args.hosted:
        parser.error("--uploads requires a dedicated HTTP service without local authorizations.")
    if args.http and args.server:
        parser.error("--server is a client option.")
    if args.hosted and (not args.asr or args.correction_helper or
                        min(args.max_upload_mib, args.ttl, args.quota_mib, args.queue_limit) < 1):
        parser.error("Upload service requires the CLI and positive storage and task limits.")
    server = os.environ.pop("ASR_SERVER", None)
    if not args.hosted:
        extras = os.environ.pop("ASR_EXTRA_TOKENS", "")
        if args.http and extras.strip() and not os.environ.get("ASR_HTTP_TOKEN"):
            parser.error("ASR_EXTRA_TOKENS applies only to the upload service. Set ASR_HTTP_TOKEN for shared files.")
    if not args.http:
        args.server = args.server or server
        if args.server and not (args.audio or args.inbox or args.task):
            args.inbox = Path(os.environ.get("ASR_INBOX") or Path.home() / "asr-inbox")
            args.inbox.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.server and (args.read_only or args.correction_helper):
        parser.error("Remote inference cannot be combined with read-only or correction options.")
    token = os.environ.pop("ASR_HTTP_TOKEN", "")
    if args.http:
        if token and not (token.isascii() and token.isprintable() and " " not in token and len(token) >= 32):
            parser.error("Set ASR_HTTP_TOKEN to a random token of at least 32 ASCII characters without spaces.")
        if args.port is not None and not 1 <= args.port <= 65535:
            parser.error("Choose a port in 1..65535.")
    elif args.port is not None:
        parser.error("--port requires HTTP mode.")
    if args.read_only:
        if not args.transcript or args.task or args.correction_helper:
            parser.error("--read-only requires a transcript without task or correction options.")
        args.asr = None
    if args.inbox and (not args.asr or not args.inbox.is_dir() or args.inbox.is_symlink()):
        parser.error("--inbox requires a local directory and enabled file tasks.")
    if not (args.hosted or args.server or args.transcript or args.audio or args.task or args.inbox):
        parser.error("Supply a transcript, --audio FILE, --inbox DIR or --task ID.")
    client_token = os.environ.pop("ASR_TOKEN", "")
    args.client_token = (client_token or token) if args.server else ""
    return parser, args, token


def _authorized_tasks(parser, args):
    tasks = None
    if not all(path.is_file() for path in args.audio):
        parser.error("--audio requires a regular local file.")
    paths = list(dict.fromkeys(path.resolve() for path in args.audio))
    if paths and not args.transcript and not args.asr:
        parser.error("Supply a transcript or --asr to use authorized recordings.")
    if args.task or args.inbox or (paths and args.asr):
        if not args.asr or not args.asr.is_file() or not os.access(args.asr, os.X_OK):
            parser.error("Task tools require --asr with an asr-tool executable.")
        if not all(TASK_ID.fullmatch(task_id) for task_id in args.task):
            parser.error("--task requires a native file task ID.")
        tasks = FileTasks(args.asr.resolve(), paths, args.task, args.inbox.resolve() if args.inbox else None)
    if args.server:
        from .remote_proxy import RemoteTasks
        try:
            tasks = RemoteTasks(args.asr, paths, args.task, args.inbox.resolve() if args.inbox else None,
                                args.server, args.client_token)
        except ValueError as error:
            parser.error(str(error))
    return paths, tasks


def _correction_helper(parser, args, tasks):
    correction_helper = args.correction_helper
    if correction_helper is not None:
        if tasks is None or not correction_helper.is_file() or not os.access(correction_helper, os.X_OK):
            parser.error("--correction-helper requires file tasks and an executable ASRDictation binary.")
        correction_helper = correction_helper.resolve()
        # A trial app routes --correct-transcript to its GUI instead of reading stdin.
        contents = correction_helper.parent.parent
        if correction_helper.parent.name == "MacOS" and contents.name == "Contents":
            try:
                info = plistlib.loads((contents / "Info.plist").read_bytes())
            except (OSError, plistlib.InvalidFileException, ValueError, ExpatError) as error:
                parser.error(f"Cannot inspect correction helper app: {error}")
            if not isinstance(info, dict):
                parser.error("Invalid correction helper Info.plist.")
            if info.get("ASRFilesOnly") or "ASRFileDraftHome" in info:
                parser.error("The file-only app cannot correct transcripts. Use the dictation app's "
                             "ASRDictation binary or omit --correction-helper.")
    return correction_helper


def _load_documents(parser, paths):
    documents: dict[str, tuple[TranscriptEntry, IndexedTranscript]] = {}
    for path in paths:
        try:
            if not path.is_file():
                parser.error(f"Expected a regular transcript file: {path}")
            raw = path.read_bytes()
        except OSError as error:
            parser.error(f"Cannot read transcript: {error}")
        try:
            transcript = IndexedTranscript.model_validate_json(raw)
        except ValidationError:
            parser.error(f"Invalid transcript: {path}. Supply current CLI JSON or desktop .asr.json.")
        document_id = hashlib.sha256(raw).hexdigest()
        documents.setdefault(document_id, (
            TranscriptEntry(document_id=document_id, name=path.name, duration=transcript.duration,
                            paragraph_count=len(transcript.paragraphs)), transcript,
        ))
    return documents


def _add_transcript_tools(server, documents, read_only):
    @server.tool(annotations=read_only)
    def list_transcripts() -> TranscriptListing:
        """List authorized transcript snapshots and their document IDs."""
        return TranscriptListing(transcripts=[entry for entry, _ in documents.values()])

    @server.tool(annotations=read_only)
    def read_transcript(document_id: str, start: int = 0, query: str | None = None) -> TranscriptPage:
        """Read up to 20 paragraphs from a document ID, starting at the specified paragraph ID.

        A reference consists of the document ID, paragraph ID, millisecond interval and source SHA-256.
        A missing source or a zero-length interval cannot be used for audio playback.
        overlap_paragraph_ids lists possible simultaneous speech across all pages.
        language_replacements shows previous automatic text for whole windows on this page.
        Cite only delivered paragraphs.
        speaker_hint and speaker_checks are listening cues only. Never use candidates as attribution.
        Optional query finds case-insensitive substrings in saved text. Spaces between English
        letters and nonnumeric Han characters are optional. A continuation completes
        a possible match from ID minus one. Check both clips. Never infer shared attribution.
        Keep query and pass next_paragraph as start for more hits. No hit cannot rule out speech.
        """
        if document_id not in documents:
            raise ToolError("Unknown transcript. Use list_transcripts for authorized document IDs.")
        _, transcript = documents[document_id]
        return transcript_page(document_id, transcript, start, query)


def _add_recording_tools(server, tasks, paths, documents, read_only, playback):
    def available():
        return tasks.recordings if tasks else {str(i): path for i, path in enumerate(paths, 1)}

    @server.tool(annotations=read_only)
    async def list_recordings(include_sha256: bool = False) -> RecordingListing:
        """List authorized recording IDs and names. For renamed or same-name files,
        include_sha256 reads each authorized file to match a transcript's source.sha256.
        Skip fingerprint_unavailable entries. Playback always verifies the file again.
        """
        entries = []
        recordings = available()
        for key, path in recordings.items():
            entry = RecordingEntry(recording_id=key, name=path.name)
            if include_sha256:
                try:
                    recording = authorized_recording(recordings, key)
                    entry.sha256 = await asyncio.to_thread(fingerprint, recording)
                except (OSError, ToolError):
                    entry.fingerprint_unavailable = True
            entries.append(entry)
        return RecordingListing(recordings=entries)

    if documents:
        @server.tool(annotations=read_only, structured_output=False)
        async def read_transcript_audio(document_id: str, recording_id: str, paragraph_id: int,
                                        include_context: bool = False,
                                        fact_index: int | None = None) -> list[AudioContent]:
            """Listen to an authorized saved paragraph. Match the original by fingerprint.
            Use a zero-based fact_index for its disagreement clip or include_context for
            the paragraph with up to 1.5 s on either side. Other voices may be audible.
            """
            if document_id not in documents:
                raise ToolError("Unknown transcript. Use list_transcripts for authorized document IDs.")
            recording = authorized_recording(available(), recording_id)
            _, snapshot = documents[document_id]
            return [await playback.read(snapshot.model_dump_json().encode(), recording,
                                        paragraph_id, include_context, fact_index)]


def build_server(args, paths, tasks, documents, correction_helper):
    server = FastMCP("asr-tool", lifespan=tasks.lifespan if tasks and not args.http else None,
                     stateless_http=args.http, json_response=args.http, host="127.0.0.1")
    playback = ParagraphPlayback()
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    _add_transcript_tools(server, documents, read_only)
    if args.hosted or args.server or paths or args.inbox:
        _add_recording_tools(server, tasks, paths, documents, read_only, playback)
    if tasks:
        add_task_tools(server, tasks, read_only, correction_helper, playback)
    return server


def main():
    parser, args, token = _parse_options()
    if args.hosted:
        from .hosting import hosted_app
        try:
            app = hosted_app(args, token, build_server)
        except (ValueError, OSError) as error:
            parser.error(str(error))
    else:
        paths, tasks = _authorized_tasks(parser, args)
        helper = _correction_helper(parser, args, tasks)
        documents = _load_documents(parser, args.transcript)
        server = build_server(args, paths, tasks, documents, helper)
    if args.http:
        import uvicorn
        from .http_api import create_app
        if not args.hosted:
            app = create_app(server, tasks, token, bool(paths or args.inbox), bool(documents))
        host = "0.0.0.0" if os.environ.get("ASR_CONTAINER_BIND") == "1" else "127.0.0.1"
        uvicorn.run(app, host=host, port=args.port or 8765,
                    proxy_headers=False, access_log=False, ws="websockets-sansio" if args.hosted else "none",
                    ws_max_size=65536, ws_max_queue=8)
    else:
        server.run(transport="stdio")


if __name__ == "__main__":
    main()
