import AVFoundation
import CryptoKit
import DictationCore
import Foundation

enum MeetingPlaybackError: LocalizedError {
    case recordingChanged
    case intervalUnavailable
    case audioUnavailable
    case audioTrackUnavailable

    var errorDescription: String? {
        switch self {
        case .recordingChanged: return "原录音已变更，请重新转写。"
        case .intervalUnavailable: return "此段落没有可播放的原音区间。"
        case .audioUnavailable: return "无法播放原录音，请检查文件位置和格式。"
        case .audioTrackUnavailable: return "此文件的原音轨无法与转写时间对齐。"
        }
    }
}

struct MeetingRecording: Sendable {
    let url: URL
    private let sha256: String

    let audioStart: Double

    init(url: URL, sha256: String, audioStartMS: Int64? = nil) {
        self.audioStart = Double(audioStartMS ?? 0) / 1000
        self.url = url
        self.sha256 = sha256
    }

    static func capture(_ url: URL) async throws -> Self {
        let worker = Task.detached(priority: .utility) {
            let file = try FileHandle(forReadingFrom: url)
            defer { try? file.close() }
            var hash = SHA256()
            while let block = try file.read(upToCount: 1_048_576), !block.isEmpty {
                try Task.checkCancellation()
                hash.update(data: block)
            }
            let sha256 = hash.finalize().map { String(format: "%02x", $0) }.joined()
            return Self(url: url, sha256: sha256)
        }
        return try await withTaskCancellationHandler {
            try await worker.value
        } onCancel: {
            worker.cancel()
        }
    }

    func verify() async throws {
        let current = try await Self.capture(url)
        guard current.sha256 == sha256 else { throw MeetingPlaybackError.recordingChanged }
    }
}

@MainActor
final class MeetingPlayback {
    let player = AVPlayer()
    private var request = UUID()

    func play(_ paragraph: MeetingParagraph, from recording: MeetingRecording,
              includeContext: Bool = false) async throws {
        try await play(start: paragraph.start, end: paragraph.end, from: recording, includeContext: includeContext)
    }

    func play(start: Double, end: Double, from recording: MeetingRecording,
              includeContext: Bool = false) async throws {
        stop()
        let current = request
        guard start.isFinite, end.isFinite, start >= 0, end > start else {
            throw MeetingPlaybackError.intervalUnavailable
        }

        try await recording.verify()
        let asset = AVURLAsset(url: recording.url, options: [AVURLAssetPreferPreciseDurationAndTimingKey: true])
        let duration = try await asset.load(.duration).seconds
        guard duration.isFinite, start < duration, end <= duration + 0.001 else {
            throw MeetingPlaybackError.intervalUnavailable
        }
        let tracks = try await asset.loadTracks(withMediaType: .audio)
        guard tracks.count == 1, let track = tracks.first else {
            throw MeetingPlaybackError.audioTrackUnavailable
        }
        // AVFoundation includes a leading empty MP4 edit in timeRange.
        // Only a single contiguous media segment has a constant decoder offset.
        let media = try await track.load(.segments).filter { !$0.isEmpty }
        guard media.count == 1, let mapping = media.first?.timeMapping,
              abs(mapping.target.start.seconds - recording.audioStart) < 0.001,
              abs(mapping.target.duration.seconds - mapping.source.duration.seconds) < 0.001,
              start >= recording.audioStart, end <= mapping.target.end.seconds + 0.001 else {
            throw MeetingPlaybackError.audioTrackUnavailable
        }
        try Task.checkCancellation()
        guard current == request else { throw CancellationError() }

        let item = AVPlayerItem(asset: asset)
        let padding = includeContext ? 1.5 : 0
        item.forwardPlaybackEndTime = CMTime(seconds: min(end + padding, duration, mapping.target.end.seconds), preferredTimescale: 1_000)
        player.replaceCurrentItem(with: item)
        let position = CMTime(seconds: max(recording.audioStart, start - padding), preferredTimescale: 1_000)
        let positioned = await player.seek(to: position, toleranceBefore: .zero, toleranceAfter: .zero)
        guard current == request else { throw CancellationError() }
        if Task.isCancelled || !positioned { stop() }
        try Task.checkCancellation()
        guard positioned else { throw MeetingPlaybackError.audioUnavailable }
        player.play()
    }

    func stop() {
        request = UUID()
        player.pause()
        player.replaceCurrentItem(with: nil)
    }
}
