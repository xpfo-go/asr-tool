import AppKit
import AVFoundation
import Darwin
import DictationCore

struct OverlapReview: Decodable {
    struct Candidate: Decodable {
        let text: String
        let audio: Data
    }

    let start_ms: Int
    let end_ms: Int
    let sha256: String
    let review_only: Bool
    let original: Data
    let candidates: [Candidate]

    static var installation: URL? {
        let configured = ProcessInfo.processInfo.environment["ASR_OVERLAP_HOME"] ?? ""
        guard configured.isEmpty || configured.hasPrefix("/") else { return nil }
        let root = configured.isEmpty
            ? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/asr-tool/overlap")
            : URL(fileURLWithPath: configured)
        guard ["venv/bin/python", "torch/bin/python"].allSatisfy({
            FileManager.default.isExecutableFile(atPath: root.appendingPathComponent($0).path)
        }), ["asr/overlap_review.py", "asr/overlap_audio.py", "model/model.safetensors",
            "separator/pytorch_model.pt"].allSatisfy({
            FileManager.default.isReadableFile(atPath: root.appendingPathComponent($0).path)
        }) else { return nil }
        return root
    }

    // Short paragraphs need context. Long paragraphs can be reviewed in successive slices.
    static func intervals(_ paragraph: MeetingParagraph, duration: Double) -> [Range<Int>] {
        guard let length = Int(exactly: (duration * 1000).rounded()), length >= 1000,
              let start = Int(exactly: (paragraph.start * 1000).rounded()),
              let end = Int(exactly: (paragraph.end * 1000).rounded()),
              start >= 0, start < end, end <= length, end - start <= 120_000 else { return [] }
        let width = min(length, 12_000)
        let first = max(0, min(length - width, start - max(0, width - (end - start)) / 2))
        return stride(from: first, to: end, by: width).map { point in
            let left = min(point, length - width)
            return left..<(left + width)
        }
    }

    func valid(for range: Range<Int>, digest: String) -> Bool {
        review_only && start_ms == range.lowerBound && end_ms == range.upperBound && sha256 == digest
            && (candidates.isEmpty || candidates.count == 2)
            && !original.isEmpty && candidates.allSatisfy {
                !$0.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !$0.audio.isEmpty
            }
    }

    static func load(root: URL, recording: URL, digest: String, range: Range<Int>) async throws -> Self {
        let process = Process()
        let pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/sandbox-exec")
        process.arguments = ["-p", "(version 1)(allow default)(deny network*)",
            root.appendingPathComponent("venv/bin/python").path, "-E", "-s", "-B",
            root.appendingPathComponent("asr/overlap_review.py").path, recording.path, digest,
            String(range.lowerBound), String(range.upperBound)]
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (environment["PATH"] ?? "")
        process.environment = environment
        process.standardOutput = pipe
        process.standardError = FileHandle.nullDevice
        process.standardInput = FileHandle.nullDevice
        try Task.checkCancellation()
        try process.run()
        let data = try await withTaskCancellationHandler {
            try await Task.detached(priority: .userInitiated) {
                let data = try pipe.fileHandleForReading.readToEnd()
                process.waitUntilExit()
                guard process.terminationStatus == 0, let data else { throw MeetingPlaybackError.audioUnavailable }
                return data
            }.value
        } onCancel: {
            if process.isRunning {
                let pid = process.processIdentifier
                if pid > 1 && getpgid(pid) == pid { kill(-pid, SIGTERM) }
                else { process.terminate() }
            }
        }
        try Task.checkCancellation()
        let result = try JSONDecoder().decode(Self.self, from: data)
        guard result.valid(for: range, digest: digest) else { throw MeetingPlaybackError.audioUnavailable }
        return result
    }
}

@MainActor
final class OverlapReviewSheet: NSObject {
    private let result: OverlapReview
    private var player: AVAudioPlayer?
    private let status = NSTextField(labelWithString: "")
    private let suggestions = NSTextView()

    init(_ result: OverlapReview) { self.result = result }

    func present(on window: NSWindow) {
        let alert = NSAlert()
        alert.messageText = result.candidates.isEmpty ? "未找到可区分的两路发言" : "分路复听 · 试用"
        let interval = String(format: "%.1f–%.1f 秒", Double(result.start_ms)/1000, Double(result.end_ms)/1000)
        alert.informativeText = interval + (result.candidates.isEmpty
            ? "。仍可听原音，无法据此排除重叠。"
            : "。分路可能串音或产生错误文字。A、B 仅表示本段声轨，不代表发言人。候选未写入稿件。")
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 10
        let controls = NSStackView()
        status.stringValue = result.candidates.isEmpty ? "点击原音试听" : "选择原音或分路试听"
        for (i, title) in ["原音", "A 路", "B 路"].prefix(result.candidates.count + 1).enumerated() {
            let button = NSButton(title: title, target: self, action: #selector(play(_:)))
            button.tag = i
            controls.addArrangedSubview(button)
        }
        controls.addArrangedSubview(NSButton(title: "停止", target: self, action: #selector(stop)))
        stack.addArrangedSubview(controls)
        stack.addArrangedSubview(status)
        if !result.candidates.isEmpty {
            let toggle = NSButton(checkboxWithTitle: "查看未核实的中文候选", target: self, action: #selector(toggleText(_:)))
            stack.addArrangedSubview(toggle)
            let scroll = NSScrollView()
            scroll.hasVerticalScroller = true
            scroll.borderType = .bezelBorder
            scroll.widthAnchor.constraint(equalToConstant: 360).isActive = true
            scroll.heightAnchor.constraint(equalToConstant: 126).isActive = true
            suggestions.isEditable = false
            suggestions.isVerticallyResizable = true
            suggestions.autoresizingMask = [.width]
            suggestions.textContainer?.widthTracksTextView = true
            suggestions.textContainerInset = NSSize(width: 6, height: 6)
            suggestions.font = .systemFont(ofSize: 14)
            scroll.documentView = suggestions
            stack.addArrangedSubview(scroll)
            toggleText(toggle)
        }
        stack.frame.size = stack.fittingSize
        alert.accessoryView = stack
        alert.addButton(withTitle: "关闭")
        alert.beginSheetModal(for: window) { [self] _ in stop() }
    }

    @objc private func toggleText(_ sender: NSButton) {
        suggestions.textColor = sender.state == .on ? .labelColor : .secondaryLabelColor
        suggestions.string = sender.state == .on
            ? result.candidates.enumerated().map { index, candidate in
                (index == 0 ? "A 路候选  " : "B 路候选  ") + candidate.text
            }.joined(separator: "\n\n")
            : "建议先听原音，再分别听 A、B 两路。\n\n分路转写可能漏字、添加原音中没有的内容，或把英文译成中文。请特别核对数字、否定词和人名。"
        suggestions.scrollToBeginningOfDocument(nil)
    }

    @objc private func play(_ sender: NSButton) {
        stop()
        let audio = sender.tag == 0 ? result.original : result.candidates[sender.tag - 1].audio
        player = try? AVAudioPlayer(data: audio, fileTypeHint: AVFileType.wav.rawValue)
        status.stringValue = player?.play() == true ? "已选择" + sender.title : "音频不可用"
    }

    @objc private func stop() {
        player?.stop()
        player = nil
        status.stringValue = "已停止"
    }
}
