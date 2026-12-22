import AppKit
import DictationCore

final class GlobalShortcut {
    var isRecording: () -> Bool = { false }
    var action: ((ShortcutAction) -> Void)?
    var userEdited: (() -> Void)?
    var rightOptionChanged: ((Bool) -> Void)?
    var key: HoldKey = .rightOption {
        didSet { resetGesture() }
    }
    var suspended = false {
        didSet { if suspended { resetGesture() } }
    }
    private func resetGesture() {
        timer?.invalidate()
        gesture = ShortcutGesture()
        down = false
    }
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
        resetGesture()
        if let global { NSEvent.removeMonitor(global) }
        if let local { NSEvent.removeMonitor(local) }
        let mask: NSEvent.EventTypeMask = [.flagsChanged, .keyDown, .leftMouseDown, .rightMouseDown]
        global = NSEvent.addGlobalMonitorForEvents(matching: mask) { [weak self] in self?.handle($0) }
        local = NSEvent.addLocalMonitorForEvents(matching: mask) { [weak self] event in self?.handle(event); return event }
    }
    func handle(_ event: NSEvent) {
        if suspended || DictationKeyboard.isOwnEvent(event) { return }
        if event.type == .flagsChanged, event.keyCode == key.rawValue {
            // A queued event must use its own state, not the keyboard's later state.
            let pressed = key.pressed(event.modifierFlags)
            if key == .rightOption { rightOptionChanged?(pressed) }
            if pressed, !down {
                down = true
                gesture.press(at: event.timestamp, recording: isRecording())
                if !key.alone(event.modifierFlags) {
                    action?(gesture.otherKey())
                    return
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
