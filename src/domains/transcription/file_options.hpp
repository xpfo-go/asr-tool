#pragma once

#include "src/contracts/native/messages.hpp"
#include <optional>
#include <string>

namespace asr::tasks {

struct FileOptions {
    bool no_speakers = false;
    bool qwen = false;
    bool meeting = false;
    bool check_facts = false;
    bool check_speakers = false;
    bool whisper = false;
    bool transformers = false;
    bool fast = false;
    bool accurate = false;
    std::string prompt;
    std::optional<std::string> language;

    // Resolve only new submissions. A retry always uses the stored engine.
    void select_default(bool portable_available = false) {
#if defined(__APPLE__) && defined(__aarch64__)
        (void)portable_available;
#else
        if (!portable_available && language != "zh-en") return;
#endif
        if (whisper || qwen || meeting || !prompt.empty()) return;
        if (!language || *language == "auto" || *language == "zh" ||
            *language == "en" || *language == "zh-en") qwen = true;
    }

    std::string effective_language() const {
        // Qwen auto can translate Mandarin-led speech into English.
        return language.value_or(qwen || meeting ? "zh" : "auto");
    }

    std::optional<std::string> error(bool (*supports_language)(const char*)) const {
        if (fast && (meeting || check_facts || check_speakers || effective_language() == "zh-en"))
            return "Use auto or accurate for meeting and review tasks.";
        if (whisper && (qwen || meeting)) return "--whisper cannot be combined with Qwen.";
        if (check_speakers && (!meeting || effective_language() != "zh"))
            return "Speaker review requires --meeting and Chinese (-l zh).";
        if (check_facts && !qwen && !meeting) return "--check-facts requires --qwen or --qwen-meeting.";
        if (meeting && (qwen || no_speakers))
            return "--qwen-meeting cannot be combined with --qwen or --no-speakers.";
        const auto code = effective_language();
        const bool bilingual = qwen && code == "zh-en";
        if ((meeting || qwen) && (!prompt.empty() ||
            (!bilingual && code != "auto" && code != "en" && code != "zh")))
            return "For Qwen use auto, zh or en without a prompt. zh-en requires --qwen.";
        if (!bilingual && code != "auto" && (code == "zh-en" || !supports_language(code.c_str())))
            return (asr::ui::chinese() ? "不支持的语言: " : "Unsupported language: ") + code;
        return std::nullopt;
    }

    std::string settings_json() const {
        std::string value = meeting || (!qwen && !no_speakers)
            ? R"({"speakers":true)" : R"({"speakers":false)";
        if (meeting || qwen) value += R"(,"qwen":true)";
        if (qwen && transformers) value += R"(,"transformers":true)";
        if (fast && qwen) value += R"(,"fast":true)";
        if (accurate && transformers) value += R"(,"accurate":true)";
        if (check_facts) value += R"(,"check_facts":true)";
        if (check_speakers) value += R"(,"check_speakers":true)";
        return value + "}";
    }
};

}  // namespace asr::tasks
