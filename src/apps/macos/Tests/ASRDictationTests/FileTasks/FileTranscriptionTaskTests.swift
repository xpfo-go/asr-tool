import CryptoKit
import Foundation
import XCTest
@testable import ASRDictation

@MainActor
final class FileTranscriptionTaskTests: XCTestCase {
    func testRemoteRequiresExplicitSelection() throws {
        let token = String(repeating: "x", count: 32)
        let base = ["ASR_SERVER": "https://wrong.example", "ASR_HTTP_TOKEN": token, "ASR_TOKEN": token,
                    "ASR_EXTRA_TOKENS": token, "PATH": "/bin"]
        XCTAssertEqual(RemoteEndpoint.environment(base, for: nil), ["PATH": "/bin"])
        XCTAssertNil(RemoteEndpoint(address: "http://example.org", token: token))
        XCTAssertNil(RemoteEndpoint(address: "https://name@example.org", token: token))
        XCTAssertNil(RemoteEndpoint(address: "https://example.org", token: "short"))
        let open = try XCTUnwrap(RemoteEndpoint(address: "https://example.org", token: ""))
        XCTAssertEqual(RemoteEndpoint.environment(base, for: open), ["ASR_SERVER": open.address, "PATH": "/bin"])
        let endpoint = try XCTUnwrap(RemoteEndpoint(address: "http://127.0.0.1:8765", token: token))
        XCTAssertEqual(RemoteEndpoint.environment(base, for: endpoint),
                       ["ASR_SERVER": endpoint.address, "ASR_TOKEN": token, "PATH": "/bin"])
    }

    private func fixtureScript(in directory: URL, body: String) throws -> (URL, URL, String) {
        let recording = directory.appendingPathComponent("meeting.wav")
        let recordingData = Data("synthetic audio fixture".utf8)
        try recordingData.write(to: recording)
        let digest = SHA256.hash(data: recordingData).map { String(format: "%02x", $0) }.joined()
        let executable = directory.appendingPathComponent("asr-tool")
        try body.replacingOccurrences(of: "SOURCE_HASH", with: digest)
            .write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700],
                                               ofItemAtPath: executable.path)
        return (executable, recording, digest)
    }

    func testRemoteSubmissionAndResultUseSelectedServerAndOriginalAudio() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try fixtureScript(in: directory, body: #"""
#!/bin/sh
[ "$ASR_SERVER" = "https://asr.example" ] && [ "${#ASR_TOKEN}" = 32 ] || exit 1
case "$2" in
    run)
        [ "$5" = --qwen ] || exit 2
        echo '{"id":"0123456789abcdef0123456789abcdef","state":"succeeded"}'
        ;;
    result)
        echo '{"duration":1,"source":{"sha256":"SOURCE_HASH","file_name":"recording.wav"},"paragraphs":[{"id":0,"start_ms":0,"end_ms":500,"overlap":false,"timing":"estimated","text":"hello"}]}'
        ;;
    *) exit 1 ;;
