#pragma once

#include <filesystem>

inline constexpr const char* SPEAKER_MODEL_FILENAME = "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx";
inline constexpr const char* LEGACY_SPEAKER_MODEL_FILENAME = "wespeaker_en_voxceleb_resnet34_LM.onnx";
inline constexpr const char* STREAMING_MODEL_DIRECTORY = "streaming-zipformer-bilingual-zh-en-2023-02-20";
inline constexpr const char* ENGLISH_STREAMING_MODEL_DIRECTORY = "streaming-zipformer-en-2023-06-26";

// 解析主模型路径。
// - model_dir 为空：使用 prepare_profile 选定的共享缓存视图
// - model_dir 非空：在该目录下优先选择默认模型名，其次自动发现 ggml-large-v3*.bin
std::filesystem::path get_default_model_path(
    const std::filesystem::path& model_dir = {});

// Downloads are allowed only during explicit model preparation.
bool ensure_main_model(const std::filesystem::path& model_path, bool allow_download = false);

// Downloads are explicit; normal transcription never calls these functions.
bool prepare_meeting_models(const std::filesystem::path& model_dir);
bool prepare_streaming_model(const std::filesystem::path& model_dir);
bool prepare_english_streaming_model(const std::filesystem::path& model_dir);
bool english_streaming_model_ready(const std::filesystem::path& model_dir);

#if defined(__APPLE__)
// macOS: 尝试准备预构建 CoreML encoder。
// 返回 true 表示 CoreML encoder 可用；false 时仍可使用 Metal。
bool ensure_coreml_encoder_model(const std::filesystem::path& model_path, bool allow_download = false);
#endif

// A separate helper receives only feature names. Inference workers stay offline.
int run_model_command(int argc, char* argv[]);
bool portable_qwen_available(bool fast, bool accurate);
bool prepare_profile(const char* profile, int* failure = nullptr);
