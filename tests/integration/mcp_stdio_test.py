import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


SERVER = Path(__file__).resolve().parents[2] / "src/agent.py"


sys.path.insert(0, str(SERVER.parent))
try:
    from apps.mcp import playback, server
finally:
    sys.path.pop(0)


def _paged_transcript():
    original = b"reference recording fixture"
    source = {"file_name": "recording.wav", "sha256": hashlib.sha256(original).hexdigest()}
    paragraphs = [
        {"id": index, "start_ms": 1000 * index, "end_ms": 1000 * (index + 1),
         "speaker": None if index == 2 else "speaker_0", "overlap": index == 2,
         "timing": "approximate" if index == 2 else "estimated", "text": f"会议 paragraph {index}"}
        for index in range(25)
    ]
    paragraphs[3]["text"] = "We needn't   pay +3.5%"
    paragraphs[20]["text"] = "一次性费用"
    paragraphs[20]["end_ms"] -= 1
    paragraphs[22]["fact_checks"] = [
        {"kinds": ["language"], "primary": "安排下周上线", "alternate": "安排 next week 上线"}
    ]
    paragraphs[22]["overlap"] = True
    paragraphs[2]["speaker_hint"] = "speaker_3"
    archive = {"source": source, "duration": 25, "speakers_available": True,
               "language_checks": [
                   {"start": 0, "end": 19, "replaced": False},
                   {"start": 19, "end": 21, "replaced": True,
                    "original": {"start": 19, "end": 21, "result": {"text": "earlier automatic draft"}}}],
               "fact_review": {"model": "whisper", "count": 1},
               "segments": [{"text": "会议", "start": 0, "end": 1, "confidence": None}],
               "paragraphs": paragraphs, "correction_fallback": False}
    return archive, source, paragraphs


def _paragraph_audio_server(work):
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
                        "timing": "estimated", "overlap": True, "text": "运行 Test任务",
                        "fact_checks": [{"kinds": ["number"], "primary": "50", "alternate": "15",
                                         "clip": {"start_ms": 1500, "end_ms": 2000}}]}],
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
    return original, task_id, document, params


def _correction_server(work, task_id, document, marker, override):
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
        f"document.update(json.load(open({str(override)!r})))\n"
        "print(json.dumps(document))\n"
    )
    override.write_text("{}")
    for binary in (native, helper):
        binary.chmod(0o700)
    params = StdioServerParameters(command=sys.executable, args=[
        str(SERVER), "--asr", str(native), "--task", task_id, "--correction-helper", str(helper)
    ])
    return params


def _write_test_recordings(source, other):
    for path, offset in [(source, 0), (other, 100)]:
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            for second in range(90):
                wav.writeframes(struct.pack("<h", second + offset) * 16000)


