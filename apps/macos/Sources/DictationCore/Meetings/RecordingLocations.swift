import Foundation

/// An explicit choice is a location hint. Playback still checks the entire recording.
public struct RecordingLocations {
    private var choices: [String: URL] = [:]

    public init() {}

    public subscript(digest: String) -> URL? { choices[digest] }

    public mutating func rememberVerified(_ url: URL, for digest: String) {
        choices[digest] = url
    }

    public mutating func invalidate(_ url: URL, for digest: String) {
        // A late failure from another window must not forget a newer choice.
        if choices[digest] == url { choices[digest] = nil }
    }

    public mutating func close(_ digest: String, remaining: [String]) {
        if !remaining.contains(digest) { choices[digest] = nil }
    }
}
