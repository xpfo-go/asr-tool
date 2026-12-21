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
