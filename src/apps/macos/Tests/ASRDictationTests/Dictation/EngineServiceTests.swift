import Foundation
import XCTest
@testable import ASRDictation

@MainActor
final class EngineServiceTests: XCTestCase {
    func testReadyRequiresCurrentMicrophoneAccess() {
        XCTAssertEqual(DictationStartAction.next(microphone: .authorized, engineReady: true, allowRequest: true), .start)
        XCTAssertEqual(DictationStartAction.next(microphone: .authorized, engineReady: false, allowRequest: true), .wait)
        XCTAssertEqual(DictationStartAction.next(microphone: .notDetermined, engineReady: false, allowRequest: true), .requestPermission)
        XCTAssertEqual(DictationStartAction.next(microphone: .notDetermined, engineReady: true, allowRequest: false), .wait)
        XCTAssertEqual(DictationStartAction.next(microphone: .denied, engineReady: true, allowRequest: false), .denied)
        XCTAssertEqual(DictationStartAction.next(microphone: .restricted, engineReady: true, allowRequest: true), .denied)
    }

    func testXAsrOptInExcludesOtherAcousticModes() {
        XCTAssertEqual(DictationMode.selected([]), .whisper)
        XCTAssertEqual(DictationMode.selected(["--qwen-review"]), .bilingual)
        XCTAssertEqual(DictationMode.selected(["--qwen-review", "--english-dictation"]), .english)
        let mode = DictationMode.selected(["--x-asr", "--english-dictation", "--qwen-review"])
        XCTAssertEqual(mode, .xAsr)
        XCTAssertFalse(mode.usesQwen)
    }

