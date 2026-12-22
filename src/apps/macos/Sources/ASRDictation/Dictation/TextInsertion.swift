import AppKit
import Carbon.HIToolbox
import ApplicationServices
import DictationCore

final class TextInsertion {
    var secureInput: Bool { IsSecureEventInputEnabled() }
    private var secureFocus = false
    private var originalPID: pid_t?
    private var confirmedFocus = false
    private var unsupportedFocus = false
    var canAutoCopy: Bool {
        guard Self.permitsAutoCopy(reason: detachReason, detached: detached),
              let originalPID, NSWorkspace.shared.frontmostApplication?.processIdentifier == originalPID,
              AXIsProcessTrusted(), !secureInput, focused() == nil else { return false }
        return confirmedFocus && !secureFocus && !unsupportedFocus
    }
    static func permitsAutoCopy(reason: String, detached: Bool) -> Bool {
        !detached && reason == "no_focused_input"
    }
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
        if value(focused, kAXSubroleAttribute) as? String == kAXSecureTextFieldSubrole {
            secureFocus = true
            return nil
        }
        if isTextInput(focused) { return focused }
        if [kAXTextAreaRole, kAXTextFieldRole, kAXComboBoxRole].contains(value(focused, kAXRoleAttribute) as? String ?? "") {
            unsupportedFocus = true
        }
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
            if value(item, kAXSubroleAttribute) as? String == kAXSecureTextFieldSubrole { secureFocus = true; return nil }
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
        if candidates.count > 1 { unsupportedFocus = true }
        return candidates.count == 1 ? candidates[0] : nil
    }
    private func focused() -> AXUIElement? {
        confirmedFocus = false
        if secureInput { secureFocus = true; return nil }
        let system = AXUIElementCreateSystemWide()
        let application: AXUIElement?
        if let current = value(system, kAXFocusedApplicationAttribute), CFGetTypeID(current) == AXUIElementGetTypeID() {
            application = (current as! AXUIElement)
        } else {
            application = NSWorkspace.shared.frontmostApplication.map { AXUIElementCreateApplication($0.processIdentifier) }
        }
        for source in [application, system].compactMap({ $0 }) {
            if let result = value(source, kAXFocusedUIElementAttribute), CFGetTypeID(result) == AXUIElementGetTypeID() {
                let item = result as! AXUIElement
                if value(item, kAXRoleAttribute) != nil { confirmedFocus = true }
                if let input = textInput(in: item) { return input }
                if secureFocus || unsupportedFocus { return nil }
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
        originalPID = NSWorkspace.shared.frontmostApplication?.processIdentifier
        secureFocus = false
        unsupportedFocus = false
        guard !secureInput else { detachReason = "secure_input"; return }
        guard AXIsProcessTrusted() else { detachReason = "accessibility_denied"; return }
        guard let item = focused() else {
            if secureFocus { detachReason = "secure_input" }
            else if unsupportedFocus { detachReason = "input_not_writable" }
            else { detachReason = confirmedFocus ? "no_focused_input" : "input_unavailable" }
            return
        }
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
        if reason == "secure_input" { detachReason = reason }
        if element != nil { destination = "已转为悬浮听写"; detached = true; detachReason = reason }
        element = nil; anchor = nil
        transaction = UUID()
        let wasUpdating = isUpdating
        isUpdating = false
        if wasUpdating { DispatchQueue.main.async { [weak self] in self?.onSettled?() } }
    }
    var caretFrame: NSRect? {
        guard let item = element, let selection = selection(item),
              let range = selectionValue(selection) else { return nil }
        var value: CFTypeRef?
        guard AXUIElementCopyParameterizedAttributeValue(item, kAXBoundsForRangeParameterizedAttribute as CFString,
            range, &value) == .success, let value, CFGetTypeID(value) == AXValueGetTypeID() else { return nil }
        var rect = CGRect.zero
        guard AXValueGetValue(value as! AXValue, .cgRect, &rect), rect.height > 0,
              let screen = NSScreen.screens.first else { return nil }
        rect.origin.y = screen.frame.maxY - rect.maxY
        return rect
    }
    private func selectionValue(_ selection: NSRange) -> AXValue? {
        var range = CFRange(location: NSMaxRange(selection), length: 0)
        return AXValueCreate(.cfRange, &range)
    }
    func checkFocus() {
        guard let item = element else {
            if detachReason == "no_focused_input" { detachReason = "focus_changed" }
            return
        }
        if let current = focused(), CFEqual(current, item) { return }
        detach(reason: "focus_changed")
    }
    enum SelectionState { case reached, previous, changed }

    // AX writes can settle asynchronously. Only the selection we started
    // from and the requested destination belong to this transaction.
    static func selectionState(_ current: NSRange?, from previous: NSRange, to target: NSRange) -> SelectionState {
        if current == target { return .reached }
        return current == previous ? .previous : .changed
    }

    func update(_ text: String) {
        desiredText = keyboardInput ? DictationKeyboard.inlineText(text) : text
        guard !desiredText.utf8.elementsEqual(lastText.utf8), !isUpdating, let item = element, var captured = anchor else { return }
        let text = desiredText
        guard let current = focused(), CFEqual(current, item) else { detach(reason: "focus_changed"); return }
        guard let value = documentValue(item),
              let selected = selection(item) else { detach(reason: "input_unavailable"); return }
        guard let edit = captured.incrementalReplacement(current: value, selection: selected, text: text) else {
            detach(reason: captured.matches(value) ? "caret_changed" : "document_changed"); return
        }
        guard selected == edit.range || select(edit.range, in: item) else { detach(reason: "selection_failed"); return }
        isUpdating = true
        transaction = UUID()
        let token = transaction
        // Web editors apply AX selections asynchronously and may ignore AXSelectedText.
        let editEnd = NSRange(location: edit.range.location + edit.text.utf16.count, length: 0)
        waitForSelection(edit.range, from: selected, value: value, item: item, token: token,
                         deadline: Date().addingTimeInterval(0.6)) { [weak self] in
            guard let self else { return }
            // An empty keyboard event sends Backspace. Only send it to delete a selection.
            let noChange = edit.range.length == 0 && edit.text.isEmpty
            if !noChange && self.keyboardInput {
                let chunks = DictationKeyboard.chunks(for: edit.text)
                self.sendWebText(chunks[...], replacing: edit.range, in: value, item: item, token: token) { [weak self] in
                    self?.waitForReplacement(captured, editEnd: editEnd, text: text, item: item, token: token,
                                             deadline: Date().addingTimeInterval(0.8))
                }
                return
            } else if !noChange, AXUIElementSetAttributeValue(
                item, kAXSelectedTextAttribute as CFString, edit.text as CFString) != .success {
                guard let focus = self.focused(), CFEqual(focus, item) else {
                    self.detach(reason: "focus_changed"); return
                }
                guard self.documentValue(item)?.utf8.elementsEqual(value.utf8) == true else {
                    self.detach(reason: "document_changed"); return
                }
                guard self.selection(item) == edit.range else { self.detach(reason: "caret_changed"); return }
                if edit.range != selected { _ = self.select(selected, in: item) }
                self.detach(reason: "replacement_failed"); return
            }
            self.waitForReplacement(captured, editEnd: editEnd, text: text, item: item, token: token,
                                    deadline: Date().addingTimeInterval(0.8))
        }
    }
    // Posting all chunks to a PID at once lets a page redirect queued text
    // into another field. Confirm each insertion before sending the next.
    private func sendWebText(_ chunks: ArraySlice<String>, replacing range: NSRange, in value: String,
                             item: AXUIElement, token: UUID, completion: @escaping () -> Void) {
        guard let chunk = chunks.first else { return }
        var pid: pid_t = 0
        guard AXUIElementGetPid(item, &pid) == .success, DictationKeyboard.sendChunk(chunk, to: pid) else {
            detach(reason: "input_unavailable"); return
        }
        guard chunks.count > 1 else { completion(); return }
        let next = (value as NSString).replacingCharacters(in: range, with: chunk)
        let caret = NSRange(location: range.location + chunk.utf16.count, length: 0)
        let deadline = Date().addingTimeInterval(0.8)
        DispatchQueue.main.async { [weak self] in
            self?.waitForWebChunk(next, caret: caret, item: item, token: token, deadline: deadline) { [weak self] in
                self?.sendWebText(chunks.dropFirst(), replacing: caret, in: next, item: item, token: token,
                                  completion: completion)
            }
        }
    }
    private func waitForWebChunk(_ expected: String, caret: NSRange, item: AXUIElement, token: UUID,
                                 deadline: Date, completion: @escaping () -> Void) {
        guard transaction == token, element != nil else { return }
        guard let current = focused(), CFEqual(current, item) else { detach(reason: "focus_changed"); return }
        if documentValue(item)?.utf8.elementsEqual(expected.utf8) == true {
            guard selection(item) == caret else { detach(reason: "caret_changed"); return }
            completion()
            return
        }
        guard Date() < deadline else { detach(reason: "document_changed"); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.02) { [weak self] in
            self?.waitForWebChunk(expected, caret: caret, item: item, token: token,
                                  deadline: deadline, completion: completion)
        }
    }
    private func waitForSelection(_ range: NSRange, from previous: NSRange, value expected: String,
                                  item: AXUIElement, token: UUID,
                                  deadline: Date, completion: @escaping () -> Void) {
        guard transaction == token, element != nil else { return }
        guard let current = focused(), CFEqual(current, item) else { detach(reason: "focus_changed"); return }
        guard documentValue(item)?.utf8.elementsEqual(expected.utf8) == true else { detach(reason: "document_changed"); return }
        switch Self.selectionState(selection(item), from: previous, to: range) {
        case .reached: completion(); return
        case .changed: detach(reason: "caret_changed"); return
        case .previous: break
        }
        guard Date() < deadline else { detach(reason: "selection_failed"); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.02) { [weak self] in
            self?.waitForSelection(range, from: previous, value: expected, item: item, token: token,
                                   deadline: deadline, completion: completion)
        }
    }
    private func waitForReplacement(_ captured: InsertionAnchor, editEnd: NSRange, text: String,
                                    item: AXUIElement, token: UUID, deadline: Date) {
        guard transaction == token, element != nil else { return }
        guard let current = focused(), CFEqual(current, item) else { detach(reason: "focus_changed"); return }
        let value = documentValue(item)
        if let value, captured.matches(value) {
            // A revision in an earlier paragraph leaves the native caret at
            // the end of the changed fragment. Never move a different caret.
            switch Self.selectionState(selection(item), from: editEnd, to: captured.expectedSelection) {
            case .reached: break
            case .previous:
                guard select(captured.expectedSelection, in: item) else { detach(reason: "selection_failed"); return }
            case .changed: detach(reason: "caret_changed"); return
            }
            waitForSelection(captured.expectedSelection, from: editEnd, value: captured.expectedValue,
                             item: item, token: token,
                             deadline: Date().addingTimeInterval(0.6)) { [weak self] in
                guard let self else { return }
                self.anchor = captured
                self.lastText = text
                self.completedUpdates += 1
                self.isUpdating = false
                if !self.desiredText.utf8.elementsEqual(text.utf8) { self.update(self.desiredText) }
                else { self.onSettled?() }
            }
            return
        }
        guard Date() < deadline else {
            let unchanged = value.map { anchor?.matches($0) == true } ?? false
            detach(reason: unchanged ? "verification_failed" : "document_changed")
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.02) { [weak self] in
            self?.waitForReplacement(captured, editEnd: editEnd, text: text, item: item, token: token, deadline: deadline)
        }
    }
}
