import AppKit

// Reproduces apps whose accessibility focus points to the composer container.
final class GroupedApplication: NSApplication {
    var composer: NSView?
    override var accessibilityFocusedUIElement: Any? { composer ?? super.accessibilityFocusedUIElement }
}

let app = GroupedApplication.shared as! GroupedApplication
app.setActivationPolicy(.regular)
let window = NSWindow(contentRect: NSRect(x: 200, y: 300, width: 600, height: 240),
    styleMask: [.titled, .closable], backing: .buffered, defer: false)
window.title = "ASR Grouped Input Fixture"
let group = NSView(frame: NSRect(x: 0, y: 0, width: 600, height: 240))
group.setAccessibilityElement(true)
group.setAccessibilityRole(.group)
let text = NSTextView(frame: group.bounds)
text.font = .systemFont(ofSize: 20)
text.string = "前缀🙂 [填入] 后缀"
text.setSelectedRange(NSRange(location: "前缀🙂 ".utf16.count, length: 4))
group.addSubview(text)
group.setAccessibilityChildren([text])
app.composer = group
window.contentView = group
window.makeKeyAndOrderFront(nil)
window.makeFirstResponder(text)
app.activate(ignoringOtherApps: true)
let path = CommandLine.arguments[1]
var edited = false
var requestedQuit = false
var inactiveWrite = false
var previous = text.string
let timer = Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { _ in
    if FileManager.default.fileExists(atPath: path + ".close") { app.terminate(nil); return }
    let front = app.isActive && window.isKeyWindow
    if !front, previous != text.string { inactiveWrite = true }
    if !requestedQuit, CommandLine.arguments.count == 4, CommandLine.arguments[2] == "--quit",
       let raw = try? String(contentsOfFile: path + ".quit", encoding: .utf8), let pid = Int32(raw) {
        guard let replay = NSRunningApplication(processIdentifier: pid),
              replay.executableURL?.lastPathComponent == "ASRDictation",
              replay.executableURL?.resolvingSymlinksInPath().path == CommandLine.arguments[3],
              replay.terminate() else { exit(2) }
        requestedQuit = true
    }
    if !edited, CommandLine.arguments.contains("--takeover"), !text.string.contains("[填入]") {
        text.string = "前缀🙂 自己改写 后缀"
        text.setSelectedRange(NSRange(location: 5, length: 0))
        edited = true
    }
    previous = text.string
    let state: [String: Any] = ["text": text.string, "selection": text.selectedRange().location,
        "length": text.selectedRange().length, "pid": getpid(), "front": front,
        "inactiveWrite": inactiveWrite, "requestedQuit": requestedQuit,
        "clipboardChanges": NSPasteboard.general.changeCount]
    if let data = try? JSONSerialization.data(withJSONObject: state) {
        try? data.write(to: URL(fileURLWithPath: path), options: .atomic)
    }
}
let end = Timer.scheduledTimer(withTimeInterval: 90, repeats: false) { _ in app.terminate(nil) }
app.run()
