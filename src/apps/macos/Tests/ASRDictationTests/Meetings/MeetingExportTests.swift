import AppKit
import DictationCore
import Foundation
import XCTest
@testable import ASRDictation

final class MeetingExportTests: XCTestCase {
    @MainActor
    func testSubtitleMenuExportsCurrentParagraphsAfterOfflineReopen() throws {
        let folder = try makeFolder()
        let file = folder.appendingPathComponent("lecture.asr.json")
        let raw = Data(#"""
        {"duration":7200.1,"speakers_available":true,"source":{"file_name":"lecture.mp4","audio_start_ms":2000,
         "sha256":"\#(String(repeating: "a", count: 64))"},
         "segments":[{"start":0,"end":1,"text":"旧识别片段"}],
         "paragraphs":[
           {"id":0,"start_ms":2010,"end_ms":3150,"speaker":"speaker_2","overlap":true,
            "timing":"estimated","text":"A < B & C > D\n\n第二行","original_text":"旧稿"},
           {"id":1,"start_ms":3010,"end_ms":4150,"speaker_hint":"speaker_3","overlap":true,
            "timing":"approximate","text":"插话","language_alternative":"候选"},
           {"id":2,"start_ms":7199999,"end_ms":7200100,"overlap":false,
            "timing":"approximate","text":"结束"}]}
        """#.utf8)
        try raw.write(to: file)
        let window = MeetingPlaybackWindow(output: try .open(file))
        defer { window.close() }
        let content = try XCTUnwrap(window.window?.contentView as? NSStackView)
        let navigation = try XCTUnwrap(content.arrangedSubviews[1] as? NSStackView)
        let menu = try XCTUnwrap(navigation.arrangedSubviews.compactMap { $0 as? NSPopUpButton }.first)
        XCTAssertTrue(menu.isEnabled && menu.pullsDown)
        XCTAssertEqual(menu.itemArray.compactMap { $0.representedObject as? String }, ["srt", "vtt"])
        for item in menu.itemArray.dropFirst() {
            XCTAssertTrue(item.target === window && window.responds(to: item.action))
        }
        let existing = folder.appendingPathComponent("lecture.asr.srt")
        try Data("保留".utf8).write(to: existing)
        let srt = try window.exportSubtitles(.srt, to: folder)
        XCTAssertEqual(srt.lastPathComponent, "lecture.asr-2.srt")
        XCTAssertEqual(try String(contentsOf: srt, encoding: .utf8),
            "1\n00:00:02,010 --> 00:00:03,150\n[说话人 2] [重叠发言] A < B & C > D  第二行\n\n" +
            "2\n00:00:03,010 --> 00:00:04,150\n[重叠发言] 插话\n\n" +
            "3\n01:59:59,999 --> 02:00:00,100\n[说话人不确定] 结束\n\n")
        let vtt = try window.exportSubtitles(.vtt, to: folder)
        XCTAssertEqual(try String(contentsOf: vtt, encoding: .utf8),
            "WEBVTT\n\n00:00:02.010 --> 00:00:03.150\n[说话人 2] [重叠发言] A &lt; B &amp; C &gt; D  第二行\n\n" +
            "00:00:03.010 --> 00:00:04.150\n[重叠发言] 插话\n\n" +
            "01:59:59.999 --> 02:00:00.100\n[说话人不确定] 结束\n\n")
        XCTAssertEqual(try Data(contentsOf: file), raw)
        XCTAssertEqual(try Data(contentsOf: existing), Data("保留".utf8))
    }

    @MainActor
    func testExportingSubtitlesDoesNotMarkDraftSaved() throws {
        let folder = try makeFolder()
        let document = try MeetingDocument(data: Data(#"{"segments":[{"start":1,"end":2,"text":"正文"}]}"#.utf8))
        let output = FileTranscription.Output(file: nil, document: document, recording: nil,
            correctionFallback: false, textFile: nil, textExportFailed: false, taskID: nil)
        let controller = MeetingPlaybackWindow(output: output)
        defer { controller.close() }
        let url = try controller.exportSubtitles(.srt, to: folder)
        XCTAssertEqual(try String(contentsOf: url, encoding: .utf8), "1\n00:00:01,000 --> 00:00:02,000\n正文\n\n")
        XCTAssertTrue(try XCTUnwrap(controller.window).isDocumentEdited)
        XCTAssertThrowsError(try controller.referenceForSelection())
    }

    func testInvalidSubtitleTimingNeverPublishesPartialFile() throws {
        let folder = try makeFolder()
        let audio = folder.appendingPathComponent("meeting.wav")
        for bad in ["", "500", "2000"] {
            let rows = bad.isEmpty ? "" : """
            {"id":0,"start_ms":1000,"end_ms":1500,"overlap":false,"timing":"estimated","text":"第一段"},
            {"id":1,"start_ms":\(bad),"end_ms":2000,"overlap":false,"timing":"estimated","text":"第二段"}
            """
            let data = Data("{\"duration\":2,\"paragraphs\":[\(rows)]}".utf8)
            let document = try MeetingDocument(data: data)
            for format in MeetingExport.SubtitleFormat.allCases {
                XCTAssertThrowsError(try MeetingExport.saveSubtitles(document, format: format, beside: audio))
            }
        }
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: folder.path), [])
    }

    func testLongRecordingNamesStillPublishBothFilesWithoutReplacingEarlierExports() throws {
        for stem in [String(repeating: "a", count: 250), String(repeating: "会议纪要", count: 62)] {
            let folder = try makeFolder()
            let audio = folder.appendingPathComponent(stem + ".wav")
            try Data("recording".utf8).write(to: audio)
            for text in ["first", "second"] {
                let result = try MeetingExport.saveArchive(Data(text.utf8), text: text, beside: audio)
                let companion = try XCTUnwrap(result.textFile)
                XCTAssertEqual(companion, result.file.deletingPathExtension().appendingPathExtension("txt"))
                XCTAssertEqual(try Data(contentsOf: result.file), Data(text.utf8))
                XCTAssertEqual(try Data(contentsOf: companion), Data(text.utf8))
            }
            XCTAssertEqual(try Data(contentsOf: audio), Data("recording".utf8))
            XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: folder.path).count, 5)
        }
    }

    func testAddingAnExportNumberCanExceedTheNameLimit() throws {
        let folder = try makeFolder()
        let stem = String(repeating: "z", count: 246)
        let audio = folder.appendingPathComponent(stem + ".wav")
        let existing = folder.appendingPathComponent(stem + ".asr.json")
        try Data("keep".utf8).write(to: existing)
        let result = try MeetingExport.saveArchive(Data("new".utf8), text: "body", beside: audio)
        XCTAssertNotNil(result.textFile)
        XCTAssertEqual(try Data(contentsOf: existing), Data("keep".utf8))
        XCTAssertEqual(try Data(contentsOf: result.file), Data("new".utf8))
    }

    func testKeepsOccupiedNamesIncludingDanglingSymlinks() throws {
        let folder = try makeFolder()
        let audio = folder.appendingPathComponent("会议 01.wav")
        let linked = folder.appendingPathComponent("会议 01.asr.txt")
        let previous = folder.appendingPathComponent("会议 01.asr-2.txt")
        let missing = folder.appendingPathComponent("missing")
        try Data("audio".utf8).write(to: audio)
        try FileManager.default.createSymbolicLink(at: linked, withDestinationURL: missing)
        try Data("旧稿".utf8).write(to: previous)

        let output = try MeetingExport.save("新稿", beside: audio)

        XCTAssertEqual(output.lastPathComponent, "会议 01.asr-3.txt")
        XCTAssertEqual(try FileManager.default.destinationOfSymbolicLink(atPath: linked.path), missing.path)
        XCTAssertFalse(FileManager.default.fileExists(atPath: missing.path))
        XCTAssertEqual(try String(contentsOf: previous, encoding: .utf8), "旧稿")
        XCTAssertEqual(try String(contentsOf: audio, encoding: .utf8), "audio")
        XCTAssertEqual(try String(contentsOf: output, encoding: .utf8), "新稿")
    }

    func testConcurrentExportsEachKeepTheirCompleteResult() async throws {
        let folder = try makeFolder()
        let audio = folder.appendingPathComponent("meeting.wav")
        let count = 12
        let results = try await withThrowingTaskGroup(of: (URL, String).self) { group in
            for index in 0..<count {
                group.addTask {
                    let text = String(repeating: "会议稿 \(index)\n", count: 4096)
                    return (try MeetingExport.save(text, beside: audio), text)
                }
            }
            return try await group.reduce(into: [(URL, String)]()) { $0.append($1) }
        }

        XCTAssertEqual(Set(results.map { $0.0 }).count, count)
        for (output, expected) in results {
            let saved = try String(contentsOf: output, encoding: .utf8)
            XCTAssertTrue(saved == expected, "Output of \(output.lastPathComponent) was replaced")
        }
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: folder.path).count, count)
    }

    func testPairedExportsSkipOccupiedTextAndDanglingLinks() throws {
        let folder = try makeFolder()
        let previous = folder.appendingPathComponent("meeting.asr.txt")
        let link = folder.appendingPathComponent("meeting.asr-2.txt")
        let missing = folder.appendingPathComponent("missing")
        try Data("old".utf8).write(to: previous)
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: missing)
        let result = try MeetingExport.saveArchive(Data("{}".utf8), text: "new",
                                                   beside: folder.appendingPathComponent("meeting.wav"))
        XCTAssertEqual(result.file.lastPathComponent, "meeting.asr-3.json")
        XCTAssertEqual(result.textFile?.lastPathComponent, "meeting.asr-3.txt")
        XCTAssertEqual(try String(contentsOf: previous, encoding: .utf8), "old")
        XCTAssertEqual(try FileManager.default.destinationOfSymbolicLink(atPath: link.path), missing.path)
        XCTAssertFalse(FileManager.default.fileExists(atPath: missing.path))
    }

    func testConcurrentArchivesKeepTheirOwnText() async throws {
        let folder = try makeFolder()
        let audio = folder.appendingPathComponent("会议 01.wav")
        try await withThrowingTaskGroup(of: Void.self) { group in
            for index in 0..<12 {
                group.addTask {
                    let text = "稿件 \(index)"
                    let result = try MeetingExport.saveArchive(Data(text.utf8), text: text, beside: audio)
                    let companion = try XCTUnwrap(result.textFile)
                    XCTAssertEqual(companion, result.file.deletingPathExtension().appendingPathExtension("txt"))
                    XCTAssertEqual(try String(contentsOf: result.file, encoding: .utf8), text)
                    XCTAssertEqual(try String(contentsOf: companion, encoding: .utf8), text)
                }
            }
            try await group.waitForAll()
        }
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: folder.path).count, 24)
    }

    private func makeFolder() throws -> URL {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        addTeardownBlock { try FileManager.default.removeItem(at: folder) }
        return folder
    }
}
