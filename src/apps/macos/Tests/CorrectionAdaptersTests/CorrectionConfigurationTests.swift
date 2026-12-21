import XCTest
@testable import CorrectionAdapters

final class CorrectionConfigurationTests: XCTestCase {
    func testCodexTOMLAndAuthImport() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let config = #"""
        model_provider = "wrong"
        profile = "work"
        [profiles.work]
        model_provider = "gateway"
        [model_providers.gateway]
        base_url = 'https://example.test/v1/'
        wire_api = "responses"
        # A real TOML parser must handle quoted keys and unrelated multiline values.
        [unrelated]
        "a.b" = """multiline
        value"""
        """#
        try config.write(to: root.appendingPathComponent("config.toml"), atomically: true, encoding: .utf8)
        try Data(#"{"OPENAI_API_KEY":"synthetic-test-key"}"#.utf8).write(to: root.appendingPathComponent("auth.json"))
        let loaded = try CodexConfiguration.load(root: root, environment: [:])
        XCTAssertEqual(loaded.endpoint.absoluteString, "https://example.test/v1/responses")
        XCTAssertEqual(loaded.apiKey, "synthetic-test-key")
        XCTAssertEqual(loaded.model, "gpt-5.6-luna")
        try Data(#"{"tokens":{"access_token":"not-an-api-key"}}"#.utf8).write(to: root.appendingPathComponent("auth.json"))
        XCTAssertThrowsError(try CodexConfiguration.load(root: root, environment: [:]))
    }
    func testEndpointValidation() throws {
        XCTAssertThrowsError(try CorrectionConfiguration(baseURL: "http://example.test/v1", apiKey: "test"))
        XCTAssertThrowsError(try CorrectionConfiguration(baseURL: "https://example.test/v1?key=secret", apiKey: "test"))
        XCTAssertThrowsError(try CorrectionConfiguration(baseURL: "https://user:password@example.test", apiKey: "test"))
        XCTAssertThrowsError(try CorrectionConfiguration(baseURL: "https://example.test", apiKey: "test\nheader"))
        XCTAssertEqual(try CorrectionConfiguration(baseURL: "http://127.0.0.1:8080/v1", apiKey: "test", responsesAPI: false).endpoint.path, "/v1/chat/completions")
    }
    func testResponsesSSERequiresCompletedOutput() throws {
        let stream = #"data: {"type":"response.output_text.delta","delta":"partial"}"# + "\n\n" +
            #"data: {"type":"response.completed","response":{"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"完成。"}]}]}}"# + "\n\n"
        XCTAssertEqual(try CorrectionClient.decode(Data(stream.utf8)), "完成。")
        XCTAssertThrowsError(try CorrectionClient.decode(Data(#"data: {"type":"response.output_text.delta","delta":"partial"}"#.utf8)))
        XCTAssertThrowsError(try CorrectionClient.decode(Data(#"{"status":"incomplete","output_text":"截断"}"#.utf8)))
        XCTAssertEqual(try CorrectionClient.decode(Data(#"{"choices":[{"message":{"content":"你好。"}}]}"#.utf8)), "你好。")
        XCTAssertEqual(try CorrectionClient.decode(Data(#"{"choices":[{"finish_reason":"stop","message":{"content":"你好。"}}]}"#.utf8)), "你好。")
        for reason in ["length", "content_filter", "tool_calls"] {
            let data = try JSONSerialization.data(withJSONObject: ["choices": [["finish_reason": reason,
                "message": ["content": "截断的文字"]]]])
            XCTAssertThrowsError(try CorrectionClient.decode(data))
        }
    }
}
