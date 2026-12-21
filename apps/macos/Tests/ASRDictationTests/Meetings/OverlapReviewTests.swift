import AppKit
import AVFoundation
import CryptoKit
import DictationCore
import XCTest
@testable import ASRDictation

final class OverlapReviewTests: XCTestCase {
    private func document(start: Int, end: Int, duration: Int = 60) throws -> MeetingDocument {
        try MeetingDocument(data: Data("""
        {"duration":\(duration),"source":{"sha256":"\(String(repeating: "a", count: 64))"},
         "paragraphs":[{"id":0,"start_ms":\(start),"end_ms":\(end),"text":"原稿",
                        "timing":"approximate","overlap":false}]}
        """.utf8))
    }

    func testIntervalClampsAndCoversLongWindows() throws {
        func intervals(_ start: Int, _ end: Int, _ duration: Int = 60) throws -> [Range<Int>] {
            let doc = try document(start: start, end: end, duration: duration)
            return OverlapReview.intervals(try XCTUnwrap(doc.paragraphs.first), duration: Double(duration))
        }
        XCTAssertEqual(try intervals(100, 500), [0..<12000])
        XCTAssertEqual(try intervals(10000, 12000), [5000..<17000])
        XCTAssertEqual(try intervals(59000, 60000), [48000..<60000])
        XCTAssertEqual(try intervals(0, 5700, 6), [0..<6000])
        XCTAssertEqual(try intervals(35000, 60000), [35000..<47000, 47000..<59000, 48000..<60000])
        XCTAssertTrue(try intervals(100, 100).isEmpty)
    }

    func testRejectsMismatchedOrPartialReview() {
        let candidate = OverlapReview.Candidate(text: "候选", audio: Data([1]))
        func review(_ items: [OverlapReview.Candidate]) -> OverlapReview {
            .init(start_ms: 2000, end_ms: 14000, sha256: "hash", review_only: true,
                  original: Data([2]), candidates: items)
        }
        XCTAssertTrue(review([]).valid(for: 2000..<14000, digest: "hash"))
        XCTAssertFalse(review([candidate]).valid(for: 2000..<14000, digest: "hash"))
        let result = review([candidate, candidate])
        XCTAssertTrue(result.valid(for: 2000..<14000, digest: "hash"))
        XCTAssertFalse(result.valid(for: 2000..<14000, digest: "other"))
        XCTAssertFalse(result.valid(for: 0..<12000, digest: "hash"))
    }

    @MainActor
    func testConfiguredLinkLeavesTranscriptUntouched() throws {
        let doc = try document(start: 12000, end: 13500)
        let output = FileTranscription.Output(file: nil, document: doc, recording: nil,
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let range = (view.string as NSString).range(of: "分路复听")
        XCTAssertEqual(range.location != NSNotFound, OverlapReview.installation != nil)
        if range.location != NSNotFound {
            let link = try XCTUnwrap(view.textStorage?.attribute(.link, at: range.location, effectiveRange: nil) as? URL)
            XCTAssertEqual(link.absoluteString, "asr-overlap:0-0")
            XCTAssertTrue(controller.textView(view, clickedOnLink: link, at: range.location))
        }
        XCTAssertEqual(output.document.text, "原稿\n")
    }

    // Optional integration run with a known local public excerpt. Never start audio playback.
    @MainActor
    func testPublicExcerptWhenConfigured() async throws {
        guard let path = ProcessInfo.processInfo.environment["ASR_TEST_OVERLAP_WAV"] else { return }
        let root = try XCTUnwrap(OverlapReview.installation)
        let url = URL(fileURLWithPath: path)
        let bytes = try Data(contentsOf: url)
        let hash = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
        let file = try AVAudioFile(forReading: url)
        let end = Int((Double(file.length) / file.fileFormat.sampleRate * 1000).rounded())
        let review = try await OverlapReview.load(root: root, recording: url, digest: hash, range: 0..<end)
        XCTAssertEqual(review.candidates.count, 2)
        for wav in [review.original] + review.candidates.map(\.audio) {
            let player = try AVAudioPlayer(data: wav, fileTypeHint: AVFileType.wav.rawValue)
            XCTAssertEqual(player.duration, Double(end)/1000, accuracy: 0.001)
        }
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 600, height: 400),
                              styleMask: [.titled], backing: .buffered, defer: false)
        OverlapReviewSheet(review).present(on: window)
        let sheet = try XCTUnwrap(window.attachedSheet)
        func descendants(_ view: NSView) -> [NSView] {
            [view] + view.subviews.flatMap { descendants($0) }
        }
        let views = descendants(try XCTUnwrap(sheet.contentView))
        let buttons = views.compactMap { $0 as? NSButton }
        for name in ["原音", "A 路", "B 路", "停止"] {
            XCTAssertTrue(buttons.contains { $0.title == name })
        }
        let toggle = try XCTUnwrap(buttons.first { $0.title == "查看未核实的中文候选" })
        let text = try XCTUnwrap(views.compactMap { $0 as? NSTextView }.first { $0.string.contains("建议先听原音") })
        XCTAssertFalse(text.string.contains(review.candidates[0].text))
        toggle.performClick(nil)
        XCTAssertTrue(text.string.contains(review.candidates[0].text))
        XCTAssertTrue(text.string.contains(review.candidates[1].text))
        toggle.performClick(nil)
        XCTAssertFalse(text.string.contains(review.candidates[1].text))
        window.endSheet(sheet)
        let cancelled = Task {
            try await OverlapReview.load(root: root, recording: url, digest: hash, range: 0..<end)
        }
        try await Task.sleep(nanoseconds: 1_500_000_000)
        cancelled.cancel()
        do {
            _ = try await cancelled.value
            XCTFail("Expected cancellation")
        } catch {
            XCTAssertTrue(cancelled.isCancelled)
        }
    }
}
