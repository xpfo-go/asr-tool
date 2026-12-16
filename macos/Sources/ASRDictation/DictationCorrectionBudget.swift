struct DictationCorrectionBudget {
    private var deadline: ContinuousClock.Instant?

    mutating func begin(at stop: ContinuousClock.Instant) -> ContinuousClock.Instant? {
        guard deadline == nil else { return nil }
        let expiry = stop.advanced(by: .milliseconds(1800))
        deadline = expiry
        return expiry
    }

    func allowsCorrection(at time: ContinuousClock.Instant) -> Bool {
        deadline.map { time < $0 } ?? true
    }
}
