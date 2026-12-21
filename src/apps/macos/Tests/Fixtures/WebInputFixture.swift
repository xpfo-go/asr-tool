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
let takeover = CommandLine.arguments.contains("--focus") ? "focus"
    : CommandLine.arguments.contains("--caret") ? "caret"
    : CommandLine.arguments.contains("--edit") ? "edit" : ""
editor.loadHTMLString("""
    <!doctype html><meta charset="utf-8">
    <style>body { margin: 20px; font: 20px system-ui; } #editor { min-height: 160px; outline: none; }</style>
    <div id="editor" contenteditable="true" role="textbox" aria-label="Meeting draft" aria-multiline="true">\(content)</div>
    <textarea id="other" \(takeover == "focus" ? "" : "hidden")>第二输入框</textarea>
    <script>
    window.writes = 0;
    window.interruptedText = null;
    document.getElementById('editor').addEventListener('input', event => {
        if (++window.writes !== 1) return;
        const box = event.currentTarget;
        switch ('\(takeover)') {
            case 'focus': document.getElementById('other').focus(); break;
            case 'caret': window.getSelection().collapse(box.firstChild, 0); break;
            case 'edit': box.prepend('手动编辑'); break;
            default: return;
        }
        window.interruptedText = box.innerText;
    });
    </script>
    """, baseURL: nil)
window.contentView = editor
window.makeKeyAndOrderFront(nil)
window.makeFirstResponder(editor)
app.activate(ignoringOtherApps: true)
let output = URL(fileURLWithPath: CommandLine.arguments[1])
let timer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { _ in
    if FileManager.default.fileExists(atPath: output.path + ".close") { app.terminate(nil); return }
    editor.evaluateJavaScript("""
        (() => {
            const selection = window.getSelection();
            return { text: document.getElementById('editor').innerText,
                     other: document.getElementById('other').value,
                     writes: window.writes, interruptedText: window.interruptedText,
                     anchor: selection.anchorOffset, focus: selection.focusOffset };
        })()
        """) { result, _ in
        guard var state = result as? [String: Any] else { return }
        state["pid"] = getpid()
        state["front"] = app.isActive && window.isKeyWindow
        state["clipboardChanges"] = NSPasteboard.general.changeCount
        if let data = try? JSONSerialization.data(withJSONObject: state) {
            try? data.write(to: output, options: .atomic)
        }
    }
}
let end = Timer.scheduledTimer(withTimeInterval: 90, repeats: false) { _ in app.terminate(nil) }
app.run()
