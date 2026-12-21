#pragma once

#include "src/contracts/native/source_sha256.hpp"

#include <cstdlib>
#include <filesystem>
#include <stdexcept>

inline constexpr char X_ASR_STREAM_MODEL[] = "x-asr-480ms-zh-en-punct-int8-2026-06-05";

// Shared by the macOS desktop helper and live CLI.
inline std::filesystem::path x_asr_directory() {
    const auto* configured = std::getenv("ASR_X_ASR_HOME");
    const auto* home = std::getenv("HOME");
    const auto dir = configured && *configured ? std::filesystem::path(configured) :
        std::filesystem::path(home ? home : "") / "Library/Application Support/asr-tool/x-asr";
    if (!dir.is_absolute()) throw std::runtime_error("Expected absolute X-ASR model directory");
    // Pin the complete 480 ms model. The 160 ms archive uses identical
    // filenames but a different encoder advance at every endpoint.
    static constexpr struct { const char* name; const char* digest; } files[] = {
        {"encoder.int8.onnx", "908596dcc137a73b95be908ca55e88caa1b3dbbe8027c171615f4b0609c5eb1e"},
        {"decoder.onnx", "a1cbc9eac2d5e3fb6617a218c67ad6daaa7f4e0fd225f08b2c22ab0413c8c257"},
        {"joiner.int8.onnx", "aedb7fa697b2ab43f20499826fff7c997eea7d67db77be97769aeeeb726e63b3"},
        {"tokens.txt", "b818a60878b9aae978cbb8ad594acbd403d76d1af2e31ef4197c84e2dbdba27c"}
    };
    for (const auto& file : files) {
        if (!std::filesystem::is_regular_file(dir / file.name) ||
            source_sha256(dir / file.name, {}) != file.digest)
            throw std::runtime_error("Missing or incorrect X-ASR model. Run tools/setup/setup-x-asr.sh");
    }
    return dir;
}
