# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.26.0"]
# ///

import argparse
import hashlib
import math
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


PAGE_SIZE = 20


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


class TranscriptPage(BaseModel):
    document_id: str
    source: Recording | None
    speakers_available: bool
    correction_fallback: bool
    paragraphs: list[Paragraph]
    next_paragraph: int | None


def main():
    parser = argparse.ArgumentParser(description="Share explicit ASR transcript snapshots over MCP stdio.")
    parser.add_argument("transcript", type=Path, nargs="+", help="CLI JSON or desktop .asr.json")
    args = parser.parse_args()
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

    server = FastMCP("asr-tool")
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
        if not 0 <= start < max(1, len(transcript.paragraphs)):
            raise ToolError("start must be an existing paragraph ID, or 0 for an empty transcript.")
        end = start + PAGE_SIZE
        return TranscriptPage(document_id=document_id, source=transcript.source,
                              speakers_available=transcript.speakers_available,
                              correction_fallback=transcript.correction_fallback,
                              paragraphs=transcript.paragraphs[start:end],
                              next_paragraph=end if end < len(transcript.paragraphs) else None)

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
