import Foundation
import XCTest
@testable import ASRDictation

final class MeetingExportTests: XCTestCase {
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

    private func makeFolder() throws -> URL {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        addTeardownBlock { try FileManager.default.removeItem(at: folder) }
        return folder
    }
}
