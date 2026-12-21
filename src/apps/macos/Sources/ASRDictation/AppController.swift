import CorrectionAdapters
import AppKit
import AVFoundation
import DictationCore
import UniformTypeIdentifiers

enum DictationStartAction {
    case wait, requestPermission, start, denied

    static func next(microphone: AVAuthorizationStatus, engineReady: Bool,
                     allowRequest: Bool) -> Self {
        switch microphone {
        case .authorized: return engineReady ? .start : .wait
        case .notDetermined: return allowRequest ? .requestPermission : .wait
        default: return .denied
        }
    }
}

@MainActor
final class AppController: NSObject, NSApplicationDelegate {
    private enum State { case idle, starting, listening, finishing }
    private var state = State.idle
    private let engine = EngineService()
    private let shortcut = GlobalShortcut()
    private let filesOnly = filesOnlyApplication
    private let insertion = TextInsertion()
    private let panel = FloatingPanel()
    private let microphoneIndicator = MicrophoneIndicator()
    private var settings: SettingsWindow?
    private var statusItem: NSStatusItem!
    private var transcript = Transcript()
    private var sessionID = UUID()
    private var configuration: CorrectionConfiguration?
    private var requests: [UInt64: Task<Void, Never>] = [:]
    private var generations: [UInt64: Int] = [:]
    private var engineStarted = false
    private var localFinished = false
    private var networkFailed = false
    private var finishTimer: Timer?
    private var stopTimer: Timer?
    private let clock = ContinuousClock()
    private var correctionBudget = DictationCorrectionBudget()
    private var correctionExpiry: Task<Void, Never>?
    private var stopRequestedAt: ContinuousClock.Instant?
    private var captureStoppedAt: ContinuousClock.Instant?
    private var lastResult = ""
    private var reviewWindow: DictationReviewWindow?
    private let reviewLast = NSMenuItem(title: "核对最近听写…", action: #selector(showReview), keyEquivalent: "")
    private var finishingInsertion = false
    private var inputInterrupted = false
    private var captureInterrupted = false
    private var modelPreparation: Process?
    private var fileJob: FileTranscription?
    private var retrySource: (id: String, file: URL, language: FileTranscription.DraftLanguage?)?
    private let retryFile = NSMenuItem(title: "重试上次转写…", action: #selector(retryLastFile), keyEquivalent: "")
    private let meetings = MeetingWindows()
    private var focusObserver: NSObjectProtocol?
    private var replayStats: [String: Int] = [:]
    private var shortcutStarts = 0
    private var shortcutStops = 0
    private var permissionTimer: Timer?
    private lazy var accessibilityTrusted = AXIsProcessTrusted()
    private lazy var keyboardAuthorized = GlobalShortcut.authorized
    private lazy var microphoneAuthorization = AVCaptureDevice.authorizationStatus(for: .audio)
    private var engineProblem: String?
    private var engineTerms = ""
    private var reviewMode = DictationMode.selected(CommandLine.arguments)
    private var qwenReview: Bool { reviewMode.usesQwen }
    private var continuousSpeech = CommandLine.arguments.contains("--continuous-speech")
        && DictationMode.selected(CommandLine.arguments) == .bilingual
    private var xAsrItem: NSMenuItem?
    private var bilingualItem: NSMenuItem?
    private var englishItem: NSMenuItem?
    private var continuousItem: NSMenuItem?
    private var boostQuiet = CommandLine.arguments.contains("--boost-quiet")
    private let replay = argument("--replay")
    private let replayOutput = argument("--replay-output")
    private var replayShortcut: Bool { replay != nil && CommandLine.arguments.contains("--replay-shortcut") }
    private var terms: String { AppStorage.preferences.string(forKey: "terminology") ?? "" }
    private var recording: Bool { state == .starting || state == .listening }

    func applicationDidFinishLaunching(_ notification: Notification) {
        AppStorage.preferences.register(defaults: ["correctionMode": "off", "correctionModel": "gpt-5.6-luna", "showInMenuBar": true])
        installApplicationMenu()
        installStatusItem()
        panel.stop = { [weak self] in
            if let job = self?.fileJob { job.cancel() } else { self?.stop() }
        }
        panel.copy = { [weak self] in self?.copyResult() }
        if !filesOnly { configureDictation() }
        if !filesOnly, let destination = argument("--ui-preview") {
            preview(destination)
            return
        }
        if let file = argument("--file-replay") {
            let draft: FileTranscription.DraftLanguage?
            if CommandLine.arguments.contains("--qwen-meeting") { draft = .chineseMeeting }
            else if CommandLine.arguments.contains("--qwen-bilingual") { draft = .bilingual }
            else if CommandLine.arguments.contains("--qwen-auto") { draft = .automatic }
            else { draft = filesOnly || CommandLine.arguments.contains("--qwen") ? .chinese : nil }
            transcribe(file: URL(fileURLWithPath: file), draftLanguage: draft,
                       checkFacts: CommandLine.arguments.contains("--check-facts"))
            return
        }
        if let file = argument("--meeting-replay") {
            do {
                let output = try FileTranscription.Output.open(URL(fileURLWithPath: file))
                self.showMeeting(output)
                if let locator = argument("--locate-reference"), let controller = meetings.open.last {
                    let paragraph = try controller.locateReference(locator)
                    print("Located paragraph: \(paragraph.id) \(Int((paragraph.start * 1000).rounded())) \(Int((paragraph.end * 1000).rounded()))")
                }
                if let path = replayOutput, let window = meetings.open.last?.window { snapshot(window, to: path) }
                print("Reopened meeting: \(output.document.paragraphs.count) paragraphs")
                quit()
            } catch {
                fputs("Could not reopen meeting: \(error.localizedDescription)\n", stderr)
                exit(1)
            }
            return
        }
        if filesOnly {
            DispatchQueue.main.async { self.openRecording() }
            return
        }
        launchEngine()
        if replay != nil {
            if replayShortcut { showSettings(); return }
            if let pid = argument("--replay-target-pid").flatMap(Int32.init) {
                let target = AXUIElementCreateApplication(pid)
                AXUIElementSetAttributeValue(target, kAXFrontmostAttribute as CFString, kCFBooleanTrue)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.start() }
            } else { start() }
        }
        else { showSettings(); settings?.requestInitialAuthorization() }
    }
    private func configureDictation() {
        shortcut.isRecording = { [weak self] in self?.recording ?? false }
        shortcut.action = { [weak self] action in
            switch action {
            case .start: self?.shortcutStarts += 1; self?.start()
            case .stop: self?.shortcutStops += 1; self?.stop()
            case .none: break
            }
        }
        shortcut.userEdited = { [weak self] in
            guard let self, self.state != .idle, self.insertion.isAttached else { return }
            self.replayStats["user_edit_events", default: 0] += 1
            self.interruptInput(reason: "user_input")
            if self.state != .idle { self.render() }
        }
        insertion.onSettled = { [weak self] in
            guard let self, self.state != .idle else { return }
            self.render()
            if self.finishingInsertion { self.finishSession() }
        }
        focusObserver = NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didActivateApplicationNotification,
            object: nil, queue: .main) { [weak self] _ in
                DispatchQueue.main.async { [weak self] in
                    self?.insertion.checkFocus()
                    if let self, self.state != .idle, self.insertion.detached { self.render() }
                    self?.refreshPermissions()
                }
            }
        shortcut.install()
        permissionTimer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.refreshPermissions() }
        }
        engine.onEvent = { [weak self] event in self?.receive(event) }
        engine.onFailure = { [weak self] message in self?.failed(message) }
    }
    func applicationDidBecomeActive(_ notification: Notification) {
        guard !filesOnly else { return }
        shortcut.install()
        settings?.refresh()
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if state == .idle, fileJob == nil {
            if filesOnly {
                if !flag && NSApp.modalWindow == nil { openRecording() }
                return true
            }
            if engineProblem != nil, modelPreparation == nil { launchEngine() }
            showSettings()
        }
        else if fileJob != nil { panel.show() }
        else { render() }
        return true
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if argument("--file-replay") != nil { return .terminateNow }
        return meetings.canQuit() ? .terminateNow : .terminateCancel
    }
    func applicationWillTerminate(_ notification: Notification) {
        permissionTimer?.invalidate()
        engine.shutdown(immediately: true)
        requests.values.forEach { $0.cancel() }
        if modelPreparation?.isRunning == true { modelPreparation?.terminate() }
        fileJob?.cancel()
    }
    @objc private func toggle() { if recording { stop() } else { start() } }
    private var appTitle: String { filesOnly ? "ASR 文件转写" : "ASR 听写" }
    private func installStatusItem() {
        let positionKey = "NSStatusItem Preferred Position ASRDictation"
        if AppStorage.preferences.object(forKey: positionKey) == nil {
            // Place our icon to the right of menu-bar hiders' separator items.
            AppStorage.preferences.set(0, forKey: positionKey)
        }
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        if AppStorage.build == nil { statusItem.autosaveName = "ASRDictation" }
        let icon = NSImage(systemSymbolName: "waveform", accessibilityDescription: appTitle)
        icon?.size = NSSize(width: 18, height: 18)
        icon?.isTemplate = true
        statusItem.button?.image = icon
        statusItem.button?.toolTip = appTitle
        let menu = NSMenu()
        if !filesOnly { addDictationItems(to: menu) }
        menu.addItem(withTitle: filesOnly ? "转写录音…" : "转写录音（Whisper 与术语表）…", action: #selector(openRecording), keyEquivalent: "")
        retryFile.isHidden = true
        menu.addItem(retryFile)
        if !filesOnly && FileTranscription.qwenMeetingAvailable {
            menu.addItem(withTitle: "中文会议原稿（区分说话人，试用）…", action: #selector(openMeetingDraft), keyEquivalent: "")
        }
        if !filesOnly && FileTranscription.qwenAvailable {
            menu.addItem(withTitle: "中文与混说原稿（不分说话人）…", action: #selector(openChineseDraft), keyEquivalent: "")
            menu.addItem(withTitle: "英文为主原稿（不分说话人）…", action: #selector(openEnglishDraft), keyEquivalent: "")
        }
        menu.addItem(withTitle: "打开会议稿…", action: #selector(openMeeting), keyEquivalent: "")
        menu.addItem(withTitle: "复制最近文字", action: #selector(copyResult), keyEquivalent: "")
        reviewLast.isHidden = true
        menu.addItem(reviewLast)
        menu.addItem(.separator())
        if !filesOnly { menu.addItem(withTitle: "设置…", action: #selector(showSettings), keyEquivalent: ",") }
        menu.addItem(withTitle: "模型管理…", action: #selector(showModels), keyEquivalent: "")
        menu.addItem(withTitle: "退出", action: #selector(quit), keyEquivalent: "q")
        for item in menu.items { item.target = self }
        statusItem.menu = menu
        statusItem.isVisible = filesOnly || AppStorage.preferences.bool(forKey: "showInMenuBar")
    }
    private func addDictationItems(to menu: NSMenu) {
        menu.addItem(withTitle: "开始／结束听写", action: #selector(toggle), keyEquivalent: "")
        let quietItem = menu.addItem(withTitle: "低音量听写增强（试用）", action: #selector(toggleQuiet(_:)), keyEquivalent: "")
        quietItem.state = boostQuiet ? .on : .off
        quietItem.toolTip = "适用于持续音量偏低的麦克风，也可能放大背景噪声。仅本次运行生效。"
        if reviewMode == .xAsr || EngineService.xAsrInstalled {
            xAsrItem = menu.addItem(withTitle: "中英混说原稿听写（试用）", action: #selector(toggleReview(_:)), keyEquivalent: "")
            xAsrItem?.toolTip = "X-ASR 直接出稿，首字较慢。跳过术语和二次识别，文字纠错仍按设置执行。"
        }
        if qwenReview || EngineService.qwenReviewInstalled {
            let reviewItem = menu.addItem(withTitle: "中文与混说听写复核（试用）", action: #selector(toggleReview(_:)), keyEquivalent: "")
            bilingualItem = reviewItem
            reviewItem.toolTip = "本次运行使用本地 Qwen 复核，适合中文和中英混说。"
            let item = menu.addItem(withTitle: "中文连续听写（试用）", action: #selector(toggleContinuous(_:)), keyEquivalent: "")
            item.toolTip = "长段讲话时保留上下文，英文可能漏词或重复。仅本次运行生效。"
            continuousItem = item
            englishItem = menu.addItem(withTitle: "纯英文听写（试用）", action: #selector(toggleReview(_:)), keyEquivalent: "")
            englishItem?.toolTip = "使用英文流式模型和本地 Qwen 英文复核。可能丢失中文。再点一次恢复默认。"
        }
        updateReviewMenu()
    }
    private func installApplicationMenu() {
        let menu = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu(title: appTitle)
        if filesOnly {
            appMenu.addItem(withTitle: "转写录音…", action: #selector(openRecording), keyEquivalent: "o").target = self
            appMenu.addItem(withTitle: "打开会议稿…", action: #selector(openMeeting), keyEquivalent: "").target = self
        } else {
            appMenu.addItem(withTitle: "设置…", action: #selector(showSettings), keyEquivalent: ",").target = self
        }
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "隐藏 " + appTitle, action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "退出 " + appTitle, action: #selector(quit), keyEquivalent: "q").target = self
        appItem.submenu = appMenu
        menu.addItem(appItem)
        let editItem = NSMenuItem()
        let edit = NSMenu(title: "编辑")
        for (title, action, key) in [("撤销", Selector(("undo:")), "z"), ("剪切", #selector(NSText.cut(_:)), "x"),
                                      ("复制", #selector(NSText.copy(_:)), "c"), ("粘贴", #selector(NSText.paste(_:)), "v"),
                                      ("全选", #selector(NSText.selectAll(_:)), "a")] {
            edit.addItem(withTitle: title, action: action, keyEquivalent: key)
        }
        let find = edit.addItem(withTitle: "查找…", action: #selector(NSTextView.performTextFinderAction(_:)), keyEquivalent: "f")
        find.tag = NSTextFinder.Action.showFindInterface.rawValue
        edit.addItem(.separator())
        let listen = edit.addItem(withTitle: "回听选中正文", action: #selector(MeetingPlaybackWindow.playSelection(_:)), keyEquivalent: "r")
        listen.keyEquivalentModifierMask = [.command, .shift]
        let locate = edit.addItem(withTitle: "定位段落引用…", action: #selector(MeetingPlaybackWindow.promptForReference(_:)), keyEquivalent: "g")
        locate.keyEquivalentModifierMask = [.command, .shift]
        let copy = edit.addItem(withTitle: "复制段落定位码", action: #selector(MeetingPlaybackWindow.copyReference(_:)), keyEquivalent: "c")
        copy.keyEquivalentModifierMask = [.command, .shift]
        editItem.submenu = edit
        menu.addItem(editItem)
        NSApp.mainMenu = menu
    }
    private func refreshPermissions() {
        let trusted = AXIsProcessTrusted()
        let microphone = AVCaptureDevice.authorizationStatus(for: .audio)
        let keyboard = GlobalShortcut.authorized
        let changed = trusted != accessibilityTrusted || microphone != microphoneAuthorization || keyboard != keyboardAuthorized
        if trusted != accessibilityTrusted || keyboard != keyboardAuthorized {
            accessibilityTrusted = trusted
            keyboardAuthorized = keyboard
            shortcut.install()
        }
        microphoneAuthorization = microphone
        if changed { updateSettings() }
        if settings?.window.isVisible == true { settings?.refresh() }
    }
    private func enterBackground() {
        NSApp.setActivationPolicy(.accessory)
        NSApp.hide(nil)
        // Window and icon visibility must not control the dictation service.
        shortcut.install()
        refreshPermissions()
        if state == .idle, fileJob == nil, modelPreparation == nil, engineProblem == nil, !engine.running { launchEngine() }
        updateSettings()
    }
    @objc private func toggleQuiet(_ sender: NSMenuItem) {
        guard state == .idle, fileJob == nil, modelPreparation == nil else { return }
        boostQuiet.toggle()
        sender.state = boostQuiet ? .on : .off
        launchEngine()
    }
    private func updateReviewMenu() {
        xAsrItem?.state = reviewMode == .xAsr ? .on : .off
        bilingualItem?.state = reviewMode == .bilingual ? .on : .off
        englishItem?.state = reviewMode == .english ? .on : .off
        continuousItem?.isHidden = reviewMode != .bilingual
        continuousItem?.state = continuousSpeech ? .on : .off
    }
    @objc private func toggleReview(_ sender: NSMenuItem) {
        guard state == .idle, fileJob == nil, modelPreparation == nil else { return }
        let choice: DictationMode = sender === xAsrItem ? .xAsr : sender === englishItem ? .english : .bilingual
        reviewMode = reviewMode == choice ? .whisper : choice
        continuousSpeech = false
        updateReviewMenu()
        launchEngine()
    }
    @objc private func toggleContinuous(_ sender: NSMenuItem) {
        guard reviewMode == .bilingual, state == .idle, fileJob == nil, modelPreparation == nil else { return }
        continuousSpeech.toggle()
        sender.state = continuousSpeech ? .on : .off
        launchEngine()
    }
    private func launchEngine() {
        guard !filesOnly else { return }
        engineProblem = nil
        engineTerms = terms
        let paced = replayShortcut || CommandLine.arguments.contains("--replay-realtime")
        engine.launch(terms: engineTerms, replay: replay, realtime: paced, mode: reviewMode,
                      boostQuiet: boostQuiet, continuousSpeech: continuousSpeech)
        updateSettings()
    }
    private func updateSettings() {
        if filesOnly {
            statusItem.button?.toolTip = fileJob == nil ? appTitle : "正在转写录音"
            return
        }
        let status: String
        if fileJob != nil { status = "正在转写录音" }
        else if modelPreparation != nil { status = "正在联网准备模型…" }
        else if let engineProblem { status = engineProblem }
        else {
            switch state {
            case .idle:
                if !engine.ready { status = "正在准备本地识别…" }
                else if !keyboardAuthorized { status = "后台听写需要辅助功能授权" }
                else if microphoneAuthorization != .authorized { status = "听写需要麦克风授权" }
                else { status = "已就绪 · 后台待命" }
            case .starting: status = "正在开始听写…"
            case .listening: status = "正在聆听"
            case .finishing: status = "正在完成转写…"
            }
        }
        settings?.update(status: status, canPrepareModels: state == .idle && fileJob == nil
                         && modelPreparation == nil && replay == nil)
        statusItem.button?.toolTip = "ASR 听写 · " + status
    }
    private func start() {
        guard state == .idle, modelPreparation == nil, fileJob == nil else { return }
        meetings.stopAll()
        sessionID = UUID()
        state = .starting
        finishingInsertion = false
        inputInterrupted = false
        captureInterrupted = false
        reviewWindow?.close()
        reviewWindow = nil
        reviewLast.isHidden = true
        transcript = Transcript(protectAudioReview: qwenReview || boostQuiet, collectDifferences: qwenReview)
        requests.removeAll(); generations.removeAll()
        localFinished = false; engineStarted = false; networkFailed = false
        correctionBudget = DictationCorrectionBudget()
        stopRequestedAt = nil
        captureStoppedAt = nil
        configuration = try? CorrectionMode.selected().resolve()
        replayStats = ["qwen_review": qwenReview ? 1 : 0, "boost_quiet": boostQuiet ? 1 : 0,
                       "continuous_speech": continuousSpeech || reviewMode == .xAsr ? 1 : 0,
                       "x_asr": reviewMode == .xAsr ? 1 : 0,
                       "english_dictation": reviewMode == .english ? 1 : 0,
            "cloud_configured": configuration?.isLocal == false ? 1 : 0,
            "local_correction_configured": configuration?.isLocal == true ? 1 : 0, "requests": 0, "corrections": 0, "failures": 0,
            "panel_shown": 0]
        if replay == nil { insertion.begin() }
        else if let pid = argument("--replay-target-pid").flatMap(Int32.init) { insertion.begin(expectedPID: pid) }
        else { insertion.detach() }
        replayStats["input_attached"] = insertion.destination.hasPrefix("输入到") ? 1 : 0
        render()
        if !engine.running || engineTerms != terms { launchEngine() }
        beginWhenReady(allowRequest: true)
    }
    private func beginWhenReady(allowRequest: Bool = false) {
        guard state == .starting, !engineStarted else { return }
        // A ready event can arrive before the permission callback or after
        // access changed. Never reuse a previous session's decision.
        let permission: AVAuthorizationStatus = replay == nil ? AVCaptureDevice.authorizationStatus(for: .audio) : .authorized
        switch DictationStartAction.next(microphone: permission, engineReady: engine.ready, allowRequest: allowRequest) {
        case .wait:
            return
        case .start:
            engineStarted = true
            engine.start()
        case .denied:
            failed("麦克风未授权，请在设置中授权")
            showSettings()
        case .requestPermission:
            let token = sessionID
            AVCaptureDevice.requestAccess(for: .audio) { [weak self] allowed in
                DispatchQueue.main.async {
                    guard let self, self.sessionID == token, self.state == .starting else { return }
                    if allowed { self.beginWhenReady() }
                    else { self.failed("麦克风未授权，请在设置中授权"); self.showSettings() }
                }
            }
        }
    }
    private func stop() {
        guard recording else { return }
        if !engineStarted {
            state = .idle
            transcript.seal()
            insertion.detach()
            panel.window.orderOut(nil)
            microphoneIndicator.hide()
            updateSettings()
            return
        }
        state = .finishing
        stopRequestedAt = clock.now
        beginCorrectionBudget()
        guard engine.stop() else {
            suspendAfterInterruption(reason: "control_failed")
            return
        }
        render()
        scheduleStopTimeout()
    }
    private func suspendAfterInterruption(reason: String) {
        captureInterrupted = true
        correctionExpiry?.cancel()
        requests.values.forEach { $0.cancel() }
        requests.removeAll()
        generations.removeAll()
        insertion.detach(reason: reason)
        microphoneIndicator.hide()
        statusItem.button?.contentTintColor = nil
        scheduleStopTimeout()
        updateSettings()
    }
    private func scheduleStopTimeout() {
        let token = sessionID
        stopTimer?.invalidate()
        stopTimer = Timer.scheduledTimer(withTimeInterval: 20, repeats: false) { [weak self] _ in
            Task { @MainActor in
                guard let self, self.sessionID == token, self.state == .finishing else { return }
                self.failed("结束听写超时，已收到的文字可能不完整")
                self.launchEngine()
            }
        }
    }
    private func receive(_ event: ASREvent) {
        if captureInterrupted {
            // The remaining packets are recoverable, but must never trigger
            // correction, input writes or the normal auto-copy path.
            if ["error", "run_end", "ready"].contains(event.type) {
                engine.shutdown(immediately: true)
                failed("麦克风采集中断，请检查输入设备和系统负载后重试")
            } else {
                _ = transcript.receive(event, correctionEnabled: false)
            }
            return
        }
        if event.type == "ready" { engineProblem = nil; beginWhenReady(); updateSettings(); return }
        if event.type == "error" {
            if state == .idle, reviewMode == .whisper {
                engineProblem = "本地引擎启动失败，请检查模型或点“联网准备模型”"
                updateSettings()
                return
            }
            if reviewMode == .xAsr {
                failed("请检查 X-ASR 模型和麦克风权限，或关闭中英混说原稿听写后重试")
                return
            }
            failed(qwenReview ? "听写失败，请检查本地 Qwen 模型和麦克风权限，或关闭试用复核"
                              : "本地引擎启动失败，请检查模型和麦克风权限")
            return
        }
        guard state != .idle else { return }
        if replay != nil, event.type == "final", let reason = event.reason,
           ["review_deadline", "review_failed", "review_queue_full", "correction_rejected", "local_audio_review", "streaming_final"].contains(reason) {
            replayStats["final_" + reason, default: 0] += 1
            if reason == "local_audio_review", event.partial_review == true {
                replayStats["engine_partial_reviews", default: 0] += 1
            }
        }
        if event.type == "run_start" {
            if state == .starting { state = .listening }
            else if !engine.stop() { suspendAfterInterruption(reason: "control_failed") }
        } else if event.type == "capture_stopped" {
            captureStoppedAt = clock.now
            state = .finishing
            if event.reason == "capture_failed" {
                suspendAfterInterruption(reason: "capture_failed")
                return
            }
            beginCorrectionBudget()
        } else if event.type == "run_end" {
            localFinished = true
            state = .finishing
            stopTimer?.invalidate()
            if requests.isEmpty { finishSession(); return }
            if configuration?.isLocal == true {
                if !correctionBudget.allowsCorrection(at: clock.now) { expireLocalCorrection() }
                return
            }
            let token = sessionID
            finishTimer = Timer.scheduledTimer(withTimeInterval: 5, repeats: false) { [weak self] _ in
                Task { @MainActor in
                    guard let self, self.sessionID == token, self.state == .finishing else { return }
                    self.finishSession()
                }
            }
        } else if let task = transcript.receive(event, correctionEnabled: configuration != nil) {
            submit(task)
        }
        render()
    }
    private func beginCorrectionBudget() {
        guard configuration?.isLocal == true,
              let deadline = correctionBudget.begin(at: stopRequestedAt ?? captureStoppedAt ?? clock.now) else { return }
        let token = sessionID
        let clock = clock
        correctionExpiry = Task { [weak self] in
            do {
                try await clock.sleep(until: deadline)
                guard !Task.isCancelled, let self, self.sessionID == token else { return }
                self.expireLocalCorrection()
            } catch {}
        }
    }
    private func expireLocalCorrection() {
        guard state == .finishing, !requests.isEmpty else { return }
        networkFailed = true
        replayStats["correction_budget_expired", default: 0] += 1
        requests.values.forEach { $0.cancel() }
        requests.removeAll()
        generations.removeAll()
        if localFinished { finishSession() }
        else { render() }
    }
    private func submit(_ task: CorrectionTask) {
        guard let config = configuration else { return }
        guard correctionBudget.allowsCorrection(at: clock.now) else {
            networkFailed = true
            return
        }
        requests[task.id]?.cancel()
        requests.removeValue(forKey: task.id)
        guard requests.count < 4 else { networkFailed = true; return }
        let token = sessionID, terminology = terms
        generations[task.id] = task.generation
        replayStats["requests", default: 0] += 1
        requests[task.id] = Task { @MainActor [weak self] in
            do {
                let corrected = try await CorrectionClient().correct(text: task.text, context: task.context,
                    terms: terminology, configuration: config)
                guard !Task.isCancelled, let self, self.sessionID == token,
                      self.generations[task.id] == task.generation else { return }
                guard self.correctionBudget.allowsCorrection(at: self.clock.now) else {
                    self.expireLocalCorrection()
                    return
                }
                if self.transcript.correct(task, with: corrected, cleanup: config.isLocal) { self.replayStats["corrections", default: 0] += 1 }
            } catch {
                guard !Task.isCancelled, let self, self.sessionID == token,
                      self.generations[task.id] == task.generation else { return }
                self.networkFailed = true
                self.replayStats["failures", default: 0] += 1
            }
            guard let self, self.sessionID == token, self.generations[task.id] == task.generation else { return }
            self.requests.removeValue(forKey: task.id)
            self.render()
            if self.localFinished && self.requests.isEmpty { self.finishSession() }
        }
    }
    private func interruptInput(reason: String) {
        guard state != .idle, !inputInterrupted else { return }
        inputInterrupted = true
        replayStats["input_interrupted"] = 1
        // Once the user takes over, late ASR/LLM results must not restore edits.
        transcript.seal(discardDifferences: true)
        requests.values.forEach { $0.cancel() }; requests.removeAll(); generations.removeAll()
        insertion.detach(reason: reason)
        if recording { stop() }
        if localFinished {
            let token = sessionID
            DispatchQueue.main.async { [weak self] in
                guard let self, self.sessionID == token, self.inputInterrupted, self.state != .idle else { return }
                self.finishSession()
            }
        }
    }
    private func render() {
        guard !captureInterrupted else { return }
        let title: String
        switch state {
        case .idle: title = "已复制"
        case .starting: title = engine.ready ? "正在启动麦克风" : "正在准备本地识别"
        case .listening: title = "正在聆听"
        case .finishing: title = requests.isEmpty ? "正在完成转写" : "正在整理文字"
        }
        let text = transcript.text
        insertion.update(text)
        if insertion.detached, ["user_input", "caret_changed", "document_changed", "focus_changed"].contains(insertion.detachReason) {
            interruptInput(reason: insertion.detachReason)
        }
        if inputInterrupted {
            panel.window.orderOut(nil)
            microphoneIndicator.hide()
            statusItem.button?.contentTintColor = nil
            updateSettings()
            return
        }
        let correction: String
        if networkFailed { correction = "纠错不可用，保留本地文字" }
        else if let configuration { correction = configuration.isLocal ? "本机纠错" : "联网纠错" }
        else { correction = "本地识别" }
        if insertion.isAttached {
            panel.window.orderOut(nil)
            if state == .listening {
                microphoneIndicator.show()
                replayStats["microphone_indicator_shown"] = 1
            } else { microphoneIndicator.hide() }
        } else {
            microphoneIndicator.hide()
            replayStats["panel_shown"] = 1
            panel.show()
            panel.update(text: text, status: title, detail: insertion.destination + " · " + correction, active: recording)
        }
        statusItem.button?.contentTintColor = recording ? .systemRed : nil
        updateSettings()
    }
    private func finishSession() {
        guard state != .idle else { return }
        finishTimer?.invalidate(); stopTimer?.invalidate()
        correctionExpiry?.cancel()
        correctionExpiry = nil
        requests.values.forEach { $0.cancel() }; requests.removeAll(); generations.removeAll()
        render()
        if insertion.isUpdating { finishingInsertion = true; return }
        finishingInsertion = false
        let usedInput = insertion.isAttached || inputInterrupted
        microphoneIndicator.hide()
        transcript.seal()
        lastResult = inputInterrupted ? "" : transcript.text
        let count = inputInterrupted ? 0 : transcript.differences.count
        reviewLast.isHidden = count == 0
        reviewLast.title = "核对最近听写（\(count) 段）…"
        replayStats["review_differences"] = count
        replayStats["input_updated"] = insertion.hasInserted ? 1 : 0
        insertion.detach()
        state = .idle
        updateSettings()
        statusItem.button?.contentTintColor = nil
        if replay == nil, !usedInput, !lastResult.isEmpty { copyResult() }
        if !usedInput {
            let detail = networkFailed ? "已保留本地识别结果" : "\(lastResult.count) 字"
            let emptyStatus = count > 0 ? "正文为空，请从菜单栏核对候选" : "未识别到语音"
            panel.update(text: lastResult, status: lastResult.isEmpty ? emptyStatus : replay == nil ? "已复制" : "回放完成",
                detail: count == 0 ? detail : detail + " · 菜单栏可核对 \(count) 段", active: false)
        }
        replayStats["panel_visible"] = panel.window.isVisible ? 1 : 0
        replayStats["microphone_indicator_visible"] = microphoneIndicator.window.isVisible ? 1 : 0
        var diagnostics = replayStats.mapValues { $0 as Any }
        diagnostics["input_detach_reason"] = insertion.detachReason
        diagnostics["input_write_count"] = insertion.completedUpdates
        diagnostics["shortcut_starts"] = shortcutStarts
        diagnostics["shortcut_stops"] = shortcutStops
        diagnostics["process_id"] = getpid()
        if let stopped = stopRequestedAt ?? captureStoppedAt {
            let elapsed = stopped.duration(to: clock.now).components
            diagnostics["stop_to_stable_ms"] = Double(elapsed.seconds) * 1000 + Double(elapsed.attoseconds) / 1e15
        }
        AppStorage.preferences.set(diagnostics, forKey: "lastInteractionDiagnostics")
        if let replayOutput {
            try? lastResult.write(toFile: replayOutput, atomically: true, encoding: .utf8)
            if let data = try? JSONSerialization.data(withJSONObject: diagnostics, options: .sortedKeys) {
                try? data.write(to: URL(fileURLWithPath: replayOutput + ".diagnostics.json"))
            }
            snapshot(panel.window, to: replayOutput + ".png")
            if replay != nil, CommandLine.arguments.contains("--replay-show-differences"), count > 0 {
                showReview()
                if let window = reviewWindow?.window { snapshot(window, to: replayOutput + ".review.png") }
            }
            quit()
        }
    }
    private func failed(_ message: String) {
        captureInterrupted = false
        microphoneIndicator.hide()
        let interrupted = state != .idle
        if interrupted {
            // A broken stream must never auto-copy or reinsert a partial result.
            finishTimer?.invalidate()
            stopTimer?.invalidate()
            correctionExpiry?.cancel()
            requests.values.forEach { $0.cancel() }
            requests.removeAll()
            generations.removeAll()
            transcript.seal(discardDifferences: true)
            lastResult = inputInterrupted ? "" : transcript.text
            finishingInsertion = false
            state = .idle
            insertion.detach(reason: "engine_failed")
            statusItem.button?.contentTintColor = nil
        }
        engineProblem = message
        updateSettings()
        if replay != nil, replayOutput != nil {
            fputs("Dictation replay failed: \(message)\n", stderr)
            engine.shutdown(immediately: true)
            exit(1)
        }
        guard !inputInterrupted else { return }
        panel.show()
        let partial = interrupted && !lastResult.isEmpty
        panel.update(text: partial ? lastResult : message, status: partial ? "听写中断，文字可能不完整" : "暂时无法听写",
                     detail: partial ? message : "", active: false)
    }
    @objc private func showReview() {
        guard state == .idle, !reviewLast.isHidden else { return }
        if reviewWindow == nil { reviewWindow = DictationReviewWindow(transcript.differences) }
        reviewWindow?.showWindow(nil)
        NSApp.activate(ignoringOtherApps: true)
    }
    @objc private func copyResult() {
        let text = state == .idle ? lastResult : transcript.text
        guard !text.isEmpty else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
    }
    @objc private func showSettings() {
        if settings == nil {
            settings = SettingsWindow()
            settings?.closed = { [weak self] in self?.enterBackground() }
            settings?.prepareModels = { [weak self] in self?.prepareModels() }
            settings?.menuBarChanged = { [weak self] visible in
                guard let self else { return }
                if visible {
                    AppStorage.preferences.set(0, forKey: "NSStatusItem Preferred Position ASRDictation")
                }
                self.statusItem.isVisible = visible
            }
        }
        NSApp.setActivationPolicy(.regular)
        updateSettings()
        settings?.show()
    }
    private func prepareModels() {
        guard !filesOnly, replay == nil, state == .idle, fileJob == nil, modelPreparation == nil else { return }
        guard let executable = Bundle.main.url(forAuxiliaryExecutable: "asr-tool") else {
            failed("找不到模型准备工具，请重新构建应用")
            return
        }
        engineProblem = nil
        let process = Process()
        process.executableURL = executable
        process.arguments = ["--prepare-models"]
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (environment["PATH"] ?? "")
        process.environment = environment
        process.standardOutput = FileHandle.nullDevice; process.standardError = FileHandle.nullDevice
        process.terminationHandler = { [weak self] process in
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.modelPreparation = nil
                if process.terminationStatus == 0 { self.launchEngine() }
                else { self.engineProblem = "模型准备失败，请检查网络和磁盘空间后重试" }
                self.updateSettings()
            }
        }
        do {
            try process.run(); modelPreparation = process
            updateSettings()
        } catch { failed("无法准备本地模型") }
    }
    @objc private func openRecording() { startFileTranscription() }
    @objc private func openMeetingDraft() { startFileTranscription(draftLanguage: .chineseMeeting) }
    @objc private func openChineseDraft() { startFileTranscription(draftLanguage: .chinese) }
    @objc private func openEnglishDraft() { startFileTranscription(draftLanguage: .automatic) }
    @objc private func openMeeting() {
        guard state == .idle, fileJob == nil else { return }
        let picker = NSOpenPanel()
        picker.title = "打开会议稿"
        picker.allowedContentTypes = [.json]
        NSApp.activate(ignoringOtherApps: true)
        guard picker.runModal() == .OK, let file = picker.url else { return }
        do {
            showMeeting(try FileTranscription.Output.open(file))
        } catch {
            let alert = NSAlert()
            alert.messageText = "无法打开会议稿"
            alert.informativeText = "请选择 ASR 听写或 asr-tool 生成的 JSON 稿件。"
            alert.runModal()
        }
    }

    private func showMeeting(_ output: FileTranscription.Output) {
        lastResult = output.document.text
        NSApp.activate(ignoringOtherApps: true)
        meetings.show(output)
    }

    private func startFileTranscription(draftLanguage: FileTranscription.DraftLanguage? = nil) {
        guard state == .idle, fileJob == nil, modelPreparation == nil else { return }
        guard let selection = FileSelection.pick(filesOnly: filesOnly, draftLanguage: draftLanguage) else { return }
        transcribe(file: selection.file, draftLanguage: selection.language, checkFacts: selection.checkFacts)
    }

    @objc private func retryLastFile() {
        guard state == .idle, fileJob == nil, modelPreparation == nil, let source = retrySource else { return }
        transcribe(file: source.file, draftLanguage: source.language, retrying: source.id)
    }

    private func transcribe(file: URL, draftLanguage: FileTranscription.DraftLanguage? = nil,
                            checkFacts: Bool = false, retrying previousID: String? = nil) {
        retrySource = nil
        retryFile.isHidden = true
        meetings.stopAll()
        microphoneIndicator.hide()
        engine.shutdown(immediately: true)
        let job = FileTranscription()
        fileJob = job
        panel.show()
        job.progress = { [weak self] status in
            guard let self else { return }
            self.panel.update(text: file.lastPathComponent, status: status, detail: "", active: true)
            if argument("--file-replay") != nil { print("File task progress: \(status)") }
        }
        job.completion = { [weak self] result in
            guard let self else { return }
            let retryID = self.fileJob?.retryID
            self.fileJob = nil
            let fileReplay = argument("--file-replay") != nil
            switch result {
            case .success(let output):
                self.lastResult = output.document.text
                self.panel.window.orderOut(nil)
                if !fileReplay || self.replayOutput != nil {
                    self.showMeeting(output)
                    if fileReplay, let path = self.replayOutput, let window = self.meetings.open.last?.window {
                        snapshot(window, to: path)
                    }
                }
                if fileReplay {
                    if let taskID = output.taskID { print("File task: \(taskID)") }
                    if let textFile = output.textFile {
                        print("File replay: \(textFile.path); correction fallback: \(output.correctionFallback)")
                    }
                    if let file = output.file { print("Meeting archive: \(file.path)") }
                    else { print("Meeting archive not saved") }
                }
            case .failure(let error):
                if let retryID {
                    self.retrySource = (retryID, file, draftLanguage)
                    self.retryFile.title = "从头重试原稿（不纠错）"
                    self.retryFile.toolTip = file.lastPathComponent
                    self.retryFile.isHidden = false
                }
                let status = error is CancellationError ? "已取消" :
                    (error as? FileTaskFailure)?.errorDescription ??
                    (previousID == nil ? "转写失败，请检查录音与本地模型" : "重试失败，请检查原录音是否已移动或变更")
                self.panel.update(text: "", status: status,
                    detail: (error as? MeetingPlaybackError)?.errorDescription ??
                        (retryID == nil ? "" : "可在菜单栏从头重试原稿"), active: false)
                if fileReplay {
                    fputs("File replay: \(status)\n", stderr)
                    if let path = self.replayOutput { snapshot(self.panel.window, to: path) }
                    exit(error is CancellationError ? 130 : 1)
                }
            }
            if fileReplay { self.quit() }
            else if self.filesOnly { self.updateSettings() }
            else { self.launchEngine() }
        }
        let config = !filesOnly && previousID == nil && draftLanguage == nil ? try? CorrectionMode.selected().resolve() : nil
        job.start(file: file, terms: terms, configuration: config, draftLanguage: draftLanguage,
                  checkFacts: checkFacts, retrying: previousID)
        updateSettings()
    }
    private lazy var models = ModelWindow()
    @objc private func showModels() { models.show() }

    @objc private func quit() { NSApp.terminate(nil) }
    private func preview(_ path: String) {
        if let appearance = argument("--preview-appearance") {
            NSApp.appearance = NSAppearance(named: appearance == "light" ? .aqua : .darkAqua)
        }
        panel.show()
        panel.update(text: "明天下午三点开会。\n请带上库存报表，我们一起确认项目进度。", status: "正在聆听",
                     detail: "输入到 文本编辑 · 联网纠错", active: true)
        let settings = SettingsWindow()
        self.settings = settings
        settings.window.makeKeyAndOrderFront(nil)
        let delay = Double(argument("--preview-delay") ?? "0.5") ?? 0.5
        print("Preview window: \(settings.window.windowNumber)")
        fflush(stdout)
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) {
            self.microphoneIndicator.show()
            snapshot(self.microphoneIndicator.window, to: path + "-microphone.png")
            self.microphoneIndicator.hide()
            snapshot(self.panel.window, to: path + "-listening.png")
            snapshot(settings.window, to: path + "-settings.png")
            self.panel.update(text: "明天下午三点开会。\n请带上库存报表，我们一起确认项目进度。", status: "已复制", detail: "37 字", active: false)
            snapshot(self.panel.window, to: path + "-copied.png")
            self.panel.update(text: "", status: "正在聆听", detail: "", active: true)
            snapshot(self.panel.window, to: path + "-compact.png")
            self.panel.update(text: String(repeating: "请确认库存报表中的物料编码与项目进度。", count: 20), status: "正在聆听", detail: "", active: true)
            snapshot(self.panel.window, to: path + "-long.png")
            self.quit()
        }
    }
}

func argument(_ name: String) -> String? {
    let arguments = CommandLine.arguments
    guard let index = arguments.firstIndex(of: name), index + 1 < arguments.count else { return nil }
    return arguments[index + 1]
}

func snapshot(_ window: NSWindow, to path: String) {
    window.displayIfNeeded()
    if CGPreflightScreenCaptureAccess() {
        let capture = Process()
        capture.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
        capture.arguments = ["-x", "-l", String(window.windowNumber), path]
        capture.standardError = FileHandle.nullDevice
        if (try? capture.run()) != nil {
            capture.waitUntilExit()
            if capture.terminationStatus == 0 { return }
        }
    }
    guard let view = window.contentView else { return }
    view.layoutSubtreeIfNeeded()
    guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
    view.effectiveAppearance.performAsCurrentDrawingAppearance {
        view.cacheDisplay(in: view.bounds, to: bitmap)
    }
    try? bitmap.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
}
