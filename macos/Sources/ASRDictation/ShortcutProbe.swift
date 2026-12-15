import AppKit

// Developer-only event-path check. Never starts the engine or microphone.
@MainActor
func checkShortcut(to path: String) {
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    let shortcut = GlobalShortcut()
    var recording = false
    var presses = 0, releases = 0, starts = 0, stops = 0
    shortcut.isRecording = { recording }
    shortcut.rightOptionChanged = { pressed in
        if pressed { presses += 1 } else { releases += 1 }
    }
    shortcut.action = { action in
        switch action {
        case .start: starts += 1; recording = true
        case .stop: stops += 1; recording = false
        case .none: break
        }
    }
    shortcut.install()
    Timer.scheduledTimer(withTimeInterval: 10, repeats: false) { _ in
        Task { @MainActor in
            let report: [String: Any] = ["accessibility_authorized": AXIsProcessTrusted(),
                "keyboard_authorized": GlobalShortcut.authorized, "monitor_installed": shortcut.isMonitoring,
                "presses": presses, "releases": releases, "starts": starts, "stops": stops]
            do {
                let data = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
                try data.write(to: URL(fileURLWithPath: path), options: .atomic)
                exit(0)
            } catch { exit(1) }
        }
    }
    withExtendedLifetime(shortcut) { app.run() }
}
