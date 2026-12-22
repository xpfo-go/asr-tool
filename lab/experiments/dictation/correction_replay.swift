import Foundation
import CorrectionAdapters
import DictationCore

// Run each final independently with the same preceding ASR context in every arm.
// Use the app's guards and deadline, without microphone or input field timing.
@main
struct CorrectionReplay {
    static func main() async throws {
        let configuration = try CorrectionConfiguration.local()
        let cleanup = DictationCleanup(hotwords: [])
        let client = CorrectionClient()
        var history: [String] = []
        while let line = readLine() {
            let event = try JSONDecoder().decode(ASREvent.self, from: Data(line.utf8))
            if event.type == "run_start" { history.removeAll() }
            guard event.type == "final" else { continue }
            var transcript = Transcript()
            guard let task = transcript.receive(event, correctionEnabled: true) else {
                if event.text?.trimmingCharacters(in: .whitespacesAndNewlines) == "" { continue }
                throw CorrectionError.invalidResponse
            }
            let local = cleanup.apply(to: task.text)
            if local != task.text { transcript.correct(task, with: local, cleanup: true) }
            let builtin = transcript.text
            let start = DispatchTime.now().uptimeNanoseconds
            var status = "off"
            if let config = configuration {
                do {
                    let output = try await client.correct(text: local, context: history, terms: "", configuration: config)
                    let candidate = cleanup.apply(to: output)
                    let accepted = transcript.correct(task, with: candidate, cleanup: true)
                    status = accepted ? (transcript.text == builtin ? "unchanged" : "changed") : "rejected"
                } catch let error as URLError where error.code == .timedOut {
                    status = "timeout"
                } catch {
                    status = "failed"
                    FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
                }
            }
            history = Array((history + [task.text]).suffix(3))
            let row: [String: Any] = ["engine": configuration?.engine?.rawValue ?? "off",
                "model": configuration?.model ?? "", "raw": task.text, "builtin": builtin, "delivered": transcript.text,
                "status": status, "id": task.id, "seconds": Double(DispatchTime.now().uptimeNanoseconds - start) / 1e9]
            try FileHandle.standardOutput.write(contentsOf: JSONSerialization.data(withJSONObject: row) + Data([10]))
        }
    }
}
