#pragma once

#include "meeting.hpp"
#include "pcm_view.hpp"
#include "cancellation.hpp"

#include <filesystem>
#include <vector>

std::vector<TimeRange> detect_speech(PcmView samples,
                                    const std::filesystem::path& model_path,
                                    float threshold = .5f,
                                    const CancellationCheck& cancelled = {});
