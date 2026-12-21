import AppKit

final class MicrophoneIndicator {
    let window: NSPanel
    init() {
        window = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 38, height: 38),
            styleMask: [.nonactivatingPanel, .borderless], backing: .buffered, defer: false)
        window.title = "ASR 麦克风"
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = true
        window.level = .floating
        window.hidesOnDeactivate = false
        window.ignoresMouseEvents = true
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        window.isReleasedWhenClosed = false
        let surface = NSVisualEffectView()
        surface.material = .hudWindow
        surface.blendingMode = .behindWindow
        surface.state = .active
        surface.wantsLayer = true
        surface.layer?.cornerRadius = 8
        surface.layer?.masksToBounds = true
        let icon = NSImageView()
        icon.image = NSImage(systemSymbolName: "mic.fill", accessibilityDescription: "正在聆听")?
            .withSymbolConfiguration(.init(pointSize: 18, weight: .medium))
        icon.contentTintColor = .systemGreen
        icon.translatesAutoresizingMaskIntoConstraints = false
        surface.addSubview(icon)
        NSLayoutConstraint.activate([
            icon.centerXAnchor.constraint(equalTo: surface.centerXAnchor),
            icon.centerYAnchor.constraint(equalTo: surface.centerYAnchor),
            icon.widthAnchor.constraint(equalToConstant: 22),
            icon.heightAnchor.constraint(equalToConstant: 22)])
        window.contentView = surface
    }
    func show() {
        if !window.isVisible, let screen = NSScreen.screens.first(where: { NSMouseInRect(NSEvent.mouseLocation, $0.frame, false) }) ?? NSScreen.main {
            let area = screen.visibleFrame
            window.setFrameOrigin(NSPoint(x: area.midX - 19, y: area.minY + 64))
        }
        window.orderFrontRegardless()
    }
    func hide() { window.orderOut(nil) }
}
