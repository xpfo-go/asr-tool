import AppKit
import DictationCore
import IOKit.hidsystem

final class GlobalShortcut {
    var isRecording: () -> Bool = { false }
    var action: ((ShortcutAction) -> Void)?
    var userEdited: (() -> Void)?
    var rightOptionChanged: ((Bool) -> Void)?
    private var global: Any?
    private var local: Any?
    private var timer: Timer?
    private var gesture = ShortcutGesture()
    private var down = false
    private var authorization: Bool?
    static var authorized: Bool { AXIsProcessTrusted() || CGPreflightListenEventAccess() }
    var isMonitoring: Bool { global != nil }
    deinit {
        timer?.invalidate()
        if let global { NSEvent.removeMonitor(global) }
        if let local { NSEvent.removeMonitor(local) }
    }
    func install() {
        let allowed = Self.authorized
        if global != nil, local != nil, authorization == allowed { return }
        authorization = allowed
        timer?.invalidate()
        gesture = ShortcutGesture()
        down = false
        if let global { NSEvent.removeMonitor(global) }
        if let local { NSEvent.removeMonitor(local) }
        let mask: NSEvent.EventTypeMask = [.flagsChanged, .keyDown, .leftMouseDown, .rightMouseDown]
        global = NSEvent.addGlobalMonitorForEvents(matching: mask) { [weak self] in self?.handle($0) }
        local = NSEvent.addLocalMonitorForEvents(matching: mask) { [weak self] event in self?.handle(event); return event }
    }
    func handle(_ event: NSEvent) {
        if DictationKeyboard.isOwnEvent(event) { return }
        if event.type == .flagsChanged, event.keyCode == 61 {
            // A queued event must use its own state, not the keyboard's later state.
            let pressed = event.modifierFlags.rawValue & UInt(NX_DEVICERALTKEYMASK) != 0
            rightOptionChanged?(pressed)
            if pressed, !down {
                down = true
                gesture.press(at: event.timestamp, recording: isRecording())
                if !event.modifierFlags.intersection([.command, .control, .shift]).isEmpty ||
                    event.modifierFlags.rawValue & UInt(NX_DEVICELALTKEYMASK) != 0 {
                    action?(gesture.otherKey())
                }
                timer?.invalidate()
                timer = Timer(timeInterval: 0.16, repeats: false) { [weak self] _ in
                    guard let self else { return }
                    self.action?(self.gesture.tick(at: ProcessInfo.processInfo.systemUptime))
                }
                RunLoop.main.add(timer!, forMode: .common)
            } else if !pressed, down {
                down = false
                timer?.invalidate()
                action?(gesture.release())
            }
        } else if event.type == .keyDown || event.type == .leftMouseDown || event.type == .rightMouseDown {
            if down { action?(gesture.otherKey()); timer?.invalidate() }
            if event.type == .keyDown || event.window?.styleMask.contains(.nonactivatingPanel) != true { userEdited?() }
        } else if down, event.type == .flagsChanged {
            action?(gesture.otherKey()); timer?.invalidate()
        }
    }
}
