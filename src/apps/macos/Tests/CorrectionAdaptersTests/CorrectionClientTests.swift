import XCTest
@testable import CorrectionAdapters
@testable import DictationCore

private final class StubTransport: URLProtocol {
    static var respond: ((URLRequest) throws -> (Int, Data))?
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        do {
            let (status, data) = try Self.respond!(request)
            let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        } catch { client?.urlProtocol(self, didFailWithError: error) }
    }
    override func stopLoading() {}
}

final class CorrectionClientTests: XCTestCase {
    func testMeetingCorrectionCanBeDisabledAndFallsBackOnFailure() async throws {
        let digest = String(repeating: "a", count: 64)
        let source = """
        {"duration":3,"source":{"sha256":"\(digest)"},"speakers_available":true,"paragraphs":[
        {"id":0,"start_ms":100,"end_ms":800,"speaker":"speaker_1","overlap":false,"timing":"estimated","text":"明天开会"},
        {"id":1,"start_ms":1000,"end_ms":2200,"speaker":"speaker_2","overlap":true,"timing":"approximate","text":"不要付500元"}
        ]}
        """
        let original = try MeetingDocument(data: Data(source.utf8))
        var requests = 0
        let disabled = try await original.corrected(using: nil) { _ in requests += 1 }
        XCTAssertEqual(disabled.document.text, original.text)
        XCTAssertFalse(disabled.fallback)
        let rejected = try await original.corrected(using: { paragraphs in
            var edited = paragraphs
            edited[0].cleanupRejected = true
            edited[1].text += "。"
            return edited
        })
        XCTAssertTrue(rejected.fallback)
        XCTAssertEqual(rejected.document.paragraphs[0].text, "明天开会")
        XCTAssertEqual(rejected.document.paragraphs[1].originalText, "不要付500元")
        XCTAssertEqual(requests, 0)
        let failed = try await original.corrected(using: { _ in
            throw CorrectionError.invalidResponse
        })
        XCTAssertTrue(failed.fallback)
        XCTAssertEqual(failed.document.text, original.text)
        let revised = try await original.corrected(using: { paragraphs in
            var edited = paragraphs
            edited[0].text += "。"
            return edited
        })
        let archive = try revised.document.archiveData(correctionFallback: revised.fallback)
        let decoded = try MeetingDocument(data: archive)
        XCTAssertEqual(decoded.sourceSHA256, digest)
        XCTAssertEqual(decoded.paragraphs.map(\.speaker), ["speaker_1", "speaker_2"])
        XCTAssertEqual(decoded.paragraphs.map(\.end), [0.8, 2.2])
        XCTAssertEqual(decoded.paragraphs[0].text, "明天开会。")
        XCTAssertEqual(original.paragraphs[0].text, "明天开会")
        XCTAssertEqual(decoded.paragraphs[0].originalText, "明天开会")
        XCTAssertNil(decoded.paragraphs[1].originalText)
        XCTAssertFalse(decoded.correctionFallback)
    }