esac
"""#)
        let remote = try XCTUnwrap(RemoteEndpoint(address: "https://asr.example", token: String(repeating: "x", count: 32)))
        let job = FileTranscription(executable: executable, remote: remote)
        let finished = expectation(description: "verified remote draft")
        job.completion = { result in
            defer { finished.fulfill() }
            guard case .success(let output) = result else { return XCTFail("Expected a verified remote draft") }
            XCTAssertEqual(output.document.text, "hello\n")
            XCTAssertEqual(output.recording?.url, recording)
        }
        job.start(file: recording, terms: "", configuration: nil, draftLanguage: .chinese)
        await fulfillment(of: [finished], timeout: 5)
    }

    func testStreamsWindowProgressAndPublishesTaskResult() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try resultFixture(in: directory)
        let finished = expectation(description: "task result is published")
        let task = FileTranscription(executable: executable)
        var updates: [String] = []
        task.progress = { updates.append($0) }
        task.completion = { result in
            defer { finished.fulfill() }
            guard case .success(let output) = result else {
                return XCTFail("Expected the shared task result")
            }
            XCTAssertEqual(output.taskID, "0123456789abcdef0123456789abcdef")
            XCTAssertEqual(output.document.text, "hello\n")
            XCTAssertTrue(output.file.map { FileManager.default.fileExists(atPath: $0.path) } == true)
            XCTAssertEqual(output.recording?.url, recording)
        }
        task.start(file: recording, terms: "term", configuration: nil)
        await fulfillment(of: [finished], timeout: 5)
        XCTAssertTrue(updates.contains("正在本地转写录音"))
        XCTAssertTrue(updates.contains("正在转写录音 50%"))
        XCTAssertTrue(updates.contains("正在转写录音 100%"))
        XCTAssertTrue(updates.contains("正在复核录音 1/2"))
        XCTAssertFalse(updates.contains("正在复核录音 7/10"))
    }

    func testBilingualReviewIsOptInAndFailureSurvivesExport() async throws {
        XCTAssertEqual(FileTranscription.DraftLanguage.automatic.arguments, ["--qwen", "-l", "auto"])
        XCTAssertEqual(FileTranscription.DraftLanguage.bilingual.arguments, ["--qwen", "-l", "zh-en"])
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try fixtureScript(in: directory, body: #"""
#!/bin/sh
if [ "$2" = result ]; then
    echo '{"duration":2,"warnings":["language_check_unavailable"],"text":"Hi","primary_text":"Hi","speakers_available":false,"source":{"sha256":"SOURCE_HASH","file_name":"meeting.wav"},"paragraphs":[{"id":0,"start_ms":0,"end_ms":2000,"overlap":false,"timing":"approximate","text":"Hi"}]}'
    exit 0
fi
[ "$#" = 7 ] && [ "$5" = --qwen ] && [ "$6" = -l ] && [ "$7" = zh-en ] || exit 1
echo '{"id":"0123456789abcdef0123456789abcdef","state":"succeeded"}'
"""#)
        let task = FileTranscription(executable: executable)
        let finished = expectation(description: "draft published")
        var result: Result<FileTranscription.Output, Error>?
        task.completion = { result = $0; finished.fulfill() }
        task.start(file: recording, terms: "unused", configuration: nil, draftLanguage: .bilingual)
        await fulfillment(of: [finished], timeout: 5)
        let file = try XCTUnwrap(XCTUnwrap(result).get().file)
        let reopened = try FileTranscription.Output.open(file)
        XCTAssertTrue(reopened.document.languageCheckUnavailable)
        XCTAssertFalse(reopened.document.speakerAnalysisUnavailable)
        XCTAssertEqual(reopened.document.text, "Hi\n")
    }

    func testChineseDraftUsesTaskModeWithoutTerminologyOrSpeakerInference() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, digest) = try fixtureScript(in: directory, body: #"""
#!/bin/sh
if [ "$2" = result ]; then
    echo '{"duration":2,"model":"test-mlx","windows":[{"start":0}],"text":"确认 API。","speakers_available":false,"source":{"sha256":"SOURCE_HASH","file_name":"target.wav"},"paragraphs":[{"id":0,"start_ms":0,"end_ms":2000,"overlap":false,"timing":"approximate","text":"确认 API。"}]}'
    exit 0
fi
[ "$#" = 7 ] && [ "$2" = run ] && [ "$4" = --progress ] && [ "$5" = --qwen ] && [ "$6" = -l ] && [ "$7" = zh ] || exit 1
echo '{"id":"0123456789abcdef0123456789abcdef","state":"succeeded"}'
"""#)
        let task = FileTranscription(executable: executable)
        let finished = expectation(description: "draft published")
        var result: Result<FileTranscription.Output, Error>?
        task.completion = { result = $0; finished.fulfill() }
        task.start(file: recording, terms: "unused", configuration: nil, draftLanguage: .chinese)
        await fulfillment(of: [finished], timeout: 5)
        let output = try XCTUnwrap(result).get()
        let reopened = try FileTranscription.Output.open(XCTUnwrap(output.file))
        let saved = try Data(contentsOf: XCTUnwrap(output.file))
        let draft = try XCTUnwrap(JSONSerialization.jsonObject(with: saved) as? [String: Any])
        XCTAssertEqual(draft["model"] as? String, "test-mlx")
        XCTAssertEqual(draft["windows"] as? [[String: Int]], [["start": 0]])
        XCTAssertEqual(draft["text"] as? String, "确认 API。")
        XCTAssertEqual(reopened.document.sourceSHA256, digest)
        XCTAssertEqual(reopened.document.text, "确认 API。\n")
        XCTAssertEqual(reopened.document.paragraphs.first?.timing, .approximate)
        XCTAssertEqual(reopened.recording?.url, recording)
    }

    func testMeetingDraftExportsAnonymousLabelsAndPreservesOriginalText() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try fixtureScript(in: directory, body: #"""
