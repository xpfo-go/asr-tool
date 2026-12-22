#include "firered_result.hpp"
#include "src/domains/transcripts/output.hpp"
#include "src/domains/transcription/transcriber.hpp"

#include <CommonCrypto/CommonDigest.h>
#include <sherpa-onnx/c-api/c-api.h>

#include <array>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>

namespace {
std::string sha256(const std::filesystem::path& path) {
    std::ifstream input(path, std::ios::binary);
    if (!input) throw std::runtime_error("Cannot read model file: " + path.string());
    CC_SHA256_CTX context;
    CC_SHA256_Init(&context);
    std::array<char, 1024 * 1024> buffer;
    while (input.read(buffer.data(), buffer.size()) || input.gcount())
        CC_SHA256_Update(&context, buffer.data(), static_cast<CC_LONG>(input.gcount()));
    if (!input.eof()) throw std::runtime_error("Cannot hash complete model file: " + path.string());
    std::array<unsigned char, CC_SHA256_DIGEST_LENGTH> digest;
    CC_SHA256_Final(digest.data(), &context);
    std::ostringstream output;
    for (const auto byte : digest) output << std::hex << std::setw(2) << std::setfill('0') << int(byte);
    return output.str();
}

void verify_models(const std::filesystem::path& directory) {
    const std::pair<const char*, const char*> files[] = {
        {"encoder.int8.onnx", "54048d66b6e8f3c80ea7ce95efe794587b0fd81d7271651d0decd3803852ae82"},
        {"decoder.int8.onnx", "b840ce7196ae4a14d05ae84bbf56082b6b61ccec5610fda907dddbcea37354ff"},
        {"tokens.txt", "1bc613de2112d257e61a349c3e72d1b1a9cf19c33d3ca954197ad2171e5ea07b"},
    };
    for (const auto& [name, expected] : files) {
        if (sha256(directory / name) != expected)
            throw std::runtime_error("Unverified FireRed model file: " + std::string(name));
    }
}

class FireRedDecoder final : public SpeechDecoder {
public:
    explicit FireRedDecoder(const std::filesystem::path& directory)
        : recognizer_(nullptr, SherpaOnnxDestroyOfflineRecognizer) {
        const auto encoder = (directory / "encoder.int8.onnx").string();
        const auto decoder = (directory / "decoder.int8.onnx").string();
        const auto tokens = (directory / "tokens.txt").string();
        SherpaOnnxOfflineRecognizerConfig config{};
        config.decoding_method = "greedy_search";
        config.model_config.num_threads = 4;
        config.model_config.provider = "cpu";
        config.model_config.fire_red_asr.encoder = encoder.c_str();
        config.model_config.fire_red_asr.decoder = decoder.c_str();
        config.model_config.tokens = tokens.c_str();
        recognizer_.reset(SherpaOnnxCreateOfflineRecognizer(&config));
    }

    bool is_ready() const override { return recognizer_ != nullptr; }
    bool prompt_truncated(const std::string&) const override { return false; }

    SpeechDecodeResult decode(const float* samples, int count, const std::string&,
                              const SpeechPromptContext& prompt, const DecodingSettings&, int,
                              const std::string&, const CancellationCheck& cancelled) override {
        if (!prompt.terms.empty()) throw std::runtime_error("FireRed does not support terminology prompts");
        check_cancelled(cancelled);
        using Stream = std::unique_ptr<const SherpaOnnxOfflineStream, decltype(&SherpaOnnxDestroyOfflineStream)>;
        Stream stream(SherpaOnnxCreateOfflineStream(recognizer_.get()), SherpaOnnxDestroyOfflineStream);
        if (!stream) throw std::runtime_error("Cannot create FireRed stream");
        SherpaOnnxOfflineStreamSetOption(stream.get(), "max_token_per_second", "8");
        SherpaOnnxAcceptWaveformOffline(stream.get(), 16000, samples, count);
        SherpaOnnxDecodeOfflineStream(recognizer_.get(), stream.get());
        check_cancelled(cancelled);
        using Result = std::unique_ptr<const SherpaOnnxOfflineRecognizerResult,
                                       decltype(&SherpaOnnxDestroyOfflineRecognizerResult)>;
        Result result(SherpaOnnxGetOfflineStreamResult(stream.get()), SherpaOnnxDestroyOfflineRecognizerResult);
        if (!result || !result->text || (result->count > 0 && !result->tokens_arr))
            throw std::runtime_error("Missing FireRed result or tokens");
        for (int i = 0; i < result->count; ++i) {
            if (!result->tokens_arr[i] || std::string(result->tokens_arr[i]).find("\xef\xbf\xbd") != std::string::npos ||
                correction_rejection_reason(result->tokens_arr[i], result->tokens_arr[i]) == "invalid_utf8")
                throw std::runtime_error("Invalid FireRed token");
        }
        // The pinned encoder's verified metadata reports max_len=1024.
        return firered_result(result->text, result->count, count, 1024);
    }

private:
    std::unique_ptr<const SherpaOnnxOfflineRecognizer, decltype(&SherpaOnnxDestroyOfflineRecognizer)> recognizer_;
};
}

int main(int argc, char** argv) {
    try {
        if (argc != 4) throw std::runtime_error("Expected AUDIO MODEL_DIRECTORY OUTPUT.json");
        const std::filesystem::path models = argv[2];
        verify_models(models);
        DecoderAdapter firered{"sherpa-onnx", {Backend::CPU, 0, "explicit", false},
            [](const std::string& path, const asr::inference::Selection&, bool) {
                return std::make_unique<FireRedDecoder>(path);
            }};
        Transcriber transcriber(models.string(), "auto", "", std::move(firered), false,
                                make_whisper_speech_detector(models / "ggml-silero-v6.2.0.bin"));
        if (!transcriber.is_ready()) throw std::runtime_error(transcriber.error_message());
        auto result = transcriber.transcribe(argv[1]);
        if (!result.success) throw std::runtime_error(transcriber.error_message());
        result.decoding_settings.strategy = "greedy_search";
        result.decoding_settings.threads = 4;
        result.decoding_settings.history_prompt = false;
        result.decoding_settings.local_token_selection = false;
        verify_models(models);
        if (!write_output(result, OutputFormat::Json, argv[3]))
            throw std::runtime_error("Cannot write FireRed result");
        return 0;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "[ERROR] %s\n", error.what());
        return 1;
    }
}
