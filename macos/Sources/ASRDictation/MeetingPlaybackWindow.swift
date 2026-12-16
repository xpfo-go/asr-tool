import AppKit
import AVFoundation
import DictationCore

@MainActor
final class MeetingPlaybackWindow: NSWindowController, NSWindowDelegate, NSTextViewDelegate {
    private let output: FileTranscription.Output
    private let playback = MeetingPlayback()
    private let status = NSTextField(wrappingLabelWithString: "")
    private var request: Task<Void, Never>?
    private var playbackEnd: NSObjectProtocol?
    private lazy var stopButton = NSButton(title: "停止播放", target: self, action: #selector(stop))

    init(output: FileTranscription.Output) {
        self.output = output
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 640, height: 480),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable],
                              backing: .buffered, defer: false)
        window.title = output.recording.url.lastPathComponent
        window.minSize = NSSize(width: 380, height: 240)
        window.center()
        super.init(window: window)
        window.delegate = self

        let scroll = NSTextView.scrollableTextView()
        let transcript = scroll.documentView as! NSTextView
        transcript.isEditable = false
        transcript.isSelectable = true
        transcript.textContainerInset = NSSize(width: 18, height: 12)
        transcript.delegate = self
        let contents = NSMutableAttributedString()
        let font = NSFont.systemFont(ofSize: 15)
        let paragraphStyle = NSMutableParagraphStyle()
        paragraphStyle.lineSpacing = 4
        for paragraph in output.document.paragraphs {
            let time = Int(paragraph.start.rounded(.down))
            let stamp = String(format: "%02d:%02d:%02d", time / 3600, time / 60 % 60, time % 60)
            var link: [NSAttributedString.Key: Any] = [.font: NSFont.monospacedDigitSystemFont(ofSize: 13, weight: .medium)]
            if paragraph.end > paragraph.start { link[.link] = URL(string: "asr-paragraph:\(paragraph.id)") }
            contents.append(NSAttributedString(string: stamp, attributes: link))
            let speaker: String
            if paragraph.overlap { speaker = "重叠发言  " }
            else if let name = paragraph.speaker {
                speaker = "说话人 " + name.replacingOccurrences(of: "speaker_", with: "") + "  "
            } else { speaker = "说话人不确定  " }
            contents.append(NSAttributedString(string: "  " + speaker + paragraph.text + "\n\n",
                                               attributes: [.font: font, .paragraphStyle: paragraphStyle]))
        }
        transcript.textStorage?.setAttributedString(contents)
        status.textColor = .secondaryLabelColor
        status.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let revealButton = NSButton(title: "显示稿件", target: self, action: #selector(reveal))
        let footer = NSStackView(views: [status, NSView(), stopButton, revealButton])
        footer.spacing = 10
        let content = NSStackView(views: [scroll, footer])
        content.orientation = .vertical
        content.alignment = .width
        content.spacing = 8
        content.edgeInsets = NSEdgeInsets(top: 12, left: 14, bottom: 12, right: 14)
        window.contentView = content
        resetStatus()
        window.makeFirstResponder(transcript)
    }

    required init?(coder: NSCoder) { nil }

    func textView(_ textView: NSTextView, clickedOnLink link: Any, at charIndex: Int) -> Bool {
        guard let address = link as? URL, address.scheme == "asr-paragraph",
              let id = Int(address.absoluteString.dropFirst("asr-paragraph:".count)),
              let paragraph = output.document.paragraphs.first(where: { $0.id == id }) else { return false }
        stop()
        status.stringValue = "正在定位原音…"
        stopButton.isEnabled = true
        request = Task { [weak self] in
            guard let self else { return }
            do {
                try await playback.play(paragraph, from: output.recording)
                status.stringValue = "正在播放选中的段落"
                if let item = playback.player.currentItem {
                    playbackEnd = NotificationCenter.default.addObserver(forName: AVPlayerItem.didPlayToEndTimeNotification,
                                                                          object: item, queue: .main) { [weak self] _ in
                        Task { @MainActor in
                            guard let self, self.playback.player.currentItem === item else { return }
                            self.stop()
                        }
                    }
                }
            } catch is CancellationError {
                return
            } catch {
                stop()
                status.stringValue = (error as? MeetingPlaybackError)?.errorDescription ??
                    "无法播放原录音，请检查文件位置和格式。"
            }
        }
        return true
    }

    @objc func stop() {
        request?.cancel()
        request = nil
        if let playbackEnd { NotificationCenter.default.removeObserver(playbackEnd) }
        playbackEnd = nil
        playback.stop()
        resetStatus()
    }

    func windowWillClose(_ notification: Notification) { stop() }

    @objc private func reveal() { NSWorkspace.shared.activateFileViewerSelecting([output.file]) }

    private func resetStatus() {
        stopButton.isEnabled = false
        if output.document.paragraphs.isEmpty { status.stringValue = "未检测到语音" }
        else if output.correctionFallback { status.stringValue = "部分段落保留原文。点击时间戳回听" }
        else { status.stringValue = "点击时间戳回听" }
    }
}