#!/bin/sh
if [ "$2" = result ]; then
    echo '{"duration":2,"text":"确认。好。","speakers_available":true,"source":{"sha256":"SOURCE_HASH","file_name":"meeting.wav"},"paragraphs":[{"id":0,"start_ms":0,"end_ms":800,"speaker":"speaker_1","overlap":false,"timing":"approximate","text":"确认。"},{"id":1,"start_ms":850,"end_ms":1200,"speaker":null,"overlap":true,"timing":"approximate","text":"好。"}]}'
    exit 0
fi
[ "$#" = 7 ] && [ "$5" = --qwen-meeting ] && [ "$6" = -l ] && [ "$7" = zh ] || exit 1
echo '{"id":"0123456789abcdef0123456789abcdef","state":"succeeded"}'
"""#)
        let task = FileTranscription(executable: executable)
        let finished = expectation(description: "meeting draft published")
        var result: Result<FileTranscription.Output, Error>?
        task.completion = { result = $0; finished.fulfill() }
        task.start(file: recording, terms: "unused", configuration: nil, draftLanguage: .chineseMeeting)
        await fulfillment(of: [finished], timeout: 5)
        let output = try XCTUnwrap(result).get()
        let reopened = try FileTranscription.Output.open(XCTUnwrap(output.file))
        let saved = try Data(contentsOf: XCTUnwrap(output.file))
        let draft = try XCTUnwrap(JSONSerialization.jsonObject(with: saved) as? [String: Any])
        XCTAssertEqual(draft["text"] as? String, "确认。好。")
        XCTAssertTrue(reopened.document.text.contains("[说话人 1] 确认。"))
        XCTAssertTrue(reopened.document.text.contains("[重叠发言] 好。"))
        XCTAssertFalse(reopened.document.speakerAnalysisUnavailable)
    }

    func testEnglishMeetingUsesAutomaticLanguageWithoutTerms() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try fixtureScript(in: directory, body: #"""
#!/bin/sh
if [ "$2" = result ]; then
    echo '{"duration":2,"source":{"sha256":"SOURCE_HASH","file_name":"meeting.wav"},"paragraphs":[{"id":0,"start_ms":0,"end_ms":2000,"overlap":false,"timing":"approximate","text":"Budget"}]}'
    exit 0
fi
[ "$#" = 7 ] && [ "$5" = --qwen ] && [ "$6" = -l ] && [ "$7" = auto ] || exit 1
echo '{"id":"0123456789abcdef0123456789abcdef","state":"succeeded"}'
"""#)
        let task = FileTranscription(executable: executable)
        let finished = expectation(description: "English draft published")
        var result: Result<FileTranscription.Output, Error>?
        task.completion = { result = $0; finished.fulfill() }
        task.start(file: recording, terms: "unused", configuration: nil, draftLanguage: .automatic)
        await fulfillment(of: [finished], timeout: 5)
        let output = try XCTUnwrap(result).get()
        XCTAssertEqual(output.document.text, "Budget\n")
        XCTAssertEqual(try Data(contentsOf: XCTUnwrap(output.file)), output.rawDraft)
    }

    func testCompletedDraftStreamsWithoutAnotherTemporaryFile() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try fixtureScript(in: directory, body: #"""
#!/bin/sh
if [ "$2" = result ]; then
    [ -p /dev/stdout ] || exit 4
    /usr/bin/awk 'BEGIN { printf "%1048576s", "" }'
    echo '{"duration":1,"source":{"sha256":"SOURCE_HASH","file_name":"meeting.wav"},"paragraphs":[{"id":0,"start_ms":0,"end_ms":500,"speaker":null,"overlap":false,"timing":"estimated","text":"末尾"}]}'
    exit 0
