#pragma once

#include "src/contracts/native/cancellation.hpp"
#include "src/apps/engine/file_task_runner.hpp"

#include <filesystem>
#include <string>

namespace asr::tasks {

void select_file_engine(FileOptions& options);

int run_file_task_command(int argc, char* argv[], SourceFingerprint fingerprint,
                          const CancellationCheck& cancelled);

}  // namespace asr::tasks
