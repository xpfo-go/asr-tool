import AppKit
import DictationCore
import IOKit.hidsystem
import XCTest
@testable import ASRDictation

final class GlobalShortcutTests: XCTestCase {
    private func modifier(_ key: CGKeyCode = 61, flags: UInt64) -> NSEvent {
        let event = CGEvent(keyboardEventSource: nil, virtualKey: key, keyDown: false)!
        event.type = .flagsChanged
        event.flags = CGEventFlags(rawValue: flags)
        return NSEvent(cgEvent: event)!
    }
    private var rightOption: UInt64 { CGEventFlags.maskAlternate.rawValue | UInt64(NX_DEVICERALTKEYMASK) }

    func testQueuedRightOptionTapNeverStartsAfterRelease() {
        let shortcut = GlobalShortcut()
        var actions: [ShortcutAction] = []
        shortcut.action = { if $0 != .none { actions.append($0) } }
        // Neither event is posted: current physical key state cannot describe this tap.
        shortcut.handle(modifier(flags: rightOption))
        shortcut.handle(modifier(flags: 0))
        XCTAssertTrue(actions.isEmpty)
        shortcut.handle(modifier(flags: rightOption))
        shortcut.handle(modifier(flags: 0))
        RunLoop.main.run(until: Date().addingTimeInterval(0.22))
        XCTAssertTrue(actions.isEmpty)
    }

    func testLeftOptionAndModifierChordsDoNotStart() {
        let shortcut = GlobalShortcut()
        var actions: [ShortcutAction] = []
        shortcut.action = { if $0 != .none { actions.append($0) } }
        let leftOption = CGEventFlags.maskAlternate.rawValue | UInt64(NX_DEVICELALTKEYMASK)
        shortcut.handle(modifier(58, flags: leftOption))
        shortcut.handle(modifier(58, flags: 0))
        shortcut.handle(modifier(flags: rightOption | CGEventFlags.maskCommand.rawValue))
        shortcut.handle(modifier(flags: CGEventFlags.maskCommand.rawValue))
        shortcut.handle(modifier(flags: rightOption | leftOption))
        shortcut.handle(modifier(flags: leftOption))
        XCTAssertTrue(actions.isEmpty)
    }

    func testOptionKeyCombinationCancelsDictationGesture() {
        let shortcut = GlobalShortcut()
        var actions: [ShortcutAction] = []
        shortcut.action = { if $0 != .none { actions.append($0) } }
        shortcut.handle(modifier(flags: rightOption))
        let key = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: true)!
        key.flags = CGEventFlags(rawValue: rightOption)
        shortcut.handle(NSEvent(cgEvent: key)!)
        shortcut.handle(modifier(flags: 0))
        XCTAssertTrue(actions.isEmpty)
    }

    func testHoldStartsAndReleaseStopsWithoutMicrophone() {
        let shortcut = GlobalShortcut()
        var actions: [ShortcutAction] = []
        shortcut.action = { if $0 != .none { actions.append($0) } }
        shortcut.handle(modifier(flags: rightOption))
        RunLoop.main.run(until: Date().addingTimeInterval(0.22))
        shortcut.handle(modifier(flags: 0))
        RunLoop.main.run(until: Date().addingTimeInterval(0.22))
        XCTAssertEqual(actions, [.start, .stop])
    }

    func testDictationTypingDoesNotDetachInputOrCancelHold() {
        let shortcut = GlobalShortcut()
        var actions: [ShortcutAction] = []
        var edits = 0
        shortcut.action = { if $0 != .none { actions.append($0) } }
        shortcut.userEdited = { edits += 1 }
        shortcut.handle(modifier(flags: rightOption))
        RunLoop.main.run(until: Date().addingTimeInterval(0.22))
        for event in DictationKeyboard.events(for: "自动纠错 ASR🙂") {
            shortcut.handle(NSEvent(cgEvent: event)!)
        }
        shortcut.handle(modifier(flags: 0))
        XCTAssertEqual(actions, [.start, .stop])
        XCTAssertEqual(edits, 0)
        let userKey = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: true)!
        shortcut.handle(NSEvent(cgEvent: userKey)!)
        XCTAssertEqual(edits, 1)
    }
    func testDeleteAfterReleaseStillNotifiesPendingCorrectionSession() {
        let shortcut = GlobalShortcut()
        var edits = 0
        // Capture has stopped, but an input session can still await corrections.
        shortcut.isRecording = { false }
        shortcut.userEdited = { edits += 1 }
        let deletion = CGEvent(keyboardEventSource: nil, virtualKey: 51, keyDown: true)!
        shortcut.handle(NSEvent(cgEvent: deletion)!)
        XCTAssertEqual(edits, 1)
        for event in DictationKeyboard.events(for: "") { shortcut.handle(NSEvent(cgEvent: event)!) }
        XCTAssertEqual(edits, 1)
    }
}