fi
echo '{"id":"0123456789abcdef0123456789abcdef","state":"succeeded"}'
"""#)
        let task = FileTranscription(executable: executable)
        let finished = expectation(description: "read beyond pipe capacity")
        var result: Result<FileTranscription.Output, Error>?
        task.completion = { result = $0; finished.fulfill() }
        task.start(file: recording, terms: "", configuration: nil, draftLanguage: .chinese)
        await fulfillment(of: [finished], timeout: 10)
        let output = try XCTUnwrap(result).get()
        XCTAssertEqual(output.document.text, "末尾\n")
        let draft = try XCTUnwrap(output.rawDraft)
        XCTAssertGreaterThan(draft.count, 1_048_576)
        XCTAssertEqual(try Data(contentsOf: XCTUnwrap(output.file)), draft)
    }

    func testKeepsTranscriptWhenRecordingDirectoryIsReadOnly() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let locked = directory.appendingPathComponent("read-only")
        try FileManager.default.createDirectory(at: locked, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, digest) = try resultFixture(in: locked)
        let previous = locked.appendingPathComponent("meeting.asr.json")
        try Data("existing transcript".utf8).write(to: previous)
        try FileManager.default.setAttributes([.posixPermissions: 0o500], ofItemAtPath: locked.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: locked.path) }
        let finished = expectation(description: "transcript stays readable")
        let task = FileTranscription(executable: executable)
        var result: Result<FileTranscription.Output, Error>?
        task.completion = { result = $0; finished.fulfill() }
        task.start(file: recording, terms: "", configuration: nil)
        await fulfillment(of: [finished], timeout: 5)

        var output = try XCTUnwrap(result).get()
        XCTAssertNil(output.file)
        XCTAssertEqual(output.document.text, "hello\n")
        XCTAssertEqual(output.document.sourceSHA256, digest)
        XCTAssertEqual(output.recording?.url, recording)
        XCTAssertEqual(try String(contentsOf: previous, encoding: .utf8), "existing transcript")
        XCTAssertEqual(try Set(FileManager.default.contentsOfDirectory(atPath: locked.path)),
                       ["asr-tool", "meeting.wav", "meeting.asr.json"])

        let occupied = directory.appendingPathComponent("meeting.asr.json")
        try Data("another transcript".utf8).write(to: occupied)
        try output.export(to: directory)
        let archive = try XCTUnwrap(output.file)
        XCTAssertEqual(archive.lastPathComponent, "meeting.asr-2.json")
        XCTAssertEqual(output.textFile?.lastPathComponent, "meeting.asr-2.txt")
        var reopened = try FileTranscription.Output.open(archive)
        XCTAssertEqual(reopened.document.sourceSHA256, digest)
        XCTAssertNil(reopened.recording, "The read-only source lives in a different folder")
        try reopened.export(to: directory)
        XCTAssertEqual(reopened.file?.lastPathComponent, "meeting.asr-3.json")
        XCTAssertEqual(try Data(contentsOf: XCTUnwrap(reopened.file)), try Data(contentsOf: archive))
        reopened.recording = MeetingRecording(url: recording, sha256: digest)
        try await reopened.recording?.verify()
        XCTAssertEqual(try String(contentsOf: XCTUnwrap(output.textFile), encoding: .utf8), "hello\n")
        XCTAssertEqual(try String(contentsOf: occupied, encoding: .utf8), "another transcript")
        XCTAssertEqual(try SHA256.hash(data: Data(contentsOf: recording)).map { String(format: "%02x", $0) }.joined(), digest)
    }

    func testParseableResultWithFailedExitDoesNotPublish() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try resultFixture(in: directory, exitCode: 4)
        let task = FileTranscription(executable: executable)
        let finished = expectation(description: "failed result delivery")
        task.completion = { result in
            if case .success = result { XCTFail("Do not publish a failed export") }
            finished.fulfill()
        }
        task.start(file: recording, terms: "", configuration: nil)
        await fulfillment(of: [finished], timeout: 5)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: directory.path).sorted(),
                       ["asr-tool", "meeting.wav"])
    }

    private func resultFixture(in directory: URL, exitCode: Int = 0) throws -> (URL, URL, String) {
        try fixtureScript(in: directory, body: #"""
