/// App event timestamps. A render request does not confirm a visible editor update.
struct DictationTiming {
    typealias Instant = ContinuousClock.Instant
    var startedAt: Instant?
    var firstRenderAt: Instant?
    var stopRequestedAt: Instant?
    var captureStoppedAt: Instant?

    var stopOrigin: Instant? { stopRequestedAt ?? captureStoppedAt }

    func milliseconds(at finish: Instant, stable: Bool = true) -> [String: Double] {
        var result = [String: Double]()
        func measure(_ key: String, _ start: Instant?, _ end: Instant?) {
            guard let start, let end, start <= end else { return }
            let elapsed = start.duration(to: end).components
            result[key] = Double(elapsed.seconds) * 1000 + Double(elapsed.attoseconds) / 1e15
        }
        measure("run_start_to_first_render_ms", startedAt, firstRenderAt)
        measure("stop_to_capture_ack_ms", stopRequestedAt, captureStoppedAt)
        if stable {
            measure("capture_ack_to_stable_ms", captureStoppedAt, finish)
            measure("stop_to_stable_ms", stopOrigin, finish)
        }
        return result
    }
}
