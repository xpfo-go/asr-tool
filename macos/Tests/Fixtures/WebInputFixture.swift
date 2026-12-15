import AppKit
import WebKit

final class EditorDelegate: NSObject, WKNavigationDelegate {
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        webView.evaluateJavaScript("""
            const editor = document.getElementById('editor');
            editor.focus();
            const range = document.createRange();
            const text = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT).nextNode();
            if (text) {
                const start = text.textContent.indexOf('[填入]');
                range.setStart(text, start);
                range.setEnd(text, start + '[填入]'.length);
            } else {
                range.selectNodeContents(editor);
                range.collapse(true);
            }
            window.getSelection().removeAllRanges();
            window.getSelection().addRange(range);
            """)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let window = NSWindow(contentRect: NSRect(x: 200, y: 300, width: 600, height: 240),
    styleMask: [.titled, .closable], backing: .buffered, defer: false)
window.title = "ASR Web Input Fixture"
let editor = WKWebView(frame: NSRect(x: 0, y: 0, width: 600, height: 240))
let delegate = EditorDelegate()
editor.navigationDelegate = delegate
let content = CommandLine.arguments.contains("--empty") ? "<p><br></p>"
    : CommandLine.arguments.contains("--paragraph") ? "<p>前缀🙂 [填入] 后缀</p>" : "前缀🙂 [填入] 后缀"
editor.loadHTMLString("""
    <!doctype html><meta charset="utf-8">
    <style>body { margin: 20px; font: 20px system-ui; } #editor { min-height: 160px; outline: none; }</style>
    <div id="editor" contenteditable="true" role="textbox" aria-label="Meeting draft" aria-multiline="true">\(content)</div>
    """, baseURL: nil)
window.contentView = editor
window.makeKeyAndOrderFront(nil)
window.makeFirstResponder(editor)
app.activate(ignoringOtherApps: true)
let output = URL(fileURLWithPath: CommandLine.arguments[1])
let timer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { _ in
    editor.evaluateJavaScript("""
        (() => {
            const selection = window.getSelection();
            return { text: document.getElementById('editor').innerText,
                     anchor: selection.anchorOffset, focus: selection.focusOffset };
        })()
        """) { result, _ in
        guard var state = result as? [String: Any] else { return }
        state["pid"] = getpid()
        if let data = try? JSONSerialization.data(withJSONObject: state) {
            try? data.write(to: output, options: .atomic)
        }
    }
}
let end = Timer.scheduledTimer(withTimeInterval: 90, repeats: false) { _ in app.terminate(nil) }
app.run()