#!/bin/sh
if [ "$2" = result ]; then
cat <<'JSON'
{"duration":1,"speakers_available":false,"source":{"sha256":"SOURCE_HASH"},"paragraphs":[{"id":0,"start_ms":0,"end_ms":500,"speaker":null,"overlap":false,"timing":"estimated","text":"hello"}]}
JSON
    exit \#(exitCode)
fi
[ "$4" = --progress ] || exit 1
printf '%s\n' '{"id":"0123456789abcdef0123456789abcdef","state":"queued"}'
echo '[INFO] 自动选优: 7/10' >&2
printf '%s\n' '{"id":"0123456789abcdef0123456789abcdef","state":"running","progress":{"phase":"transcribing","completed":1,"total":2}}'
printf '%s\n' '{"id":"0123456789abcdef0123456789abcdef","state":"running","progress":{"phase":"transcribing","completed":2,"total":2}}'
printf '%s\n' '{"id":"0123456789abcdef0123456789abcdef","state":"running","progress":{"phase":"reviewing","completed":1,"total":2}}'
printf '%s\n' '{"id":"0123456789abcdef0123456789abcdef","state":"succeeded"}'
"""#)
    }

    func testCancellingWindowProgressStopsTheNativeTask() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let marker = directory.appendingPathComponent("terminated")
        let (executable, recording, _) = try fixtureScript(in: directory, body: #"""
