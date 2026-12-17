import CryptoKit
import Foundation
import XCTest
@testable import ASRDictation

@MainActor
final class FileTranscriptionTaskTests: XCTestCase {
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

    func testStreamsWindowProgressAndPublishesTaskResult() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, _) = try successfulFixture(in: directory)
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

    func testKeepsTranscriptWhenRecordingDirectoryIsReadOnly() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let locked = directory.appendingPathComponent("read-only")
        try FileManager.default.createDirectory(at: locked, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let (executable, recording, digest) = try successfulFixture(in: locked)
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
        XCTAssertEqual(try FileTranscription.Output.open(archive).document.sourceSHA256, digest)
        XCTAssertEqual(try String(contentsOf: XCTUnwrap(output.textFile), encoding: .utf8), "hello\n")
        XCTAssertEqual(try String(contentsOf: occupied, encoding: .utf8), "another transcript")
        XCTAssertEqual(try SHA256.hash(data: Data(contentsOf: recording)).map { String(format: "%02x", $0) }.joined(), digest)
    }

    private func successfulFixture(in directory: URL) throws -> (URL, URL, String) {
        try fixtureScript(in: directory, body: #"""
#!/bin/sh
if [ "$2" = result ]; then
cat <<'JSON'
{"duration":1,"speakers_available":false,"source":{"sha256":"SOURCE_HASH"},"paragraphs":[{"id":0,"start_ms":0,"end_ms":500,"speaker":null,"overlap":false,"timing":"estimated","text":"hello"}]}
JSON
    exit 0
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
    }

    func testMissingModelExplainsHowToRecoverWithoutPublishing() async throws {
        let error = try await runUnsuccessfulTask(events: """
        {"id":"0123456789abcdef0123456789abcdef","state":"queued"}
        {"id":"0123456789abcdef0123456789abcdef","state":"failed","error_code":"model_unavailable"}
        """, exitCode: 4)

        XCTAssertEqual(error.localizedDescription, "缺少转写模型，请重新打开应用")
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
