import Foundation

public enum ShortcutAction { case start, stop, none }
public struct ShortcutGesture {
    private var pressedAt: TimeInterval?
    private var recordingAtPress = false
    private var held = false
    private var chord = false
    public init() {}
    public mutating func press(at time: TimeInterval, recording: Bool) {
        guard pressedAt == nil else { return }
        pressedAt = time
        recordingAtPress = recording
        held = false
        chord = false
    }
    public mutating func otherKey() -> ShortcutAction {
        chord = true
        let stop = held
        held = false
        return stop ? .stop : .none
    }
    public mutating func tick(at time: TimeInterval) -> ShortcutAction {
        guard let start = pressedAt, time - start >= 0.15, !held,
              !chord, !recordingAtPress else { return .none }
        held = true
        return .start
    }
    public mutating func release() -> ShortcutAction {
        guard pressedAt != nil else { return .none }
        pressedAt = nil
        if chord { return .none }
        return held || recordingAtPress ? .stop : .none
    }
}