#!/bin/sh
trap 'echo stopped > "MARKER"; exit 130' TERM
printf '%s\n' '{"id":"fedcba9876543210fedcba9876543210","state":"queued"}'
printf '%s\n' '{"id":"fedcba9876543210fedcba9876543210","state":"running","progress":{"phase":"transcribing","completed":1,"total":4}}'
while :; do /bin/sleep 0.05; done
"""#.replacingOccurrences(of: "MARKER", with: marker.path))
        let finished = expectation(description: "cancellation reaches the task process")
        let task = FileTranscription(executable: executable)
        task.progress = { message in
            if message == "正在转写录音 25%" { task.cancel() }
        }
        task.completion = { result in
            guard case .failure(let error) = result else {
                XCTFail("Cancellation must not publish a transcript")
                finished.fulfill()
                return
            }
            XCTAssertTrue(error is CancellationError)
            finished.fulfill()
        }
        task.start(file: recording, terms: "", configuration: nil)
        await fulfillment(of: [finished], timeout: 5)
        XCTAssertTrue(FileManager.default.fileExists(atPath: marker.path))
        XCTAssertEqual(task.retryID, "fedcba9876543210fedcba9876543210")
    }

    func testRetryUsesStoredOptionsAndChecksParentAndOriginalBeforeExport() async throws {
        let parent = String(repeating: "a", count: 32)
        for scenario in ["valid", "wrongParent", "changedRecording"] {
            let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            defer { try? FileManager.default.removeItem(at: folder) }
            let reported = scenario == "wrongParent" ? String(repeating: "c", count: 32) : parent
            let (binary, file, _) = try fixtureScript(in: folder, body: """
            #!/bin/sh
            if [ "$2" = result ]; then
              echo '{"source":{"file_name":"meeting.wav","sha256":"SOURCE_HASH"},"duration":1,"paragraphs":[{"id":0,"start_ms":0,"end_ms":1000,"text":"保留","timing":"approximate","overlap":false}]}'
              exit 0
            fi
            [ "$#" = 4 ] && [ "$2" = retry ] && [ "$3" = "\(parent)" ] && [ "$4" = --progress ] || exit 1
            echo '{"id":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","state":"queued","previous_id":"\(reported)"}'
            echo '{"id":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","state":"running","previous_id":"\(reported)","progress":{"phase":"transcribing","completed":3,"total":4}}'
            echo '{"id":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","state":"succeeded","previous_id":"\(reported)"}'
            """)
            if scenario == "changedRecording" { try Data("changed".utf8).write(to: file) }
            let task = FileTranscription(executable: binary)
            var updates = [String]()
            task.progress = { updates.append($0) }
            let finished = expectation(description: scenario)
            var result: Result<FileTranscription.Output, Error>?
            task.completion = { result = $0; finished.fulfill() }
            task.start(file: file, terms: "unused", configuration: nil, draftLanguage: .chinese,
                       checkFacts: true, retrying: parent)
            await fulfillment(of: [finished], timeout: 5)
            let outcome = try XCTUnwrap(result)
            XCTAssertNil(task.retryID)
            if scenario == "valid" {
                let output = try outcome.get()
                XCTAssertEqual(output.taskID, String(repeating: "b", count: 32))
                XCTAssertEqual(output.document.text, "保留\n")
                XCTAssertTrue(updates.contains("正在转写录音 75%"))
                XCTAssertEqual(try Data(contentsOf: XCTUnwrap(output.file)), output.rawDraft)
            } else {
                XCTAssertThrowsError(try outcome.get())
                XCTAssertFalse(FileManager.default.fileExists(atPath: folder.appendingPathComponent("meeting.asr.json").path))
            }
        }
    }

    func testMissingModelExplainsHowToRecoverWithoutPublishing() async throws {
        let error = try await runUnsuccessfulTask(events: """
        {"id":"0123456789abcdef0123456789abcdef","state":"queued"}
        {"id":"0123456789abcdef0123456789abcdef","state":"failed","error_code":"model_unavailable"}
        """, exitCode: 4)

        XCTAssertEqual(error.localizedDescription, "缺少转写模型，请在菜单栏“模型管理…”中准备模型后重试")
    }

    func testMissingQwenDoesNotSuggestDownloadingDictationModels() async throws {
        let error = try await runUnsuccessfulTask(events: """
        {"id":"0123456789abcdef0123456789abcdef","state":"queued"}
        {"id":"0123456789abcdef0123456789abcdef","state":"failed","error_code":"qwen_unavailable"}
        """, exitCode: 4)

        XCTAssertEqual(error.localizedDescription, "本地 Qwen 未就绪，请检查 Qwen 模型和运行环境后重试")
    }

    func testDraftStorageFailureExplainsRetryWithoutFetchingResult() async throws {
        let error = try await runUnsuccessfulTask(events: """
        {"id":"0123456789abcdef0123456789abcdef","state":"queued"}
        {"id":"0123456789abcdef0123456789abcdef","state":"failed","error_code":"result_storage_failed"}
        """, exitCode: 4)

        XCTAssertEqual(error.localizedDescription, "稿件未保存，请检查可用磁盘空间和写入权限后从头重试")
    }

    func testRejectsFailureFromAnotherTask() async throws {
        let error = try await runUnsuccessfulTask(events: """
        {"id":"0123456789abcdef0123456789abcdef","state":"queued"}
        {"id":"fedcba9876543210fedcba9876543210","state":"failed","error_code":"model_unavailable"}
        """, exitCode: 4)

        XCTAssertEqual((error as? CocoaError)?.code, .fileReadUnknown)
    }

    func testRejectsSuccessWhenNativeProcessFails() async throws {
        let error = try await runUnsuccessfulTask(events: """
        {"id":"0123456789abcdef0123456789abcdef","state":"succeeded"}
        """, exitCode: 4)

        XCTAssertEqual((error as? CocoaError)?.code, .fileReadUnknown)
    }

    private func runUnsuccessfulTask(events: String, exitCode: Int) async throws -> Error {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try fixtureScript(in: directory, body: """
        #!/bin/sh
        if [ "$2" = result ]; then
            touch "$(dirname "$0")/result-requested"
            exit 1
        fi
        cat <<'JSON'
        \(events)
        JSON
        exit \(exitCode)
        """)
        let finished = expectation(description: "failed task finishes without publishing")
        let task = FileTranscription(executable: executable)
        var failure: Error?
        task.completion = { result in
            switch result {
            case .success: XCTFail("A failed task must not publish a transcript")
            case .failure(let error): failure = error
            }
            finished.fulfill()
        }
        task.start(file: recording, terms: "", configuration: nil)
        await fulfillment(of: [finished], timeout: 5)
        let files = try FileManager.default.contentsOfDirectory(atPath: directory.path)
        XCTAssertEqual(files.sorted(), ["asr-tool", "meeting.wav"])
        return try XCTUnwrap(failure)
    }
}