    private func client() -> CorrectionClient {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubTransport.self]
        return CorrectionClient(session: URLSession(configuration: configuration))
    }
    private func config() throws -> CorrectionConfiguration {
        try CorrectionConfiguration(baseURL: "https://example.test/v1", apiKey: "test-only")
    }
    func testHTTPFailureDoesNotReturnErrorBodyAsText() async throws {
        StubTransport.respond = { request in
            XCTAssertEqual(request.url?.path, "/v1/responses")
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer test-only")
            return (401, Data(#"{"output_text":"must not be inserted"}"#.utf8))
        }
        do {
            _ = try await client().correct(text: "原文", context: [], terms: "", configuration: config())
            XCTFail("HTTP failures must preserve the caller's ASR text")
        } catch CorrectionError.rejected(let status) { XCTAssertEqual(status, 401) }
    }
    func testExplicitLocalEngineUsesOnlyLoopbackAndItsOwnModel() throws {
        for (name, model) in [("llama.cpp", "local"), ("mlx-lm", "default_model")] {
            let config = try XCTUnwrap(CorrectionConfiguration.local(
                environment: ["ASR_LOCAL_CORRECTION_ENGINE": name], savedOllamaModel: "other"))
            XCTAssertEqual(config.engine?.rawValue, name)
            XCTAssertEqual(config.model, model)
            XCTAssertEqual(config.endpoint.absoluteString, "http://127.0.0.1:8080/v1/chat/completions")
            XCTAssertNil(config.apiKey)
        }
        let config = try XCTUnwrap(CorrectionConfiguration.local(environment: [
            "ASR_LOCAL_CORRECTION_PORT": "9011", "ASR_LOCAL_CORRECTION_MODEL": "custom"]))
        XCTAssertEqual(config.engine, .ollama)
        XCTAssertEqual(config.endpoint.port, 9011)
        XCTAssertEqual(config.model, "custom")
        XCTAssertNil(try CorrectionConfiguration.local(environment: ["ASR_LOCAL_CORRECTION_ENGINE": "off"]))
        XCTAssertThrowsError(try CorrectionConfiguration.local(environment: ["ASR_LOCAL_CORRECTION_ENGINE": "cloud"]))
        for value in ["0", "-1", "65536", "host:80"] {
            XCTAssertThrowsError(try CorrectionConfiguration.local(environment: ["ASR_LOCAL_CORRECTION_PORT": value]))
        }
    }

    func testLocalTruncatedResponseFailsCorrection() async throws {
        let configuration = try XCTUnwrap(CorrectionMode.local.configuration { try self.config() })
        StubTransport.respond = { _ in
            (200, Data(#"{"choices":[{"finish_reason":"length","message":{"content":"明天"}}]}"#.utf8))
        }
        do {
            _ = try await client().correct(text: "明天下午开会。", context: [], terms: "", configuration: configuration)
            XCTFail("Truncated output must not be returned as a correction")
        } catch CorrectionError.invalidResponse {}
    }
    func testLocalCorrectionUsesLoopbackWithoutCredentials() async throws {
        var remoteLookups = 0
        let config = try XCTUnwrap(CorrectionMode.local.configuration(ollamaPort: 11435,
                                                                     localModel: "qwen3:0.6b") {
            remoteLookups += 1
            return try self.config()
        })
        XCTAssertNil(try CorrectionMode.off.configuration {
            remoteLookups += 1
            return try self.config()
        })
        let defaultLocal = try XCTUnwrap(CorrectionMode.local.configuration {
            remoteLookups += 1
            return try self.config()
        })
        XCTAssertEqual(defaultLocal.model, CorrectionConfiguration.localModel)
        let blankLocal = try XCTUnwrap(CorrectionMode.local.configuration(localModel: "   ") {
            remoteLookups += 1
            return try self.config()
        })
        XCTAssertEqual(blankLocal.model, CorrectionConfiguration.localModel)
        XCTAssertEqual(remoteLookups, 0)
        StubTransport.respond = { request in
            XCTAssertEqual(request.url?.absoluteString, "http://127.0.0.1:11435/v1/chat/completions")
            XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
            let body: Data
            if let data = request.httpBody { body = data }
            else {
                let stream = try XCTUnwrap(request.httpBodyStream)
                stream.open()
                defer { stream.close() }
                var data = Data()
                var buffer = [UInt8](repeating: 0, count: 1024)
                while true {
                    let count = stream.read(&buffer, maxLength: buffer.count)
                    if count < 0 { throw try XCTUnwrap(stream.streamError) }
                    if count == 0 { break }
                    data.append(contentsOf: buffer.prefix(count))
                }
                body = data
            }
            let json = try XCTUnwrap(JSONSerialization.jsonObject(with: body) as? [String: Any])
            XCTAssertEqual(json["model"] as? String, "qwen3:0.6b")
            XCTAssertEqual(json["stream"] as? Bool, false)
            return (200, Data(#"{"choices":[{"message":{"content":"空车载重。"}}]}"#.utf8))
        }
        let result = try await client().correct(text: "空车载动。", context: [], terms: "空车载重", configuration: config)
        XCTAssertEqual(result, "空车载重。")
    }
    func testMeetingResponseCannotReassignParagraphs() async throws {
        let paragraphs = [MeetingParagraph(id: 10, start: 1, end: 2, speaker: "speaker_1", overlap: false, text: "明天开会。"),
                          MeetingParagraph(id: 11, start: 2, end: 3, speaker: "speaker_2", overlap: false, text: "我不同意。")]
        StubTransport.respond = { _ in
            let reversed = "[{\"id\":11,\"text\":\"明天开会。\"},{\"id\":10,\"text\":\"我不同意。\"}]"
            return (200, try JSONSerialization.data(withJSONObject: ["status": "completed", "output_text": reversed]))
        }
        do {
            _ = try await client().correctMeeting(paragraphs, terms: "", configuration: config())
            XCTFail("Reordered IDs must reject the batch")
        } catch CorrectionError.invalidResponse {}
    }
    func testLocalMeetingReturnsValidatedParagraphsFromStructuredResponse() async throws {
        let configuration = try XCTUnwrap(CorrectionMode.local.configuration { try self.config() })
        let original = MeetingParagraph(id: 5, start: 1, end: 2, speaker: "speaker_1", overlap: true,
                                        text: "嗯，那个，我们，我们对比空车载动的数据。")
        StubTransport.respond = { _ in
            let edits = #"{"paragraphs":[{"id":5,"text":"我们对比空车载重的数据。"}]}"#
            let response = ["choices": [["message": ["content": edits]]]]
            return (200, try JSONSerialization.data(withJSONObject: response))
        }
        let result = try await client().correctMeeting([original], terms: "空车载重", configuration: configuration)
        XCTAssertEqual(result.first?.text, "我们对比空车载重的数据。")
        XCTAssertEqual(result.first?.speaker, original.speaker)
        XCTAssertEqual(result.first?.start, original.start)
        XCTAssertEqual(result.first?.end, original.end)
        XCTAssertEqual(result.first?.overlap, original.overlap)
    }
    func testMeetingLightEditPreservesMetadataAndRejectsFacts() async throws {
        let paragraphs = [MeetingParagraph(id: 0, start: 1, end: 2, speaker: "speaker_1", overlap: false, text: "嗯，明天下午三点开会。"),
                          MeetingParagraph(id: 1, start: 2, end: 3, speaker: "speaker_2", overlap: true, text: "费用是300元。")]
        StubTransport.respond = { _ in
            let edits = "[{\"id\":0,\"text\":\"明天下午三点开会。\"},{\"id\":1,\"text\":\"费用是500元。\"}]"
            return (200, try JSONSerialization.data(withJSONObject: ["status": "completed", "output_text": edits]))
        }
        let result = try await client().correctMeeting(paragraphs, terms: "", configuration: config())
        XCTAssertEqual(result[0].text, "明天下午三点开会。")
        XCTAssertEqual(result[1].text, "费用是300元。")
        XCTAssertEqual(result[0].speaker, paragraphs[0].speaker)
        XCTAssertEqual(result[1].start, paragraphs[1].start)
        XCTAssertEqual(result[1].overlap, paragraphs[1].overlap)
    }
}
