#pragma once

#include "src/contracts/native/cancellation.hpp"
#include "src/contracts/native/types.hpp"
#include "src/domains/jobs/file_task.hpp"
#include "src/domains/transcripts/output.hpp"
#include "src/domains/transcription/file_options.hpp"

#include <filesystem>

namespace asr::tasks {

using SourceFingerprint = std::string (*)(const std::filesystem::path&, const CancellationCheck&);
TranscriptionProgressSink task_progress_sink(const std::filesystem::path& task_output);
int transcribe_to_file(const std::filesystem::path& input, const FileOptions& options, OutputFormat format,
                       const std::filesystem::path& output, OutputDestination destination,
                       SourceFingerprint fingerprint, const CancellationCheck& cancelled);
int run_file_task(const std::string& operation, const std::string& argument, const FileOptions& options,
                  bool stream_progress, OutputFormat result_format, SourceFingerprint fingerprint,
                  const CancellationCheck& cancelled);

}  // namespace asr::tasks
