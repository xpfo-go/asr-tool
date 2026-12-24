#pragma once

#include "src/domains/transcription/inference.hpp"

namespace asr::inference {
Hardware probe_host_hardware();
Hardware probe_whisper_hardware(bool include_gpu = true);
Selection whisper_device(std::string_view request = "auto", uint64_t weight_bytes = 0);
}  // namespace asr::inference
