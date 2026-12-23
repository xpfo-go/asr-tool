import AppKit
import SwiftUI

final class StatusDot: NSView {
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
}

enum MenuStatus: Equatable {
    case loading, ready, starting, listening, finishing, permission, failed
    var canStop: Bool { self == .starting || self == .listening }
    var label: String {
        switch self {
        case .loading: return "正在加载模型"
        case .ready: return "模型已就绪"
        case .starting: return "正在启动听写"
        case .listening: return "正在听写"
        case .finishing: return "正在定稿"
        case .permission: return "待授权"
        case .failed: return "听写不可用"
        }
    }
    var color: Color {
        switch self {
        case .ready: return Color(nsColor: .systemGreen)
        case .listening: return .red
        case .failed, .permission: return .orange
        default: return .secondary
        }
    }
    var symbol: String {
        switch self {
        case .loading, .starting, .finishing: return "ellipsis"
        default: return "waveform"
        }
    }
}

@MainActor
final class DictationMenu: NSObject, ObservableObject, NSPopoverDelegate {
    enum Page { case main, hotwords, shortcut, language }
    enum Action { case retry, authorize, stop, review, copy, update, quit, key(HoldKey), words(Hotwords), language(DictationMode) }

    @Published var status = MenuStatus.loading
    @Published var hasText = false
    @Published var differences = 0
    @Published var language = DictationMode.whisper
    @Published var page = Page.main
    @Published var draft = ""
    @Published var key = HoldKey.rightOption
    @Published var capturing = false
    @Published var invalidKey = false
    private var pendingKey: HoldKey?
    var action: ((Action) -> Void)?
    var visibility: ((Bool) -> Void)?
    let preferences: DictationPreferences
    private let popover = NSPopover()
    private var monitor: Any?
    var window: NSWindow? { popover.contentViewController?.view.window }
    var isShown: Bool { popover.isShown }

    init(preferences: DictationPreferences) {
        self.preferences = preferences
        super.init()
        popover.behavior = .transient
        popover.animates = false
        popover.delegate = self
    }
    func show(from button: NSStatusBarButton) {
        if isShown { close(); return }
        open(.main)
        visibility?(true)
        // Menu bar buttons can inherit the wallpaper contrast appearance.
        // Match the application instead, including when previewing dark mode.
        popover.appearance = NSApp.effectiveAppearance
        popover.contentViewController = NSHostingController(rootView: DictationMenuView(menu: self))
        popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
        guard isShown else { popover.contentViewController = nil; visibility?(false); return }
        window?.appearance = NSApp.effectiveAppearance
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKey()
        monitor = NSEvent.addLocalMonitorForEvents(matching: [.flagsChanged, .keyDown]) { [weak self] event in
            guard let self, self.isShown else { return event }
            return self.consume(event) ? nil : event
        }
    }
    func close() { popover.performClose(nil) }
    func popoverDidClose(_ notification: Notification) {
        if let monitor { NSEvent.removeMonitor(monitor); self.monitor = nil }
        popover.contentViewController = nil
        open(.main)
        visibility?(false)
    }
    func open(_ destination: Page) {
        capturing = false
        invalidKey = false
        pendingKey = nil
        key = preferences.key
        draft = destination == .hotwords ? preferences.words.prompt : ""
        page = destination
    }
    func consume(_ event: NSEvent) -> Bool {
        if event.type == .keyDown, event.keyCode == 53 {
            if capturing { capturing = false; invalidKey = false; pendingKey = nil }
            else if page == .main { close() }
            else { open(.main) }
            return true
        }
        guard page == .shortcut, capturing else { return false }
        if event.type == .flagsChanged, let candidate = HoldKey(rawValue: event.keyCode) {
            if candidate.pressed(event.modifierFlags) {
                invalidKey = !candidate.alone(event.modifierFlags)
                pendingKey = invalidKey ? nil : candidate
            } else if pendingKey == candidate {
                key = candidate
                pendingKey = nil
                capturing = false
            }
        } else {
            pendingKey = nil
            invalidKey = true
        }
        return true
    }
    func perform(_ command: Action) {
        close()
        action?(command)
    }
}

