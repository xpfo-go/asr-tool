import AppKit
import AVFoundation
import CryptoKit
import Foundation
import XCTest
import DictationCore
@testable import ASRDictation

final class MeetingPlaybackTests: XCTestCase {
    @MainActor
    func testReadingGroupsKeepOriginalTimingAndTextBoundaries() throws {
        let long = String(repeating: "字", count: 110)
        let items = [(0, 1000, "一"), (2999, 30000, "二"), (30000, 30001, "三"),
                     (32001, 34000, "四"), (33000, 35000, "交叠"), (31000, 32000, "倒序"),
                     (32000, 32000, "无时长"), (32000, 32100, long), (32100, 33000, "👩‍💻"),
                     (33000, 65000, "单段超长")]
        let rows: [[String: Any]] = items.enumerated().map { index, item in
            ["id": index, "start_ms": item.0, "end_ms": item.1, "text": item.2,
             "timing": "approximate", "overlap": false]
        }
        let data = try JSONSerialization.data(withJSONObject: ["duration": 65, "paragraphs": rows])
        let layout = try MeetingReading(MeetingDocument(data: data).paragraphs)
        let links = Dictionary(uniqueKeysWithValues: layout.intervals.map { ($0.key.absoluteString, $0.value) })
        XCTAssertEqual(links, ["asr-reading:0": 0..<30, "asr-reading:2": 30..<30.001,
                               "asr-reading:3": 32.001..<34, "asr-reading:4": 33..<35,
                               "asr-reading:5": 31..<32, "asr-reading:7": 32..<32.1,
                               "asr-reading:8": 32.1..<33, "asr-reading:9": 33..<65])
        let text = layout.contents.string as NSString
        XCTAssertEqual(layout.ranges.map { text.substring(with: $0) }, items.map { $0.2 })
        XCTAssertNil(layout.contents.attribute(.link, at: text.range(of: "无时长").location - 10,
                                               effectiveRange: nil))
    }

