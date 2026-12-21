import AppKit
import CryptoKit
import DictationCore
import XCTest
@testable import ASRDictation

final class DraftComparisonTests: XCTestCase {
    @MainActor
    func testCompareSavedDraftsAndReopenWithoutAlteringOriginals() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let bin = folder.appendingPathComponent("venv/bin")
        try FileManager.default.createDirectory(at: bin, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        var repo = URL(fileURLWithPath: #filePath)
        for _ in 0..<7 { repo.deleteLastPathComponent() }
        try FileManager.default.createSymbolicLink(at: folder.appendingPathComponent("asr"),
            withDestinationURL: repo.appendingPathComponent("src/adapters/recognition/qwen"))
        // Apple's Python launcher looks up the executable by name.
        let python = bin.appendingPathComponent("python")
        try Data("#!/bin/sh\nexec /usr/bin/python3 \"$@\"\n".utf8).write(to: python)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: python.path)
        XCTAssertTrue(DraftComparison.installed(at: folder))
        let audio = folder.appendingPathComponent("例会.wav")
        try Data("original".utf8).write(to: audio)
        let digest = SHA256.hash(data: try Data(contentsOf: audio)).map { String(format: "%02x", $0) }.joined()
        let a = folder.appendingPathComponent("例会.asr.json")
        let b = folder.appendingPathComponent("另一稿.json")
        let text = """
        {"source":{"sha256":"\(digest)","file_name":"例会.wav"},"duration":5,"paragraphs":[
          {"id":0,"start_ms":0,"end_ms":5000,"timing":"approximate","overlap":false,
           "speaker":"speaker_1","text":"We will not accept this order"}]}
        """
        let original = Data(text.utf8)
        let alt = Data(text.replacingOccurrences(of: "will not", with: "will").utf8)
        try original.write(to: a)
        try alt.write(to: b)
        let source = try FileTranscription.Output.open(a)
        let result = try await DraftComparison.review(source, alternate: b, root: folder)
        XCTAssertNil(result.file)
        XCTAssertEqual(result.document.comparisonCount, 1)
        XCTAssertEqual(result.document.text, source.document.text)
        let windows = MeetingWindows()
        defer { windows.open.forEach { $0.close() } }
        let primary = windows.show(source)
        XCTAssertTrue(windows.canQuit())
        let controller = windows.show(result, title: "对照结果")
        primary.close()
        let another = windows.show(result, title: "第二次对照")
        XCTAssertEqual(windows.open.count, 2)
        XCTAssertFalse(windows.canQuit())
        let secondWindow = try XCTUnwrap(another.window)
        secondWindow.performClose(nil)
        let prompt = try XCTUnwrap(secondWindow.attachedSheet)
        XCTAssertEqual(windows.open.count, 2)
        let closed = expectation(forNotification: NSWindow.willCloseNotification, object: secondWindow)
        secondWindow.endSheet(prompt, returnCode: .alertSecondButtonReturn)
        await fulfillment(of: [closed], timeout: 3)
        XCTAssertEqual(windows.open.count, 1)
        XCTAssertTrue(windows.open.first === controller)
        XCTAssertFalse(windows.canQuit())
        XCTAssertTrue(try XCTUnwrap(controller.window).isDocumentEdited)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        XCTAssertTrue(view.string.contains("对照稿（未采纳）"))
        XCTAssertTrue(view.string.contains("否定词有分歧"))
        XCTAssertThrowsError(try controller.save(to: a))
        XCTAssertFalse(windows.canQuit())
        try controller.save(to: folder)
        XCTAssertFalse(try XCTUnwrap(controller.window).isDocumentEdited)
        XCTAssertTrue(windows.canQuit())
        controller.window?.performClose(nil)
        XCTAssertTrue(windows.open.isEmpty)
        let reopened = try FileTranscription.Output.open(folder.appendingPathComponent("例会.asr-2.json"))
        let check = try XCTUnwrap(reopened.document.paragraphs.first?.factChecks.first)
        XCTAssertEqual(check.compared_document_id, SHA256.hash(data: alt).map { String(format: "%02x", $0) }.joined())
        XCTAssertEqual(reopened.document.comparisonID, check.compared_document_id)
        XCTAssertEqual(reopened.document.paragraphs.first?.speaker, "speaker_1")
        XCTAssertEqual(try String(contentsOf: folder.appendingPathComponent("例会.asr-2.txt"), encoding: .utf8), source.document.text)
        XCTAssertEqual(try Data(contentsOf: a), original)
        XCTAssertEqual(try Data(contentsOf: b), alt)
        try Data(text.replacingOccurrences(of: digest, with: String(repeating: "0", count: 64)).utf8).write(to: b)
        do {
            _ = try await DraftComparison.review(source, alternate: b, root: folder)
            XCTFail("Mismatched recording accepted")
        } catch let error as CocoaError { XCTAssertEqual(error.code, .fileReadCorruptFile) }
    }
}
