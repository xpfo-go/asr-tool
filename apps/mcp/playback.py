"""Verified, session-local audio for the task and saved-document MCP tools."""

import asyncio
import base64
from contextlib import suppress
from dataclasses import dataclass
import io
import json
import math
import os
from pathlib import Path
import signal
import sys
import wave

from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import AudioContent

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/transcripts"))
try:
    from paragraph_audio import (SAMPLE_RATE, check_frames, decode_command, fingerprint,
                                 paragraph_reference, probe_command, verify_audio_track)
finally:
    sys.path.pop(0)


BYTES_PER_MS = SAMPLE_RATE * 2 // 1000
MAX_WINDOW_MS = 60_000
NEIGHBOUR_MS = 15_000


@dataclass(frozen=True)
class Window:
    recording: Path
    digest: str
    offset: int
    duration: float
    start: int
    pcm: bytes

    def covers(self, recording, digest, offset, duration, start, end):
        return (recording == self.recording and digest == self.digest and offset == self.offset
                and duration == self.duration and self.start <= start
                and (end - self.start) * BYTES_PER_MS <= len(self.pcm))

    def clip(self, start, end):
        pcm = self.pcm[(start - self.start) * BYTES_PER_MS:(end - self.start) * BYTES_PER_MS]
        check_frames(len(pcm) // 2, start, end)
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            wav.writeframes(pcm)
        return AudioContent(type="audio", mimeType="audio/wav",
                            data=base64.b64encode(output.getbuffer()).decode("ascii"))


async def run_media(command):
    process = await asyncio.create_subprocess_exec(
        *command, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
    # Keep draining stdout after cancellation. Process.wait() alone can hang
    # when the pipe is full and asyncio has paused its reader.
    drain = asyncio.create_task(process.communicate())
    try:
        output, _ = await asyncio.shield(drain)
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
        if not drain.done():
            await drain
        await process.wait()
    if process.returncode:
        raise ToolError("Could not decode the authorized recording.")
    return output


class ParagraphPlayback:
    """Keep one small PCM range per stdio session. Never cache an authorization decision."""

    def __init__(self):
        self.window: Window | None = None

    async def read(self, raw: bytes, recording: Path, paragraph_id: int, include_context: bool = False,
                   fact_index: int | None = None) -> AudioContent:
        try:
            async with asyncio.timeout(60):
                document = json.loads(raw)
                digest, offset, start, end = paragraph_reference(document, paragraph_id, include_context=include_context,
                                                        fact_index=fact_index)
                if await asyncio.to_thread(fingerprint, recording) != digest:
                    raise ToolError("Original recording fingerprint does not match the transcript")
                duration = document["duration"]
                window = self.window
                if window is None or not window.covers(recording, digest, offset, duration, start, end):
                    metadata = json.loads(await run_media(probe_command(recording)))
                    track = verify_audio_track(metadata, offset, duration)
                    # Retain at most a minute, and never enlarge a long request.
                    margin = min(NEIGHBOUR_MS, max(0, (MAX_WINDOW_MS - (end - start)) // 2))
                    left = max(offset, start - margin)
                    right = min(math.floor(duration * 1000 + 0.5), end + margin)
                    command = decode_command(recording, track, left - offset, right - offset)
                    pcm = await run_media([*command, "-f", "s16le", "pipe:1"])
                    window = Window(recording, digest, offset, duration, left, pcm)
                result = window.clip(start, end)
                if await asyncio.to_thread(fingerprint, recording) != digest:
                    raise ToolError("Original recording fingerprint changed during extraction")
                if len(window.pcm) <= MAX_WINDOW_MS * BYTES_PER_MS:
                    self.window = window
                return result
        except TimeoutError as exc:
            raise ToolError("Excerpt extraction timed out.") from exc
        except (ValueError, OSError, OverflowError, wave.Error) as exc:
            raise ToolError(str(exc)) from exc
