import Foundation

/// An explicitly selected, user-managed server. Never discover services by
/// sending a transcript to a sequence of ports.
public enum LocalCorrectionEngine: String, CaseIterable {
    case ollama
    case llamaCpp = "llama.cpp"
    case mlxLM = "mlx-lm"

    var port: UInt16 {
        switch self {
        case .ollama: return 11434
        case .llamaCpp: return 8080
        case .mlxLM: return 8080
        }
    }

    var model: String {
        switch self {
        case .ollama: return CorrectionConfiguration.localModel
        case .llamaCpp: return "local"
        case .mlxLM: return "default_model"
        }
    }
}

extension CorrectionConfiguration {
    public static func local(environment: [String: String] = ProcessInfo.processInfo.environment,
                             savedOllamaModel: String? = nil) throws -> Self? {
        let name = environment["ASR_LOCAL_CORRECTION_ENGINE"] ?? "ollama"
        if name == "off" { return nil }
        guard let engine = LocalCorrectionEngine(rawValue: name) else { throw ConfigurationError.localEngine }
        var port = engine.port
        if let value = environment["ASR_LOCAL_CORRECTION_PORT"] {
            guard let number = UInt16(value), number > 0 else { throw ConfigurationError.localEngine }
            port = number
        }
        let model = environment["ASR_LOCAL_CORRECTION_MODEL"] ?? (engine == .ollama ? savedOllamaModel : nil)
        return Self(engine: engine, port: port, model: model ?? engine.model)
    }
}
