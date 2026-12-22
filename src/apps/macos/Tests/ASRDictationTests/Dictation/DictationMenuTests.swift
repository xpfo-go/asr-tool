import AppKit
import DictationCore
import XCTest
@testable import ASRDictation

@MainActor
final class DictationMenuTests: XCTestCase {
    private func preferences() -> DictationPreferences {
        let name = "asr-menu-tests-" + UUID().uuidString
        let store = UserDefaults(suiteName: name)!
        addTeardownBlock { UserDefaults.standard.removePersistentDomain(forName: name) }
        return DictationPreferences(storage: store)
    }

    func testDefaultCorrectionNeverInheritsRemoteSettings() throws {
        let prefs = preferences()
        for legacy in [nil, "off", "codex", "local"] {
            prefs.storage.set(legacy, forKey: "correctionMode")
            let correction = try XCTUnwrap(prefs.correction)
            XCTAssertTrue(correction.isLocal)
            XCTAssertEqual(correction.endpoint.host, "127.0.0.1")
            XCTAssertNil(correction.apiKey)
        }
    }

    func testSaveAndClearHotwordsAcrossLaunches() {
        let prefs = preferences()
        let input = Hotwords("  OpenPencil，赛轮； Claude Code\r\nOPENPENCIL,赛轮、\n ")
        XCTAssertEqual(input.words, ["OpenPencil", "赛轮", "Claude Code"])
        XCTAssertTrue(prefs.save(input))
        XCTAssertFalse(prefs.save(Hotwords(String(repeating: "词", count: 1366))))
        XCTAssertFalse(prefs.save(Hotwords("a\u{0}b")))
        XCTAssertNil(Hotwords(String(repeating: "a", count: 4096)).error)
        XCTAssertEqual(DictationPreferences(storage: prefs.storage).words.prompt, "OpenPencil\n赛轮\nClaude Code")
        XCTAssertTrue(prefs.save(Hotwords("")))
        XCTAssertEqual(prefs.words.words, [])
    }

    func testEditsAreTentativeUntilSaved() {
        let prefs = preferences()
        XCTAssertTrue(prefs.save(Hotwords("原词")))
        let menu = DictationMenu(preferences: prefs)
        menu.open(.hotwords)
        menu.draft = "新词"
        menu.open(.main)
        menu.open(.hotwords)
        XCTAssertEqual(menu.draft, "原词")
        menu.action = { if case .words(let words) = $0 { XCTAssertTrue(prefs.save(words)) } }
        menu.perform(.words(Hotwords("新词")))
        XCTAssertEqual(prefs.words.prompt, "新词")
        XCTAssertEqual(prefs.key, .rightOption)
        XCTAssertEqual(prefs.mode, .whisper)
        prefs.mode = .english
        prefs.key = .rightControl
        let next = DictationPreferences(storage: prefs.storage)
        XCTAssertEqual(next.mode, .english)
        XCTAssertEqual(next.key, .rightControl)
    }

    func testPendingStartCanStopWithoutIndicatingActiveRecording() {
        XCTAssertTrue(MenuStatus.starting.canStop)
        XCTAssertTrue(MenuStatus.listening.canStop)
        XCTAssertEqual(MenuStatus.starting.symbol, "ellipsis")
        XCTAssertNotEqual(MenuStatus.starting.symbol, MenuStatus.listening.symbol)
        for status in [MenuStatus.loading, .ready, .finishing, .permission, .failed] {
            XCTAssertFalse(status.canStop)
        }
    }

    func testOnlyConfirmedNoFocusCanAutoCopy() {
        for reason in ["", "secure_input", "input_not_writable", "input_unavailable", "accessibility_denied",
                       "focus_changed", "user_input", "document_changed", "replacement_failed"] {
            XCTAssertFalse(TextInsertion.permitsAutoCopy(reason: reason, detached: false))
        }
        XCTAssertTrue(TextInsertion.permitsAutoCopy(reason: "no_focused_input", detached: false))
        XCTAssertFalse(TextInsertion.permitsAutoCopy(reason: "no_focused_input", detached: true))
    }

