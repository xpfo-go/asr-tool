import AppKit

struct FileSelection {
    let file: URL
    let language: FileTranscription.DraftLanguage?
    let checkFacts: Bool

    @MainActor
    static func pick(filesOnly: Bool, draftLanguage: FileTranscription.DraftLanguage?) -> Self? {
        let picker = NSOpenPanel()
        picker.canChooseDirectories = false
        picker.allowsMultipleSelection = false
        picker.title = "选择要转写的录音或视频"
        let check = NSButton(checkboxWithTitle: "复核英文段中可能漏掉的中文（试用，耗时较长）", target: nil, action: nil)
        let facts = NSButton(checkboxWithTitle: "用 Whisper 核对数字、否定词和中英混说（试用，需再识别一次）", target: nil, action: nil)
        facts.toolTip = "只标出两份识别结果的分歧，不自动改字。重要决定请回听。"
        var choices: [NSView] = []
        let modes = filesOnly ? FileTranscription.DraftLanguage.availableModes(
            qwen: FileTranscription.qwenAvailable, bilingual: FileTranscription.bilingualAvailable,
            meeting: FileTranscription.qwenMeetingAvailable) : []
        let mode = NSPopUpButton()
        if filesOnly {
            guard !modes.isEmpty else {
                let alert = NSAlert()
                alert.messageText = "未找到本机转写模型"
                alert.informativeText = "请检查文件版关联的 Qwen 目录。已有稿件仍可从菜单栏打开。"
                alert.runModal()
                return nil
            }
            mode.addItems(withTitles: modes.map { $0.title })
            mode.setAccessibilityLabel("转写模式")
            choices.append(mode)
            picker.message = "在本机转写。中英交替时优先选中文与混说。会议模式的说话人编号仅供核对。"
        }
        if draftLanguage == .automatic && FileTranscription.bilingualAvailable { choices.append(check) }
        if (draftLanguage != nil || filesOnly) && FileTranscription.factReviewAvailable { choices.append(facts) }
        if !choices.isEmpty {
            let stack = NSStackView(views: choices)
            stack.orientation = .vertical
            stack.alignment = .leading
            stack.setFrameSize(stack.fittingSize)
            picker.accessoryView = stack
            picker.isAccessoryViewDisclosed = true
        }
        if draftLanguage == .chineseMeeting {
            picker.message = "用本地 Qwen 转写并估计说话人，不使用术语和文字纠错。重叠或不确定的发言可能没有编号，重要内容请回听原音。"
        } else if let draftLanguage {
            let hint = draftLanguage == .chinese ? "适合普通话或中英混说。英文长段可能被译成中文。"
                : "自动识别语言，适合英文会议。频繁切换语言请用中文与混说原稿。"
            picker.message = hint + "本地 Qwen 不区分说话人，不使用术语表或文字纠错。"
        }
        let location = AppStorage.build == nil ? "稿件保存在录音旁。" : "开发稿件保存在 build/user-data/transcripts/。"
        picker.message = (picker.message ?? "") + location
        NSApp.activate(ignoringOtherApps: true)
        guard picker.runModal() == .OK, let file = picker.url else { return nil }
        let language = filesOnly ? modes[mode.indexOfSelectedItem] : draftLanguage
        return Self(file: file, language: check.state == .on ? .bilingual : language,
                    checkFacts: facts.state == .on)
    }
}
