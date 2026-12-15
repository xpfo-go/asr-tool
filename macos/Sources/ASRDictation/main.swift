import AppKit
import DictationCore

if let path = argument("--check-shortcut") {
    MainActor.assumeIsolated { checkShortcut(to: path) }
} else if CommandLine.arguments.contains("--check-service") {
    Task {
        do {
            let start = Date()
            let config = try CodexConfiguration.load()
            let result = try await CorrectionClient().correct(text: "嗯，明天下午三点开会。", context: [], terms: "", configuration: config)
            print("Model: \(config.model); elapsed: \(Date().timeIntervalSince(start)); result: \(result)")
            exit(0)
        } catch { print("Correction test failed: \(error.localizedDescription)"); exit(1) }
    }
    dispatchMain()
} else {
    MainActor.assumeIsolated {
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        let delegate = AppController()
        app.delegate = delegate
        app.run()
    }
}
