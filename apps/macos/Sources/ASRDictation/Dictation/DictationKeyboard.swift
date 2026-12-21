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
    static func chunks(for text: String) -> [String] {
        var chunks: [String] = []
        var chunk = ""
        for character in inlineText(text) {
            let next = String(character)
            if !chunk.isEmpty, chunk.utf16.count + next.utf16.count > 20 {
                // WebKit can turn a trailing space next to the existing
                // suffix into a nonbreaking space until the next keypress.
                let spaces = chunk.reversed().prefix { $0 == " " }.count
                if spaces > 0, spaces < chunk.count, spaces + next.utf16.count <= 20 {
                    chunks.append(String(chunk.dropLast(spaces)))
                    chunk = String(chunk.suffix(spaces))
                } else {
                    chunks.append(chunk)
                    chunk = ""
                }
            }
            chunk += next
        }
        if !chunk.isEmpty { chunks.append(chunk) }
        return chunks.isEmpty ? [""] : chunks
    }
    static func events(for text: String) -> [CGEvent] {
        let chunks = chunks(for: text)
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
    static func sendChunk(_ text: String, to pid: pid_t) -> Bool {
        let pair = events(for: text)
        guard pair.count == 2, pair[0].type == .keyDown, pair[1].type == .keyUp else { return false }
        for event in pair { event.postToPid(pid) }
        return true
    }
}
