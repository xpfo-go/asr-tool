import AppKit
import AVFoundation
import DictationCore

/// A comparison must outlive the window it came from, even before its first export.
@MainActor
final class MeetingWindows {
    private(set) var open: [MeetingPlaybackWindow] = []
    private weak var playing: MeetingPlaybackWindow?
    fileprivate var audioLocations = RecordingLocations()

    @discardableResult
    func show(_ output: FileTranscription.Output, title: String? = nil) -> MeetingPlaybackWindow {
        beginPlayback(nil)
        let controller = MeetingPlaybackWindow(output: output)
        controller.windowGroup = self
        if let title { controller.window?.title = title }
        if let previous = open.last?.window {
            controller.window?.cascadeTopLeft(from: NSPoint(x: previous.frame.minX, y: previous.frame.maxY))
        }
        open.append(controller)
        controller.showWindow(nil)
        return controller
    }

    fileprivate func closed(_ controller: MeetingPlaybackWindow) {
        open.removeAll { $0 === controller }
        if let digest = controller.sourceDigest {
            audioLocations.close(digest, remaining: open.compactMap(\.sourceDigest))
        }
    }

    fileprivate func beginPlayback(_ controller: MeetingPlaybackWindow?) {
        playing?.stop()
        playing = controller
    }

    fileprivate func endedPlayback(_ controller: MeetingPlaybackWindow) {
        if playing === controller { playing = nil }
    }

    func stopAll() { open.forEach { $0.stop() } }

    func canQuit() -> Bool {
        guard let draft = open.last(where: { $0.needsSave }) else { return true }
        draft.remindBeforeQuit()
        return false
    }
}

