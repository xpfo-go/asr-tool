#pragma once

#include "cancellation.hpp"
#include "types.hpp"

#include <filesystem>
#include <string>

namespace asr::tasks {

using SourceFingerprint = std::string (*)(const std::filesystem::path&, const CancellationCheck&);
TranscriptionProgressSink task_progress_sink(const std::filesystem::path& task_output);
int run_file_task_command(int argc, char* argv[], SourceFingerprint fingerprint,
                          const CancellationCheck& cancelled);

}  // namespace asr::tasks
