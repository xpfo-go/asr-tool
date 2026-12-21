#pragma once

#include "src/contracts/native/time_range.hpp"
#include "src/contracts/native/pcm_view.hpp"
#include "src/contracts/native/cancellation.hpp"

#include <filesystem>
#include <vector>

std::vector<TimeRange> detect_speech(PcmView samples,
                                    const std::filesystem::path& model_path,
                                    float threshold = .5f,
                                    const CancellationCheck& cancelled = {});
