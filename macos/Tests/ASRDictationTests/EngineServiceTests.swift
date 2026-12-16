import Foundation
import XCTest
@testable import ASRDictation

@MainActor
final class EngineServiceTests: XCTestCase {
    func testErrorRetiresStillRunningProcessBeforeClientRetries() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let executable = directory.appendingPathComponent("engine")
        try """
        #!/bin/sh
        echo '{"type":"ready"}'
        read command
        echo '{"type":"error"}'
        exec /bin/sleep 10
        """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let engine = EngineService(executable: executable)
        defer { engine.shutdown(immediately: true) }
        let recovered = expectation(description: "replacement process is ready")
        let staleFailure = expectation(description: "retired process does not report failure")
        staleFailure.isInverted = true
        var starts = 0
        engine.onFailure = { _ in staleFailure.fulfill() }
        engine.onEvent = { event in
            if event.type == "ready" {
                starts += 1
                if starts == 1 { engine.start() }
                else { recovered.fulfill() }
            }
            if event.type == "error" {
                XCTAssertFalse(engine.running)
                XCTAssertFalse(engine.ready)
                engine.launch(terms: "")
            }
        }
        engine.launch(terms: "")
        await fulfillment(of: [recovered], timeout: 5)
        await fulfillment(of: [staleFailure], timeout: 0.5)
        XCTAssertTrue(engine.running)
        XCTAssertTrue(engine.ready)
    }
}
