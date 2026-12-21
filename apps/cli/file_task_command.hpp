#pragma once

#include "contracts/native/cancellation.hpp"
#include "apps/engine/file_task_runner.hpp"

#include <filesystem>
#include <string>

namespace asr::tasks {

int run_file_task_command(int argc, char* argv[], SourceFingerprint fingerprint,
                          const CancellationCheck& cancelled);

}  // namespace asr::tasks
