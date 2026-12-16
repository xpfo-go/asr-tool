import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


SERVER = Path(__file__).resolve().parents[1] / "adapters/mcp/server.py"


class TranscriptToolTest(unittest.IsolatedAsyncioTestCase):
    async def test_read_only_session_with_paging_and_references(self):
        original = b"reference recording fixture"
        source = {"file_name": "recording.wav", "sha256": hashlib.sha256(original).hexdigest()}
        paragraphs = [
            {"id": index, "start_ms": 1000 * index, "end_ms": 1000 * (index + 1),
             "speaker": None if index == 2 else "speaker_0", "overlap": index == 2,
             "timing": "approximate" if index == 2 else "estimated", "text": f"会议 paragraph {index}"}
            for index in range(25)
        ]
        archive = {"source": source, "duration": 25, "speakers_available": True,
                   "segments": [{"text": "会议", "start": 0, "end": 1, "confidence": None}],
                   "paragraphs": paragraphs, "correction_fallback": False}
        with tempfile.TemporaryDirectory() as directory:
            supplied = Path(directory) / "meeting.asr.json"
            supplied.write_text(json.dumps(archive), encoding="utf-8")
            document_id = hashlib.sha256(supplied.read_bytes()).hexdigest()
            private = Path(directory) / "private.asr.json"
            private.write_text(json.dumps(dict(archive, duration=26)), encoding="utf-8")
            params = StdioServerParameters(command=sys.executable, args=[str(SERVER), str(supplied)])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                self.assertEqual({tool.name for tool in tools}, {"list_transcripts", "read_transcript"})
                self.assertTrue(all(tool.annotations.readOnlyHint for tool in tools))
                listing = (await client.call_tool("list_transcripts")).structuredContent
                self.assertEqual([entry["document_id"] for entry in listing["transcripts"]], [document_id])
                self.assertEqual(listing["transcripts"][0]["paragraph_count"], 25)

                first = (await client.call_tool("read_transcript", {"document_id": document_id})).structuredContent
                self.assertEqual(first["source"], source)
                self.assertEqual(first["paragraphs"], paragraphs[:20])
                self.assertEqual(first["next_paragraph"], 20)
                last = (await client.call_tool(
                    "read_transcript", {"document_id": document_id, "start": first["next_paragraph"]}
                )).structuredContent
                self.assertEqual(last["paragraphs"], paragraphs[20:])
                self.assertIsNone(last["next_paragraph"])

                for args, message in [
                    ({"document_id": str(private)}, "Unknown transcript"),
                    ({"document_id": hashlib.sha256(private.read_bytes()).hexdigest()}, "Unknown transcript"),
                    ({"document_id": document_id, "start": -1}, "start"),
                    ({"document_id": document_id, "start": 25}, "start"),
                ]:
                    result = await client.call_tool("read_transcript", args)
                    self.assertTrue(result.isError)
                    self.assertIn(message, result.content[0].text)
            self.assertEqual(hashlib.sha256(supplied.read_bytes()).hexdigest(), document_id)

    async def test_empty_cli_transcript_without_source_can_be_read(self):
        raw = b'{"duration":0,"paragraphs":[]}'
        with tempfile.TemporaryDirectory() as directory:
            supplied = Path(directory) / "empty.json"
            supplied.write_bytes(raw)
            params = StdioServerParameters(command=sys.executable, args=[str(SERVER), str(supplied)])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                page = (await client.call_tool(
                    "read_transcript", {"document_id": hashlib.sha256(raw).hexdigest()}
                )).structuredContent
                self.assertIsNone(page["source"])
                self.assertEqual(page["paragraphs"], [])
                self.assertIsNone(page["next_paragraph"])

    def test_invalid_transcript_cannot_be_shared(self):
        paragraph = {"id": 0, "start_ms": 10, "end_ms": 100, "overlap": False,
                     "timing": "estimated", "text": "paragraph"}
        with tempfile.TemporaryDirectory() as directory:
            supplied = Path(directory) / "invalid.json"
            for data in [
                {"duration": 1, "paragraphs": [dict(paragraph, id=4)]},
                {"duration": 1, "paragraphs": [dict(paragraph, end_ms=1001)]},
                {"duration": 1, "paragraphs": [paragraph],
                 "source": {"sha256": "0" * 64, "file_name": "../other.wav"}},
            ]:
                with self.subTest(data=data):
                    supplied.write_text(json.dumps(data), encoding="utf-8")
                    process = subprocess.run([sys.executable, str(SERVER), str(supplied)], input="",
                                             text=True, capture_output=True, timeout=5)
                    self.assertEqual(process.returncode, 2)
                    self.assertEqual(process.stdout, "")
                    self.assertIn("Invalid transcript", process.stderr)


if __name__ == "__main__":
    unittest.main()
