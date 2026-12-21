#pragma once

#include "src/contracts/native/cancellation.hpp"
#include "src/contracts/native/types.hpp"
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <iosfwd>
#include <string>

struct LiveEvent;
void write_live_event(std::ostream& output, const LiveEvent& event);
enum class LiveRunOutcome { Completed, CaptureFailed, TranscriptionFailed, ReviewFailed };
void write_live_end(std::ostream& output, int64_t received_samples, size_t pending_review_samples,
                    uint64_t utterance_count, LiveRunOutcome outcome);

enum class OutputDestination { Exact, NextAvailable };

bool write_transcript_json(const std::string& document, const std::filesystem::path& output_path,
                           OutputDestination destination, const CancellationCheck& cancelled);

bool write_output(const TranscriptionResult& result,
                  OutputFormat format,
                  const std::filesystem::path& output_path,
                  OutputDestination destination = OutputDestination::Exact,
                  const CancellationCheck& cancelled = {});
