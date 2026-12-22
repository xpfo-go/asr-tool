#include "src/domains/jobs/file_task.hpp"
#include "src/domains/transcription/file_options.hpp"

#include <stdexcept>

namespace {
void require(bool condition) {
    if (!condition) throw std::runtime_error("unexpected file request policy");
}
}

int main() {
    using namespace asr::tasks;
    const auto supported = [](const char* code) { return std::string(code) == "zh"; };
    FileOptions draft;
    draft.select_default();
#if defined(__APPLE__) && defined(__aarch64__)
    require(draft.qwen && draft.effective_language() == "zh");
    require(draft.settings_json() == R"({"speakers":false,"qwen":true})");
    FileOptions automatic;
    automatic.language = "auto";
    automatic.select_default();
    require(automatic.qwen && automatic.effective_language() == "auto");
#else
    require(!draft.qwen);
#endif
    FileOptions portable;
    portable.select_default(true);
    require(portable.qwen && portable.effective_language() == "zh");
    portable.transformers = true;
    require(portable.settings_json() == R"({"speakers":false,"qwen":true,"transformers":true})");
    FileOptions mixed;
    mixed.language = "zh-en";
    mixed.select_default(false);
    require(mixed.qwen);
    FileOptions terms;
    terms.prompt = "SAP";
    terms.select_default(true);
    require(!terms.qwen && terms.effective_language() == "auto");
    FileOptions native;
    native.whisper = true;
    native.select_default(true);
    require(!native.qwen && !native.error(supported));
    native.qwen = true;
    require(native.error(supported).has_value());
    FileOptions other;
    other.language = "ja";
    other.select_default(true);
    require(!other.qwen);
    FileOptions options;
    require(options.effective_language() == "auto");
    require(options.settings_json() == R"({"speakers":true})");
    options.check_facts = true;
    require(options.error(supported).has_value());
    options.qwen = true;
    require(options.effective_language() == "zh" && !options.error(supported));
    require(options.settings_json() == R"({"speakers":false,"qwen":true,"check_facts":true})");
    options.language = "auto";
    require(options.effective_language() == "auto");
    options.language = "zh-en";
    require(!options.error(supported));
    options.meeting = true;
    require(options.error(supported).has_value());
    options.qwen = false;
    require(options.error(supported).has_value());
    options.language.reset();
    require(!options.error(supported));
    options.check_speakers = true;
    require(!options.error(supported));
    require(options.settings_json() == R"({"speakers":true,"qwen":true,"check_facts":true,"check_speakers":true})");
    options.language = "auto";
    require(options.error(supported).has_value());
    options.language.reset();
    options.meeting = false;
    require(options.error(supported).has_value());
    options.meeting = true;
    options.prompt = "terms";
    require(options.error(supported).has_value());

    FileTask task{};
    task.state = FileTaskState::Queued;
    task.request.source_sha256 = "original";
    require(!retire_unclaimed(task, "changed"));
    require(retire_unclaimed(task, "original"));
    task.state = FileTaskState::Running;
    require(!retire_unclaimed(task, "original"));
}
