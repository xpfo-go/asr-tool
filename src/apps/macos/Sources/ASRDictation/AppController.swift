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
    private let statusDot = StatusDot(frame: NSRect(x: 0, y: 0, width: 6, height: 6))
    private var transcript = Transcript()
    private var sessionID = UUID()
    private var cleanup = DictationCleanup(hotwords: [])
    private var streamSpellings = DictationCleanup(hotwords: [])
    private var deliveredText: String { streamSpellings.restoringSpellings(in: transcript.text) }
    private var configuration: CorrectionConfiguration?
    private var requests: [UInt64: Task<Void, Never>] = [:]
    private var generations: [UInt64: Int] = [:]
    private var engineStarted = false
    private var localFinished = false
    private var correctionFallback = false
    private var stopTimer: Timer?
    private let clock = ContinuousClock()
    private var correctionBudget = DictationCorrectionBudget()
    private var correctionExpiry: Task<Void, Never>?
    private var timing = DictationTiming()
    private var lastResult = ""
    private var reviewWindow: DictationReviewWindow?
    private var finishingInsertion = false
    private var inputInterrupted = false
    private var captureInterrupted = false
    private var modelPreparation: Process?
    private var fileJob: FileTranscription?
    private var retrySource: (id: String, file: URL, language: FileTranscription.DraftLanguage?, remote: RemoteEndpoint?)?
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
    private let preferences = DictationPreferences(storage: AppStorage.preferences)
    private lazy var dictationMenu = DictationMenu(preferences: preferences)
    private let boostQuiet = CommandLine.arguments.contains("--boost-quiet")
    private let replay = argument("--replay")
    private var rawReplay: Bool { replay != nil && CommandLine.arguments.contains("--replay-raw") }
    private let replayOutput = argument("--replay-output")
    private var replayShortcut: Bool { replay != nil && CommandLine.arguments.contains("--replay-shortcut") }
    private var terms: String {
        let words = preferences.words
        return words.error == nil ? words.prompt : ""
    }
    private var recording: Bool { state == .starting || state == .listening }

    func applicationDidFinishLaunching(_ notification: Notification) {
        if !filesOnly {
            shortcut.key = preferences.key
            if replay == nil, reviewMode == .whisper { reviewMode = preferences.mode }
        }
        installApplicationMenu()
        installStatusItem()
        panel.stop = { [weak self] in
            if let job = self?.fileJob { job.cancel() } else { self?.stop() }
        }
        panel.copy = { [weak self] in self?.copyResult() }
        if !filesOnly, let destination = argument("--ui-preview") {
            preview(destination)
            return
        }
        if !filesOnly { configureDictation() }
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
            if replayShortcut { return }
            if let pid = argument("--replay-target-pid").flatMap(Int32.init) {
                let target = AXUIElementCreateApplication(pid)
                AXUIElementSetAttributeValue(target, kAXFrontmostAttribute as CFString, kCFBooleanTrue)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.start() }
            } else { start() }
        }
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
            if !dictationMenu.isShown { toggleMenu() }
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
        shortcut.suspended = true
        correctionExpiry?.cancel()
        insertion.detach(reason: "quit")
        NSStatusBar.system.removeStatusItem(statusItem)
        engine.shutdown(immediately: true)
        if state != .idle { recordInteraction(.cancelled) }
        requests.values.forEach { $0.cancel() }
        if modelPreparation?.isRunning == true { modelPreparation?.terminate() }
        fileJob?.cancel()
    }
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
        statusItem.isVisible = true
        if !filesOnly {
            if let button = statusItem.button {
                statusDot.wantsLayer = true
                statusDot.layer?.cornerRadius = 3
                statusDot.isHidden = true
                statusDot.setAccessibilityElement(false)
                statusDot.frame.origin = NSPoint(x: button.bounds.maxX - 8, y: button.isFlipped ? 2 : button.bounds.maxY - 8)
                button.addSubview(statusDot)
            }
            statusItem.button?.target = self
            statusItem.button?.action = #selector(toggleMenu)
            dictationMenu.action = { [weak self] command in self?.handleMenu(command) }
            dictationMenu.visibility = { [weak self] visible in
                guard let self else { return }
                if visible && self.recording { self.stop() }
                self.shortcut.suspended = visible
            }
            return
        }
        let menu = NSMenu()
        menu.addItem(withTitle: "转写录音…", action: #selector(openRecording), keyEquivalent: "")
        retryFile.isHidden = true
        menu.addItem(retryFile)
        menu.addItem(withTitle: "打开会议稿…", action: #selector(openMeeting), keyEquivalent: "")
        menu.addItem(withTitle: "复制最近文字", action: #selector(copyResult), keyEquivalent: "")
        menu.addItem(.separator())
        menu.addItem(withTitle: "模型管理…", action: #selector(showModels), keyEquivalent: "")
        menu.addItem(withTitle: "检查更新…", action: #selector(checkUpdates), keyEquivalent: "")
        menu.addItem(withTitle: "退出", action: #selector(quit), keyEquivalent: "q")
        for item in menu.items { item.target = self }
        statusItem.menu = menu
    }
    @objc private func toggleMenu() {
        guard !filesOnly, let button = statusItem.button else { return }
        refreshPermissions()
        updateSettings()
        dictationMenu.show(from: button)
    }
    private func handleMenu(_ command: DictationMenu.Action) {
        let canConfigure = state == .idle && fileJob == nil && modelPreparation == nil
        switch command {
        case .update: checkUpdates()
        case .quit: quit()
        case .stop: stop()
        case .authorize: showSettings()
        case .review: showReview()
        case .copy: copyResult()
        case .key(let key):
            guard canConfigure else { return }
            preferences.key = key
            shortcut.key = key
        case .words(let words):
            guard canConfigure, preferences.save(words), engineTerms != terms else { return }
            // X-ASR applies spelling after joining text and never consumes an acoustic prompt.
            if reviewMode == .xAsr { engineTerms = terms }
            else { launchEngine() }
        case .language(let mode):
            guard canConfigure, reviewMode != mode else { return }
            preferences.mode = mode
            reviewMode = mode
            continuousSpeech = false
            launchEngine()
        case .retry:
            guard canConfigure else { return }
            launchEngine()
        }
    }
    private func installApplicationMenu() {
        let menu = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu(title: appTitle)
        if filesOnly {
            appMenu.addItem(withTitle: "转写录音…", action: #selector(openRecording), keyEquivalent: "o").target = self
            appMenu.addItem(withTitle: "打开会议稿…", action: #selector(openMeeting), keyEquivalent: "").target = self
        } else {
            appMenu.addItem(withTitle: "权限与模型…", action: #selector(showSettings), keyEquivalent: ",").target = self
        }
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "检查更新…", action: #selector(checkUpdates), keyEquivalent: "").target = self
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
        if state != .idle, replay == nil, !inputInterrupted, insertion.secureInput {
            interruptInput(reason: "secure_input")
        }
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
    private func launchEngine() {
        guard !filesOnly else { return }
        panel.window.orderOut(nil)
        engineProblem = nil
        engineTerms = terms
        let paced = replayShortcut || CommandLine.arguments.contains("--replay-realtime")
        engine.launch(terms: engineTerms, replay: replay, realtime: paced, mode: reviewMode,
                      boostQuiet: boostQuiet, continuousSpeech: continuousSpeech,
                      adaptive: CommandLine.arguments.contains("--adaptive"))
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
                else if !keyboardAuthorized || !accessibilityTrusted { status = "后台听写需要辅助功能授权" }
                else if microphoneAuthorization != .authorized { status = "听写需要麦克风授权" }
                else { status = "已就绪 · 后台待命" }
            case .starting: status = "正在开始听写…"
            case .listening: status = "正在聆听"
            case .finishing: status = "正在完成转写…"
            }
        }
        settings?.update(status: status, canPrepareModels: state == .idle && fileJob == nil
                         && modelPreparation == nil && replay == nil)
        let current: MenuStatus
        if modelPreparation != nil { current = .loading }
        else if state == .starting { current = .starting }
        else if state == .listening { current = .listening }
        else if state == .finishing { current = .finishing }
        else if engineProblem != nil { current = .failed }
        else if !engine.ready { current = .loading }
        else if replay == nil && (!accessibilityTrusted || !keyboardAuthorized || microphoneAuthorization != .authorized) {
            current = .permission
        } else { current = .ready }
        if current != dictationMenu.status || statusItem.button?.toolTip == appTitle {
            dictationMenu.status = current
            statusItem.button?.image = NSImage(systemSymbolName: current.symbol, accessibilityDescription: current.label)
            statusItem.button?.image?.isTemplate = true
            statusItem.button?.image?.size = NSSize(width: 18, height: 18)
            statusDot.isHidden = ![.listening, .permission, .failed].contains(current)
            statusDot.layer?.backgroundColor = (current == .listening ? NSColor.systemRed : .systemOrange).cgColor
        }
        dictationMenu.language = reviewMode
        dictationMenu.hasText = !lastResult.isEmpty
        dictationMenu.differences = state == .idle ? transcript.differences.count : 0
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
        transcript = Transcript(protectAudioReview: qwenReview || boostQuiet, collectDifferences: qwenReview)
        requests.removeAll(); generations.removeAll()
        localFinished = false; engineStarted = false; correctionFallback = false
        correctionBudget = DictationCorrectionBudget()
        timing = DictationTiming()
        configuration = rawReplay ? nil : preferences.correction
        cleanup = DictationCleanup(hotwords: Hotwords(engineTerms).words)
        streamSpellings = DictationCleanup(hotwords: [])
        replayStats = ["qwen_review": qwenReview ? 1 : 0, "boost_quiet": boostQuiet ? 1 : 0,
                       "continuous_speech": continuousSpeech || reviewMode == .xAsr ? 1 : 0,
                       "x_asr": reviewMode == .xAsr ? 1 : 0,
                       "english_dictation": reviewMode == .english ? 1 : 0,
            "hotwords": reviewMode == .xAsr ? 0 : Hotwords(terms).words.count,
            "cloud_configured": configuration?.isLocal == false ? 1 : 0,
            "local_correction_configured": configuration?.isLocal == true ? 1 : 0, "requests": 0, "corrections": 0, "failures": 0,
            "panel_shown": 0]
        if replay == nil {
            insertion.begin()
            if insertion.detachReason == "secure_input" {
                state = .idle
                recordInteraction(.blocked)
                panel.window.orderOut(nil)
                microphoneIndicator.hide()
                return
            }
        }
        else if let pid = argument("--replay-target-pid").flatMap(Int32.init) {
            insertion.begin(expectedPID: pid)
            guard insertion.isAttached else {
                failed("回放目标不可写或已失去焦点")
                return
            }
        }
        else { insertion.detach() }
        replayStats["input_attached"] = insertion.destination.hasPrefix("输入到") ? 1 : 0
        render()
        if !engine.running || engineTerms != terms { launchEngine() }
        beginWhenReady(allowRequest: true)
        // Start capture first. A synchronous launch or permission failure may
        // already have ended this attempt and recorded its terminal outcome.
        if state == .starting { recordInteraction(.pending) }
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
            if replay != nil, replayOutput != nil {
                failed("回放在引擎就绪前被中断")
                return
            }
            state = .idle
            transcript.seal()
            recordInteraction(inputInterrupted ? .interrupted : .cancelled)
            insertion.detach()
            panel.window.orderOut(nil)
            microphoneIndicator.hide()
            updateSettings()
            return
        }
        state = .finishing
        timing.stopRequestedAt = clock.now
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
            if replay != nil, engineStarted {
                failed("请检查回放音频和本地识别引擎")
                return
            }
            if state == .idle, reviewMode == .whisper {
                engineProblem = "本地引擎启动失败，请检查网络和模型缓存后重试"
                updateSettings()
                return
            }
            if reviewMode == .xAsr {
                failed("请检查 X-ASR 模型和麦克风权限")
                return
            }
            failed(qwenReview ? "听写失败，请检查权限或切换到自动识别"
                              : "本地引擎启动失败，请检查模型和麦克风权限")
            return
        }
        guard state != .idle else { return }
        if replay == nil, !inputInterrupted, insertion.secureInput {
            interruptInput(reason: "secure_input")
        }
        if event.type == "final", let reason = event.reason,
           ["review_deadline", "review_failed", "review_queue_full", "correction_rejected", "local_audio_review", "streaming_final"].contains(reason) {
            replayStats["final_" + reason, default: 0] += 1
            if reason == "local_audio_review", event.partial_review == true {
                replayStats["engine_partial_reviews", default: 0] += 1
            }
        }
        if event.type == "run_start" {
            if event.profile == "x-asr" || reviewMode == .xAsr {
                replayStats["x_asr"] = 1
                replayStats["continuous_speech"] = 1
                replayStats["hotwords"] = 0
                replayStats["display_terms"] = rawReplay ? 0 : Hotwords(engineTerms).words.count
                if !rawReplay { streamSpellings = cleanup }
                // No acoustic bias or per-fragment spelling edits for X-ASR.
                cleanup = DictationCleanup(hotwords: [])
                if ProcessInfo.processInfo.environment["ASR_LOCAL_CORRECTION_ENGINE"] == nil {
                    configuration = nil
                    replayStats["local_correction_configured"] = 0
                }
            }
            timing.startedAt = clock.now
            if state == .starting { state = .listening }
            else if !engine.stop() { suspendAfterInterruption(reason: "control_failed") }
        } else if event.type == "capture_stopped" {
            timing.captureStoppedAt = clock.now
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
            if !correctionBudget.allowsCorrection(at: clock.now) { expireLocalCorrection() }
            return
        } else if let task = transcript.receive(event, correctionEnabled: !rawReplay) {
            submit(task)
        }
        render()
    }
    private func beginCorrectionBudget() {
        guard configuration?.isLocal == true,
              let deadline = correctionBudget.begin(at: timing.stopOrigin ?? clock.now) else { return }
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
        correctionFallback = true
        replayStats["correction_budget_expired", default: 0] += 1
        requests.values.forEach { $0.cancel() }
        requests.removeAll()
        generations.removeAll()
        if localFinished { finishSession() }
        else { render() }
    }
    private func submit(_ task: CorrectionTask) {
        let local = cleanup.apply(to: task.text)
        if local != task.text, transcript.correct(task, with: local, cleanup: true) {
            replayStats["builtin_corrections", default: 0] += 1
        }
        guard let config = configuration else { return }
        guard correctionBudget.allowsCorrection(at: clock.now) else {
            correctionFallback = true
            return
        }
        requests[task.id]?.cancel()
        requests.removeValue(forKey: task.id)
        guard requests.count < 4 else { correctionFallback = true; return }
        let token = sessionID, terminology = engineTerms
        generations[task.id] = task.generation
        replayStats["requests", default: 0] += 1
        requests[task.id] = Task { @MainActor [weak self] in
            do {
                let corrected = try await CorrectionClient().correct(text: local, context: task.context,
                    terms: terminology, configuration: config)
                guard !Task.isCancelled, let self, self.sessionID == token,
                      self.generations[task.id] == task.generation else { return }
                guard self.correctionBudget.allowsCorrection(at: self.clock.now) else {
                    self.expireLocalCorrection()
                    return
                }
                let candidate = self.cleanup.apply(to: corrected)
                if self.cleanup.preservesTerms(in: local, candidate: candidate),
                   self.streamSpellings.preservesTerms(in: local, candidate: candidate),
                   self.transcript.correct(task, with: candidate, cleanup: true) {
                    self.replayStats["corrections", default: 0] += 1
                }
            } catch {
                guard !Task.isCancelled, let self, self.sessionID == token,
                      self.generations[task.id] == task.generation else { return }
                self.correctionFallback = true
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
        let text = deliveredText
        if timing.firstRenderAt == nil, !text.isEmpty { timing.firstRenderAt = clock.now }
        insertion.update(text)
        if insertion.detached, ["secure_input", "user_input", "caret_changed", "document_changed", "focus_changed"].contains(insertion.detachReason) {
            interruptInput(reason: insertion.detachReason)
        }
        if inputInterrupted {
            panel.window.orderOut(nil)
            microphoneIndicator.hide()
            updateSettings()
            return
        }
        panel.window.orderOut(nil)
        if insertion.isAttached {
            if state == .listening {
                microphoneIndicator.show(near: insertion.caretFrame)
                replayStats["microphone_indicator_shown"] = 1
            } else { microphoneIndicator.hide() }
        } else {
            replayStats["panel_shown"] = 1
            let waiting = engineStarted || engine.ready ? "正在启动听写…" : "正在准备模型…"
            microphoneIndicator.show(text: state == .starting ? waiting : text, active: state == .listening)
        }
        updateSettings()
    }
    private func finishSession() {
        guard state != .idle else { return }
        stopTimer?.invalidate()
        correctionExpiry?.cancel()
        correctionExpiry = nil
        requests.values.forEach { $0.cancel() }; requests.removeAll(); generations.removeAll()
        render()
        if insertion.isUpdating { finishingInsertion = true; return }
        finishingInsertion = false
        let usedInput = insertion.isAttached || inputInterrupted
        microphoneIndicator.hide()
        transcript.seal()
        lastResult = inputInterrupted ? "" : deliveredText
        let count = inputInterrupted ? 0 : transcript.differences.count
        replayStats["review_differences"] = count
        replayStats["input_updated"] = insertion.hasInserted ? 1 : 0
        let canAutoCopy = !usedInput && replay == nil && !lastResult.isEmpty && insertion.canAutoCopy
        insertion.detach()
        state = .idle
        updateSettings()
        let autoCopy = canAutoCopy && copyToPasteboard()
        if !usedInput {
            let emptyStatus = count > 0 ? "请从菜单核对候选" : "未识别到语音"
            let message = lastResult.isEmpty ? emptyStatus : autoCopy ? "已复制文字" : "请从菜单复制"
            if replay == nil { microphoneIndicator.show(active: false, message: message, success: autoCopy) }
            else { microphoneIndicator.show(text: lastResult, active: false) }
        } else if inputInterrupted && insertion.detachReason != "secure_input" {
            microphoneIndicator.show(active: false, message: "已停止自动写入")
        }
        replayStats["panel_visible"] = !usedInput && microphoneIndicator.window.isVisible ? 1 : 0
        replayStats["microphone_indicator_visible"] = usedInput && !inputInterrupted && microphoneIndicator.window.isVisible ? 1 : 0
        replayStats["correction_fallback"] = correctionFallback ? 1 : 0
        recordInteraction(inputInterrupted ? .interrupted : lastResult.isEmpty ? .empty : .completed)
        if let replayOutput {
            try? lastResult.write(toFile: replayOutput, atomically: true, encoding: .utf8)
            snapshot(microphoneIndicator.window, to: replayOutput + ".png")
            if replay != nil, CommandLine.arguments.contains("--replay-show-differences"), count > 0 {
                showReview()
                if let window = reviewWindow?.window { snapshot(window, to: replayOutput + ".review.png") }
            }
            quit()
        }
    }
    private enum Outcome: String {
        case pending, blocked, cancelled, failed, interrupted, empty, completed
    }
    private func recordInteraction(_ outcome: Outcome) {
        // Replace the entire snapshot. A failed round must never inherit a
        // successful transcript's latency, input status or correction counts.
        var diagnostics: [String: Any] = [
            "session_id": sessionID.uuidString, "outcome": outcome.rawValue,
            "process_id": getpid(), "audio_source": replay == nil ? "microphone" : "replay",
            "shortcut_starts": shortcutStarts, "shortcut_stops": shortcutStops
        ]
        if outcome != .pending && outcome != .blocked {
            for (name, value) in replayStats { diagnostics[name] = value }
            diagnostics["input_detach_reason"] = insertion.detachReason
            diagnostics["input_write_count"] = insertion.completedUpdates
            for (name, value) in timing.milliseconds(at: clock.now, stable: outcome == .completed) {
                diagnostics[name] = value
            }
        }
        AppStorage.preferences.set(diagnostics, forKey: "lastInteractionDiagnostics")
        if outcome != .pending, replay != nil, let replayOutput,
           let data = try? JSONSerialization.data(withJSONObject: diagnostics, options: .sortedKeys) {
            try? data.write(to: URL(fileURLWithPath: replayOutput + ".diagnostics.json"))
        }
    }
    private func failed(_ message: String) {
        captureInterrupted = false
        microphoneIndicator.hide()
        let interrupted = state != .idle
        if interrupted {
            // A broken stream must never auto-copy or reinsert a partial result.
            stopTimer?.invalidate()
            correctionExpiry?.cancel()
            requests.values.forEach { $0.cancel() }
            requests.removeAll()
            generations.removeAll()
            transcript.seal(discardDifferences: true)
            lastResult = inputInterrupted ? "" : deliveredText
            finishingInsertion = false
            state = .idle
            insertion.detach(reason: "engine_failed")
            recordInteraction(.failed)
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
        guard state == .idle, !transcript.differences.isEmpty else { return }
        if reviewWindow == nil { reviewWindow = DictationReviewWindow(transcript.differences) }
        reviewWindow?.showWindow(nil)
        NSApp.activate(ignoringOtherApps: true)
    }
    @objc private func copyResult() { _ = copyToPasteboard() }
    private func copyToPasteboard() -> Bool {
        let text = state == .idle ? lastResult : deliveredText
        guard !text.isEmpty else { return false }
        NSPasteboard.general.clearContents()
        return NSPasteboard.general.setString(text, forType: .string)
    }
    @objc private func showSettings() {
        if settings == nil {
            settings = SettingsWindow()
            settings?.closed = { [weak self] in self?.enterBackground() }
            settings?.prepareModels = { [weak self] in self?.prepareModels() }
        }
        NSApp.setActivationPolicy(.regular)
        updateSettings()
        settings?.show()
        settings?.requestInitialAuthorization()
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
        transcribe(file: selection.file, draftLanguage: selection.language, checkFacts: selection.checkFacts, remote: selection.remote)
    }

    @objc private func retryLastFile() {
        guard state == .idle, fileJob == nil, modelPreparation == nil, let source = retrySource else { return }
        transcribe(file: source.file, draftLanguage: source.language, retrying: source.id, remote: source.remote)
    }

    private func transcribe(file: URL, draftLanguage: FileTranscription.DraftLanguage? = nil,
                            checkFacts: Bool = false, retrying previousID: String? = nil, remote: RemoteEndpoint? = nil) {
        retrySource = nil
        retryFile.isHidden = true
        meetings.stopAll()
        microphoneIndicator.hide()
        engine.shutdown(immediately: true)
        let job = FileTranscription(remote: remote)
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
                    self.retrySource = (retryID, file, draftLanguage, remote)
                    self.retryFile.title = remote == nil ? "从头重试原稿（不纠错）" : "在原服务器重试转写"
                    self.retryFile.toolTip = file.lastPathComponent
                    self.retryFile.isHidden = false
                }
                let status = error is CancellationError ? "已取消" :
                    remote != nil ? "远程转写失败，请检查服务器、令牌和录音" :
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
        job.start(file: file, terms: terms, configuration: nil, draftLanguage: draftLanguage,
                  checkFacts: checkFacts, retrying: previousID)
        updateSettings()
    }
    private lazy var models = ModelWindow()
    @objc private func showModels() { models.show() }

    @objc private func checkUpdates() { ReleaseCheck.check() }
    @objc private func quit() { NSApp.terminate(nil) }
    private func preview(_ path: String) {
        if let appearance = argument("--preview-appearance") {
            NSApp.appearance = NSAppearance(named: appearance == "light" ? .aqua : .darkAqua)
        }
        let delay = Double(argument("--preview-delay") ?? "0.35") ?? 0.35
        let indicator = microphoneIndicator
        indicator.show()
        dictationMenu.status = .ready
        dictationMenu.hasText = true
        guard let button = statusItem.button else { quit(); return }
        dictationMenu.show(from: button)
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) {
            snapshot(indicator.window, to: path + "-microphone.png")
            indicator.show(text: "明天下午三点，一起过下方案")
            snapshot(indicator.window, to: path + "-listening.png")
            indicator.show(active: false, message: "已复制文字", success: true)
            snapshot(indicator.window, to: path + "-copied.png")
            indicator.show(text: "")
            snapshot(indicator.window, to: path + "-compact.png")
            indicator.show(text: String(repeating: "请确认库存报表中的物料编码与项目进度。", count: 20))
            snapshot(indicator.window, to: path + "-long.png")
            indicator.hide()
            self.previewMenu(path, pages: [(.main, "menu"), (.hotwords, "hotwords"), (.shortcut, "shortcut"), (.language, "language")])
        }
    }
    private func previewMenu(_ path: String, pages: [(DictationMenu.Page, String)]) {
        guard let (page, name) = pages.first else { quit(); return }
        dictationMenu.open(page)
        if page == .hotwords { dictationMenu.draft = "OpenPencil\n赛轮\nClaude Code" }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
            if let window = self.dictationMenu.window { snapshot(window, to: path + "-" + name + ".png") }
            self.previewMenu(path, pages: Array(pages.dropFirst()))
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
