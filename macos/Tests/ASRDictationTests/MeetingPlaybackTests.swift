import AppKit
import AVFoundation
import CryptoKit
import Foundation
import XCTest
import DictationCore
@testable import ASRDictation

final class MeetingPlaybackTests: XCTestCase {
    @MainActor
    func testUnsavedTranscriptRemainsReadableInMeetingWindow() throws {
        let document = try MeetingDocument(data: Data("""
        {"duration":2,"paragraphs":[
          {"id":0,"start_ms":500,"end_ms":900,"overlap":false,"timing":"estimated","text":"Sample"}
        ]}
        """.utf8))
        let output = FileTranscription.Output(file: nil, document: document, recording: nil,
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let body = view.string as NSString
        let index = body.range(of: "Sample").location
        guard index != NSNotFound else { return XCTFail("Expected the transcript body") }
        XCTAssertEqual(view.textStorage?.attribute(.foregroundColor, at: index, effectiveRange: nil) as? NSColor,
                       .labelColor)
        let footer = try XCTUnwrap(content.arrangedSubviews.last as? NSStackView)
        XCTAssertTrue(footer.arrangedSubviews.compactMap { $0 as? NSButton }
            .contains { $0.title == "保存稿件…" && $0.isEnabled })
    }

    func testSourceRejectsReplacementAtSamePath() async throws {
        let file = try makeRecording()
        let source = try await MeetingRecording.capture(file)
        try await source.verify()
        var modified = try Data(contentsOf: file)
        modified[modified.count - 1] ^= 1
        try modified.write(to: file, options: .atomic)
        do {
            try await source.verify()
            XCTFail("A replacement must not play under the old reference")
        } catch let error as MeetingPlaybackError {
            XCTAssertEqual(error, .recordingChanged)
        }
    }

    @MainActor
    func testNativePlayerSeeksToReferencedParagraphAndStops() async throws {
        let file = try makeRecording()
        let source = try await MeetingRecording.capture(file)
        let data = Data(#"{"duration":2,"segments":[],"paragraphs":[{"id":0,"start_ms":500,"end_ms":900,"overlap":false,"timing":"estimated","text":"Sample"}]}"#.utf8)
        let paragraph = try XCTUnwrap(MeetingDocument(data: data).paragraphs.first)
        let playback = MeetingPlayback()
        try await playback.play(paragraph, from: source)
        let item = try XCTUnwrap(playback.player.currentItem)
        XCTAssertEqual(item.currentTime().seconds, 0.5, accuracy: 0.15)
        XCTAssertEqual(item.forwardPlaybackEndTime.seconds, 0.9, accuracy: 0.001)
        let finished = expectation(description: "Playback stops at the end of the linked paragraph")
        let observer = NotificationCenter.default.addObserver(forName: AVPlayerItem.didPlayToEndTimeNotification,
                                                               object: item, queue: .main) { _ in finished.fulfill() }
        defer { NotificationCenter.default.removeObserver(observer) }
        await fulfillment(of: [finished], timeout: 5)
        XCTAssertEqual(item.currentTime().seconds, 0.9, accuracy: 0.10)
        playback.stop()
        XCTAssertNil(playback.player.currentItem)
    }

    @MainActor
    func testOpenedArchiveResolvesRecordingBesideMovedDocument() async throws {
        let original = try makeRecording()
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        addTeardownBlock { try FileManager.default.removeItem(at: directory) }
        let recording = directory.appendingPathComponent("例会.wav")
        try FileManager.default.copyItem(at: original, to: recording)
        let hash = SHA256.hash(data: try Data(contentsOf: recording)).map { String(format: "%02x", $0) }.joined()
        let archive = directory.appendingPathComponent("例会.asr.json")
        try Data("""
        {"duration":2,"source":{"sha256":"\(hash)","file_name":"例会.wav"},
         "paragraphs":[{"id":0,"start_ms":500,"end_ms":900,"overlap":false,"timing":"estimated","text":"例会"}]}
        """.utf8).write(to: archive)

        let opened = try FileTranscription.Output.open(archive)
        XCTAssertEqual(opened.document.paragraphs.first?.text, "例会")
        let source = try XCTUnwrap(opened.recording)
        XCTAssertEqual(source.url, recording)
        try await source.verify()
    }

    private func makeRecording() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".wav")
        addTeardownBlock { try FileManager.default.removeItem(at: url) }
        let format = try XCTUnwrap(AVAudioFormat(standardFormatWithSampleRate: 16_000, channels: 1))
        let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 32_000))
        buffer.frameLength = 32_000
        let channel = try XCTUnwrap(buffer.floatChannelData?[0])
        for frame in 0..<Int(buffer.frameLength) {
            channel[frame] = 0.05 * sin(Float(frame) * .pi * 440 / 8_000)
        }
        let file = try AVAudioFile(forWriting: url, settings: format.settings)
        try file.write(from: buffer)
        return url
    }
}
