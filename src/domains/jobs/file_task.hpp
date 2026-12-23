#pragma once

#include <optional>
#include <string>

namespace asr::tasks {

enum class FileTaskState { Queued, Running, Succeeded, Failed, Cancelled };

struct FileTaskRequest {
    std::string source_path;
    std::string source_sha256;
    std::string options_json;
    std::string prompt{};
    std::string language = "auto";
};

struct FileTask {
    std::string id;
    std::optional<std::string> previous_id;
    int attempt;
    FileTaskState state;
    FileTaskRequest request;
    std::optional<std::string> effective_settings_json;
    std::optional<std::string> error_code;
    bool speakers = true;
    bool qwen = false;
    bool check_facts = false;
    bool check_speakers = false;
    bool transformers = false;
    bool fast = false;
    bool accurate = false;
};

// The caller holds the exclusive worker lease. The store must still
// atomically recheck the source digest and terminal state on retry.
inline bool retire_unclaimed(const FileTask& task, const std::string& verified_digest) {
    return task.state == FileTaskState::Queued && !verified_digest.empty() &&
           verified_digest == task.request.source_sha256;
}

}  // namespace asr::tasks
