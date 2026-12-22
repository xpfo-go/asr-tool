import AppKit
import CorrectionAdapters
import IOKit.hidsystem

enum HoldKey: UInt16, CaseIterable {
    case rightOption = 61, leftOption = 58, rightControl = 62, leftControl = 59, rightShift = 60, leftShift = 56

    var title: String {
        switch self {
        case .rightOption: return "右 Option"
        case .leftOption: return "左 Option"
        case .rightControl: return "右 Control"
        case .leftControl: return "左 Control"
        case .rightShift: return "右 Shift"
        case .leftShift: return "左 Shift"
        }
    }
    var mask: UInt {
        switch self {
        case .rightOption: return UInt(NX_DEVICERALTKEYMASK)
        case .leftOption: return UInt(NX_DEVICELALTKEYMASK)
        case .rightControl: return UInt(NX_DEVICERCTLKEYMASK)
        case .leftControl: return UInt(NX_DEVICELCTLKEYMASK)
        case .rightShift: return UInt(NX_DEVICERSHIFTKEYMASK)
        case .leftShift: return UInt(NX_DEVICELSHIFTKEYMASK)
        }
    }

    func pressed(_ flags: NSEvent.ModifierFlags) -> Bool { flags.rawValue & mask != 0 }

    func alone(_ flags: NSEvent.ModifierFlags) -> Bool {
        var others: NSEvent.ModifierFlags = [.command, .control, .option, .shift, .function]
        switch self {
        case .rightOption, .leftOption: others.remove(.option)
        case .rightControl, .leftControl: others.remove(.control)
        case .rightShift, .leftShift: others.remove(.shift)
        }
        return flags.intersection(others).isEmpty && !Self.allCases.contains { $0 != self && $0.pressed(flags) }
    }
}

struct Hotwords: Equatable {
    let words: [String]
    var prompt: String { words.joined(separator: "\n") }
    var error: String? {
        if prompt.utf8.count > 4096 { return "热词过长，请缩短至 4096 字节以内" }
        if words.contains(where: { $0.rangeOfCharacter(from: .controlCharacters) != nil }) {
            return "请移除不可见的控制字符"
        }
        return nil
    }
    init(_ text: String) {
        var seen = Set<String>()
        words = text.components(separatedBy: CharacterSet.newlines.union(CharacterSet(charactersIn: ",;，；、")))
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty && seen.insert($0.lowercased()).inserted }
    }
}

struct DictationPreferences {
    let storage: AppPreferences
    var key: HoldKey {
        get { storage.string(forKey: "holdKey").flatMap(UInt16.init).flatMap(HoldKey.init) ?? .rightOption }
        nonmutating set { storage.set(String(newValue.rawValue), forKey: "holdKey") }
    }
    var words: Hotwords { Hotwords(storage.string(forKey: "terminology") ?? "") }
    func save(_ hotwords: Hotwords) -> Bool {
        guard hotwords.error == nil else { return false }
        storage.set(hotwords.prompt, forKey: "terminology")
        return true
    }
    var mode: DictationMode {
        get {
            switch storage.string(forKey: "dictationLanguage") {
            case "zh": return .bilingual
            case "en": return .english
            default: return .whisper
            }
        }
        nonmutating set {
            storage.set(newValue == .english ? "en" : newValue == .bilingual ? "zh" : "auto",
                        forKey: "dictationLanguage")
        }
    }
    var correction: CorrectionConfiguration? {
        // Never inherit an old cloud selection from a previous installation.
        try? CorrectionConfiguration.local()
    }
}

extension DictationMode {
    var title: String {
        switch self {
        case .whisper: return "自动识别"
        case .english: return "英语"
        case .bilingual: return "中文与混说"
        case .xAsr: return "X-ASR"
        }
    }
}
