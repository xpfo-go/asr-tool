import AppKit

private final class WaveSurface: NSView {
    let label = NSTextField(labelWithString: "")
    var active = false
    var caret = false
    var success = false
    var phase = 0.0
    let green = NSColor(srgbRed: 0.035, green: 0.686, blue: 0.44, alpha: 1)

    override init(frame: NSRect) {
        super.init(frame: frame)
        label.font = .systemFont(ofSize: 16, weight: .medium)
        label.lineBreakMode = .byTruncatingHead
        label.maximumNumberOfLines = 1
        addSubview(label)
    }
    required init?(coder: NSCoder) { fatalError() }
    override func viewDidChangeEffectiveAppearance() { needsDisplay = true }

    override func draw(_ dirtyRect: NSRect) {
        let dark = effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        let radius = bounds.height * 0.36
        let shape = NSBezierPath(roundedRect: bounds.insetBy(dx: 0.5, dy: 0.5), xRadius: radius, yRadius: radius)
        NSColor(white: dark ? 0.16 : 1, alpha: 1).setFill()
        shape.fill()
        NSColor(white: dark ? 1 : 0, alpha: 0.10).setStroke()
        shape.stroke()
        let accent = dark ? NSColor.systemMint : green
        accent.setFill()
        let small = bounds.width < 60
        if success {
            NSBezierPath(ovalIn: NSRect(x: 16, y: bounds.midY - 10, width: 20, height: 20)).fill()
            let check = NSBezierPath()
            check.move(to: NSPoint(x: 21, y: bounds.midY))
            check.line(to: NSPoint(x: 25, y: bounds.midY - 4))
            check.line(to: NSPoint(x: 31, y: bounds.midY + 4))
            check.lineCapStyle = .round
            check.lineWidth = 2
            NSColor.white.setStroke()
            check.stroke()
            return
        }
        for (i, level) in [5.0, 12, 20, 10, 23, 15, 7].enumerated() {
            let amplitude = 0.76 + sin(phase + Double(i) * 1.4) * 0.24
            let height = active ? max(3, level * amplitude * (small ? 0.78 : 1)) : 3
            let bar = NSRect(x: small ? 11 + CGFloat(i * 4) : 16 + CGFloat(i * 5),
                             y: bounds.midY - height / 2, width: 3, height: height)
            NSBezierPath(roundedRect: bar, xRadius: 1.5, yRadius: 1.5).fill()
        }
        if caret {
            NSBezierPath(roundedRect: NSRect(x: bounds.maxX - 17, y: bounds.midY - 9, width: 2, height: 18),
                         xRadius: 1, yRadius: 1).fill()
        }
    }
}

/// One non-activating window for both the insertion indicator and the fallback transcript.
final class MicrophoneIndicator {
    let window: NSPanel
    private let surface = WaveSurface()
    private var animation: Timer?
    private var dismissal: Timer?

    init() {
        window = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 48, height: 34),
            styleMask: [.nonactivatingPanel, .borderless], backing: .buffered, defer: false)
        window.title = "ASR 听写"
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = true
        window.level = .floating
        window.hidesOnDeactivate = false
        window.ignoresMouseEvents = true
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        window.isReleasedWhenClosed = false
        window.contentView = surface
    }
    deinit { animation?.invalidate(); dismissal?.invalidate() }

    func show(near caret: NSRect? = nil, text: String? = nil, active: Bool = true,
              message: String? = nil, success: Bool = false) {
        dismissal?.invalidate()
        let inline = text == nil && message == nil
        let preview = DictationKeyboard.inlineText(String((text ?? "").suffix(96)))
        let label = surface.label
        label.stringValue = message ?? (preview.isEmpty ? "请说话" : preview)
        label.textColor = preview.isEmpty && message == nil ? .secondaryLabelColor : .labelColor
        label.isHidden = inline
        surface.active = active
        surface.success = success
        surface.caret = active && !preview.isEmpty
        let x: CGFloat = success ? 44 : 59
        let width: CGFloat = inline ? 48 : min(320, max(126, ceil((label.stringValue as NSString).size(withAttributes: [.font: label.font!]).width) + x + 29))
        let height: CGFloat = inline ? 34 : preview.isEmpty ? 44 : 48
        let screens = NSScreen.screens
        guard let screen = screens.first(where: { display in caret.map { display.frame.contains($0.origin) } ?? false })
            ?? NSScreen.main else { return }
        let area = screen.visibleFrame
        var origin = NSPoint(x: area.midX - width / 2, y: area.minY + 64)
        if let caret, area.contains(caret.origin) {
            origin.x = min(max(area.minX, caret.midX - width / 2), area.maxX - width)
            origin.y = caret.minY - height - 8
            if origin.y < area.minY { origin.y = min(area.maxY - height, caret.maxY + 8) }
        }
        window.setFrame(NSRect(origin: origin, size: NSSize(width: width, height: height)), display: false)
        label.frame = NSRect(x: x, y: (height - 22) / 2, width: max(0, width - x - 17), height: 22)
        surface.needsDisplay = true
        window.setAccessibilityLabel(inline ? "正在听写" : label.stringValue)
        window.orderFrontRegardless()
        if active && animation == nil && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            animation = Timer.scheduledTimer(withTimeInterval: 0.075, repeats: true) { [weak self] _ in
                self?.surface.phase += 0.65
                self?.surface.needsDisplay = true
            }
        } else if !active {
            animation?.invalidate()
            animation = nil
        }
        if message != nil {
            dismissal = Timer.scheduledTimer(withTimeInterval: success ? 1.2 : 2.4, repeats: false) { [weak self] _ in self?.hide() }
        }
    }
    func hide() {
        animation?.invalidate()
        animation = nil
        dismissal?.invalidate()
        window.orderOut(nil)
    }
}