    func testAudioReviewRequiresOptInAndKeepsReplayArgumentsSeparate() async throws {
        let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: executable) }
        try """
        #!/bin/sh
        [ "$1" = "-p" ] && [ "$3" = "--replay" ] &&
          [ "$4" = "语音 replay.wav" ] && [ "$5" = "--replay-realtime" ] || exit 1
        if [ "$#" = 6 ] && [ "$6" = "--x-asr" ] && [ -z "$2" ]; then
            echo '{"type":"ready","reason":"x-asr"}'
        elif [ "$2" != "API 服务" ]; then
            exit 1
        elif [ "$#" = 5 ]; then
            echo '{"type":"ready"}'
        elif [ "$#" = 6 ] && [ "$6" = "--qwen-review" ]; then
            echo '{"type":"ready","reason":"qwen"}'
        elif [ "$#" = 6 ] && [ "$6" = "--boost-quiet" ]; then
            echo '{"type":"ready","reason":"quiet"}'
        elif [ "$#" = 7 ] && [ "$6" = "--qwen-review" ] && [ "$7" = "--boost-quiet" ]; then
            echo '{"type":"ready","reason":"both"}'
        elif [ "$#" = 7 ] && [ "$6" = "--qwen-review" ] && [ "$7" = "--continuous-speech" ]; then
            echo '{"type":"ready","reason":"continuous"}'
        elif [ "$#" = 7 ] && [ "$6" = "--qwen-review" ] && [ "$7" = "--english-dictation" ]; then
            echo '{"type":"ready","reason":"english"}'
        else
            exit 1
        fi
        read command
        """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let engine = EngineService(executable: executable)
        defer { engine.shutdown() }
        let options: [(DictationMode, Bool, Bool, String?)] = [
            (.whisper, false, false, nil), (.bilingual, false, false, "qwen"),
            (.whisper, true, false, "quiet"), (.bilingual, true, false, "both"),
            (.bilingual, false, true, "continuous"), (.english, false, false, "english"),
            (.english, false, true, "english"), (.whisper, false, true, nil),
            (.xAsr, false, true, "x-asr"), (.whisper, false, false, nil)]
        for (mode, boost, continuous, expected) in options {
            let ready = expectation(description: "selected service ready")
            engine.onEvent = { event in
                XCTAssertEqual(event.type, "ready")
                XCTAssertEqual(event.reason, expected)
                ready.fulfill()
            }
            engine.launch(terms: "API 服务", replay: "语音 replay.wav", realtime: true,
                          mode: mode, boostQuiet: boost, continuousSpeech: continuous)
            await fulfillment(of: [ready], timeout: 3)
        }
    }

    func testControlPipeClosedBeforeStartFailsWithoutKillingApp() async throws {
        let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: executable) }
        try """
        #!/bin/sh
        exec 0<&-
        echo '{"type":"ready"}'
        exec /bin/sleep 8
        """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let engine = EngineService(executable: executable)
        defer { engine.shutdown(immediately: true) }
        let failed = expectation(description: "control channel failed")
        engine.onEvent = { [weak engine] event in
            if event.type == "ready" { engine?.start() }
        }
        engine.onFailure = { message in
            XCTAssertTrue(message.contains("控制通道"))
            failed.fulfill()
        }
        engine.launch(terms: "")
        await fulfillment(of: [failed], timeout: 4)
        XCTAssertFalse(engine.running)
    }

    func testStopPipeFailureDrainsBufferedTextWithoutReportingSuccess() async throws {
        let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: executable) }
        // Close the control pipe, then write all events in one short packet.
        // Releasing the key on the first preview races with the buffered final.
        try """
        #!/bin/sh
        echo '{"type":"ready"}'
        read command
        [ "$command" = START ] || exit 1
        exec 0<&-
        printf '%s\\n' '{"type":"run_start"}' \\
          '{"type":"provisional","utterance_id":1,"revision":1,"text":"预算"}' \\
          '{"type":"final","utterance_id":1,"revision":2,"text":"预算不变"}' \\
          '{"type":"capture_stopped"}' '{"type":"run_end"}' '{"type":"ready"}'
        exec /bin/sleep 8
        """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let engine = EngineService(executable: executable)
        defer { engine.shutdown(immediately: true) }
        let failed = expectation(description: "failed after the last complete event")
        var received: [String] = []
        engine.onEvent = { [weak engine] event in
            received.append(event.text ?? event.type)
            if event.type == "ready" { engine?.start() }
            if event.type == "provisional" { XCTAssertEqual(engine?.stop(), false) }
        }
        engine.onFailure = { message in
            XCTAssertTrue(message.contains("控制通道"))
            received.append("failure")
            failed.fulfill()
        }
        engine.launch(terms: "")
        await fulfillment(of: [failed], timeout: 4)
        XCTAssertEqual(received, ["ready", "run_start", "预算", "预算不变", "failure"])
        XCTAssertFalse(engine.running)
        XCTAssertFalse(engine.ready)

        // The old drain deadline must not retire a newly launched engine.
        let retried = expectation(description: "retry ready")
        let stale = expectation(description: "no late failure")
        stale.isInverted = true
        engine.onFailure = { _ in stale.fulfill() }
        engine.onEvent = { event in
            XCTAssertEqual(event.type, "ready")
            retried.fulfill()
        }
        engine.launch(terms: "")
        await fulfillment(of: [retried], timeout: 3)
        await fulfillment(of: [stale], timeout: 1.2)
        XCTAssertTrue(engine.running)
        XCTAssertTrue(engine.ready)
    }

    func testDamagedStreamPreservesPreviousTextAndRejectsFalseCompletion() async throws {
        for invalid in ["not-json", #"{"type":"final","utterance_id":1,"revision":2}"#,
                        String(repeating: "x", count: 131_073)] {
            let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            defer { try? FileManager.default.removeItem(at: executable) }
            try """
            #!/bin/sh
            cat <<'EVENTS'
            {"type":"ready"}
            {"type":"run_start"}
            {"type":"provisional","utterance_id":1,"revision":1,"text":"确认"}
            \(invalid)
            {"type":"run_end"}
            EVENTS
            exec /bin/sleep 8
            """.write(to: executable, atomically: true, encoding: .utf8)
            try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
            let engine = EngineService(executable: executable)
            defer { engine.shutdown(immediately: true) }
            let failed = expectation(description: "damaged stream retired")
            var received: [String] = []
            engine.onEvent = { received.append($0.text ?? $0.type) }
            engine.onFailure = { message in
                XCTAssertTrue(message.contains("不完整"))
                XCTAssertFalse(engine.running)
                XCTAssertFalse(engine.ready)
                failed.fulfill()
            }
            engine.launch(terms: "")
            await fulfillment(of: [failed], timeout: 4)
            XCTAssertEqual(received, ["ready", "run_start", "确认"])
        }
    }

    func testMissingOrStaleFinalCannotReportCompletion() async throws {
        let preview = #"{"type":"provisional","utterance_id":1,"revision":2,"text":"预算"}"#
        let stale = #"{"type":"final","utterance_id":1,"revision":1,"text":"旧稿"}"#
        let done = #"{"type":"final","utterance_id":2,"revision":4,"text":"不变"}"#
        let end = #"{"type":"run_end","utterance_count":2}"#
        for records in [[preview, done, #"{"type":"run_end"}"#], [preview, stale, done, end],
                        [done, done, end], [preview, #"{"type":"ready"}"#],
                        [done, #"{"type":"run_end","status":"failed"}"#]] {
            let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            defer { try? FileManager.default.removeItem(at: executable) }
            try """
            #!/bin/sh
            cat <<'EVENTS'
            {"type":"ready"}
            {"type":"run_start"}
            \(records.joined(separator: "\n"))
            {"type":"ready"}
            EVENTS
            """.write(to: executable, atomically: true, encoding: .utf8)
            try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
            let engine = EngineService(executable: executable)
            let failed = expectation(description: "incomplete dictation")
            var received: [String] = []
            engine.onEvent = { received.append($0.text ?? $0.type) }
            engine.onFailure = { message in
                XCTAssertTrue(message.contains("不完整"))
                failed.fulfill()
            }
            engine.launch(terms: "")
            await fulfillment(of: [failed], timeout: 3)
            XCTAssertFalse(received.contains("run_end"))
            XCTAssertEqual(received.filter { $0 == "ready" }.count, 1)
            XCTAssertTrue(received.contains(records.first == preview ? "预算" : "不变"))
            XCTAssertFalse(engine.running)
        }
    }

    func testCompleteRunsCanReuseIDsAndFinishOutOfOrder() async throws {
        let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: executable) }
        try """
        #!/bin/sh
        cat <<'EVENTS'
        {"type":"ready"}
        {"type":"run_start"}
        {"type":"provisional","utterance_id":1,"revision":1,"text":"确认"}
        {"type":"final","utterance_id":2,"revision":2,"text":""}
        {"type":"revision","utterance_id":1,"revision":2,"text":"确认收款"}
        {"type":"final","utterance_id":1,"revision":3,"text":"确认收款"}
        {"type":"run_end","utterance_count":2}
        {"type":"ready"}
        {"type":"run_start"}
        {"type":"final","utterance_id":1,"revision":1,"text":"第二次"}
        {"type":"run_end"}
        {"type":"ready"}
        {"type":"run_start"}
        {"type":"run_end","utterance_count":0}
        EVENTS
        read command
        """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let engine = EngineService(executable: executable)
        defer { engine.shutdown(immediately: true) }
        let ended = expectation(description: "all sessions completed")
        ended.expectedFulfillmentCount = 3
        engine.onEvent = { if $0.type == "run_end" { ended.fulfill() } }
        engine.onFailure = { XCTFail($0) }
        engine.launch(terms: "")
        await fulfillment(of: [ended], timeout: 3)
    }

    func testUnexpectedExitDrainsLastCompleteEventBeforeFailure() async throws {
        let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: executable) }
        try """
        #!/bin/sh
        echo '{"type":"final","utterance_id":2,"revision":4,"text":"last"}'
        printf '{"type":"run_'
        exit 1
        """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let engine = EngineService(executable: executable)
        defer { engine.shutdown(immediately: true) }
        let failed = expectation(description: "unexpected EOF")
        var received: [String] = []
        engine.onEvent = { received.append($0.text ?? $0.type) }
        engine.onFailure = { _ in received.append("failure"); failed.fulfill() }
        engine.launch(terms: "")
        await fulfillment(of: [failed], timeout: 4)
        XCTAssertEqual(received, ["last", "failure"])
    }

    func testExitAfterReadyDoesNotBlameModelInstallation() async throws {
        let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: executable) }
        try """
        #!/bin/sh
        echo '{"type":"ready"}'
        read command
        echo '{"type":"run_start"}'
        exit 1
        """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let engine = EngineService(executable: executable)
        defer { engine.shutdown(immediately: true) }
        let failed = expectation(description: "exit reported after start")
        var events = [String]()
        engine.onEvent = { [weak engine] event in
            events.append(event.type)
            if event.type == "ready" { engine?.start() }
        }
        engine.onFailure = { message in
            XCTAssertTrue(message.contains("引擎已停止"))
            XCTAssertFalse(message.contains("模型"))
            failed.fulfill()
        }
        engine.launch(terms: "", mode: .xAsr)
        await fulfillment(of: [failed], timeout: 3)
        XCTAssertEqual(events, ["ready", "run_start"])
    }

    func testUnacknowledgedStartRetiresHelperAndRetryCanKeepListening() async throws {
        let executable = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: executable) }
        try """
        #!/bin/sh
        echo '{"type":"ready"}'
        read command
        [ "$command" = START ] || exit 1
        if [ "$2" = retry ]; then echo '{"type":"run_start"}'; fi
        exec /bin/sleep 10
        """.write(to: executable, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: executable.path)
        let engine = EngineService(executable: executable, startTimeout: 0.4)
        defer { engine.shutdown(immediately: true) }
        let failed = expectation(description: "silent helper times out")
        let started = expectation(description: "new helper confirms start")
        let stale = expectation(description: "listening has no start deadline")
        stale.isInverted = true
        engine.onEvent = { [weak engine] event in
            if event.type == "ready" { engine?.start() }
            if event.type == "run_start" { started.fulfill() }
        }
        engine.onFailure = { message in
            XCTAssertTrue(message.contains("超时"))
            failed.fulfill()
        }
        engine.launch(terms: "")
        await fulfillment(of: [failed], timeout: 3)
        XCTAssertFalse(engine.running)
        XCTAssertFalse(engine.ready)
        engine.onFailure = { _ in stale.fulfill() }
        engine.launch(terms: "retry")
        await fulfillment(of: [started], timeout: 3)
        await fulfillment(of: [stale], timeout: 0.6)
        XCTAssertTrue(engine.running)
        XCTAssertFalse(engine.ready)
    }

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
