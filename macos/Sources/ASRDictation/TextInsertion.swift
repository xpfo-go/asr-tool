import AppKit
import ApplicationServices
import DictationCore

final class TextInsertion {
    private var element: AXUIElement?
    private var anchor: InsertionAnchor?
    private var lastText = ""
    private var desiredText = ""
    private var keyboardInput = false
    private var transaction = UUID()
    private(set) var isUpdating = false
    private(set) var completedUpdates = 0
    var onSettled: (() -> Void)?
    var isAttached: Bool { element != nil }
    var hasInserted: Bool { !lastText.isEmpty }
    private(set) var destination = "悬浮听写"
    private(set) var detached = false
    private(set) var detachReason = ""
    private func value(_ item: AXUIElement, _ attribute: String) -> CFTypeRef? {
        var result: CFTypeRef?
        guard AXUIElementCopyAttributeValue(item, attribute as CFString, &result) == .success else { return nil }
        return result
    }
    private func isTextInput(_ item: AXUIElement) -> Bool {
        guard [kAXTextAreaRole, kAXTextFieldRole, kAXComboBoxRole].contains(value(item, kAXRoleAttribute) as? String ?? ""),
            value(item, kAXSubroleAttribute) as? String != kAXSecureTextFieldSubrole &&
            value(item, kAXEnabledAttribute) as? Bool != false else { return false }
        var writable = DarwinBoolean(false)
        return AXUIElementIsAttributeSettable(item, kAXSelectedTextAttribute as CFString, &writable) == .success && writable.boolValue
    }
    private func textInput(in focused: AXUIElement) -> AXUIElement? {
        if isTextInput(focused) { return focused }
        guard [kAXGroupRole, kAXScrollAreaRole].contains(value(focused, kAXRoleAttribute) as? String ?? "") else { return nil }
        // Some apps focus a composer container instead of its editable child.
        var pending: [(AXUIElement, Int)] = [(focused, 0)]
        var visited: [AXUIElement] = []
        var candidates: [AXUIElement] = []
        while !pending.isEmpty, visited.count < 64 {
            let (item, depth) = pending.removeFirst()
            guard !visited.contains(where: { CFEqual($0, item) }) else { continue }
            visited.append(item)
            guard value(item, "AXHidden") as? Bool != true, value(item, kAXEnabledAttribute) as? Bool != false else { continue }
            if value(item, kAXSubroleAttribute) as? String == kAXSecureTextFieldSubrole { return nil }
            if isTextInput(item) {
                candidates.append(item)
                continue
            }
            if depth < 4 {
                pending += (value(item, kAXChildrenAttribute) as? [AXUIElement] ?? []).prefix(64).map { ($0, depth + 1) }
            }
        }
        let active = candidates.filter { value($0, kAXFocusedAttribute) as? Bool == true }
        if active.count == 1 { return active[0] }
        return candidates.count == 1 ? candidates[0] : nil
    }
    private func focused() -> AXUIElement? {
        let system = AXUIElementCreateSystemWide()
        let application: AXUIElement?
        if let current = value(system, kAXFocusedApplicationAttribute), CFGetTypeID(current) == AXUIElementGetTypeID() {
            application = (current as! AXUIElement)
        } else {
            application = NSWorkspace.shared.frontmostApplication.map { AXUIElementCreateApplication($0.processIdentifier) }
        }
        for source in [application, system].compactMap({ $0 }) {
            if let result = value(source, kAXFocusedUIElementAttribute), CFGetTypeID(result) == AXUIElementGetTypeID() {
                if let input = textInput(in: result as! AXUIElement) { return input }
            }
        }
        return nil
    }
    private func selection(_ item: AXUIElement) -> NSRange? {
        guard let result = value(item, kAXSelectedTextRangeAttribute),
              CFGetTypeID(result) == AXValueGetTypeID() else { return nil }
        var range = CFRange()
        guard AXValueGetValue(result as! AXValue, .cfRange, &range), range.location >= 0, range.length >= 0 else { return nil }
        return NSRange(location: range.location, length: range.length)
    }
    private func isWebInput(_ item: AXUIElement) -> Bool {
        var current = item
        for _ in 0..<32 {
            if value(current, kAXRoleAttribute) as? String == "AXWebArea" { return true }
            guard let parent = value(current, kAXParentAttribute), CFGetTypeID(parent) == AXUIElementGetTypeID() else { return false }
            current = parent as! AXUIElement
        }
        return false
    }
    private func select(_ range: NSRange, in item: AXUIElement) -> Bool {
        var range = CFRange(location: range.location, length: range.length)
        guard let target = AXValueCreate(.cfRange, &range) else { return false }
        return AXUIElementSetAttributeValue(item, kAXSelectedTextRangeAttribute as CFString, target) == .success
    }
    private func documentValue(_ item: AXUIElement) -> String? {
        guard let text = value(item, kAXValueAttribute) as? String else { return nil }
        let selected = selection(item)
        let placeholder = keyboardInput && selected == NSRange(location: 0, length: 0)
            ? placeholderText(in: item) : nil
        return Self.documentValue(text, webInput: keyboardInput, selection: selected, placeholder: placeholder)
    }
    private func placeholderText(in item: AXUIElement) -> String? {
        // Some web editors include a placeholder decoration in AXValue. Require
        // that subtree, not a matching label, so real text is never discarded.
        var pending = (value(item, kAXChildrenAttribute) as? [AXUIElement] ?? []).map { ($0, 0, false) }
        var visited: [AXUIElement] = []
        var text = ""
        while !pending.isEmpty, visited.count < 64 {
            let (child, depth, inherited) = pending.removeFirst()
            guard !visited.contains(where: { CFEqual($0, child) }), depth < 6 else { return nil }
            visited.append(child)
            let placeholder = inherited || (value(child, "AXDOMClassList") as? [String] ?? []).contains("placeholder")
            if value(child, kAXRoleAttribute) as? String == kAXStaticTextRole {
                let content = value(child, kAXValueAttribute) as? String ?? ""
                if !placeholder && !content.isEmpty { return nil }
                if placeholder { text += content }
            }
            pending += (value(child, kAXChildrenAttribute) as? [AXUIElement] ?? []).map { ($0, depth + 1, placeholder) }
        }
        return pending.isEmpty && !text.isEmpty ? text : nil
    }
    static func documentValue(_ text: String, webInput: Bool, selection: NSRange?, placeholder: String? = nil) -> String {
        guard webInput, selection == NSRange(location: 0, length: 0) else { return text }
        // Empty paragraphs expose <br>; decorated editors also expose their hint.
        if text == "\n" { return "" }
        if let placeholder, !placeholder.isEmpty, text == placeholder || text == placeholder + "\n" { return "" }
        return text
    }
    func begin(expectedPID: pid_t? = nil) {
        transaction = UUID(); isUpdating = false
        completedUpdates = 0
        element = nil; anchor = nil; lastText = ""; desiredText = ""; detached = false; detachReason = ""; destination = "悬浮听写"
        guard AXIsProcessTrusted() else { detachReason = "accessibility_denied"; return }
        guard let item = focused() else { detachReason = "no_focused_input"; return }
        let role = value(item, kAXRoleAttribute) as? String
        guard [kAXTextAreaRole, kAXTextFieldRole, kAXComboBoxRole].contains(role ?? ""),
              value(item, kAXSubroleAttribute) as? String != kAXSecureTextFieldSubrole else { detachReason = "not_text_input"; return }
        var pid: pid_t = 0
        AXUIElementGetPid(item, &pid)
        guard pid != getpid(), expectedPID == nil || expectedPID == pid else { detachReason = "unexpected_application"; return }
        keyboardInput = isWebInput(item)
        var settable = DarwinBoolean(false)
        guard AXUIElementIsAttributeSettable(item, kAXSelectedTextAttribute as CFString, &settable) == .success,
              settable.boolValue, let text = documentValue(item),
              let range = selection(item), let captured = InsertionAnchor(value: text, selection: range) else { detachReason = "input_not_writable"; return }
        element = item
        anchor = captured
        destination = "输入到 " + (NSRunningApplication(processIdentifier: pid)?.localizedName ?? "当前应用")
    }
    func detach(reason: String = "") {
        if element != nil { destination = "已转为悬浮听写"; detached = true; detachReason = reason }
        element = nil; anchor = nil
        transaction = UUID()
        let wasUpdating = isUpdating
        isUpdating = false
        if wasUpdating { DispatchQueue.main.async { [weak self] in self?.onSettled?() } }
    }
    func checkFocus() {
        guard let item = element else { return }
        if let current = focused(), CFEqual(current, item) { return }
        detach(reason: "focus_changed")
    }
    func update(_ text: String) {
        desiredText = keyboardInput ? DictationKeyboard.inlineText(text) : text
        guard desiredText != lastText, !isUpdating, let item = element, var captured = anchor else { return }
        let text = desiredText
        guard let current = focused(), CFEqual(current, item) else { detach(reason: "focus_changed"); return }
        guard let value = documentValue(item),
              let selected = selection(item) else { detach(reason: "input_unavailable"); return }
        guard let replace = captured.replacement(current: value, selection: selected, text: text) else {
            detach(reason: value == captured.expectedValue ? "caret_changed" : "document_changed"); return
        }
        guard select(replace, in: item) else { detach(reason: "selection_failed"); return }
        isUpdating = true
        transaction = UUID()
        let token = transaction
        // Web editors apply AX selections asynchronously and may ignore AXSelectedText.
        waitForSelection(replace, value: value, item: item, token: token, deadline: Date().addingTimeInterval(0.6)) { [weak self] in
            guard let self else { return }
            if self.keyboardInput {
                var pid: pid_t = 0
                guard AXUIElementGetPid(item, &pid) == .success else { self.detach(reason: "input_unavailable"); return }
                DictationKeyboard.replaceSelection(with: text, in: pid)
            } else if AXUIElementSetAttributeValue(item, kAXSelectedTextAttribute as CFString, text as CFString) != .success {
                _ = self.select(selected, in: item)
                self.detach(reason: "replacement_failed"); return
            }
            self.waitForReplacement(captured, text: text, item: item, token: token, deadline: Date().addingTimeInterval(0.8))
        }
    }
    private func waitForSelection(_ range: NSRange, value expected: String, item: AXUIElement, token: UUID,
                                  deadline: Date, completion: @escaping () -> Void) {
        guard transaction == token, element != nil else { return }
        guard let current = focused(), CFEqual(current, item) else { detach(reason: "focus_changed"); return }
        guard documentValue(item) == expected else { detach(reason: "document_changed"); return }
        if selection(item) == range { completion(); return }
        guard Date() < deadline else { detach(reason: "selection_failed"); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.02) { [weak self] in
            self?.waitForSelection(range, value: expected, item: item, token: token, deadline: deadline, completion: completion)
        }
    }
    private func waitForReplacement(_ captured: InsertionAnchor, text: String, item: AXUIElement, token: UUID, deadline: Date) {
        guard transaction == token, element != nil else { return }
        guard let current = focused(), CFEqual(current, item) else { detach(reason: "focus_changed"); return }
        if documentValue(item) == captured.expectedValue {
            guard select(captured.expectedSelection, in: item) else { detach(reason: "selection_failed"); return }
            waitForSelection(captured.expectedSelection, value: captured.expectedValue, item: item, token: token,
                             deadline: Date().addingTimeInterval(0.6)) { [weak self] in
                guard let self else { return }
                self.anchor = captured
                self.lastText = text
                self.completedUpdates += 1
                self.isUpdating = false
                if self.desiredText != text { self.update(self.desiredText) }
                else { self.onSettled?() }
            }
            return
        }
        guard Date() < deadline else { detach(reason: "verification_failed"); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.02) { [weak self] in
            self?.waitForReplacement(captured, text: text, item: item, token: token, deadline: deadline)
        }
    }
}
