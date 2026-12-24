#pragma once

#include "src/contracts/native/json_string.hpp"
#include "src/domains/dictation/runtime.hpp"
#include "src/domains/transcription/inference.hpp"
#include <iostream>

inline void print_hardware(const asr::inference::Hardware& hw, bool host_only) {
    using namespace asr::inference;
    const auto bytes = [](std::optional<uint64_t> value) {
        return value ? std::to_string(*value) : "null";
    };
    std::cout << '{';
    if (!host_only) std::cout << "\"engine\":\"whisper.cpp\",";
    std::cout << "\"logical_cpus\":" << hw.threads
              << ",\"memory_bytes\":" << bytes(hw.memory_bytes)
              << ",\"available_bytes\":" << bytes(hw.available_bytes)
              << ",\"memory_pressure\":\"" << hw.pressure << '"';
    if (!host_only)
        std::cout << ",\"mixed_dictation_calibrated\":" << (mixed_calibration(hw) ? "true" : "false");
    std::cout << ",\"devices\":[";
    bool first = true;
    for (const auto& device : hw.devices) {
        if (!first) std::cout << ',';
        first = false;
        std::cout << "{\"backend\":\"" << name(device.backend) << "\",\"name\":";
        write_json_string(std::cout, device.name);
        if (device.backend != Backend::CPU) std::cout << ",\"gpu_index\":" << device.index;
        std::cout << ",\"ready\":" << (device.ready ? "true" : "false")
                  << ",\"free_bytes\":" << bytes(device.free_bytes)
                  << ",\"total_bytes\":" << bytes(device.total_bytes) << '}';
    }
    std::cout << "]}\n";
}