class TranscriptToolTest(unittest.IsolatedAsyncioTestCase):
    async def test_reuse_requires_a_matching_task_grant(self):
        from unittest.mock import AsyncMock, patch
        task_id = "a" * 32
        tasks = server.FileTasks(Path("unused"), [], ["b" * 32])
        child = AsyncMock()
        child.returncode = 0
        child.communicate.return_value = (json.dumps(dict(id=task_id, state="succeeded", attempt=1)).encode(), b"")
        with patch.object(asyncio, "create_subprocess_exec", return_value=child):
            self.assertIsNone(await tasks.reuse(Path("meeting.wav"), []))
            tasks.task_ids.add(task_id)
            self.assertEqual((await tasks.reuse(Path("meeting.wav"), [])).id, task_id)
            tasks.task_ids.clear()
            self.assertIsNone(await tasks.reuse(Path("meeting.wav"), []))

    async def test_request_keys_match_once_per_authorized_operation_and_file(self):
        from unittest.mock import AsyncMock

        with tempfile.TemporaryDirectory() as folder:
            recording = Path(folder).resolve() / "sample.wav"
            recording.write_bytes(b"first")
            tasks = server.FileTasks(Path("unused"), [recording], [])
            status = tasks.status(b'{"id":"abc","state":"queued","attempt":1}')
            tasks._launch = AsyncMock(side_effect=[server.ToolError("busy"), status])
            tasks.call = AsyncMock(return_value=status.model_dump_json().encode())

            async def submit(key="test-1"):
                return await tasks.start("run", str(recording), request_id=key)

            with self.assertRaisesRegex(server.ToolError, "request_id"):
                await submit(" ")
            with self.assertRaisesRegex(server.ToolError, "busy"):
                await submit()
            self.assertEqual(await asyncio.gather(submit(), submit()), [status, status])
            tasks.call.assert_awaited_once_with("status", status.id)
            with self.assertRaisesRegex(server.ToolError, "different request"):
                await tasks.start("retry", status.id, request_id="test-1")
            recording.write_bytes(b"replacement")
            with self.assertRaisesRegex(server.ToolError, "different request"):
                await submit()
            self.assertEqual(tasks._launch.await_count, 2)

    async def test_task_pages_reuse_only_the_current_authorized_document(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            native, result = root / "asr-tool", root / "result.json"
            native.write_text('#!/bin/sh\ncat "$(dirname "$0")/result.json"\n')
            native.chmod(0o700)
            task_id = "a" * 32
            tasks = server.FileTasks(native, [], [task_id])
            mcp = server.FastMCP("test")
            server.add_task_tools(mcp, tasks, server.ToolAnnotations(readOnlyHint=True),
                                  None, playback.ParagraphPlayback())

            async def read(**options):
                _, page = await mcp.call_tool("read_file_task", dict(task_id=task_id, **options))
                self.assertEqual(page["document_id"], hashlib.sha256(result.read_bytes()).hexdigest())
                return page

            paragraphs = [dict(id=i, start_ms=i * 1000, end_ms=(i+1) * 1000, text=f"item {i}",
                               overlap=False, timing="estimated") for i in range(21)]
            original = json.dumps(dict(duration=21, paragraphs=paragraphs)).encode()
            result.write_bytes(original)
            model = server.IndexedTranscript
            with patch.object(model, "model_validate_json", wraps=model.model_validate_json) as parse:
                first = await read()
                last = await read(start=first["next_paragraph"])
                self.assertEqual(last["paragraphs"][0]["text"], "item 20")
                self.assertEqual((await read(query="item 20"))["paragraphs"], last["paragraphs"])
                self.assertEqual(parse.call_count, 1)
                tasks.task_ids.clear()
                with self.assertRaisesRegex(server.ToolError, "unauthorized"):
                    await read()
                tasks.task_ids.add(task_id)
                result.unlink()
                with self.assertRaises(server.ToolError):
                    await read()
                result.write_bytes(b"{}")
                with self.assertRaisesRegex(server.ToolError, "readable transcript"):
                    await read()
                result.write_bytes(original.replace(b"item 20", b"edit 20"))
                self.assertEqual((await read(start=20))["paragraphs"][0]["text"], "edit 20")
                result.write_bytes(original)
                self.assertEqual(await read(start=20), last)
                self.assertEqual(parse.call_count, 4)

    async def test_recording_fingerprints_disambiguate_names_and_refresh_on_request(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / folder / "meeting.wav" for folder in ("first", "second")]
            for index, path in enumerate(paths):
                path.parent.mkdir()
                with wave.open(str(path), "wb") as wav:
                    wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    wav.writeframes(struct.pack("<h", 100 + index) * 16000)
            first, second = paths
            original = first.read_bytes()
            sha = hashlib.sha256(original).hexdigest()
            other = hashlib.sha256(second.read_bytes()).hexdigest()
            doc = root / "renamed.asr.json"
            doc.write_text(json.dumps(dict(duration=1, source=dict(sha256=sha, file_name="old.wav"),
                paragraphs=[dict(id=0, start_ms=0, end_ms=1000, text="hello", overlap=False, timing="estimated")])))
            params = StdioServerParameters(command=sys.executable,
                args=[str(SERVER), str(doc), "--audio", str(second), "--audio", str(first)])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()

                async def listing(**options):
                    result = await client.call_tool("list_recordings", options)
                    self.assertFalse(result.isError, result.content)
                    return result.structuredContent["recordings"]

                base = [dict(recording_id=key, name="meeting.wav") for key in ("1", "2")]
                self.assertEqual(await listing(), base)
                expected = [dict(base[0], sha256=other), dict(base[1], sha256=sha)]
                self.assertEqual(await listing(include_sha256=True), expected)
                args = dict(document_id=hashlib.sha256(doc.read_bytes()).hexdigest(),
                            recording_id="2", paragraph_id=0)
                stat = first.stat()
                first.write_bytes(second.read_bytes())
                os.utime(first, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                self.assertTrue((await client.call_tool("read_transcript_audio", args)).isError)
                self.assertEqual(await listing(include_sha256=True), [dict(x, sha256=other) for x in base])
                first.unlink()
                missing = [expected[0], dict(base[1], fingerprint_unavailable=True)]
                self.assertEqual(await listing(include_sha256=True), missing)
                first.symlink_to(second)
                self.assertEqual(await listing(include_sha256=True), missing)
                first.unlink()
                first.write_bytes(original)
                self.assertEqual(await listing(include_sha256=True), expected)
                self.assertEqual(await listing(), base)

    async def test_nearby_audio_uses_one_decode_and_rechecks_the_source(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.wav"
            other = root / "other.wav"
            _write_test_recordings(source, other)
            pcm = source.read_bytes()
            digest = hashlib.sha256(pcm).hexdigest()
            rows = [dict(id=i, start_ms=a * 1000, end_ms=b * 1000) for i, (a, b) in enumerate(
                [(50, 52), (52, 53), (49, 50), (0, 1), (0, 75), (89, 91)])]
            rows[0]["fact_checks"] = [dict(clip=dict(start_ms=51500, end_ms=52200))]
            def archive(sha):
                return json.dumps(dict(duration=91, source=dict(sha256=sha), paragraphs=rows)).encode()

            def samples(result):
                with wave.open(io.BytesIO(base64.b64decode(result.data))) as clip:
                    return clip.readframes(clip.getnframes())

            engine = playback.ParagraphPlayback()
            doc = archive(digest)
            with patch.object(playback, "run_media", wraps=playback.run_media) as media:
                def decodes():
                    return sum(call.args[0][0] == "ffmpeg" for call in media.await_args_list)

                self.assertEqual(samples(await engine.read(doc, source, 0)),
                                 struct.pack("<h", 50)*16000 + struct.pack("<h", 51)*16000)
                self.assertEqual(samples(await engine.read(doc, source, 0, fact_index=0)),
                                 struct.pack("<h", 51)*8000 + struct.pack("<h", 52)*3200)
                self.assertEqual(samples(await engine.read(doc, source, 1)), struct.pack("<h", 52)*16000)
                self.assertEqual(samples(await engine.read(doc, source, 2)), struct.pack("<h", 49)*16000)
                self.assertEqual(len(samples(await engine.read(doc, source, 1, include_context=True))), 4*32000)
                self.assertEqual(decodes(), 1)
                forged = json.loads(doc)
                forged["source"]["audio_start_ms"] = 20
                with self.assertRaisesRegex(playback.ToolError, "different audio timelines"):
                    await engine.read(json.dumps(forged).encode(), source, 0)
                with self.assertRaises(playback.ToolError):
                    await engine.read(doc, source, 0, include_context=True, fact_index=0)
                with self.assertRaisesRegex(playback.ToolError, "fingerprint"):
                    await engine.read(doc, other, 0)
                original = source.stat()
                source.write_bytes(other.read_bytes())
                os.utime(source, ns=(original.st_atime_ns, original.st_mtime_ns))
                with self.assertRaisesRegex(playback.ToolError, "fingerprint"):
                    await engine.read(doc, source, 1)
                self.assertEqual(decodes(), 1)
                revised = archive(hashlib.sha256(source.read_bytes()).hexdigest())
                self.assertEqual(samples(await engine.read(revised, source, 1)), struct.pack("<h", 152)*16000)
                self.assertEqual(samples(await engine.read(revised, other, 1)), struct.pack("<h", 152)*16000)
                self.assertEqual(decodes(), 3)
                self.assertEqual(samples(await engine.read(revised, other, 3)), struct.pack("<h", 100)*16000)
                self.assertEqual(decodes(), 4)
                await playback.ParagraphPlayback().read(revised, other, 3)
                self.assertEqual(decodes(), 5)
                await engine.read(revised, other, 4)
                self.assertTrue(engine.window is None or len(engine.window.pcm) <= 60*32000)
                with self.assertRaisesRegex(playback.ToolError, "does not cover"):
                    await engine.read(revised, other, 5)

    async def test_cancel_audio_decode_reaps_the_process(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "active.pid"
            program = ("import os,sys,pathlib; pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
                       "while True: os.write(1, b'a'*262144)")
            job = asyncio.create_task(playback.run_media([sys.executable, "-c", program, str(marker)]))
            try:
                for _ in range(200):
                    if marker.exists() and marker.stat().st_size:
                        break
                    await asyncio.sleep(0.01)
                pid = int(marker.read_text())
                await asyncio.sleep(0.01)
            finally:
                job.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.wait_for(job, timeout=3)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    async def test_saved_comparison_audio_is_read_only_and_uses_the_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "source.wav"
            with wave.open(str(audio), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                stream.writeframes(struct.pack("<h", 100) * 8000 + struct.pack("<h", 200) * 8000)
            archive = Path(folder) / "meeting.asr.json"
            cue = dict(kinds=["negation"], primary="do not", alternate="do",
                       clip=dict(start_ms=500, end_ms=750), compared_document_id="b" * 64)
            paragraph = dict(id=0, start_ms=0, end_ms=1000, text="do not", overlap=False,
                             timing="estimated", fact_checks=[cue])
            archive.write_text(json.dumps(dict(duration=1, paragraphs=[paragraph],
                source=dict(sha256=hashlib.sha256(audio.read_bytes()).hexdigest()))))
            doc = hashlib.sha256(archive.read_bytes()).hexdigest()
            params = StdioServerParameters(command=sys.executable,
                args=[str(SERVER), str(archive), "--audio", str(audio)])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                self.assertEqual({t.name for t in tools}, {"list_transcripts", "read_transcript",
                                                         "list_recordings", "read_transcript_audio"})
                self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
                archive.unlink()
                page = (await client.call_tool("read_transcript", dict(document_id=doc))).structuredContent
                self.assertEqual(page["paragraphs"][0]["fact_checks"], [cue])
                tool = "read_transcript_audio"
                args = dict(document_id=doc, recording_id="1", paragraph_id=0, fact_index=0)
                result = await client.call_tool(tool, args)
                self.assertFalse(result.isError, result.content)
                with wave.open(io.BytesIO(base64.b64decode(result.content[0].data))) as clip:
                    self.assertEqual(clip.readframes(16000), struct.pack("<h", 200) * 4000)
                for change in (dict(document_id="b" * 64), dict(recording_id=str(audio)),
                               dict(fact_index=1), dict(include_context=True), dict(paragraph_id=1)):
                    self.assertTrue((await client.call_tool(tool, {**args, **change})).isError)
                audio.write_bytes(b"changed")
                self.assertTrue((await client.call_tool(tool, args)).isError)

    def test_file_only_app_cannot_be_used_as_correction_helper(self):
        with tempfile.TemporaryDirectory() as directory:
            contents = Path(directory) / "Trial.app" / "Contents"
            helper = contents / "MacOS" / "ASRDictation"
            helper.parent.mkdir(parents=True)
            helper.touch(mode=0o700)
            (contents / "Info.plist").write_bytes(plistlib.dumps({"ASRFileDraftHome": "/local/qwen"}))
            alias = Path(directory) / "helper"
            alias.symlink_to(helper)
            result = subprocess.run([sys.executable, SERVER, "--asr", sys.executable, "--task", "a" * 32,
                                     "--correction-helper", alias], text=True, input="", capture_output=True,
                                    timeout=8)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("file-only", result.stderr)
            self.assertEqual(result.stdout, "")

    async def test_completed_task_can_be_corrected_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            task_id = "a" * 32
            marker = work / "called"
            override = work / "override.json"
            document = {"duration": 1, "source": {"sha256": "e" * 64}, "paragraphs": [
                {"id": 0, "start_ms": 0, "end_ms": 1000, "speaker": None,
                 "overlap": False, "timing": "estimated", "text": "明天开会"}
            ]}
            params = _correction_server(work, task_id, document, marker, override)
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
                self.assertEqual(result.structuredContent["original_document_id"], raw.structuredContent["document_id"])
                self.assertEqual(result.structuredContent["changed_paragraph_ids"], [0])
                self.assertEqual(marker.read_text(), "called\n")
                override.write_text(json.dumps(dict(document, correction_fallback=True,
                                                    original_document_id="0" * 64, changed_paragraph_ids=[0])))
                fallback = await client.call_tool("correct_file_task", {"task_id": task_id})
                self.assertFalse(fallback.isError, fallback.content)
                self.assertTrue(fallback.structuredContent["correction_fallback"])
                self.assertEqual(fallback.structuredContent["original_document_id"],
                    raw.structuredContent["document_id"])
                self.assertEqual(fallback.structuredContent["changed_paragraph_ids"], [])
                paragraph = document["paragraphs"][0]
                for changed in [dict(source=None), dict(source={"sha256": "f" * 64}),
                                dict(duration=2), dict(paragraphs=[]), dict(speakers_available=True),
                                dict(warnings=["speaker_analysis_unavailable"]),
                                *[dict(paragraphs=[dict(paragraph, **fields)]) for fields in (
                                    dict(start_ms=1), dict(end_ms=999), dict(speaker="speaker_1"),
                                    dict(overlap=True), dict(timing="approximate"))]]:
                    with self.subTest(changed=changed):
                        override.write_text(json.dumps(changed))
                        rejected = await client.call_tool("correct_file_task", {"task_id": task_id})
                        self.assertTrue(rejected.isError)
                        self.assertIn("read_file_task", rejected.content[0].text)
                again = await client.call_tool("read_file_task", {"task_id": task_id})
                self.assertEqual(raw.structuredContent, again.structuredContent)

    async def test_file_task_forwards_language_modes_and_speakers(self):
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
                cases = [
                    ({"recording_id": "1", "speakers": False, "prompt": "赛轮 SAP", "language": "en"},
                     ["task", "run", str(recording.resolve()), "-p", "赛轮 SAP", "--no-speakers", "-l", "en"]),
                    ({"recording_id": "1", "speakers": False, "qwen": True},
                     ["task", "run", str(recording.resolve()), "--qwen", "--no-speakers"]),
                    ({"recording_id": "1", "speakers": False, "qwen": True, "language": "auto"},
                     ["task", "run", str(recording.resolve()), "--qwen", "--no-speakers", "-l", "auto"]),
                    ({"recording_id": "1", "qwen_meeting": True},
                     ["task", "run", str(recording.resolve()), "--qwen-meeting"]),
                    ({"recording_id": "1", "qwen_meeting": True, "check_speakers": True, "check_facts": True},
                     ["task", "run", str(recording.resolve()), "--qwen-meeting", "--check-facts", "--check-speakers"]),
                    ({"recording_id": "1"}, ["task", "run", str(recording.resolve())]),
                    ({"recording_id": "1", "language": "auto"},
                     ["task", "run", str(recording.resolve()), "-l", "auto"]),
                    ({"recording_id": "1", "speakers": True},
                     ["task", "run", str(recording.resolve()), "--whisper"]),
                    ({"recording_id": "1", "qwen": False, "speakers": False},
                     ["task", "run", str(recording.resolve()), "--whisper", "--no-speakers"]),
                    ({"recording_id": "1", "speakers": False},
                     ["task", "run", str(recording.resolve()), "--no-speakers"]),
                ]
                for request, expected in cases:
                    with self.subTest(request=request):
                        result = await client.call_tool("submit_file_task", request)
                        self.assertFalse(result.isError, result.content)
                        self.assertEqual(result.structuredContent["id"], "a" * 32)
                        self.assertEqual(json.loads(arguments.read_text()), expected)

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
            original, task_id, document, params = _paragraph_audio_server(work)
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                name = "read_file_task_audio"
                arguments = {"task_id": task_id, "recording_id": "1", "paragraph_id": 0}
                page = (await client.call_tool("read_file_task", {"task_id": task_id})).structuredContent
                self.assertEqual(page["overlap_paragraph_ids"], [0])
                self.assertEqual(page["paragraphs"], document["paragraphs"])
                found = await client.call_tool("read_file_task", {"task_id": task_id, "query": "ＴＥＳＴ"})
                self.assertEqual(found.structuredContent, page)
                mixed = await client.call_tool("read_file_task", {"task_id": task_id, "query": "运行test 任务"})
                self.assertEqual(mixed.structuredContent, page)
                arguments["paragraph_id"] = found.structuredContent["paragraphs"][0]["id"]
                absent = await client.call_tool("read_file_task", {"task_id": task_id, "query": "15"})
                self.assertEqual(absent.structuredContent["paragraphs"], [])
                self.assertEqual(absent.structuredContent["fact_paragraph_ids"], [0])
                self.assertTrue((await client.call_tool("read_file_task",
                                                       {"task_id": "b" * 32, "query": "Test"})).isError)
                cue = await client.call_tool(name, dict(arguments, fact_index=0))
                self.assertFalse(cue.isError, cue.content)
                with wave.open(io.BytesIO(base64.b64decode(cue.content[0].data)), "rb") as excerpt:
                    self.assertEqual(excerpt.getnframes(), 8000)
                    self.assertEqual(excerpt.readframes(8000), struct.pack("<h", 1500) * 8000)
                for options in (dict(fact_index=1), dict(fact_index=-1), dict(fact_index=0, include_context=True)):
                    self.assertTrue((await client.call_tool(name, dict(arguments, **options))).isError)
                result = await client.call_tool(name, arguments)
                self.assertFalse(result.isError, result.content)
                self.assertEqual(len(result.content), 1)
                part = result.content[0]
                self.assertEqual((part.type, part.mimeType), ("audio", "audio/wav"))
                with wave.open(io.BytesIO(base64.b64decode(part.data)), "rb") as excerpt:
                    expected = struct.pack("<h", 1500) * 12000 + struct.pack("<h", 2500) * 4000
                    self.assertEqual((excerpt.getframerate(), excerpt.getnframes()), (16000, 16000))
                    self.assertEqual(excerpt.readframes(16000), expected)
                extended = await client.call_tool(name, dict(arguments, include_context=True))
                self.assertFalse(extended.isError, extended.content)
                with wave.open(io.BytesIO(base64.b64decode(extended.content[0].data)), "rb") as excerpt:
                    with wave.open(str(original), "rb") as source:
                        self.assertEqual(excerpt.readframes(48000), source.readframes(48000))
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
                mismatch = await client.call_tool(name, dict(arguments, include_context=True))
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

    async def test_qwen_mode_reports_only_recognized_decoder_settings(self):
        archive = dict(duration=1, paragraphs=[], model="mlx-community/Qwen3-ASR-1.7B-8bit#test",
                       language="English", qwen_language_mode="en")
        settings = dict(backend="mlx", language="Chinese", prompt="private words")
        cases = [(dict(archive, decoding_settings=dict(settings, language=language)), mode)
                 for language, mode in (("Chinese", "zh"), ("English", "en"), ("auto", "auto"),
                                        ("zh-en", "zh-en"), ("unknown", None), ([], None))]
        cases.extend([(archive, None), (dict(archive, decoding_settings=None), None),
                      (dict(archive, model="other", decoding_settings=settings), None)])
        with tempfile.TemporaryDirectory() as directory:
            files = []
            for i, (data, _) in enumerate(cases):
                path = Path(directory) / f"{i}.json"
                path.write_text(json.dumps(data))
                files.append(str(path))
            params = StdioServerParameters(command=sys.executable, args=[str(SERVER), *files])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                for path, (_, expected) in zip(files, cases):
                    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
                    result = await client.call_tool("read_transcript", {"document_id": digest})
                    self.assertFalse(result.isError, result.content)
                    page = result.structuredContent
                    self.assertEqual(page["document_id"], digest)
                    self.assertEqual(page.get("qwen_language_mode"), expected)
                    if expected is None:
                        self.assertNotIn("qwen_language_mode", page)
                    self.assertNotIn("private words", json.dumps(page))

    async def test_partial_timing_hints_require_matching_window_and_paragraph(self):
        archive = dict(duration=8, source=dict(sha256="f"*64, audio_start_ms=2000),
                       windows=[dict(end=5.9999), dict(end=8)],
                       paragraphs=[dict(id=0, start_ms=2000, end_ms=6000, overlap=False,
                                        timing="approximate", text="段尾。"),
                                   dict(id=1, start_ms=6000, end_ms=8000, overlap=False,
                                        timing="approximate", text="下一段")])
        entry = dict(window=0, status="partial", untimed_suffix="尾")
        playback = dict(status="available", windows=[entry, dict(window=1, status="aligned")])
        with tempfile.TemporaryDirectory() as directory:
            files = []
            for i, index in enumerate([playback, None, dict(playback, status="unavailable"),
                                       dict(playback, windows=[]), "legacy",
                                       *[dict(playback, windows=[dict(entry, **change), playback["windows"][1]])
                                         for change in (dict(window=1), dict(untimed_suffix="错"),
                                                        dict(untimed_suffix=""), dict(status="aligned"))]]):
                path = Path(directory) / f"{i}.json"
                path.write_text(json.dumps(dict(archive, playback=index)))
                files.append(path)
            params = StdioServerParameters(command=sys.executable, args=[str(SERVER), *map(str, files)])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                for i, path in enumerate(files):
                    result = await client.call_tool("read_transcript", dict(
                        document_id=hashlib.sha256(path.read_bytes()).hexdigest(), start=1))
                    self.assertFalse(result.isError, result.content)
                    page = result.structuredContent
                    self.assertEqual(page.get("partial_timing_paragraph_ids"), [0] if i == 0 else None)
                    self.assertNotIn("playback", page)
                    self.assertNotIn("windows", page)

    async def _check_page_references(self, client, document_id, source, paragraphs, archive):
        first = (await client.call_tool("read_transcript", {"document_id": document_id})).structuredContent
        self.assertEqual(first["source"], source)
        self.assertEqual(first["paragraphs"], paragraphs[:20])
        self.assertEqual(first["next_paragraph"], 20)
        self.assertEqual(first["fact_paragraph_ids"], [22])
        self.assertEqual(first["overlap_paragraph_ids"], [2, 22])
        self.assertIsNone(first["paragraphs"][2]["speaker"])
        self.assertEqual(first["paragraphs"][2]["speaker_hint"], "speaker_3")
        self.assertNotIn("speaker_hint", first["paragraphs"][0])
        self.assertEqual(first["fact_review"], archive["fact_review"])
        replacement = {"start_ms": 19000, "end_ms": 21000, "paragraph_ids": [19, 20],
                       "previous_text": "earlier automatic draft"}
        self.assertEqual(first["language_replacements"], [replacement])
        last = (await client.call_tool(
            "read_transcript", {"document_id": document_id, "start": first["next_paragraph"]}
        )).structuredContent
        self.assertEqual(last["paragraphs"], paragraphs[20:])
        self.assertEqual(last["language_replacements"], [replacement])
        self.assertEqual(last["overlap_paragraph_ids"], [2, 22])
        self.assertIsNone(last["next_paragraph"])
        return first, last, replacement

    async def test_read_only_session_with_paging_and_references(self):
        archive, source, paragraphs = _paged_transcript()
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

                first, last, replacement = await self._check_page_references(
                    client, document_id, source, paragraphs, archive)

                async def search(query, start=0):
                    result = await client.call_tool("read_transcript", {
                        "document_id": document_id, "query": query, "start": start,
                    })
                    self.assertFalse(result.isError, result.content)
                    return result.structuredContent

                self.assertEqual((await search("earlier automatic draft"))["paragraphs"], [])
                self.assertNotIn("language_replacements", await search("paragraph 18"))
                self.assertEqual((await search("一次性"))["language_replacements"], [replacement])
                matches = [p for p in paragraphs if "会议" in p["text"]]
                hits = await search("  会议   PARAGRAPH ")
                self.assertEqual(hits, dict(first, paragraphs=matches[:20], next_paragraph=22))
                self.assertEqual(await search("会议paragraph"), hits)
                more = await search("会议 paragraph", hits["next_paragraph"])
                # Other pages can intersect this window even if the returned hits do not.
                no_window = dict(last)
                del no_window["language_replacements"]
                self.assertEqual(more, dict(no_window, paragraphs=matches[20:]))
                self.assertEqual((await search("NEEDN’T pay +3.5%"))["paragraphs"], [paragraphs[3]])
                for query in ("-3.5%", ".*", "next week", "speaker_3", "费用会议"):
                    self.assertEqual(await search(query), dict(no_window, paragraphs=[], next_paragraph=None))
                self.assertEqual((await search("费用", 21))["paragraphs"], [])

                for args, message in [
                    ({"document_id": document_id, "query": "  "}, "query"),
                    ({"document_id": str(private), "query": "会议"}, "Unknown transcript"),
                    ({"document_id": str(private)}, "Unknown transcript"),
                    ({"document_id": hashlib.sha256(private.read_bytes()).hexdigest()}, "Unknown transcript"),
                    ({"document_id": document_id, "start": -1}, "start"),
                    ({"document_id": document_id, "start": 25}, "start"),
                ]:
                    result = await client.call_tool("read_transcript", args)
                    self.assertTrue(result.isError)
                    self.assertIn(message, result.content[0].text)
            self.assertEqual(hashlib.sha256(supplied.read_bytes()).hexdigest(), document_id)

    async def test_mixed_search_preserves_word_number_and_speaker_boundaries(self):
        texts = ["用 API 接口", "用ＡＰＩ接口", "New York", "报表 Q 2", "甲 三 B", "A -5%",
                 "变更 API，接口", "对接", "API 服务", "取消", "API 合约"]
        rows = [dict(id=i, start_ms=i*1000, end_ms=(i+1)*1000, text=t, overlap=False,
                     speaker="speaker_1", timing="approximate") for i, t in enumerate(texts)]
        rows[-1]["speaker"] = "speaker_2"
        with tempfile.TemporaryDirectory() as directory:
            supplied = Path(directory) / "mixed.json"
            raw = json.dumps(dict(duration=len(rows), paragraphs=rows)).encode()
            supplied.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            params = StdioServerParameters(command=sys.executable, args=[str(SERVER), str(supplied)])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()

                async def search(query):
                    result = await client.call_tool("read_transcript", {"document_id": digest, "query": query})
                    self.assertFalse(result.isError, result.content)
                    self.assertEqual(result.structuredContent["document_id"], digest)
                    return result.structuredContent

                for query in ("用api接口", "用 ＡＰＩ 接口", "用\tApi接口"):
                    self.assertEqual((await search(query))["paragraphs"], rows[:2])
                cross = await search("对接 API服务")
                self.assertEqual(cross["paragraphs"], [rows[7]])
                self.assertEqual(cross["continuations"], [rows[8]])
                for query in ("NewYork", "报表Q2", "三B", "A-5%", "变更API接口", "取消 API合约"):
                    self.assertEqual((await search(query))["paragraphs"], [], query)
            self.assertEqual(supplied.read_bytes(), raw)

    async def test_search_keeps_both_sides_of_a_split_phrase(self):
        texts = ["这些东西"] * 19 + ["这些东", "西", "这些东西", "we need", "more time",
                                        "预算三", "十万元", "财务报", "告"]
        rows = [dict(id=i, start_ms=i*1000, end_ms=(i+1)*1000, text=t, overlap=False,
                     speaker="speaker_1", timing="approximate") for i, t in enumerate(texts)]
        rows[20].update(overlap=True, speaker=None, speaker_hint="speaker_1")
        rows[-1]["speaker"] = "speaker_2"
        with tempfile.TemporaryDirectory() as directory:
            supplied = Path(directory) / "split.json"
            supplied.write_text(json.dumps(dict(duration=len(rows), paragraphs=rows)), encoding="utf-8")
            document_id = hashlib.sha256(supplied.read_bytes()).hexdigest()
            params = StdioServerParameters(command=sys.executable, args=[str(SERVER), str(supplied)])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()

                async def search(query, start=0):
                    result = await client.call_tool("read_transcript", {
                        "document_id": document_id, "query": query, "start": start,
                    })
                    self.assertFalse(result.isError, result.content)
                    return result.structuredContent

                page = await search("这些东西")
                self.assertEqual(page["paragraphs"], rows[:20])
                self.assertEqual(page["continuations"], [rows[20]])
                self.assertIsNone(page["continuations"][0]["speaker"])
                self.assertEqual(page["next_paragraph"], 21)
                last = await search("这些东西", page["next_paragraph"])
                self.assertEqual(last["paragraphs"], [rows[21]])
                self.assertIsNone(last["next_paragraph"])
                self.assertNotIn("continuations", last)
                self.assertEqual((await search("NEED more"))["continuations"], [rows[23]])
                for query in ("needmore", "三十万", "财务报告"):
                    self.assertFalse((await search(query))["paragraphs"])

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
                {"duration": 1, "paragraphs": [paragraph], "language_checks": [
                    {"start": 0, "end": 1, "replaced": True,
                     "original": {"start": 0.2, "end": 1, "result": {"text": "wrong interval"}}}]},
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
