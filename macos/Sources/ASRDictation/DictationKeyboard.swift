import AppKit

enum DictationKeyboard {
    static let eventMarker: Int64 = 0x41535244494354
    static func isOwnEvent(_ event: NSEvent) -> Bool {
        event.cgEvent?.getIntegerValueField(.eventSourceUserData) == eventMarker
    }
    static func inlineText(_ text: String) -> String {
        text.replacingOccurrences(of: "\r\n", with: "\n")
            .replacingOccurrences(of: "\r", with: "\n")
            .replacingOccurrences(of: "\n", with: " ")
            .replacingOccurrences(of: "\t", with: " ")
    }
    static func events(for text: String) -> [CGEvent] {
        var chunks: [String] = []
        var chunk = ""
        for character in inlineText(text) {
            let next = String(character)
            if !chunk.isEmpty, chunk.utf16.count + next.utf16.count > 20 {
                chunks.append(chunk); chunk = ""
            }
            chunk += next
        }
        if !chunk.isEmpty { chunks.append(chunk) }
        if chunks.isEmpty { chunks = [""] }
        let source = CGEventSource(stateID: .privateState)
        return chunks.flatMap { chunk -> [CGEvent] in
            [true, false].compactMap { down in
                guard let event = CGEvent(keyboardEventSource: source, virtualKey: chunk.isEmpty ? 51 : 0, keyDown: down) else { return nil }
                event.flags = []
                event.setIntegerValueField(.eventSourceUserData, value: eventMarker)
                if !chunk.isEmpty {
                    let units = Array(chunk.utf16)
                    units.withUnsafeBufferPointer {
                        event.keyboardSetUnicodeString(stringLength: units.count, unicodeString: $0.baseAddress)
                    }
                }
                return event
            }
        }
    }
    static func replaceSelection(with text: String, in pid: pid_t) {
        for event in events(for: text) { event.postToPid(pid) }
    }
}
