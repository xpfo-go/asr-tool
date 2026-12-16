#pragma once

#include "cancellation.hpp"

#include <filesystem>
#include <string>

namespace asr::tasks {

using SourceFingerprint = std::string (*)(const std::filesystem::path&, const CancellationCheck&);
int run_file_task_command(int argc, char* argv[], SourceFingerprint fingerprint,
                          const CancellationCheck& cancelled);

}  // namespace asr::tasks
