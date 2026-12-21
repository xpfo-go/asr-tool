#pragma once

#include "contracts/native/cancellation.hpp"
#include "contracts/native/types.hpp"
#include "modules/jobs/file_task.hpp"
#include "modules/transcription/file_options.hpp"

#include <filesystem>

namespace asr::tasks {

using SourceFingerprint = std::string (*)(const std::filesystem::path&, const CancellationCheck&);
TranscriptionProgressSink task_progress_sink(const std::filesystem::path& task_output);
int run_file_task(const std::string& operation, const std::string& argument, const FileOptions& options,
                  bool stream_progress, OutputFormat result_format, SourceFingerprint fingerprint,
                  const CancellationCheck& cancelled);

}  // namespace asr::tasks