struct DictationMenuView: View {
    @ObservedObject var menu: DictationMenu
    @Environment(\.colorScheme) private var scheme
    @FocusState private var editing: Bool
    private var busy: Bool { menu.status.canStop || menu.status == .finishing }
    var body: some View {
        VStack(spacing: 0) {
            switch menu.page {
            case .main: main
            case .language: languages
            case .hotwords: hotwords
            case .shortcut: shortcut
            }
        }
        .font(.system(size: 14))
        .padding(.horizontal, 6)
        .padding(.bottom, 8)
        .frame(width: menu.page == .main ? 264 : 290)
        .fixedSize(horizontal: false, vertical: true)
        .background(scheme == .dark ? Color(red: 0.16, green: 0.15, blue: 0.19) : Color(red: 0.99, green: 0.985, blue: 1))
    }
    private var line: some View { Divider().padding(.horizontal, 8).padding(.vertical, 5) }

    private var main: some View {
        Group {
            HStack(spacing: 7) {
                Text("ASR 听写").font(.system(size: 15, weight: .semibold))
                Spacer()
                Circle().fill(menu.status.color).frame(width: 7, height: 7)
                Text(menu.status.label).font(.system(size: 12, weight: .medium))
                    .foregroundStyle(menu.status == .ready ? (scheme == .dark ? Color.mint : Color(red: 0, green: 0.46, blue: 0.31)) : Color.primary)
            }.padding(.horizontal, 11).frame(height: 39)
            line
            if menu.status == .permission {
                MenuRow("lock", "打开权限设置…") { menu.perform(.authorize) }
            } else if menu.status == .failed {
                MenuRow("arrow.clockwise", "重新加载模型") { menu.perform(.retry) }
            } else if menu.status.canStop {
                MenuRow("stop.circle", "结束听写") { menu.perform(.stop) }
            }
            Group {
                MenuRow("keyboard", "听写快捷键", menu.preferences.key.title, next: true) { menu.open(.shortcut) }
                MenuRow("globe", "识别语言", menu.language.title, next: true) { menu.open(.language) }
                let count = menu.preferences.words.words.count
                MenuRow("text.badge.plus", "自定义热词", count == 0 ? "添加" : "\(count) 个", next: true) {
                    menu.open(.hotwords)
                }
            }.disabled(busy)
            line
            if menu.differences > 0 {
                MenuRow("text.magnifyingglass", "核对识别分歧", "\(menu.differences) 段") { menu.perform(.review) }
            }
            MenuRow("doc.on.doc", "复制最近听写") { menu.perform(.copy) }.disabled(!menu.hasText || busy)
            line
            MenuRow("arrow.down.circle", "检查更新…") { menu.perform(.update) }.disabled(busy)
            MenuRow("power", "退出 ASR 听写", "⌘Q") { menu.perform(.quit) }.keyboardShortcut("q")
        }
    }
    private func header(_ title: String) -> some View {
        VStack(spacing: 0) {
            Text(title).fontWeight(.semibold).frame(maxWidth: .infinity).frame(height: 40)
                .overlay(alignment: .leading) {
                    Button { menu.open(.main) } label: {
                        Image(systemName: "chevron.left").frame(width: 30, height: 30).contentShape(Rectangle())
                    }.buttonStyle(.plain).accessibilityLabel("返回")
                }
            line
        }
    }
    private var languages: some View {
        Group {
            header("识别语言")
            ForEach([DictationMode.bilingual, .english, .whisper], id: \.self) { mode in
                MenuRow(menu.language == mode ? "checkmark" : "", mode.title) { menu.perform(.language(mode)) }
            }
        }
    }
    private func buttons(enabled: Bool, save: @escaping () -> Void) -> some View {
        HStack {
            if menu.page == .shortcut {
                Button("恢复默认") {
                    menu.open(.shortcut)
                    menu.key = .rightOption
                }.buttonStyle(.link).disabled(menu.key == .rightOption && !menu.capturing)
            }
            Spacer()
            Button { menu.open(.main) } label: { Text("取消").frame(minWidth: 38) }
            Button(action: save) { Text("保存").frame(minWidth: 38) }.buttonStyle(.borderedProminent)
                .tint(enabled ? .blue : .gray).disabled(!enabled)
        }.controlSize(.large).font(.system(size: 13)).padding(10)
    }
    private var shortcut: some View {
        Group {
            header("听写快捷键")
            Button {
                menu.capturing = true
                menu.invalidKey = false
            } label: {
                Text(menu.capturing ? "请按下新快捷键" : menu.key.title)
                    .font(.system(size: 17, weight: .medium))
                    .frame(maxWidth: .infinity).frame(height: 47)
                    .background(.quaternary, in: RoundedRectangle(cornerRadius: 10))
                    .overlay(RoundedRectangle(cornerRadius: 10).stroke(menu.capturing ? Color.accentColor : .clear))
            }.buttonStyle(.plain).padding(10)
            Text(menu.invalidKey ? "请单独按下 Option、Control 或 Shift" :
                    menu.capturing ? "可按左右两侧的 Option、Control 或 Shift" : "按住说话，松开结束")
                .font(.system(size: 12)).foregroundStyle(menu.invalidKey ? Color.red : .secondary)
            buttons(enabled: !menu.capturing && menu.key != menu.preferences.key) {
                menu.perform(.key(menu.key))
            }
        }
    }
    private var hotwords: some View {
        let words = Hotwords(menu.draft)
        return Group {
            header("自定义热词")
            VStack(alignment: .leading, spacing: 10) {
                Text(menu.language == .xAsr ? "X-ASR 仅恢复英文单词大小写，每行一个。" : "输入人名、项目名或术语，每行一个。")
                    .font(.system(size: 13)).foregroundStyle(.secondary)
                TextEditor(text: $menu.draft).font(.system(size: 14)).scrollContentBackground(.hidden)
                    .padding(6).frame(height: 104).accessibilityLabel("热词列表")
                    .background(Color.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 8))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(editing ? Color.accentColor : .clear))
                    .focused($editing).onAppear { editing = true }
                Text(words.error ?? (words.words.isEmpty ? "保存后清空热词" :
                    "\(words.words.count) 个热词 · " + (menu.language == .xAsr ? "下次听写生效" : "保存后重新加载模型")))
                    .font(.system(size: 12)).foregroundStyle(words.error == nil ? Color.secondary : .red)
            }.padding(10)
            buttons(enabled: words.error == nil && words != menu.preferences.words) { menu.perform(.words(words)) }
        }
    }
}

private struct MenuRow: View {
    let icon: String, title: String, value: String
    let next: Bool
    let action: () -> Void
    @State private var hovered = false
    @Environment(\.isEnabled) private var enabled
    init(_ icon: String, _ title: String, _ value: String = "", next: Bool = false, action: @escaping () -> Void) {
        self.icon = icon; self.title = title; self.value = value; self.next = next; self.action = action
    }
    var body: some View {
        Button(action: action) {
            HStack(spacing: 10) {
                Group {
                    if icon.isEmpty { Color.clear } else { Image(systemName: icon) }
                }.frame(width: 18, height: 18)
                Text(title)
                Spacer(minLength: 0)
                Text(value).font(.system(size: 13)).opacity(0.72)
                if next { Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold)).opacity(0.7) }
            }
            .padding(.horizontal, 10).frame(height: 32).contentShape(Rectangle())
            .foregroundStyle(hovered && enabled ? Color.white : .primary)
            .background(hovered && enabled ? Color.accentColor : .clear, in: RoundedRectangle(cornerRadius: 8))
        }.buttonStyle(.plain).onHover { hovered = $0 }
    }
}
