import AppKit

private final class PassivePanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

private final class PanelSurface: NSView {
    override func draw(_ dirtyRect: NSRect) {
        let dark = effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        let shape = NSBezierPath(roundedRect: bounds.insetBy(dx: 0.5, dy: 0.5), xRadius: 12, yRadius: 12)
        NSColor(white: dark ? 0.15 : 1, alpha: 1).setFill()
        shape.fill()
        NSColor(white: dark ? 1 : 0, alpha: dark ? 0.12 : 0.08).setStroke()
        shape.lineWidth = 1
        shape.stroke()
    }
    override func viewDidChangeEffectiveAppearance() { needsDisplay = true }
}

func symbolButton(_ name: String, help: String, target: AnyObject, action: Selector) -> NSButton {
    let image = NSImage(systemSymbolName: name, accessibilityDescription: help)!
        .withSymbolConfiguration(.init(pointSize: 13, weight: .regular))!
    let button = NSButton(image: image, target: target, action: action)
    button.bezelStyle = .texturedRounded
    button.isBordered = false
    button.contentTintColor = .secondaryLabelColor
    button.toolTip = help
    button.setAccessibilityLabel(help)
    button.widthAnchor.constraint(equalToConstant: 28).isActive = true
    button.heightAnchor.constraint(equalToConstant: 28).isActive = true
    return button
}

final class FloatingPanel {
    let window: NSPanel
    let textView = NSTextView()
    private let status = NSTextField(labelWithString: "准备就绪")
    private let indicator = NSImageView()
    private let scroll = NSScrollView()
    private let root = NSStackView()
    private var textHeight: NSLayoutConstraint!
    private var stopButton: NSButton!
    private var copyButton: NSButton!
    private let accent = NSColor(srgbRed: 0.03, green: 0.70, blue: 0.34, alpha: 1)
    var stop: (() -> Void)?
    var copy: (() -> Void)?
    init() {
        window = PassivePanel(contentRect: NSRect(x: 0, y: 0, width: 360, height: 52),
            styleMask: [.nonactivatingPanel, .borderless], backing: .buffered, defer: false)
        window.title = "ASR 听写"
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = true
        window.isMovableByWindowBackground = true
        window.level = .floating
        window.hidesOnDeactivate = false
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        window.isReleasedWhenClosed = false
        let surface = PanelSurface()
        window.contentView = surface
        root.orientation = .vertical
        root.spacing = 8
        root.alignment = .leading
        root.translatesAutoresizingMaskIntoConstraints = false
        surface.addSubview(root)
        NSLayoutConstraint.activate([
            root.leadingAnchor.constraint(equalTo: surface.leadingAnchor, constant: 14),
            root.trailingAnchor.constraint(equalTo: surface.trailingAnchor, constant: -14),
            root.topAnchor.constraint(equalTo: surface.topAnchor, constant: 12),
            root.bottomAnchor.constraint(equalTo: surface.bottomAnchor, constant: -12)])

        scroll.hasVerticalScroller = true
        scroll.scrollerStyle = .overlay
        scroll.drawsBackground = false
        textView.isEditable = false
        textView.isSelectable = true
        textView.drawsBackground = false
        textView.font = .systemFont(ofSize: 15)
        textView.textColor = .labelColor
        let paragraph = NSMutableParagraphStyle()
        paragraph.lineSpacing = 4
        textView.defaultParagraphStyle = paragraph
        textView.textContainerInset = NSSize(width: 1, height: 2)
        textView.isHorizontallyResizable = false
        textView.isVerticallyResizable = true
        textView.autoresizingMask = [.width]
        textView.textContainer?.widthTracksTextView = true
        textView.textContainer?.lineFragmentPadding = 0
        scroll.documentView = textView
        root.addArrangedSubview(scroll)
        scroll.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true
        textHeight = scroll.heightAnchor.constraint(equalToConstant: 44)
        textHeight.isActive = true
        scroll.isHidden = true

        indicator.image = NSImage(systemSymbolName: "waveform", accessibilityDescription: "听写状态")
        indicator.contentTintColor = accent
        indicator.widthAnchor.constraint(equalToConstant: 22).isActive = true
        indicator.heightAnchor.constraint(equalToConstant: 22).isActive = true
        status.font = .systemFont(ofSize: 12)
        status.textColor = .secondaryLabelColor
        status.lineBreakMode = .byTruncatingTail
        status.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let controls = NSStackView(views: [indicator, status, NSView()])
        controls.spacing = 8
        stopButton = symbolButton("stop.circle.fill", help: "结束听写", target: self, action: #selector(stopClicked))
        stopButton.contentTintColor = accent
        copyButton = symbolButton("doc.on.doc", help: "复制文字", target: self, action: #selector(copyClicked))
        controls.addArrangedSubview(stopButton)
        controls.addArrangedSubview(copyButton)
        controls.addArrangedSubview(symbolButton("xmark", help: "收起", target: self, action: #selector(hideClicked)))
        controls.heightAnchor.constraint(equalToConstant: 28).isActive = true
        root.addArrangedSubview(controls)
        controls.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true
    }
    func show() {
        if !window.isVisible, let screen = NSScreen.screens.first(where: { NSMouseInRect(NSEvent.mouseLocation, $0.frame, false) }) ?? NSScreen.main {
            let area = screen.visibleFrame
            let width = min(360, area.width - 32)
            window.setFrame(NSRect(x: area.midX - width / 2, y: area.minY + 64, width: width, height: window.frame.height), display: false)
        }
        window.orderFrontRegardless()
    }
    func update(text: String, status: String, detail: String, active: Bool) {
        self.status.stringValue = status
        self.status.toolTip = detail.isEmpty ? nil : detail
        self.status.setAccessibilityHelp(detail)
        stopButton.isHidden = !active
        copyButton.isHidden = active || text.isEmpty
        indicator.image = NSImage(systemSymbolName: status == "已复制" ? "checkmark.circle.fill" : "waveform", accessibilityDescription: status)
        indicator.contentTintColor = active || status == "已复制" ? accent : .secondaryLabelColor
        if !textView.string.utf8.elementsEqual(text.utf8) { textView.string = text }
        scroll.isHidden = text.isEmpty
        // The panel stops growing after a few lines. Never typeset a whole
        // meeting a second time just to size the viewport on each partial.
        if text.utf8.count > 768 || text.count > 256 {
            textHeight.constant = 116
        } else {
            let paragraph = textView.defaultParagraphStyle ?? NSParagraphStyle.default
            let measured = (text as NSString).boundingRect(with: NSSize(width: window.frame.width - 32, height: .greatestFiniteMagnitude),
                options: [.usesLineFragmentOrigin, .usesFontLeading],
                attributes: [.font: textView.font!, .paragraphStyle: paragraph]).height
            textHeight.constant = min(116, max(26, ceil(measured) + 4))
        }
        var frame = window.frame
        frame.size.height = 52 + (text.isEmpty ? 0 : textHeight.constant + 8)
        window.setFrame(frame, display: true)
        root.layoutSubtreeIfNeeded()
        textView.scrollToEndOfDocument(nil)
    }
    @objc private func stopClicked() { stop?() }
    @objc private func copyClicked() { copy?(); status.stringValue = "已复制" }
    @objc private func hideClicked() { if !stopButton.isHidden { stop?() }; window.orderOut(nil) }
}
