import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


SERVER = Path(__file__).resolve().parents[1] / "adapters/mcp/server.py"


class TranscriptToolTest(unittest.IsolatedAsyncioTestCase):
    async def test_completed_task_can_be_corrected_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            task_id = "a" * 32
            marker = work / "called"
            document = {"duration": 1, "source": {"sha256": "e" * 64}, "paragraphs": [
                {"id": 0, "start_ms": 0, "end_ms": 1000, "speaker": None,
                 "overlap": False, "timing": "estimated", "text": "明天开会"}
            ]}
            native, helper = work / "asr-tool", work / "ASRDictation"
            native.write_text(
                "#!/usr/bin/python3\n"
                "import sys\n"
                f"assert sys.argv[1:] == ['task', 'result', {task_id!r}]\n"
                f"print({json.dumps(document)!r})\n"
            )
            helper.write_text(
                "#!/usr/bin/python3\n"
                "import json, sys\n"
                "assert sys.argv[1:] == ['--correct-transcript']\n"
                f"open({str(marker)!r}, 'a').write('called\\n')\n"
                "document = json.load(sys.stdin)\n"
                "document['paragraphs'][0]['text'] += '。'\n"
                "print(json.dumps(document))\n"
            )
            for binary in (native, helper):
                binary.chmod(0o700)
            params = StdioServerParameters(command=sys.executable, args=[
                str(SERVER), "--asr", str(native), "--task", task_id, "--correction-helper", str(helper)
            ])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                raw = await client.call_tool("read_file_task", {"task_id": task_id})
                self.assertFalse(raw.isError)
                denied = await client.call_tool("correct_file_task", {"task_id": "b" * 32})
                self.assertTrue(denied.isError)
                self.assertFalse(marker.exists())
                result = await client.call_tool("correct_file_task", {"task_id": task_id})
                self.assertFalse(result.isError, result.content)
                self.assertEqual(result.structuredContent["paragraphs"], [
                    dict(document["paragraphs"][0], text="明天开会。")
                ])
                self.assertEqual(result.structuredContent["source"]["sha256"], "e" * 64)
                self.assertFalse(result.structuredContent["correction_fallback"])
                again = await client.call_tool("read_file_task", {"task_id": task_id})
                self.assertEqual(raw.structuredContent, again.structuredContent)
                self.assertEqual(marker.read_text(), "called\n")

    async def test_file_task_forwards_terminology_speakers_and_language(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            recording = work / "audio.wav"
            recording.write_bytes(b"test recording")
            arguments = work / "arguments.json"
            worker = work / "worker.py"
            worker.write_text(
                "#!/usr/bin/python3\n"
                "import json, sys\n"
                f"open({str(arguments)!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
                "print(json.dumps({'id': 'a' * 32, 'state': 'queued', 'attempt': 1}), flush=True)\n"
            )
            worker.chmod(0o700)
            params = StdioServerParameters(command=sys.executable, args=[
                str(SERVER), "--asr", str(worker), "--audio", str(recording)
            ])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                result = await client.call_tool("submit_file_task", {
                    "recording_id": "1", "speakers": False, "prompt": "赛轮 SAP", "language": "en"
                })
                self.assertFalse(result.isError)
                self.assertEqual(result.structuredContent["id"], "a" * 32)
                self.assertEqual(json.loads(arguments.read_text()), [
                    "task", "run", str(recording.resolve()), "-p", "赛轮 SAP", "--no-speakers", "-l", "en"
                ])

    async def test_status_returns_task_progress(self):
        with tempfile.TemporaryDirectory() as directory:
            worker = Path(directory) / "worker.py"
            worker.write_text(
                "#!/usr/bin/python3\n"
                "import json, sys\n"
                "counts = {'a': ('preparing', 0, 1), 'b': ('reviewing', 1, 3), 'c': ('analyzing_speakers', 3, 8)}\n"
                "phase, completed, total = counts[sys.argv[3][0]]\n"
                "print(json.dumps({'id': sys.argv[3], 'state': 'running', 'attempt': 1,"
                " 'progress': {'phase': phase, 'completed': completed, 'total': total}}))\n"
            )
            worker.chmod(0o700)
            params = StdioServerParameters(command=sys.executable, args=[
                str(SERVER), "--asr", str(worker), "--task", "a" * 32, "--task", "b" * 32, "--task", "c" * 32
            ])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                for task_id, expected in (
                    ("a" * 32, {"phase": "preparing", "completed": 0, "total": 1}),
                    ("b" * 32, {"phase": "reviewing", "completed": 1, "total": 3}),
                    ("c" * 32, {"phase": "analyzing_speakers", "completed": 3, "total": 8}),
                ):
                    with self.subTest(phase=expected["phase"]):
                        result = await client.call_tool("file_task_status", {"task_id": task_id})
                        self.assertFalse(result.isError, result.content)
                        self.assertEqual(result.structuredContent["progress"], expected)

    async def test_subtitles_are_read_only_and_require_an_authorized_task(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            worker = work / "worker.py"
            calls = work / "calls"
            worker.write_text(
                "#!/usr/bin/python3\n"
                "import sys\n"
                f"with open({str(calls)!r}, 'a') as log: log.write(' '.join(sys.argv[1:]) + '\\n')\n"
                "assert sys.argv[1:] == ['task', 'result', 'a' * 32, '-f', 'vtt']\n"
                "print('WEBVTT\\n\\n00:00:00.125 --> 00:00:00.750\\nTest\\n')\n"
            )
            worker.chmod(0o700)
            params = StdioServerParameters(command=sys.executable, args=[
                str(SERVER), "--asr", str(worker), "--task", "a" * 32
            ])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                discovered = (await client.list_tools()).tools
                tool = next((item for item in discovered if item.name == "read_file_task_subtitles"), None)
                self.assertIsNotNone(tool)
                self.assertTrue(tool.annotations.readOnlyHint)
                for arguments in [{"task_id": "b" * 32, "format": "vtt"},
                                  {"task_id": "a" * 32, "format": "mp4"}]:
                    failure = await client.call_tool(tool.name, arguments)
                    self.assertTrue(failure.isError)
                    self.assertFalse(calls.exists())
                result = await client.call_tool(tool.name, {"task_id": "a" * 32, "format": "vtt"})
                self.assertFalse(result.isError)
                self.assertEqual(result.structuredContent, {
                    "format": "vtt", "content": "WEBVTT\n\n00:00:00.125 --> 00:00:00.750\nTest\n\n"
                })

    async def test_file_task_audio_returns_only_the_authorized_paragraph(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            original = work / "会议录音.wav"
            with wave.open(str(original), "wb") as recording:
                recording.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                for sample in (500, 1500, 2500):
                    recording.writeframes(struct.pack("<h", sample) * 16000)
            task_id = "a" * 32
            document = {
                "duration": 3,
                "source": {"sha256": hashlib.sha256(original.read_bytes()).hexdigest()},
                "paragraphs": [{"id": 0, "start_ms": 1250, "end_ms": 2250, "speaker": None,
                                "timing": "estimated", "overlap": False, "text": "Test"}],
            }
            worker = work / "worker.py"
            worker.write_text(
                "#!/usr/bin/python3\n"
                "import sys\n"
                f"assert sys.argv[1:] == ['task', 'result', {task_id!r}]\n"
                f"print({json.dumps(document)!r})\n"
            )
            worker.chmod(0o700)
            params = StdioServerParameters(command=sys.executable, args=[
                str(SERVER), "--asr", str(worker), "--task", task_id, "--audio", str(original)
            ])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                name = "read_file_task_audio"
                arguments = {"task_id": task_id, "recording_id": "1", "paragraph_id": 0}
                result = await client.call_tool(name, arguments)
                self.assertFalse(result.isError, result.content)
                self.assertEqual(len(result.content), 1)
                part = result.content[0]
                self.assertEqual((part.type, part.mimeType), ("audio", "audio/wav"))
                with wave.open(io.BytesIO(base64.b64decode(part.data)), "rb") as excerpt:
                    expected = struct.pack("<h", 1500) * 12000 + struct.pack("<h", 2500) * 4000
                    self.assertEqual((excerpt.getframerate(), excerpt.getnframes()), (16000, 16000))
                    self.assertEqual(excerpt.readframes(16000), expected)
                for invalid, message in (
                    (dict(arguments, task_id="b" * 32), "unauthorized task ID"),
                    (dict(arguments, recording_id="2"), "authorized recording ID"),
                    (dict(arguments, paragraph_id=10), "supplied ID"),
                ):
                    failure = await client.call_tool(name, invalid)
                    self.assertTrue(failure.isError)
                    self.assertIn(message, failure.content[0].text)
                with original.open("ab") as recording:
                    recording.write(b"changed")
                mismatch = await client.call_tool(name, arguments)
                self.assertTrue(mismatch.isError)
                self.assertIn("fingerprint does not match", mismatch.content[0].text)

    async def test_file_task_reports_closed_stdout_and_stops_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            recording = work / "audio.wav"
            recording.write_bytes(b"test recording")
            pid_file = work / "worker.pid"
            worker = work / "worker.py"
            worker.write_text(
                "#!/usr/bin/python3\n"
                "import os, sys, time\n"
                f"open({str(pid_file)!r}, 'w').write(str(os.getpid()))\n"
                "sys.stderr.write('worker closed output\\n')\n"
                "sys.stderr.flush()\n"
                "os.close(1)\n"
                "time.sleep(30)\n"
            )
            worker.chmod(0o700)
            params = StdioServerParameters(command=sys.executable, args=[
                str(SERVER), "--asr", str(worker), "--audio", str(recording)
            ])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                result = await asyncio.wait_for(
                    client.call_tool("submit_file_task", {"recording_id": "1"}), timeout=3
                )
                self.assertTrue(result.isError)
                self.assertIn("worker closed output", result.content[0].text)
                self.assertTrue(pid_file.exists())
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(pid_file.read_text()), 0)

    async def test_closed_stdout_worker_ignoring_termination_is_reaped(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            recording = work / "audio.wav"
            recording.write_bytes(b"test recording")
            pid_file = work / "worker.pid"
            worker = work / "worker.py"
            worker.write_text(
                "#!/usr/bin/python3\n"
                "import os, signal, sys, time\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                f"open({str(pid_file)!r}, 'w').write(str(os.getpid()))\n"
                "sys.stderr.write('worker closed output\\n')\n"
                "sys.stderr.flush()\n"
                "os.close(1)\n"
                "time.sleep(30)\n"
            )
            worker.chmod(0o700)
            params = StdioServerParameters(command=sys.executable, args=[
                str(SERVER), "--asr", str(worker), "--audio", str(recording)
            ])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                reaped = False
                try:
                    result = await asyncio.wait_for(
                        client.call_tool("submit_file_task", {"recording_id": "1"}), timeout=8
                    )
                    self.assertTrue(result.isError)
                    self.assertIn("worker closed output", result.content[0].text)
                    with self.assertRaises(ProcessLookupError):
                        os.kill(int(pid_file.read_text()), 0)
                    reaped = True
                finally:
                    if not reaped and pid_file.exists():
                        try:
                            os.kill(int(pid_file.read_text()), 9)
                        except ProcessLookupError:
                            pass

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
