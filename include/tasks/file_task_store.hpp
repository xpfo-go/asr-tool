#pragma once

#include "types.hpp"

#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <utility>
#include <vector>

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
};

// Engine-owned database. Use a separate connection for each concurrent caller.
class FileTaskStore {
public:
    explicit FileTaskStore(const std::filesystem::path& database);
    ~FileTaskStore();

    std::string submit(const FileTaskRequest& request);
    std::optional<FileTask> find(const std::string& id);
    std::vector<std::string> queued();
    bool start(const std::string& id, const std::string& effective_settings_json);
    bool cancel(const std::string& id);
    bool fail(const std::string& id, const std::string& error_code);
    bool publish(const std::string& id, const std::string& transcript_json);
    std::optional<std::string> result(const std::string& id);
    std::optional<TranscriptionResult> subtitle_result(const std::string& id);
    std::optional<std::string> retry(const std::string& id, const std::string& verified_source_sha256);

    std::optional<std::string> staging_name(const std::string& id);
    void remember_staging(const std::string& id, const std::string& name);
    std::vector<std::pair<std::string, std::string>> staging();
    void forget_staging(const std::string& id);

    // Call only after acquiring exclusive ownership of the worker on startup.
    void mark_interrupted();

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

}  // namespace asr::tasks
