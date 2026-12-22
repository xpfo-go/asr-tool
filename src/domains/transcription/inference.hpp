#pragma once

#include "src/contracts/native/types.hpp"
#include <algorithm>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string_view>

namespace asr::inference {

struct Device {
    Backend backend;
    std::string name;
    int index;  // GPU ordinal in the engine's enumeration, including unsupported GPUs.
    bool ready;
    std::optional<uint64_t> free_bytes;
    std::optional<uint64_t> total_bytes;
};

struct Hardware {
    unsigned threads = 0;
    std::optional<uint64_t> memory_bytes;
    std::optional<uint64_t> available_bytes;
    std::string pressure = "unknown";
    std::vector<Device> devices;
};

// cgroup v2 reports usage including file cache. Treat the remaining allowance
// as a conservative upper bound, even if the host advertises more RAM.
inline void apply_memory_limit(Hardware& hw, uint64_t limit, uint64_t used) {
    const auto remaining = limit - std::min(limit, used);
    hw.memory_bytes = std::min(limit, hw.memory_bytes.value_or(limit));
    hw.available_bytes = std::min(remaining, hw.available_bytes.value_or(remaining));
}

struct Selection {
    Backend backend = Backend::CPU;
    int index = 0;
    std::string reason;
    bool allow_cpu_retry = false;
    unsigned threads = 0;
};

inline const char* name(Backend backend) {
    switch (backend) {
        case Backend::CPU: return "cpu";
        case Backend::CUDA: return "cuda";
        case Backend::Metal: return "metal";
        case Backend::CoreML: return "coreml+metal";
    }
    throw std::invalid_argument("Unknown inference backend");
}

// Only compare memory within a backend. Metal's budget shares system RAM.
inline Selection select_device(const Hardware& hardware, std::string_view request,
                               uint64_t weight_bytes = 0) {
    const Device* cpu = nullptr;
    const Device* gpu = nullptr;
    bool insufficient = false;
    for (const auto& d : hardware.devices) {
        if (!d.ready) continue;
        if (d.backend == Backend::CPU) {
            cpu = &d;
            continue;
        }
        if (request != "auto" && request != name(d.backend)) continue;
        const bool shared = d.backend == Backend::Metal || d.backend == Backend::CoreML;
        if ((d.free_bytes && *d.free_bytes < weight_bytes) ||
            (shared && hardware.available_bytes && *hardware.available_bytes < weight_bytes)) {
            insufficient = true;
            continue;
        }
        if (!gpu || (gpu->backend == d.backend && d.free_bytes > gpu->free_bytes))
            gpu = &d;
    }
    if (!cpu) throw std::runtime_error("Required CPU backend unavailable");
    if (request == "cpu") return {Backend::CPU, 0, "explicit", false, hardware.threads};
    if (gpu) return {gpu->backend, gpu->index, request == "auto" ? "accelerator" : "explicit", request == "auto", hardware.threads};
    if (request != "auto")
        throw std::runtime_error("Requested device unavailable or insufficient memory: " + std::string(request));
    return {Backend::CPU, 0, insufficient ? "insufficient_device_memory" : "no_usable_accelerator", false, hardware.threads};
}

}  // namespace asr::inference
