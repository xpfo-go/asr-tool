import CorrectionAdapters
import AppKit
import DictationCore

// Only the local file trial embeds a runtime path. Finder does not inherit shell settings.
let fileTrialHome = Bundle.main.object(forInfoDictionaryKey: "ASRFileDraftHome") as? String
if let home = fileTrialHome {
    guard home.hasPrefix("/"), setenv("ASR_QWEN_HOME", home, 1) == 0 else { exit(1) }
}

if fileTrialHome == nil, let path = argument("--check-shortcut") {
    MainActor.assumeIsolated { checkShortcut(to: path) }
} else if fileTrialHome == nil, CommandLine.arguments.dropFirst() == ["--correct-transcript"] {
    Task {
        do {
            let input = FileHandle.standardInput.readDataToEndOfFile()
            let document = try MeetingDocument(data: input)
            guard document.sourceSHA256 != nil else { throw CorrectionError.invalidResponse }
            let model = ProcessInfo.processInfo.environment["ASR_LOCAL_CORRECTION_MODEL"]
                ?? UserDefaults.standard.string(forKey: "localCorrectionModel")
                ?? CorrectionConfiguration.localModel
            guard let configuration = try CorrectionMode.local.configuration(localModel: model, codex: {
                throw ConfigurationError.unavailable
            }) else { throw ConfigurationError.unavailable }
            let client = CorrectionClient()
            let result = try await document.corrected(using: { paragraphs in
                try await client.correctMeeting(paragraphs, terms: "", configuration: configuration)
            })
            let output = try result.document.archiveData(correctionFallback: result.fallback)
            try FileHandle.standardOutput.write(contentsOf: output)
            exit(0)
        } catch {
            fputs("Could not correct transcript: \(error.localizedDescription)\n", stderr)
            exit(1)
        }
    }
    dispatchMain()
} else if fileTrialHome == nil, CommandLine.arguments.contains("--check-service") {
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
        app.setActivationPolicy(fileTrialHome == nil ? .accessory : .regular)
        let delegate = AppController()
        app.delegate = delegate
        app.run()
    }
}