    func testRecorderAndGlobalHoldUseSamePhysicalSide() {
        let prefs = preferences()
        let recorder = DictationMenu(preferences: prefs)
        let shortcut = GlobalShortcut()
        var actions: [ShortcutAction] = []
        shortcut.action = { if $0 != .none { actions.append($0) } }
        func modifier(_ key: HoldKey, down: Bool) -> NSEvent {
            let event = CGEvent(keyboardEventSource: nil, virtualKey: key.rawValue, keyDown: down)!
            event.type = .flagsChanged
            event.flags = down ? CGEventFlags(rawValue: UInt64(key.mask)) : []
            return NSEvent(cgEvent: event)!
        }
        for key in HoldKey.allCases {
            recorder.open(.shortcut)
            recorder.capturing = true
            XCTAssertTrue(recorder.consume(modifier(key, down: true)))
            XCTAssertTrue(recorder.consume(modifier(key, down: false)))
            XCTAssertFalse(recorder.capturing)
            XCTAssertEqual(recorder.key, key)
        }
        shortcut.key = .rightControl
        for (key, suspended) in [(HoldKey.rightOption, false), (.leftControl, false), (.rightControl, true), (.rightControl, false)] {
            shortcut.suspended = suspended
            shortcut.handle(modifier(key, down: true))
            RunLoop.main.run(until: Date().addingTimeInterval(0.23))
            shortcut.handle(modifier(key, down: false))
        }
        XCTAssertEqual(actions, [.start, .stop])
    }

    func testStreamSpellingAfterTokenJoinDoesNotChangeOriginal() throws {
        var transcript = Transcript()
        let terms = DictationCleanup(hotwords: ["OpenPencil", "Open"])
        for (i, part) in ["open", "pencil 今天不付 30 元"].enumerated() {
            let data = try JSONSerialization.data(withJSONObject: [
                "type": "final", "utterance_id": i + 1, "revision": 1, "text": part, "join_previous": i == 1
            ])
            let event = try JSONDecoder().decode(ASREvent.self, from: data)
            _ = transcript.receive(event, correctionEnabled: false)
        }
        XCTAssertEqual(terms.restoringSpellings(in: transcript.text), "OpenPencil 今天不付 30 元")
        XCTAssertEqual(transcript.rawText, "open\npencil 今天不付 30 元")
        XCTAssertEqual(terms.restoringSpellings(in: "openpencil.org"), "openpencil.org")
    }

    func testBuiltInCorrectionWorksWithoutServiceAndKeepsRaw() throws {
        let cleanup = DictationCleanup(hotwords: ["OpenPencil", "赛轮"])
        let input = "嗯，今天 ， 不付 30 元给赛轮的 openpencil 项目"
        let data = try JSONSerialization.data(withJSONObject: [
            "type": "final", "utterance_id": 1, "revision": 1, "text": input
        ])
        var transcript = Transcript()
        let event = try JSONDecoder().decode(ASREvent.self, from: data)
        let task = try XCTUnwrap(transcript.receive(event, correctionEnabled: true))
        XCTAssertTrue(transcript.correct(task, with: cleanup.apply(to: input), cleanup: true))
        XCTAssertEqual(transcript.rawText, input)
        XCTAssertEqual(transcript.text, "今天，不付 30 元给赛轮的 OpenPencil 项目")
        XCTAssertFalse(transcript.correct(task, with: "今天，付 300 元给赛轮的 OpenPencil 项目", cleanup: true))
        XCTAssertFalse(cleanup.preservesTerms(in: input, candidate: "今天，不付 30 元给赛龙的 OpenPencil 项目"))
        XCTAssertEqual(cleanup.apply(to: "openpencil.org xopenpencil openpencil@local"), "openpencil.org xopenpencil openpencil@local")
    }
}