@MainActor
final class MeetingPlaybackWindow: NSWindowController, NSWindowDelegate, NSTextViewDelegate {
    private var output: FileTranscription.Output
    private var recording: MeetingRecording?
    fileprivate var sourceDigest: String? { output.document.sourceSHA256 }
    let playback = MeetingPlayback()
    private lazy var alignment = MeetingAlignment(document: output.document, archive: output.rawDraft)
    private let status = NSTextField(wrappingLabelWithString: "")
    private(set) var request: Task<Void, Never>?
    fileprivate weak var windowGroup: MeetingWindows?
    fileprivate var needsSave: Bool { output.file == nil }
    private var playbackEnd: NSObjectProtocol?
    private var playingClip = false
    private weak var transcriptView: NSTextView?
    private var paragraphRanges: [NSRange] = []
    private var detailedView: (contents: NSAttributedString, ranges: [NSRange])?
    private var readingIntervals: [URL: Range<Double>] = [:]
    private lazy var displayMode = NSSegmentedControl(labels: ["逐段核对", "连续阅读"], trackingMode: .selectOne,
                                                      target: self, action: #selector(changeDisplayMode))
    private static let detailHint = "按原段落显示说话人和核听提示"
    private let displayHint = NSTextField(labelWithString: MeetingPlaybackWindow.detailHint)
    private var compactActions: [(button: NSButton, title: String, short: String)] = []
    private var supportsReading: Bool {
        output.document.paragraphs.count > 1 && output.document.showsSpeakerLabels
    }
    private struct ReviewMatch {
        let paragraphID: Int
        let highlight: NSRange
    }
    private var factRanges: [ReviewMatch] = []
    private var nextFact = 0
    private var overlapRanges: [ReviewMatch] = []
    private var nextOverlap = 0
    private let speakerMenu = NSPopUpButton(frame: .zero, pullsDown: true)
    private lazy var previousSpeaker = speakerStep("chevron.up", "同组上一段", -1)
    private lazy var nextSpeaker = speakerStep("chevron.down", "同组下一段", 1)
    private var speakerGroups: [(name: String, group: SpeakerGroup)] = []
    private var speakerPosition: (group: Int, index: Int)?
    private var reviewIntervals: [URL: Range<Int>] = [:]
    private var listeningIntervals: [URL: Range<Double>] = [:]
    private lazy var stopButton = NSButton(title: "停止播放", target: self, action: #selector(stop))
    private lazy var exportButton = NSButton(title: "显示稿件", target: self, action: #selector(exportOrReveal))
    private lazy var saveCopy = NSButton(title: "另存副本…", target: self, action: #selector(chooseExportFolder))

    init(output: FileTranscription.Output) {
        self.output = output
        recording = output.recording
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 640, height: 480),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable],
                              backing: .buffered, defer: false)
        window.title = output.document.recordingName ?? recording?.url.lastPathComponent ??
            output.file?.lastPathComponent ?? "转写稿"
        window.minSize = NSSize(width: 380, height: 240)
        window.center()
        super.init(window: window)
        window.delegate = self
        window.isDocumentEdited = needsSave

        let scroll = NSTextView.scrollableTextView()
        let transcript = scroll.documentView as! NSTextView
        transcriptView = transcript
        transcript.isEditable = false
        transcript.isSelectable = true
        transcript.usesFindBar = true
        transcript.textContainerInset = NSSize(width: 18, height: 12)
        transcript.delegate = self
        let contents = NSMutableAttributedString()
        let font = NSFont.systemFont(ofSize: 15)
        let paragraphStyle = NSMutableParagraphStyle()
        paragraphStyle.lineSpacing = 4
        let hasAttribution = output.document.showsSpeakerLabels
        let canReview = output.document.sourceSHA256 != nil && OverlapReview.installation != nil
        let clips = output.document.interruptionClips
        let partialTiming = MeetingAlignment.partialTimingIDs(document: output.document, archive: output.rawDraft)
        for paragraph in output.document.paragraphs {
            let paragraphStart = contents.length
            let time = Int(paragraph.start.rounded(.down))
            let stamp = String(format: "%02d:%02d:%02d", time / 3600, time / 60 % 60, time % 60)
            var link: [NSAttributedString.Key: Any] = [.font: NSFont.monospacedDigitSystemFont(ofSize: 13, weight: .medium)]
            if paragraph.end > paragraph.start {
                link[.link] = URL(string: "asr-paragraph:\(paragraph.id)")
                link[.toolTip] = "点击回听本段，按住 Option 点击可多听前后各 1.5 秒"
            }
            contents.append(NSAttributedString(string: stamp, attributes: link))
            if partialTiming.contains(paragraph.id), let url = URL(string: "asr-context:\(paragraph.id)") {
                contents.append(NSAttributedString(string: "  末词未定位 · 听上下文", attributes: [
                    .link: url, .font: NSFont.systemFont(ofSize: 12),
                    .toolTip: "末词缺少单独的时间戳。回听本段及前后各最多 1.5 秒，可能包含其他人的声音。"]))
            }
            for (index, change) in output.document.languageReplacements.enumerated()
                where max(change.start, paragraph.start) < min(change.end, paragraph.end) {
                guard let url = URL(string: "asr-language:\(index)") else { continue }
                contents.append(NSAttributedString(string: "  复核前原文", attributes: [
                    .link: url, .font: NSFont.systemFont(ofSize: 12),
                    .toolTip: String(format: "此处已改用中文提示识别结果。查看 %.1f–%.1f 秒的自动原稿",
                                     change.start, change.end)]))
            }
            if let clip = clips[paragraph.id], let url = URL(string: "asr-interruption:\(paragraph.id)") {
                listeningIntervals[url] = clip
                contents.append(NSAttributedString(string: "  听插话", attributes: [
                    .link: url, .font: NSFont.systemFont(ofSize: 12),
                    .toolTip: String(format: "回听原音 %.1f–%.1f 秒，包含前后语境", clip.lowerBound, clip.upperBound)]))
            }
            if canReview, let duration = output.document.duration {
                let ranges = OverlapReview.intervals(paragraph, duration: duration)
                for (index, range) in ranges.enumerated() {
                    guard let url = URL(string: "asr-overlap:\(paragraph.id)-\(index)") else { continue }
                    reviewIntervals[url] = range
                    let title = ranges.count == 1 ? "分路复听" : "复听\(index + 1)"
                    contents.append(NSAttributedString(string: "  " + title, attributes: [
                        .link: url, .font: NSFont.systemFont(ofSize: 12),
                        .toolTip: String(format: "本机试分离 %.1f–%.1f 秒的声音，原稿保持不变",
                                         Double(range.lowerBound)/1000, Double(range.upperBound)/1000)]))
                }
            }
            // Suggestions stay in the listening view, outside the exported speaker labels.
            var labels = paragraph.speakerLabels
            if let hint = paragraph.speakerHint {
                labels.append("可能为说话人 " + hint.dropFirst("speaker_".count))
            }
            let speaker = hasAttribution ? labels.joined(separator: " · ") + "  " : ""
            contents.append(NSAttributedString(string: "  " + speaker + paragraph.text + "\n\n",
                                               attributes: [.font: font, .foregroundColor: NSColor.labelColor,
                                                            .paragraphStyle: paragraphStyle]))
            // NSTextView uses UTF-16 offsets. Only the delivered words are
            // citable, never a timestamp, proposed attribution or alternate.
            let length = paragraph.text.utf16.count
            paragraphRanges.append(NSRange(location: contents.length - 2 - length, length: length))
            if paragraph.overlap {
                let range = NSRange(location: paragraphStart, length: contents.length - paragraphStart - 2)
                overlapRanges.append(ReviewMatch(paragraphID: paragraph.id, highlight: range))
            }
            for (index, check) in paragraph.factChecks.enumerated() {
                let start = contents.length
                let label = check.kinds.compactMap { ["number": "数字、日期或币种", "negation": "否定词", "language": "中英文片段"][$0] }.joined(separator: "、")
                var factLink = link
                if let clip = check.clip, let url = URL(string: "asr-fact:\(paragraph.id)-\(index)") {
                    let interval = Double(clip.start_ms)/1000..<Double(clip.end_ms)/1000
                    listeningIntervals[url] = interval
                    factLink[.link] = url
                    factLink[.toolTip] = String(format: "回听分歧附近 %.1f–%.1f 秒，点击段首时间可听整段",
                                               interval.lowerBound, interval.upperBound)
                }
                contents.append(NSAttributedString(string: "核对原音", attributes: factLink))
                let source = check.compared_document_id == nil ? "另一种识别" : "对照稿"
                let hint = "  \(label)有分歧，请回听确认\n原稿片段  \(check.primary)\n\(source)（未采纳）  \(check.alternate)\n\n"
                contents.append(NSAttributedString(string: hint, attributes: [
                    .font: NSFont.systemFont(ofSize: 14), .foregroundColor: NSColor.secondaryLabelColor,
                    .paragraphStyle: paragraphStyle]))
                let range = NSRange(location: start, length: contents.length - start)
                factRanges.append(ReviewMatch(paragraphID: paragraph.id, highlight: range))
            }
            if let alternative = paragraph.languageAlternative, !alternative.isEmpty {
                contents.append(NSAttributedString(string: "核对原音", attributes: link))
                contents.append(NSAttributedString(string: "  中文提示候选（可能含翻译，未采纳）\n" + alternative + "\n\n",
                    attributes: [.font: NSFont.systemFont(ofSize: 14), .foregroundColor: NSColor.secondaryLabelColor,
                                 .paragraphStyle: paragraphStyle]))
            }
        }
        transcript.textStorage?.setAttributedString(contents)
        status.textColor = .secondaryLabelColor
        status.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let chooseRecording = NSButton(title: "选择原录音…", target: self, action: #selector(selectRecording))
        chooseRecording.isEnabled = output.document.sourceSHA256 != nil
        let footer = NSStackView(views: [status, NSView(), stopButton, chooseRecording, exportButton])
        footer.spacing = 10
        let content = NSStackView(views: [scroll, footer])
        let navigation = NSStackView()
        saveCopy.isHidden = needsSave
        saveCopy.toolTip = "在所选文件夹另存 JSON 和纯文本，已有文件会保留"
        compactActions.append((saveCopy, saveCopy.title, "另存…"))
        navigation.addArrangedSubview(saveCopy)
        let subtitles = NSPopUpButton(frame: .zero, pullsDown: true)
        subtitles.addItem(withTitle: "导出字幕")
        subtitles.toolTip = "按当前稿件的段落和时间导出，不包含未采纳的候选"
        subtitles.isEnabled = !output.document.paragraphs.isEmpty
        for format in MeetingExport.SubtitleFormat.allCases {
            subtitles.addItem(withTitle: format == .srt ? "SRT 字幕…" : "WebVTT 字幕…")
            subtitles.lastItem?.representedObject = format.rawValue
            subtitles.lastItem?.target = self
            subtitles.lastItem?.action = #selector(chooseSubtitleFolder(_:))
        }
        navigation.addArrangedSubview(subtitles)
        if output.document.sourceSHA256 != nil, !output.document.paragraphs.isEmpty,
           output.document.comparisonID == nil, DraftComparison.installed(at: FileTranscription.qwenRoot) {
            let button = NSButton(title: "对照另一稿…", target: self, action: #selector(compareDraft))
            button.toolTip = "选择同一录音的另一份 JSON，检查数字、否定和中英文分歧。不会改写原稿"
            compactActions.append((button, button.title, "对照…"))
            navigation.addArrangedSubview(button)
        }
        if !overlapRanges.isEmpty {
            let button = NSButton(title: "查看重叠（\(overlapRanges.count)）", target: self, action: #selector(showNextOverlap))
            button.toolTip = "逐段定位可能同时发言的位置。部分插话可能漏记"
            compactActions.append((button, button.title, "重叠"))
            navigation.addArrangedSubview(button)
        }
        if !factRanges.isEmpty {
            let button = NSButton(title: "查看分歧（\(factRanges.count)）", target: self, action: #selector(showNextFact))
            button.toolTip = "逐条定位数字、否定词和中英文片段的分歧"
            compactActions.append((button, button.title, "分歧"))
            navigation.addArrangedSubview(button)
        }
        let hint = NSTextField(labelWithString: "⇧⌘R 回听选区，⌥ 点时间戳听上下文")
        hint.font = .systemFont(ofSize: 12)
        hint.textColor = .secondaryLabelColor
        hint.toolTip = hint.stringValue
        hint.lineBreakMode = .byTruncatingTail
        hint.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        navigation.addArrangedSubview(hint)
        navigation.setVisibilityPriority(.detachOnlyIfNecessary, for: hint)
        navigation.addArrangedSubview(NSView())
        content.insertArrangedSubview(navigation, at: 1)
        if supportsReading {
            displayMode.selectedSegment = 0
            displayMode.setAccessibilityLabel("稿件显示方式")
            displayHint.font = .systemFont(ofSize: 12)
            displayHint.lineBreakMode = .byTruncatingTail
            displayHint.textColor = .secondaryLabelColor
            displayHint.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
            content.insertArrangedSubview(speakerNavigation(), at: 2)
        }
        content.orientation = .vertical
        content.alignment = .width
        content.spacing = 8
        content.edgeInsets = NSEdgeInsets(top: 12, left: 14, bottom: 12, right: 14)
        window.contentView = content
        resetStatus()
        window.makeFirstResponder(transcript)
    }

    required init?(coder: NSCoder) { nil }

    func windowDidResize(_ notification: Notification) {
        updateActionTitles()
    }

    private func updateActionTitles() {
        let compact = (window?.contentView?.bounds.width ?? 640) < 580
        for (button, title, short) in compactActions {
            let text = compact ? short : title
            if button.title != text { button.title = text }
        }
        displayHint.isHidden = compact
    }

    private func speakerStep(_ symbol: String, _ label: String, _ direction: Int) -> NSButton {
        let button = NSButton(title: direction < 0 ? "↑" : "↓", target: self, action: #selector(stepThroughSpeaker(_:)))
        if let icon = NSImage(systemSymbolName: symbol, accessibilityDescription: label) {
            button.image = icon
            button.imagePosition = .imageOnly
        }
        button.setAccessibilityLabel(label)
        button.toolTip = label
        button.tag = direction
        button.isEnabled = false
        button.bezelStyle = .roundRect
        return button
    }

    private func speakerNavigation() -> NSStackView {
        speakerMenu.addItem(withTitle: "按发言人")
        speakerMenu.setAccessibilityLabel("按发言人定位原段落")
        speakerMenu.toolTip = "选择一组定位首段，再用上下箭头逐段核对。匿名编号可能有误"
        for group in SpeakerGroup.groups(in: output.document.paragraphs) {
            let title, short: String
            switch group.kind {
            case .unassigned:
                (title, short) = ("未归属，无重叠提示", "未归属")
            case .overlapping:
                (title, short) = ("未归属，有重叠提示", "重叠未定")
            case .speaker(let key):
                let label = key.hasPrefix("speaker_") ? String(key.dropFirst("speaker_".count)) : key
                title = "说话人 " + label
                short = title
            }
            let item = NSMenuItem(title: "\(title)（\(group.ids.count)）", action: #selector(chooseSpeaker(_:)), keyEquivalent: "")
            item.target = self
            item.tag = speakerGroups.count
            speakerMenu.menu?.addItem(item)
            speakerGroups.append((short, group))
        }
        speakerMenu.widthAnchor.constraint(equalToConstant: 118).isActive = true
        let row = NSStackView(views: [displayMode, speakerMenu, previousSpeaker, nextSpeaker, displayHint, NSView()])
        row.spacing = 5
        row.setVisibilityPriority(.detachOnlyIfNecessary, for: displayHint)
        return row
    }

    @objc private func chooseSpeaker(_ item: NSMenuItem) {
        showSpeaker(group: item.tag, index: 0)
    }

    @objc private func stepThroughSpeaker(_ sender: NSButton) {
        guard let (group, index) = speakerPosition else { return }
        let next = speakerGroups[group].group.step(from: index, forward: sender.tag > 0)
        showSpeaker(group: group, index: next)
    }

    private func showSpeaker(group: Int, index: Int) {
        guard let view = transcriptView else { return }
        let (name, selection) = speakerGroups[group]
        let ids = selection.ids
        let id = ids[index]
        setReadingMode(false)
        if playingClip { stop() }
        speakerPosition = (group, index)
        speakerMenu.item(at: 0)?.title = name
        speakerMenu.synchronizeTitleAndSelectedItem()
        previousSpeaker.isEnabled = ids.count > 1
        nextSpeaker.isEnabled = ids.count > 1
        let p = output.document.paragraphs[id]
        let warning = p.overlap ? " · 可能有重叠发言" : ""
        let progress = "\(index + 1)/\(ids.count) · #\(id)"
        speakerMenu.toolTip = "\(name)  " + progress + warning
        if !stopButton.isEnabled {
            status.stringValue = progress + warning
            window?.contentView?.layoutSubtreeIfNeeded()
        }
        window?.makeFirstResponder(view)
        view.setSelectedRange(paragraphRanges[id])
        view.scrollRangeToVisible(paragraphRanges[id])
    }

    @objc private func changeDisplayMode() {
        setReadingMode(displayMode.selectedSegment == 1)
    }

    func setReadingMode(_ enabled: Bool) {
        guard enabled != (detailedView != nil), supportsReading,
              let view = transcriptView, let storage = view.textStorage else { return }
        let selected = try? selectedBody()
        // Use the visible text, not the old insertion point, after scrolling a long document.
        let first = view.characterIndexForInsertion(at: view.visibleRect.origin)
        let anchor = paragraphRanges.firstIndex { NSMaxRange($0) > first } ?? paragraphRanges.count - 1
        if playingClip { stop() }
        displayMode.selectedSegment = enabled ? 1 : 0
        if let detail = detailedView {
            paragraphRanges = detail.ranges
            storage.setAttributedString(detail.contents)
            detailedView = nil
            readingIntervals.removeAll()
            displayHint.stringValue = Self.detailHint
        } else {
            detailedView = (NSAttributedString(attributedString: storage), paragraphRanges)
            let reading = MeetingReading(output.document.paragraphs)
            paragraphRanges = reading.ranges
            readingIntervals = reading.intervals
            storage.setAttributedString(reading.contents)
            displayHint.stringValue = "同段可能有多人发言。核对归属或引用时可切回逐段核对。"
        }
        let target: NSRange
        if let (id, range) = selected {
            target = NSRange(location: paragraphRanges[id].location + range.location, length: range.length)
        } else {
            target = NSRange(location: paragraphRanges[anchor].location, length: 0)
        }
        window?.makeFirstResponder(view)
        view.setSelectedRange(target)
        view.scrollRangeToVisible(target)
    }

    enum ReferenceError: LocalizedError {
        case unavailable, invalid, differentDocument, missing, selection

        var errorDescription: String? {
            switch self {
            case .unavailable: return "请先保存带段落编号的 JSON 稿件"
            case .invalid: return "请输入完整的稿件 ID、# 和段落编号"
            case .differentDocument: return "稿件版本不符，请打开引用对应的 JSON"
            case .missing: return "这份稿件没有该段落编号"
            case .selection: return "请只选中一个原始段落内的正文"
            }
        }
    }

    func referenceForSelection() throws -> String {
        guard let digest = output.savedDocumentID else { throw ReferenceError.unavailable }
        let (id, _) = try selectedBody()
        return "\(digest)#\(id)"
    }

    private func selectedBody() throws -> (Int, NSRange) {
        guard let view = transcriptView, view.selectedRanges.count == 1,
              view.selectedRange().length > 0,
              let id = paragraphRanges.firstIndex(where: {
                  NSIntersectionRange($0, view.selectedRange()) == view.selectedRange()
              }) else { throw ReferenceError.selection }
        let range = view.selectedRange()
        return (id, NSRange(location: range.location - paragraphRanges[id].location, length: range.length))
    }

    func selectionPlayback() throws -> (interval: Range<Double>, wholeParagraph: Bool) {
        let (id, range) = try selectedBody()
        if let excerpt = alignment?.excerpt(paragraphID: id, selection: range) {
            return (excerpt, false)
        }
        let paragraph = output.document.paragraphs[id]
        guard paragraph.end > paragraph.start else { throw MeetingPlaybackError.intervalUnavailable }
        return (paragraph.start..<paragraph.end, true)
    }

    @objc func playSelection(_ sender: Any?) {
        do {
            let selection = try selectionPlayback()
            play(selection.interval, message: selection.wholeParagraph ? "正在播放整段原音" : "正在播放选中文字附近的原音（估计位置）")
        } catch {
            if playingClip { stop() }
            status.stringValue = error.localizedDescription
        }
    }

    @discardableResult
    func locateReference(_ input: String) throws -> MeetingParagraph {
        guard let digest = output.savedDocumentID else { throw ReferenceError.unavailable }
        let locator = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let parts = locator.wholeMatch(of: #/([0-9a-f]{64})#(0|[1-9][0-9]*)/#),
              let id = Int(parts.2) else { throw ReferenceError.invalid }
        guard parts.1 == digest else { throw ReferenceError.differentDocument }
        guard paragraphRanges.indices.contains(id), let view = transcriptView else { throw ReferenceError.missing }
        setReadingMode(false)
        stop()
        window?.makeFirstResponder(view)
        view.setSelectedRange(paragraphRanges[id])
        view.scrollRangeToVisible(paragraphRanges[id])
        let p = output.document.paragraphs[id]
        status.stringValue = "已定位段落 #\(id)" + (recording == nil || p.end == p.start ? "" : "，点时间戳回听")
        return p
    }

    @objc func copyReference(_ sender: Any?) {
        do {
            let locator = try referenceForSelection()
            let board = NSPasteboard.general
            board.clearContents()
            status.stringValue = board.setString(locator, forType: .string) ? "已复制段落定位码" : "无法写入剪贴板"
        } catch {
            status.stringValue = error.localizedDescription
        }
    }

    @objc func promptForReference(_ sender: Any?) {
        guard let window else { return }
        guard output.savedDocumentID != nil else {
            status.stringValue = ReferenceError.unavailable.localizedDescription
            return
        }
        let alert = NSAlert()
        alert.messageText = "定位段落引用"
        alert.informativeText = "粘贴 Agent 或稿件窗口提供的定位码。仅在稿件版本一致时跳转。"
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 410, height: 26))
        field.placeholderString = "稿件 ID#段落编号"
        field.setAccessibilityLabel("段落定位码")
        alert.accessoryView = field
        alert.window.initialFirstResponder = field
        alert.addButton(withTitle: "定位")
        alert.addButton(withTitle: "取消")
        alert.beginSheetModal(for: window) { [weak self] response in
            guard response == .alertFirstButtonReturn, let self else { return }
            do { try self.locateReference(field.stringValue) }
            catch { self.status.stringValue = error.localizedDescription }
        }
    }

    @objc private func compareDraft() {
        guard let window else { return }
        let picker = NSOpenPanel()
        picker.title = "对照同一录音的另一份稿件"
        picker.allowedContentTypes = [.json]
        picker.message = "只比较两份稿件已有的文字，不会重新识别。分歧供回听，未提示的内容也可能有误。"
        picker.beginSheetModal(for: window) { [weak self] response in
            guard response == .OK, let self, let url = picker.url else { return }
            self.stop()
            self.stopButton.title = "取消对照"
            self.stopButton.isEnabled = true
            self.status.stringValue = "正在本机对照两份稿件…"
            self.request = Task { [weak self, output = self.output] in
                do {
                    let result = try await DraftComparison.review(output, alternate: url, root: FileTranscription.qwenRoot)
                    guard !Task.isCancelled, let self else { return }
                    self.resetStatus()
                    self.windowGroup?.show(result, title: "对照结果 · " + url.lastPathComponent)
                } catch {
                    guard !Task.isCancelled, let self else { return }
                    self.resetStatus()
                    self.status.stringValue = "无法对照，请选同一录音的另一份有效 JSON 稿件"
                }
            }
        }
    }

    func textView(_ textView: NSTextView, clickedOnLink link: Any, at charIndex: Int) -> Bool {
        if let url = link as? URL, let range = reviewIntervals[url] {
            review(range)
            return true
        }
        guard let address = link as? URL else { return false }
        if let interval = readingIntervals[address] {
            play(interval, includeContext: NSEvent.modifierFlags.contains(.option),
                 message: "正在回听连续阅读段，可能包含多位说话人")
            return true
        }
        if address.scheme == "asr-language", let index = Int(address.absoluteString.dropFirst("asr-language:".count)),
           output.document.languageReplacements.indices.contains(index), let window {
            let change = output.document.languageReplacements[index]
            let alert = NSAlert()
            alert.messageText = String(format: "复核前的自动原稿（%.1f–%.1f 秒）", change.start, change.end)
            alert.informativeText = "这段原稿可能包含多个段落或误译。正文已改用中文提示的识别结果。点击正文时间戳可逐段回听。"
            let scroll = NSTextView.scrollableTextView()
            scroll.frame = NSRect(x: 0, y: 0, width: 420, height: 180)
            let view = scroll.documentView as! NSTextView
            view.isEditable = false
            view.font = .systemFont(ofSize: 14)
            view.string = change.previousText
            alert.accessoryView = scroll
            alert.addButton(withTitle: "返回稿件")
            alert.beginSheetModal(for: window)
            return true
        }
        let interval: Range<Double>
        let clip = listeningIntervals[address]
        if let clip {
            interval = clip
        } else {
            guard let scheme = address.scheme, scheme == "asr-paragraph" || scheme == "asr-context",
                  let id = Int(address.absoluteString.dropFirst(scheme.count + 1)),
                  let paragraph = output.document.paragraphs.first(where: { $0.id == id }) else { return false }
            interval = paragraph.start..<paragraph.end
        }
        let includeContext = clip == nil && (address.scheme == "asr-context" || NSEvent.modifierFlags.contains(.option))
        let message: String
        if clip != nil {
            message = address.scheme == "asr-fact" ? "正在播放分歧附近原音" : "正在播放插话及前后原音"
        } else {
            message = includeContext ? "正在播放本段及前后原音" : "正在播放选中的段落"
        }
        play(interval, includeContext: includeContext, message: message)
        return true
    }

    private func play(_ interval: Range<Double>, includeContext: Bool = false, message: String) {
        guard let digest = sourceDigest else {
            status.stringValue = "此稿件没有原音指纹"
            return
        }
        stop()
        windowGroup?.beginPlayback(self)
        // Keep the requested interval through selection. MeetingPlayback hashes
        // the entire source before seeking, including on a shared location hit.
        let candidate: MeetingRecording
        let picked: Bool
        if let recording {
            candidate = recording
            picked = false
        } else {
            let shared = windowGroup?.audioLocations[digest]
            guard let url = shared ?? pickRecording(window, output.document.recordingName, true) else {
                windowGroup?.endedPlayback(self)
                return
            }
            candidate = MeetingRecording(url: url, sha256: digest, audioStartMS: output.document.audioStartMS)
            picked = shared == nil
        }
        playingClip = true
        status.stringValue = "正在定位原音…"
        stopButton.isEnabled = true
        request = Task { [weak self] in
            guard let self else { return }
            do {
                try await playback.play(start: interval.lowerBound, end: interval.upperBound,
                                        from: candidate, includeContext: includeContext)
                try Task.checkCancellation()
                if picked { acceptRecording(candidate, digest: digest) }
                status.stringValue = message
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
                guard !Task.isCancelled else { return }
                stop()
                if (error as? MeetingPlaybackError) == .recordingChanged ||
                    !FileManager.default.isReadableFile(atPath: candidate.url.path) {
                    windowGroup?.audioLocations.invalidate(candidate.url, for: digest)
                    if recording?.url == candidate.url {
                        recording = nil
                        output.recording = nil
                    }
                    status.stringValue = "原音缺失或与稿件不符，请再次点击回听并选择原文件。"
                    return
                }
                status.stringValue = (error as? MeetingPlaybackError)?.errorDescription ??
                    "无法播放原录音，请检查文件位置和格式。"
            }
        }
    }

    private func review(_ range: Range<Int>) {
        guard let recording, let digest = output.document.sourceSHA256 else {
            status.stringValue = "请先选择原录音"
            return
        }
        guard let root = OverlapReview.installation else {
            status.stringValue = "分路复听组件不可用"
            return
        }
        stop()
        status.stringValue = "正在本机分离声音并复听…"
        stopButton.title = "取消复听"
        stopButton.isEnabled = true
        request = Task { [weak self] in
            do {
                let result = try await OverlapReview.load(root: root, recording: recording.url,
                                                          digest: digest, range: range)
                guard !Task.isCancelled, let self, let window = self.window else { return }
                self.resetStatus()
                OverlapReviewSheet(result).present(on: window)
            } catch {
                guard !Task.isCancelled else { return }
                self?.resetStatus()
                self?.status.stringValue = "分路复听失败，请检查原录音和本机模型。原稿未改动"
            }
        }
    }

    private func showMatch(_ sender: NSButton, label: String, ranges: [ReviewMatch], index: Int,
                           selectBody: Bool) -> Int {
        guard ranges.indices.contains(index), let view = transcriptView else { return 0 }
        setReadingMode(false)
        let match = ranges[index]
        if playingClip { stop() }
        // A find indicator leaves the previous selection (and its citation) intact.
        // A disagreement is a listening cue, so it must not select citable text.
        window?.makeFirstResponder(view)
        view.setSelectedRange(selectBody ? paragraphRanges[match.paragraphID]
                                        : NSRange(location: match.highlight.location, length: 0))
        view.scrollRangeToVisible(match.highlight)
        view.showFindIndicator(for: match.highlight)
        if !stopButton.isEnabled {
            status.stringValue = selectBody ? "已选中重叠段落 #\(match.paragraphID)，请核对发言人"
                : "段落 #\(match.paragraphID) 有分歧，请回听后选中正文引用"
        }
        if let i = compactActions.firstIndex(where: { $0.button === sender }) {
            compactActions[i].title = "\(label) \(index + 1)/\(ranges.count)"
            updateActionTitles()
        }
        return (index + 1) % ranges.count
    }

    @objc private func showNextFact(_ sender: NSButton) {
        nextFact = showMatch(sender, label: "分歧", ranges: factRanges, index: nextFact, selectBody: false)
    }

    @objc private func showNextOverlap(_ sender: NSButton) {
        nextOverlap = showMatch(sender, label: "重叠", ranges: overlapRanges, index: nextOverlap, selectBody: true)
    }

    @objc func stop() {
        playingClip = false
        request?.cancel()
        request = nil
        if let playbackEnd { NotificationCenter.default.removeObserver(playbackEnd) }
        playbackEnd = nil
        windowGroup?.endedPlayback(self)
        playback.stop()
        resetStatus()
    }

    fileprivate func remindBeforeQuit() {
        showWindow(nil)
        status.stringValue = "退出前请先保存或关闭这份稿件"
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        guard sender.attachedSheet == nil else { return false }
        guard needsSave else { return true }
        let alert = NSAlert()
        alert.messageText = "这份稿件尚未保存"
        alert.informativeText = "放弃后将关闭此窗口。要保留内容，请返回稿件并点击“保存稿件…”。"
        alert.addButton(withTitle: "返回稿件")
        alert.addButton(withTitle: "放弃并关闭").hasDestructiveAction = true
        alert.beginSheetModal(for: sender) { [weak self] response in
            if response == .alertSecondButtonReturn { self?.close() }
        }
        return false
    }

    func windowWillClose(_ notification: Notification) {
        stop()
        windowGroup?.closed(self)
    }

    func save(to folder: URL) throws {
        try output.export(to: folder)
        window?.isDocumentEdited = false
        exportButton.title = "显示稿件"
        saveCopy.isHidden = false
        status.stringValue = output.textExportFailed ? "已保存 JSON，纯文本失败，可另存副本" : "稿件已保存"
    }

    @objc private func exportOrReveal() {
        if let file = output.file {
            NSWorkspace.shared.activateFileViewerSelecting([file])
            return
        }
        chooseExportFolder()
    }

    func exportSubtitles(_ format: MeetingExport.SubtitleFormat, to folder: URL,
                         alignment: SubtitleAlignment? = nil) throws -> URL {
        let name = recording?.url.lastPathComponent ?? output.document.recordingName ??
            output.file?.lastPathComponent ?? "转写稿"
        let file = try MeetingExport.saveSubtitles(output.document, format: format,
                                                   beside: folder.appendingPathComponent(name), alignment: alignment)
        status.stringValue = needsSave ? "字幕已导出，稿件尚未保存" : "已导出 \(file.lastPathComponent)"
        return file
    }

    @objc private func chooseSubtitleFolder(_ sender: NSMenuItem) {
        guard let window, let value = sender.representedObject as? String,
              let format = MeetingExport.SubtitleFormat(rawValue: value) else { return }
        stop()
        let picker = NSOpenPanel()
        picker.title = "导出 \(value.uppercased()) 字幕"
        picker.message = "默认每段正文对应一条字幕，沿用稿件时间。同名文件会自动避让。"
        let alignment = SubtitleAlignment(alignment: self.alignment)
        let shorter = NSButton(checkboxWithTitle: "按词时间拆分长段", target: nil, action: nil)
        if let alignment {
            shorter.title = "按词时间拆分长段（可拆分 \(alignment.splitCount) 段）"
            shorter.toolTip = "只拆分能核对词序和时间的段落，字幕时间为估计值。"
            shorter.sizeToFit()
            picker.accessoryView = shorter
            picker.isAccessoryViewDisclosed = true
        }
        picker.prompt = "导出"
        picker.canChooseFiles = false
        picker.canChooseDirectories = true
        picker.canCreateDirectories = true
        picker.directoryURL = output.file?.deletingLastPathComponent()
        picker.beginSheetModal(for: window) { [weak self] response in
            guard response == .OK, let self, let folder = picker.url else { return }
            do {
                let file = try self.exportSubtitles(format, to: folder,
                                                    alignment: shorter.state == .on ? alignment : nil)
                NSWorkspace.shared.activateFileViewerSelecting([file])
            } catch let error as MeetingExport.SubtitleError {
                self.status.stringValue = error.localizedDescription
            } catch {
                self.status.stringValue = "字幕导出失败，请检查可用空间或选择其他文件夹"
            }
        }
    }

    @objc private func chooseExportFolder() {
        guard let window else { return }
        let picker = NSOpenPanel()
        picker.title = needsSave ? "选择稿件保存位置" : "另存稿件副本"
        picker.message = "保存 JSON 和纯文本。原录音不会复制到此文件夹。"
        picker.prompt = "保存"
        picker.canChooseFiles = false
        picker.canChooseDirectories = true
        picker.canCreateDirectories = true
        picker.beginSheetModal(for: window) { [weak self] response in
            guard response == .OK, let self, let folder = picker.url else { return }
            do {
                try self.save(to: folder)
            } catch {
                self.status.stringValue = "保存失败，请选择其他文件夹"
            }
        }
    }

    var pickRecording: (NSWindow?, String?, Bool) -> URL? = { window, name, resume in
        guard window?.isVisible == true else { return nil }
        let picker = NSOpenPanel()
        picker.title = "选择原录音"
        picker.prompt = resume ? "核对并回听" : "核对原音"
        let action = resume ? "核对通过后播放刚才选中的片段。" : ""
        picker.message = (name.map { "原文件名为「\($0)」。" } ?? "") + action +
            "同一录音的稿件窗口可共用本次选择。"
        return picker.runModal() == .OK ? picker.url : nil
    }

    private func acceptRecording(_ selected: MeetingRecording, digest: String) {
        recording = selected
        output.recording = selected
        windowGroup?.audioLocations.rememberVerified(selected.url, for: digest)
    }

    @objc private func selectRecording() {
        guard let sha256 = sourceDigest else { return }
        stop()
        guard let url = pickRecording(window, output.document.recordingName, false) else { return }
        let selected = MeetingRecording(url: url, sha256: sha256, audioStartMS: output.document.audioStartMS)
        status.stringValue = "正在核对原录音…"
        stopButton.title = "取消核对"
        stopButton.isEnabled = true
        request = Task { [weak self] in
            do {
                try await selected.verify()
                try Task.checkCancellation()
                self?.acceptRecording(selected, digest: sha256)
                self?.resetStatus()
            } catch is CancellationError {
                return
            } catch {
                guard !Task.isCancelled else { return }
                self?.resetStatus()
                self?.status.stringValue = "无法核对原录音，请选择与稿件对应的文件。"
            }
        }
    }

    private func resetStatus() {
        stopButton.isEnabled = false
        stopButton.title = "停止播放"
        exportButton.title = output.file == nil ? "保存稿件…" : "显示稿件"
        if output.textExportFailed { status.stringValue = "已保存 JSON，纯文本失败，可另存副本" }
        else if output.file == nil && recording == nil && output.document.sourceSHA256 != nil {
            status.stringValue = "尚未保存，选择原录音后可回听"
        }
        else if let count = output.document.comparisonCount {
            let result = count == 0 ? "未发现新分歧，重要内容仍请回听" : "对照新增 \(count) 处分歧，请回听"
            status.stringValue = result + (output.file == nil ? "。尚未另存" : "")
        }
        else if output.file == nil { status.stringValue = "稿件尚未保存" }
        else if output.document.paragraphs.isEmpty { status.stringValue = "未检测到语音" }
        else if output.document.sourceSHA256 == nil { status.stringValue = "此稿件没有原音指纹" }
        else if recording == nil { status.stringValue = "点时间戳核对原音并回听" }
        else if output.document.factReviewUnavailable { status.stringValue = "Whisper 核对失败，已保留原稿。请回听重要段落" }
        else if output.document.languageCheckUnavailable { status.stringValue = "部分中英复核失败，对应段落已保留自动原稿。点击时间戳回听" }
        else if output.document.speakerAnalysisUnavailable { status.stringValue = "说话人分析不可用，已保留原稿。点击时间戳回听" }
        else if output.document.overlapReviewUnavailable { status.stringValue = "重叠发言复核不可用，已保留原稿。按住 Option 点击时间戳可听上下文" }
        else if output.document.factReviewCount == 0 && factRanges.isEmpty {
            status.stringValue = "未标出识别分歧，重要内容仍请回听"
        }
        else if output.correctionFallback { status.stringValue = "部分段落保留原文。点击时间戳回听" }
        else { status.stringValue = "点击时间戳回听，按住 Option 点击可听上下文" }
    }
}
