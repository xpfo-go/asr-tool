import Foundation
import TOMLDecoder

public enum ConfigurationError: LocalizedError {
    case unavailable, credentials, endpoint, localEngine
    public var errorDescription: String? {
        switch self {
        case .unavailable: return "未找到可用的 Codex 服务配置"
        case .credentials: return "Codex 未配置 API Key，继续使用本地识别"
        case .localEngine: return "请检查本地纠错引擎名称和端口"
        case .endpoint: return "Codex 服务地址需要 HTTPS"
        }
    }
}

public struct CorrectionConfiguration {
    public let engine: LocalCorrectionEngine?
    public let endpoint: URL
    public let apiKey: String?
    public let model: String
    public let responsesAPI: Bool
    public init(baseURL: String, apiKey: String, model: String = "gpt-5.6-luna", responsesAPI: Bool = true) throws {
        guard var url = URLComponents(string: baseURL), let host = url.host,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              url.scheme == "https" || (url.scheme == "http" && ["127.0.0.1", "localhost", "::1"].contains(host))
        else { throw ConfigurationError.endpoint }
        let suffix = responsesAPI ? "responses" : "chat/completions"
        var path = url.path
        while path.hasSuffix("/") { path.removeLast() }
        if !path.hasSuffix("/" + suffix) { path += "/" + suffix }
        url.path = path
        guard let endpoint = url.url else { throw ConfigurationError.endpoint }
        guard !apiKey.isEmpty, !apiKey.contains("\n"), !apiKey.contains("\r") else { throw ConfigurationError.credentials }
        engine = nil
        self.endpoint = endpoint
        self.apiKey = apiKey
        self.model = model.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "gpt-5.6-luna" : model
        self.responsesAPI = responsesAPI
    }

    public static let localModel = "gemma3:4b"
    public var isLocal: Bool { apiKey == nil }

    init(engine: LocalCorrectionEngine, port: UInt16, model: String) {
        self.engine = engine
        endpoint = URL(string: "http://127.0.0.1:\(port)/v1/chat/completions")!
        apiKey = nil
        let selectedModel = model.trimmingCharacters(in: .whitespacesAndNewlines)
        self.model = selectedModel.isEmpty ? engine.model : selectedModel
        responsesAPI = false
    }
}

public enum CorrectionMode: String, CaseIterable {
    case off, local, codex

    public func configuration(ollamaPort: UInt16 = 11434,
                              localModel: String = CorrectionConfiguration.localModel,
                              codex: () throws -> CorrectionConfiguration) rethrows -> CorrectionConfiguration? {
        switch self {
        case .off: return nil
        case .local: return CorrectionConfiguration(engine: .ollama, port: ollamaPort, model: localModel)
        case .codex: return try codex()
        }
    }
}

public enum CodexConfiguration {
    private struct Provider: Decodable {
        let base_url: String?
        let env_key: String?
        let wire_api: String?
    }
    private struct Profile: Decodable { let model_provider: String? }
    private struct Config: Decodable {
        let model_provider: String?
        let model_providers: [String: Provider]?
        let profile: String?
        let profiles: [String: Profile]?
    }
    private struct Auth: Decodable { let OPENAI_API_KEY: String? }
    public static func load(root: URL? = nil, environment: [String: String] = ProcessInfo.processInfo.environment,
                            model: String = "gpt-5.6-luna") throws -> CorrectionConfiguration {
        let directory = root ?? environment["CODEX_HOME"].map { URL(fileURLWithPath: $0) }
            ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".codex")
        let path = directory.appendingPathComponent("config.toml")
        guard let content = try? String(contentsOf: path, encoding: .utf8), content.utf8.count < 1_048_576,
              let config = try? TOMLDecoder().decode(Config.self, from: content) else { throw ConfigurationError.unavailable }
        let providerName = config.profile.flatMap { config.profiles?[$0]?.model_provider }
            ?? config.model_provider ?? "openai"
        let provider = config.model_providers?[providerName]
        guard provider != nil || providerName == "openai" else { throw ConfigurationError.unavailable }
        let auth = (try? Data(contentsOf: directory.appendingPathComponent("auth.json")))
            .flatMap { try? JSONDecoder().decode(Auth.self, from: $0) }
        let key: String?
        if let variable = provider?.env_key { key = environment[variable] }
        else { key = auth?.OPENAI_API_KEY ?? environment["OPENAI_API_KEY"] }
        // ChatGPT session tokens are not generic API keys and are never repurposed.
        guard let key, !key.isEmpty else { throw ConfigurationError.credentials }
        return try CorrectionConfiguration(baseURL: provider?.base_url ?? "https://api.openai.com/v1",
            apiKey: key, model: model, responsesAPI: provider?.wire_api != "chat")
    }
}