    @MainActor
    func testReadingModeKeepsOriginalReferencesAndPlaybackRanges() throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: file) }
        let raw = Data("""
        {"duration":45,"speakers_available":true,"paragraphs":[
          {"id":0,"start_ms":0,"end_ms":500,"speaker":"speaker_1","overlap":false,"timing":"approximate","text":"📅明天"},
          {"id":1,"start_ms":500,"end_ms":900,"speaker":"speaker_2","overlap":false,"timing":"approximate","text":"📅明天"},
          {"id":2,"start_ms":950,"end_ms":1500,"overlap":true,"timing":"approximate","text":"30"},
          {"id":3,"start_ms":1500,"end_ms":2100,"overlap":false,"timing":"approximate","text":"15"},
          {"id":4,"start_ms":4100,"end_ms":4200,"overlap":false,"timing":"approximate","text":"New"},
          {"id":5,"start_ms":4200,"end_ms":4600,"overlap":false,"timing":"approximate","text":"York"},
          {"id":6,"start_ms":4600,"end_ms":35000,"overlap":false,"timing":"approximate","text":"很长"},
          {"id":7,"start_ms":35000,"end_ms":35000,"overlap":false,"timing":"approximate","text":"无时长"}]}
        """.utf8)
        try raw.write(to: file)
        let output = try FileTranscription.Output.open(file)
        let id = try XCTUnwrap(output.savedDocumentID)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let mode = try XCTUnwrap(content.arrangedSubviews.compactMap { $0 as? NSStackView }
            .flatMap(\.arrangedSubviews).compactMap { $0 as? NSSegmentedControl }.first)
        let detailed = view.string
        try controller.locateReference(id + "#1")
        mode.selectedSegment = 1
        XCTAssertTrue(mode.sendAction(mode.action, to: mode.target))
        XCTAssertEqual(view.string.components(separatedBy: "\n\n").filter { !$0.isEmpty }.count, 4)
        XCTAssertFalse(view.string.contains("说话人"))
        XCTAssertFalse(controller.textView(view, clickedOnLink: URL(string: "asr-reading:999")!, at: 0))
        XCTAssertTrue(view.string.contains("30 15"))
        XCTAssertTrue(view.string.contains("New York"))
        XCTAssertEqual(try controller.referenceForSelection(), id + "#1")
        XCTAssertEqual(try controller.selectionPlayback().interval, 0.5..<0.9)
        let body = view.string as NSString
        view.setSelectedRange(body.range(of: "30 15"))
        XCTAssertThrowsError(try controller.referenceForSelection())
        XCTAssertThrowsError(try controller.selectionPlayback())
        view.setSelectedRange(body.range(of: "无时长"))
        XCTAssertEqual(try controller.referenceForSelection(), id + "#7")
        XCTAssertThrowsError(try controller.selectionPlayback())
        view.setSelectedRange(body.range(of: "York"))
        mode.selectedSegment = 0
        XCTAssertTrue(mode.sendAction(mode.action, to: mode.target))
        XCTAssertEqual(view.string, detailed)
        XCTAssertEqual(try controller.referenceForSelection(), id + "#5")
        mode.selectedSegment = 1
        XCTAssertTrue(mode.sendAction(mode.action, to: mode.target))
        try controller.locateReference(id + "#2")
        XCTAssertEqual(mode.selectedSegment, 0)
        XCTAssertEqual(try controller.referenceForSelection(), id + "#2")
        XCTAssertEqual(try Data(contentsOf: file), raw)
    }

    @MainActor
    func testPartialWindowLinksOnlyTheUntimedParagraphEnd() throws {
        let input = """
        {"duration":8,"source":{"sha256":"\(String(repeating: "a", count: 64))","audio_start_ms":2000},
         "windows":[{"end":5.9999},{"end":8}],
         "playback":{"status":"available","windows":[
          {"window":0,"status":"partial","untimed_suffix":"尾"},
          {"window":1,"status":"aligned"}]},
         "paragraphs":[
          {"id":0,"start_ms":2000,"end_ms":3000,"overlap":false,"timing":"approximate","text":"开头"},
          {"id":1,"start_ms":3000,"end_ms":6000,"overlap":false,"timing":"approximate","text":"段尾。"},
          {"id":2,"start_ms":6000,"end_ms":8000,"overlap":false,"timing":"approximate","text":"下一段"}]}
        """
        func viewFor(_ json: String) throws -> (MeetingPlaybackWindow, NSTextView) {
            let data = Data(json.utf8)
            let document = try MeetingDocument(data: data)
            XCTAssertFalse(document.text.contains("听上下文"))
            let output = FileTranscription.Output(file: nil, document: document, recording: nil,
                correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil, rawDraft: data)
            let controller = MeetingPlaybackWindow(output: output)
            let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
            let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
            return (controller, try XCTUnwrap(scroll.documentView as? NSTextView))
        }
        let (controller, view) = try viewFor(input)
        let lines = view.string.split(separator: "\n")
        XCTAssertEqual(lines.map { $0.contains("听上下文") }, [false, true, false])
        let link = (view.string as NSString).range(of: "听上下文")
        guard link.location != NSNotFound else { return XCTFail("Missing timing link") }
        let url = try XCTUnwrap(view.textStorage?.attribute(.link, at: link.location, effectiveRange: nil) as? URL)
        XCTAssertEqual(url.absoluteString, "asr-context:1")
        view.setSelectedRange(link)
        XCTAssertThrowsError(try controller.selectionPlayback())
        view.setSelectedRange((view.string as NSString).range(of: "段尾。"))
        XCTAssertEqual(try controller.selectionPlayback().interval, 3..<6)
        for (from, to) in [("partial", "aligned"), ("5.9999", "5.5"), ("available", "unavailable"),
                           (#""window":0"#, #""window":1"#), (#""尾""#, #""错""#)] {
            let (_, altered) = try viewFor(input.replacingOccurrences(of: from, with: to))
            XCTAssertFalse(altered.string.contains("听上下文"))
        }
    }

    @MainActor
    func testSelectionUsesTheRequestedOccurrenceAndPreservesTheVideoClock() throws {
        let raw = Data("""
        {"duration":14,"source":{"sha256":"\(String(repeating: "a", count: 64))","audio_start_ms":2000},
        "paragraphs":[{"id":0,"start_ms":2000,"end_ms":14000,"overlap":false,"timing":"approximate",
        "text":"📅 30，not 30 dollars。"}],
        "playback":{"status":"available","windows":[{"status":"aligned","tokens":[
        {"text":"30","start":2.1,"end":2.5},{"text":"not","start":6,"end":6.5},
        {"text":"30","start":9,"end":10},{"text":"dollars","start":12,"end":13.8}]}]}}
        """.utf8)
        let output = FileTranscription.Output(file: nil, document: try MeetingDocument(data: raw),
            recording: nil, correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil, rawDraft: raw)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let text = view.string as NSString
        XCTAssertTrue(controller.responds(to: #selector(MeetingPlaybackWindow.playSelection(_:))))
        view.setSelectedRange(text.range(of: "30"))
        XCTAssertEqual(try controller.selectionPlayback().interval, 2..<4)
        view.setSelectedRange(text.range(of: "30", options: .backwards))
        XCTAssertEqual(try controller.selectionPlayback().interval, 7.5..<11.5)
        view.setSelectedRange(text.range(of: "not 3"))
        XCTAssertEqual(try controller.selectionPlayback().interval, 4.5..<11.5)
        view.setSelectedRange(text.range(of: "ollars"))
        XCTAssertEqual(try controller.selectionPlayback().interval, 10.5..<14)
        view.setSelectedRange(text.range(of: output.document.paragraphs[0].text))
        XCTAssertTrue(try controller.selectionPlayback().wholeParagraph)
        XCTAssertEqual(try controller.selectionPlayback().interval, 2..<14)
        view.setSelectedRange(NSRange(location: 0, length: 0))
        XCTAssertThrowsError(try controller.selectionPlayback())
    }

    @MainActor
    func testReferenceUsesExactSnapshotAndDeliveredTextOnly() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let file = folder.appendingPathComponent("draft.json")
        let raw = Data("""
        {"duration":2,"source":{"sha256":"\(String(repeating: "a", count: 64))"},"paragraphs":[
        {"id":0,"start_ms":10,"end_ms":410,"overlap":true,"speaker_hint":"speaker_2",
         "timing":"approximate","text":"明天不发 📅","fact_checks":[
          {"kinds":["negation"],"primary":"不发","alternate":"已发送"}]},
        {"id":1,"start_ms":410,"end_ms":980,"overlap":false,"timing":"estimated","text":"明天不发 📅"}]}
        """.utf8)
        try raw.write(to: file)
        let id = SHA256.hash(data: raw).map { String(format: "%02x", $0) }.joined()
        let controller = MeetingPlaybackWindow(output: try .open(file))
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let text = view.string as NSString
        let reference = id + "#1"
        // Both Edit menu actions use the active window's responder chain.
        var responder: NSResponder? = view
        while let current = responder, current !== controller {
            responder = current.nextResponder
        }
        XCTAssertTrue(responder === controller)
        XCTAssertTrue(controller.responds(to: #selector(MeetingPlaybackWindow.promptForReference(_:))))
        XCTAssertTrue(controller.responds(to: #selector(MeetingPlaybackWindow.copyReference(_:))))
        // The opened window and MCP session both refer to the pre-edit bytes.
        try (raw + Data([10])).write(to: file)
        let other = MeetingPlaybackWindow(output: try .open(file))
        XCTAssertThrowsError(try other.locateReference(reference))
        let selected = try controller.locateReference(" \(reference)\n")
        XCTAssertEqual(selected.start, 0.410)
        XCTAssertEqual(text.substring(with: view.selectedRange()), selected.text)
        XCTAssertEqual(view.selectedRange(), text.range(of: selected.text, options: .backwards))
        XCTAssertEqual(try controller.referenceForSelection(), reference)
        XCTAssertEqual(try controller.selectionPlayback().interval, 0.410..<0.980)
        XCTAssertTrue(try controller.selectionPlayback().wholeParagraph)
        for bad in [id + "#2", id + "#-1", id + "#01", id + "#1#0", id + "#1a", "1",
                    id + "#9999999999999999999999999", String(repeating: "a", count: 64) + "#1"] {
            XCTAssertThrowsError(try controller.locateReference(bad))
            XCTAssertEqual(try controller.referenceForSelection(), reference)
        }
        for phrase in ["已发送", "可能为说话人", "00:00:00", view.string] {
            let range = text.range(of: phrase)
            XCTAssertNotEqual(range.location, NSNotFound)
            view.setSelectedRange(range)
            XCTAssertThrowsError(try controller.referenceForSelection())
            XCTAssertThrowsError(try controller.selectionPlayback())
        }
        view.setSelectedRange(text.range(of: "明天"))
        XCTAssertEqual(try controller.referenceForSelection(), id + "#0")
        try controller.save(to: folder)
        XCTAssertEqual(try controller.referenceForSelection(), id + "#0")
    }

    @MainActor
    func testReferenceUsesActualExportAfterChangingRecordingName() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let hash = String(repeating: "c", count: 64)
        let raw = Data("""
        {"duration":1,"source":{"sha256":"\(hash)","file_name":"input.wav"},"paragraphs":[
        {"id":0,"start_ms":100,"end_ms":100,"overlap":false,"timing":"approximate","text":"短句"}]}
        """.utf8)
        var output = FileTranscription.Output(file: nil, document: try MeetingDocument(data: raw),
            recording: MeetingRecording(url: folder.appendingPathComponent("alias.wav"), sha256: hash),
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil, rawDraft: raw)
        XCTAssertNil(output.savedDocumentID)
        try output.export(to: folder)
        let file = try XCTUnwrap(output.file)
        let saved = try Data(contentsOf: file)
        XCTAssertNotEqual(saved, raw)
        let id = SHA256.hash(data: saved).map { String(format: "%02x", $0) }.joined()
        XCTAssertEqual(output.savedDocumentID, id)
        let controller = MeetingPlaybackWindow(output: output)
        XCTAssertEqual(try controller.locateReference(id + "#0").text, "短句")
        let reopened = MeetingPlaybackWindow(output: try .open(file))
        XCTAssertEqual(try reopened.locateReference(controller.referenceForSelection()).id, 0)
    }

    @MainActor
    func testDelayedVideoRequiresMatchingClockAfterReopen() async throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let file = folder.appendingPathComponent("silent.mp4")
        let command = Process()
        command.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        command.arguments = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:r=5:d=5",
                             "-itsoffset", "2", "-f", "lavfi", "-i", "anullsrc=r=48000:d=2",
                             "-c:v", "mpeg4", "-c:a", "aac", file.path]
        try command.run()
        command.waitUntilExit()
        if command.terminationStatus == 127 { throw XCTSkip("FFmpeg required for MP4 fixture") }
        XCTAssertEqual(command.terminationStatus, 0)
        let hash = SHA256.hash(data: try Data(contentsOf: file)).map { String(format: "%02x", $0) }.joined()
        let input = """
        {"duration":3.999,"source":{"sha256":"\(hash)","file_name":"silent.mp4","audio_start_ms":1978},
         "paragraphs":[{"id":0,"start_ms":2100,"end_ms":2700,"overlap":false,"timing":"approximate","text":"A"}]}
        """
        let doc = try MeetingDocument(data: Data(input.utf8))
        let path = folder.appendingPathComponent("saved.json")
        try doc.archiveData(correctionFallback: false).write(to: path)
        let opened = try FileTranscription.Output.open(path)
        let source = try XCTUnwrap(opened.recording)
        let playback = MeetingPlayback()
        playback.player.isMuted = true
        defer { playback.stop() }
        let paragraph = try XCTUnwrap(opened.document.paragraphs.first)
        try await playback.play(paragraph, from: source, includeContext: true)
        let item = try XCTUnwrap(playback.player.currentItem)
        XCTAssertEqual(item.currentTime().seconds, 1.978, accuracy: 0.1)
        XCTAssertEqual(item.forwardPlaybackEndTime.seconds, 4, accuracy: 0.001)
        do {
            try await playback.play(paragraph, from: MeetingRecording(url: file, sha256: hash))
            XCTFail("Older drafts cannot identify a leading empty edit")
        } catch let error as MeetingPlaybackError {
            XCTAssertEqual(error, .audioTrackUnavailable)
        }
    }

    @MainActor
    func testReexportSavedArchiveWithoutOriginalRecordingKeepsRawDataAndText() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let file = folder.appendingPathComponent("draft.json")
        let raw = Data("""
        {"duration":3,"unknown_field":"preserve","paragraphs":[
          {"id":0,"start_ms":0,"end_ms":1500,"overlap":false,"timing":"estimated","text":"请勿转发"}]}
        """.utf8)
        try raw.write(to: file)
        let output = try FileTranscription.Output.open(file)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let buttons = content.arrangedSubviews.compactMap { $0 as? NSStackView }
            .flatMap { $0.arrangedSubviews }.compactMap { $0 as? NSButton }
        XCTAssertTrue(buttons.contains { $0.title == "另存副本…" && $0.isEnabled })
        try controller.save(to: folder)
        XCTAssertEqual(try Data(contentsOf: file), raw)
        XCTAssertEqual(try Data(contentsOf: folder.appendingPathComponent("draft.asr.json")), raw)
        XCTAssertEqual(try String(contentsOf: folder.appendingPathComponent("draft.asr.txt"), encoding: .utf8),
                       output.document.text)
    }

    @MainActor
    func testLanguageReplacementLinksOnlyTheAffectedParagraphs() throws {
        let input = """
        {"duration":4,"source":{"sha256":"\(String(repeating: "a", count: 64))"},
         "primary_text":"before review","language_checks":[
          {"start":0,"end":1,"replaced":false},
          {"start":1,"end":2.9999,"replaced":true,
           "original":{"start":1,"end":2.9999,"result":{"text":"before review"}}}],
         "paragraphs":[
          {"id":0,"start_ms":0,"end_ms":1000,"overlap":false,"timing":"approximate","text":"开场"},
          {"id":1,"start_ms":1000,"end_ms":2000,"overlap":false,"timing":"approximate","text":"正文"},
          {"id":2,"start_ms":2000,"end_ms":3000,"overlap":false,"timing":"approximate","text":"继续"},
          {"id":3,"start_ms":3000,"end_ms":4000,"overlap":false,"timing":"approximate","text":"结束"}]}
        """
        let original = try MeetingDocument(data: Data(input.utf8))
        let doc = try MeetingDocument(data: original.archiveData(correctionFallback: false))
        XCTAssertEqual(doc.languageReplacements.count, 1)
        XCTAssertEqual(doc.languageReplacements.first?.previousText, "before review")
        XCTAssertEqual(doc.languageReplacements.first?.end, 3)
        XCTAssertFalse(doc.text.contains("before review"))
        let output = FileTranscription.Output(file: nil, document: doc, recording: nil,
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let lines = view.string.split(separator: "\n")
        XCTAssertEqual(lines.map { $0.contains("复核前原文") }, [false, true, true, false])
        let link = (view.string as NSString).range(of: "复核前原文")
        guard link.location != NSNotFound else { return XCTFail("Missing language link") }
        let url = try XCTUnwrap(view.textStorage?.attribute(.link, at: link.location, effectiveRange: nil) as? URL)
        XCTAssertEqual(url.absoluteString, "asr-language:0")
        let invalid = input.replacingOccurrences(of: "\"original\":{\"start\":1", with: "\"original\":{\"start\":0")
        XCTAssertThrowsError(try MeetingDocument(data: Data(invalid.utf8)))
    }

    @MainActor
    func testOverlapHintSurvivesReopenButNeverBecomesAnAttribution() throws {
        let input = """
        {"duration":2,"source":{"sha256":"\(String(repeating: "a", count: 64))"},
         "speakers_available":true,"paragraphs":[
          {"id":0,"start_ms":100,"end_ms":900,"overlap":true,"speaker_hint":"speaker_12",
           "timing":"approximate","text":"先确认"}
        ]}
        """
        let original = try MeetingDocument(data: Data(input.utf8))
        let doc = try MeetingDocument(data: original.archiveData(correctionFallback: false))
        XCTAssertEqual(doc.paragraphs[0].speakerHint, "speaker_12")
        XCTAssertNil(doc.paragraphs[0].speaker)
        XCTAssertEqual(doc.paragraphs[0].speakerLabels, ["重叠发言"])
        XCTAssertFalse(doc.text.contains("说话人"))
        XCTAssertTrue(doc.interruptionClips.isEmpty)
        let output = FileTranscription.Output(file: nil, document: doc, recording: nil,
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        XCTAssertTrue(view.string.contains("重叠发言 · 可能为说话人 12"))
        for invalid in [input.replacingOccurrences(of: "true,\"speaker_hint\"", with: "false,\"speaker_hint\""),
                        input.replacingOccurrences(of: "speaker_12", with: "speaker_0"),
                        input.replacingOccurrences(of: "\"speaker_hint\"", with: "\"speaker\":\"speaker_1\",\"speaker_hint\"")] {
            XCTAssertThrowsError(try MeetingDocument(data: Data(invalid.utf8)))
        }
    }

    @MainActor
    func testInterruptionLinksUseDistinctVoicesAndMergeContext() throws {
        let doc = try MeetingDocument(data: Data("""
        {"duration":12,"source":{"sha256":"\(String(repeating: "a", count: 64))"},
         "speakers_available":true,"paragraphs":[
          {"id":0,"start_ms":0,"end_ms":12000,"overlap":true,"speaker":"A","timing":"estimated","text":"主讲"},
          {"id":1,"start_ms":200,"end_ms":400,"overlap":true,"speaker":"B","timing":"estimated","text":"等等"},
          {"id":2,"start_ms":300,"end_ms":500,"overlap":true,"speaker":"C","timing":"estimated","text":"嗯"},
          {"id":3,"start_ms":3000,"end_ms":4000,"overlap":true,"speaker":"B","timing":"estimated","text":"不是"},
          {"id":4,"start_ms":6000,"end_ms":7000,"overlap":true,"speaker":"A","timing":"estimated","text":"同一个人"},
          {"id":5,"start_ms":7000,"end_ms":9000,"overlap":true,"timing":"estimated","text":"不确定"},
          {"id":6,"start_ms":11000,"end_ms":12000,"overlap":true,"speaker":"B","timing":"estimated","text":"好"}
        ]}
        """.utf8))
        XCTAssertEqual(doc.interruptionClips, [1: 0.0..<5.5, 6: 9.5..<12.0])
        let reopened = try MeetingDocument(data: doc.archiveData(correctionFallback: false))
        XCTAssertEqual(reopened.interruptionClips, doc.interruptionClips)
        let output = FileTranscription.Output(file: nil, document: reopened, recording: nil,
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        XCTAssertEqual(view.string.components(separatedBy: "听插话").count, 3)
        let link = (view.string as NSString).range(of: "听插话", options: .backwards)
        guard link.location != NSNotFound else { return XCTFail("Missing interruption link") }
        let url = try XCTUnwrap(view.textStorage?.attribute(.link, at: link.location, effectiveRange: nil) as? URL)
        XCTAssertEqual(url.absoluteString, "asr-interruption:6")
        XCTAssertTrue(controller.textView(view, clickedOnLink: url, at: link.location))
        XCTAssertFalse(reopened.text.contains("听插话"))
    }

    func testTouchingVoicesAreNotAnInterruption() throws {
        let doc = try MeetingDocument(data: Data("""
        {"duration":3,"paragraphs":[
          {"id":0,"start_ms":0,"end_ms":1000,"overlap":true,"speaker":"A","timing":"estimated","text":"一"},
          {"id":1,"start_ms":1000,"end_ms":2000,"overlap":true,"speaker":"B","timing":"estimated","text":"二"},
          {"id":2,"start_ms":1300,"end_ms":2200,"overlap":false,"speaker":"C","timing":"estimated","text":"三"}
        ]}
        """.utf8))
        XCTAssertTrue(doc.interruptionClips.isEmpty)
    }

    @MainActor
    func testContextPlaybackClampsToRecordingWithoutChangingArchive() async throws {
        let source = try await MeetingRecording.capture(makeRecording())
        let document = try MeetingDocument(data: Data("""
        {"duration":2,"source":{"sha256":"\(String(repeating: "a", count: 64))"},
         "warnings":["speaker_analysis_unavailable"],"paragraphs":[
          {"id":0,"start_ms":800,"end_ms":960,"overlap":false,"timing":"approximate","text":"不"}
        ]}
        """.utf8))
        let playback = MeetingPlayback()
        defer { playback.stop() }
        try await playback.play(try XCTUnwrap(document.paragraphs.first), from: source, includeContext: true)
        let item = try XCTUnwrap(playback.player.currentItem)
        XCTAssertEqual(item.currentTime().seconds, 0, accuracy: 0.15)
        XCTAssertEqual(item.forwardPlaybackEndTime.seconds, 2, accuracy: 0.001)
        let reopened = try MeetingDocument(data: document.archiveData(correctionFallback: false))
        XCTAssertTrue(reopened.speakerAnalysisUnavailable)
        XCTAssertEqual(reopened.paragraphs.first?.start, 0.8)
        XCTAssertEqual(reopened.paragraphs.first?.end, 0.96)
    }

    @MainActor
    func testFactReviewNavigationPreservesPrimaryAndPlayback() throws {
        let document = try MeetingDocument(data: Data("""
        {"duration":8,"fact_review":{"model":"whisper","count":3},"source":{"sha256":"\(String(repeating: "b", count: 64))"},"paragraphs":[
          {"id":0,"start_ms":0,"end_ms":3000,"overlap":false,"timing":"approximate","text":"预计会涨。",
           "fact_checks":[{"kinds":["negation"],"primary":"预计会涨","alternate":"预计不会涨",
                           "clip":{"start_ms":250,"end_ms":4120}}]},
          {"id":1,"start_ms":3000,"end_ms":7000,"overlap":false,"timing":"approximate","text":"预算是35万元。",
           "fact_checks":[{"kinds":["number"],"primary":"预算是35万","alternate":"预算是15万"},
                          {"kinds":["language"],"primary":"下周","alternate":"next week"}]}
        ]}
        """.utf8))
        let output = FileTranscription.Output(file: nil, document: document, recording: nil,
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let navigation = try XCTUnwrap(content.arrangedSubviews.dropFirst().first as? NSStackView)
        let button = try XCTUnwrap(navigation.arrangedSubviews.compactMap { $0 as? NSButton }
            .first { $0.title.contains("查看分歧") })
        for n in [1, 2, 3, 1] {
            button.performClick(nil)
            XCTAssertEqual(button.title, "分歧 \(n)/3")
        }
        XCTAssertTrue(view.string.contains("预计不会涨"))
        XCTAssertTrue(view.string.contains("未采纳"))
        let focus = (view.string as NSString).range(of: "核对原音")
        guard focus.location != NSNotFound else { return XCTFail("Missing fact clip") }
        XCTAssertEqual((view.textStorage?.attribute(.link, at: focus.location, effectiveRange: nil) as? URL)?.absoluteString,
                       "asr-fact:0-0")
        let link = (view.string as NSString).range(of: "核对原音", options: .backwards)
        guard link.location != NSNotFound else { return XCTFail("Missing fact link") }
        XCTAssertEqual((view.textStorage?.attribute(.link, at: link.location, effectiveRange: nil) as? URL)?.absoluteString,
                       "asr-paragraph:1")
        let reopened = try MeetingDocument(data: document.archiveData(correctionFallback: false))
        XCTAssertEqual(reopened.text, "预计会涨。\n预算是35万元。\n")
        XCTAssertEqual(reopened.factReviewCount, 3)
        XCTAssertEqual(reopened.paragraphs[0].factChecks[0].clip?.start_ms, 250)
        XCTAssertEqual(reopened.paragraphs[0].factChecks[0].clip?.end_ms, 4120)
        XCTAssertTrue(view.string.contains("中英文片段有分歧"))
        XCTAssertEqual(reopened.paragraphs[1].factChecks.last?.alternate, "next week")
        XCTAssertEqual(reopened.paragraphs[1].factChecks.first?.alternate, "预算是15万")
    }

    func testFactClipsMustIntersectOwnerAndFitRecording() {
        for (start, end) in [(0, 1000), (2000, 2100), (1000, 1000), (1000, 22000), (1100, 31000)] {
            let data = Data("""
            {"duration":30,"paragraphs":[
              {"id":0,"start_ms":1000,"end_ms":2000,"overlap":false,"timing":"estimated","text":"今日",
               "fact_checks":[{"kinds":["number"],"primary":"今日","alternate":"明日",
                               "clip":{"start_ms":\(start),"end_ms":\(end)}}]}
            ]}
            """.utf8)
            XCTAssertThrowsError(try MeetingDocument(data: data))
        }
    }

    @MainActor
    func testSpeakerNavigationKeepsUnassignedHintsSeparateAndCitesOriginalBody() throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: url) }
        let data = Data("""
        {"duration":5,"speakers_available":true,"paragraphs":[
          {"id":0,"start_ms":0,"end_ms":950,"overlap":true,"speaker_hint":"speaker_2","timing":"estimated","text":"插话。"},
          {"id":1,"start_ms":950,"end_ms":2100,"overlap":false,"speaker":"speaker_2","timing":"estimated","text":"🎧继续。"},
          {"id":2,"start_ms":2100,"end_ms":2800,"overlap":false,"timing":"estimated","text":"等一下。"},
          {"id":3,"start_ms":2800,"end_ms":3500,"overlap":true,"speaker":"speaker_2","timing":"estimated","text":"好。"},
          {"id":4,"start_ms":3500,"end_ms":4800,"overlap":false,"speaker":"speaker_10","timing":"estimated","text":"明天。"}
        ]}
        """.utf8)
        try data.write(to: url)
        let output = try FileTranscription.Output.open(url)
        let digest = try XCTUnwrap(output.savedDocumentID)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let controls = content.arrangedSubviews.compactMap { $0 as? NSStackView }.flatMap(\.arrangedSubviews)
        let menu = try XCTUnwrap(controls.compactMap { $0 as? NSPopUpButton }.first { $0.title == "按发言人" })
        let buttons = controls.compactMap { $0 as? NSButton }
        let previous = try XCTUnwrap(buttons.first { $0.toolTip == "同组上一段" })
        let next = try XCTUnwrap(buttons.first { $0.toolTip == "同组下一段" })
        XCTAssertFalse(next.isEnabled)
        XCTAssertEqual(menu.itemTitles.dropFirst(), ["未归属，无重叠提示（1）", "未归属，有重叠提示（1）",
                                                    "说话人 2（2）", "说话人 10（1）"])
        func check(_ id: Int) throws {
            XCTAssertEqual(try controller.referenceForSelection(), digest + "#\(id)")
            let p = output.document.paragraphs[id]
            XCTAssertEqual((view.string as NSString).substring(with: view.selectedRange()), p.text)
            XCTAssertEqual(try controller.selectionPlayback().interval, p.start..<p.end)
        }
        func choose(_ index: Int, id: Int) throws {
            controller.setReadingMode(true)
            try XCTUnwrap(menu.menu).performActionForItem(at: index)
            try check(id)
        }
        try choose(3, id: 1)
        XCTAssertEqual(menu.title, "说话人 2")
        controller.setReadingMode(true)
        next.performClick(nil)
        try check(3)
        next.performClick(nil)
        try check(1)
        previous.performClick(nil)
        try check(3)
        try choose(1, id: 2)
        XCTAssertFalse(previous.isEnabled)
        try choose(2, id: 0)
        try choose(4, id: 4)
        XCTAssertEqual(try Data(contentsOf: url), data)
    }

    @MainActor
    func testReopenedOverlapsAndFactChecksNavigateIndependently() throws {
        let original = try MeetingDocument(data: Data("""
        {"duration":8,"source":{"sha256":"\(String(repeating: "c", count: 64))"},
         "speakers_available":true,"fact_review":{"model":"whisper","count":1},"paragraphs":[
          {"id":0,"start_ms":0,"end_ms":1200,"overlap":true,"speaker":"speaker_1","timing":"approximate","text":"📅下周。",
           "fact_checks":[{"kinds":["number"],"primary":"下周","alternate":"两周"}]},
          {"id":1,"start_ms":1250,"end_ms":3000,"overlap":false,"timing":"estimated","text":"照常。"},
          {"id":2,"start_ms":3200,"end_ms":4050,"overlap":true,"timing":"estimated","text":"等一下。"}
        ]}
        """.utf8))
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: url) }
        try original.archiveData(correctionFallback: false).write(to: url)
        let output = try FileTranscription.Output.open(url)
        let document = output.document
        let digest = try XCTUnwrap(output.savedDocumentID)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        let navigation = try XCTUnwrap(content.arrangedSubviews.dropFirst().first as? NSStackView)
        let buttons = navigation.arrangedSubviews.compactMap { $0 as? NSButton }
        let overlap = try XCTUnwrap(buttons.first { $0.title == "查看重叠（2）" })
        let fact = try XCTUnwrap(buttons.first { $0.title == "查看分歧（1）" })
        let mode = try XCTUnwrap(content.arrangedSubviews.compactMap { $0 as? NSStackView }
            .flatMap(\.arrangedSubviews).compactMap { $0 as? NSSegmentedControl }.first)
        for n in [1, 2, 1] {
            try controller.locateReference(digest + "#1")
            mode.selectedSegment = 1
            XCTAssertTrue(mode.sendAction(mode.action, to: mode.target))
            overlap.performClick(nil)
            XCTAssertEqual(mode.selectedSegment, 0)
            let target = document.paragraphs[n == 1 ? 0 : 2]
            XCTAssertEqual(try controller.referenceForSelection(), digest + "#\(target.id)")
            XCTAssertEqual((view.string as NSString).substring(with: view.selectedRange()), target.text)
            mode.selectedSegment = 1
            XCTAssertTrue(mode.sendAction(mode.action, to: mode.target))
            XCTAssertFalse(view.string.contains("两周"))
            fact.performClick(nil)
            XCTAssertEqual(mode.selectedSegment, 0)
            XCTAssertEqual(view.selectedRange().length, 0)
            XCTAssertThrowsError(try controller.referenceForSelection())
            XCTAssertEqual(overlap.title, "重叠 \(n)/2")
            XCTAssertEqual(fact.title, "分歧 1/1")
        }
        XCTAssertEqual(document.text, original.text)
        XCTAssertEqual(document.paragraphs.filter(\.overlap).map(\.id), [0, 2])
        XCTAssertEqual(document.paragraphs.first?.speaker, "speaker_1")
        controller.window?.setContentSize(NSSize(width: 380, height: 221))
        content.layoutSubtreeIfNeeded()
        XCTAssertEqual(overlap.title, "重叠")
        XCTAssertEqual(fact.title, "分歧")
        overlap.performClick(nil)
        XCTAssertEqual(try controller.referenceForSelection(), digest + "#2")
        controller.window?.setContentSize(NSSize(width: 640, height: 480))
        XCTAssertEqual(overlap.title, "重叠 2/2")
    }

    @MainActor
    func testAlternativeLinksToSameAudioButDoesNotChangeTranscript() throws {
        let document = try MeetingDocument(data: Data("""
        {"duration":2,"source":{"sha256":"\(String(repeating: "a", count: 64))"},"paragraphs":[
          {"id":0,"start_ms":0,"end_ms":1900,"overlap":false,"timing":"approximate",
           "text":"Budget","language_alternative":"预算"}
        ]}
        """.utf8))
        let output = FileTranscription.Output(file: nil, document: document, recording: nil,
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil)
        let controller = MeetingPlaybackWindow(output: output)
        let content = try XCTUnwrap(controller.window?.contentView as? NSStackView)
        let scroll = try XCTUnwrap(content.arrangedSubviews.first as? NSScrollView)
        let view = try XCTUnwrap(scroll.documentView as? NSTextView)
        XCTAssertTrue(view.string.contains("预算"))
        XCTAssertTrue(view.string.contains("未采纳"))
        let link = (view.string as NSString).range(of: "核对原音")
        guard link.location != NSNotFound else { return XCTFail("Missing review link") }
        XCTAssertEqual((view.textStorage?.attribute(.link, at: link.location, effectiveRange: nil) as? URL)?.absoluteString,
                       "asr-paragraph:0")
        let reopened = try MeetingDocument(data: document.archiveData(correctionFallback: false))
        XCTAssertEqual(reopened.text, "Budget\n")
        XCTAssertEqual(reopened.paragraphs.first?.languageAlternative, "预算")
    }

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
        XCTAssertTrue(view.usesFindBar)
        XCTAssertFalse(view.string.contains("说话人不确定"))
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

    @MainActor
    func testMissingAudioResumesExactClipAndSharesOnlyWhileMatchingDraftIsOpen() async throws {
        let audio = try makeRecording()
        let bytes = try Data(contentsOf: audio)
        let hash = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let windows = MeetingWindows()
        defer { windows.open.forEach { $0.close() } }
        func output(_ name: String, _ digest: String) throws -> FileTranscription.Output {
            let file = folder.appendingPathComponent(name)
            try Data("""
            {"duration":2,"source":{"sha256":"\(digest)","file_name":"例会.wav"},
             "paragraphs":[{"id":0,"start_ms":500,"end_ms":1400,"overlap":false,"timing":"estimated",
             "text":"明天。","fact_checks":[{"kinds":["number"],"primary":"八","alternate":"十",
             "clip":{"start_ms":200,"end_ms":1700}}]}]}
            """.utf8).write(to: file)
            return try FileTranscription.Output.open(file)
        }
        let first = try output("a.json", hash)
        let other = try output("b.json", hash)
        let different = try output("c.json", String(repeating: "a", count: 64))
        let a = windows.show(first), b = windows.show(other), c = windows.show(different)
        var picks = 0
        var chosen: URL?
        func click(_ controller: MeetingPlaybackWindow, _ link: String) async throws {
            controller.playback.player.isMuted = true
            controller.pickRecording = { _, name, resume in
                XCTAssertEqual(name, "例会.wav")
                XCTAssertTrue(resume)
                picks += 1
                return chosen
            }
            let stack = try XCTUnwrap(controller.window?.contentView as? NSStackView)
            let scroll = try XCTUnwrap(stack.arrangedSubviews.first as? NSScrollView)
            let view = try XCTUnwrap(scroll.documentView as? NSTextView)
            let url = try XCTUnwrap(URL(string: link))
            XCTAssertTrue(controller.textView(view, clickedOnLink: url, at: 0))
            await controller.request?.value
        }
        try await click(a, "asr-paragraph:0")
        XCTAssertNil(a.playback.player.currentItem)
        chosen = first.file
        try await click(a, "asr-paragraph:0")
        XCTAssertNil(a.playback.player.currentItem)
        chosen = audio
        try await click(b, "asr-fact:0-0")
        XCTAssertEqual(picks, 3)
        let fact = try XCTUnwrap(b.playback.player.currentItem)
        XCTAssertEqual(fact.currentTime().seconds, 0.2, accuracy: 0.15)
        XCTAssertEqual(fact.forwardPlaybackEndTime.seconds, 1.7, accuracy: 0.001)
        chosen = nil
        try await click(a, "asr-context:0")
        XCTAssertNil(b.playback.player.currentItem)
        XCTAssertEqual(picks, 3)
        let context = try XCTUnwrap(a.playback.player.currentItem)
        XCTAssertEqual(context.currentTime().seconds, 0, accuracy: 0.15)
        XCTAssertEqual(context.forwardPlaybackEndTime.seconds, 2, accuracy: 0.001)
        try await click(c, "asr-paragraph:0")
        XCTAssertNil(c.playback.player.currentItem)
        XCTAssertEqual(picks, 4)
        b.close()
        try await click(a, "asr-paragraph:0")
        XCTAssertEqual(picks, 4)
        XCTAssertNotNil(a.playback.player.currentItem)
        a.stop()
        var modified = bytes
        modified[modified.count - 1] ^= 1
        try modified.write(to: audio, options: .atomic)
        try await click(a, "asr-paragraph:0")
        XCTAssertNil(a.playback.player.currentItem)
        XCTAssertEqual(picks, 4)
        try bytes.write(to: audio, options: .atomic)
        chosen = audio
        try await click(a, "asr-paragraph:0")
        XCTAssertEqual(picks, 5)
        XCTAssertNotNil(a.playback.player.currentItem)
        a.close()
        chosen = nil
        let reopened = windows.show(first)
        try await click(reopened, "asr-paragraph:0")
        XCTAssertEqual(picks, 6)
        XCTAssertNil(reopened.playback.player.currentItem)
        XCTAssertEqual(try Data(contentsOf: XCTUnwrap(first.file)), first.rawDraft)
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
