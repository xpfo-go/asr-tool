#include "src/adapters/platform/platform.hpp"

#include "src/adapters/platform/runtime_paths.hpp"
#include <ggml-backend.h>
#include <cstdio>
#include <fstream>
#include <mutex>
#include <thread>
#ifdef __APPLE__
#include <mach/mach.h>
#include <sys/sysctl.h>
#elif defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace asr::inference {
namespace {
void read_memory(Hardware& hw) {
#ifdef __APPLE__
    uint64_t total = 0;
    size_t size = sizeof(total);
    if (!sysctlbyname("hw.memsize", &total, &size, nullptr, 0)) hw.memory_bytes = total;
    int pressure = 0;
    size = sizeof(pressure);
    if (!sysctlbyname("kern.memorystatus_vm_pressure_level", &pressure, &size, nullptr, 0)) {
        if (pressure == 1) hw.pressure = "normal";
        if (pressure == 2) hw.pressure = "warning";
        if (pressure == 4) hw.pressure = "critical";
    }
    vm_statistics64_data_t vm{};
    mach_msg_type_number_t count = HOST_VM_INFO64_COUNT;
    const auto host = mach_host_self();
    if (host_statistics64(host, HOST_VM_INFO64, reinterpret_cast<host_info64_t>(&vm), &count) == KERN_SUCCESS)
        hw.available_bytes = (uint64_t(vm.free_count) + vm.inactive_count) * vm_kernel_page_size;
    mach_port_deallocate(mach_task_self(), host);
#elif defined(_WIN32)
    MEMORYSTATUSEX status{};
    status.dwLength = sizeof(status);
    if (GlobalMemoryStatusEx(&status)) {
        hw.memory_bytes = status.ullTotalPhys;
        hw.available_bytes = status.ullAvailPhys;
    }
#elif defined(__linux__)
    std::ifstream info("/proc/meminfo");
    std::string key, unit;
    uint64_t value;
    while (info >> key >> value >> unit) {
        if (key == "MemTotal:") hw.memory_bytes = value * 1024;
        if (key == "MemAvailable:") hw.available_bytes = value * 1024;
        if (hw.memory_bytes && hw.available_bytes) break;
    }
    // Standard container cgroup namespace. "max" is unlimited.
    uint64_t quota, period;
    if ((std::ifstream("/sys/fs/cgroup/cpu.max") >> quota >> period) && quota && period) {
        const auto workers = 1 + (quota - 1) / period;
        if (workers < hw.threads) hw.threads = static_cast<unsigned>(workers);
    }
    uint64_t limit, used;
    if ((std::ifstream("/sys/fs/cgroup/memory.max") >> limit) &&
        (std::ifstream("/sys/fs/cgroup/memory.current") >> used))
        apply_memory_limit(hw, limit, used);
#endif
}
}  // namespace

// Even enumerating ggml devices can compile the Metal library on macOS.
Hardware probe_host_hardware() {
    Hardware hw;
    hw.threads = std::thread::hardware_concurrency();
    read_memory(hw);
    return hw;
}

Hardware probe_whisper_hardware(bool include_gpu) {
#if defined(__linux__) || defined(_WIN32)
    static std::once_flag initialized;
    std::call_once(initialized, [] {
        const auto directory = asr::runtime::executable_directory().u8string();
        if (directory.empty()) throw std::runtime_error("Cannot locate inference plugins");
        ggml_backend_load_all_from_path(directory.c_str());
    });
#endif
    auto hw = probe_host_hardware();
    int ordinal = 0;
    for (size_t i = 0; i < ggml_backend_dev_count(); ++i) {
        auto* dev = ggml_backend_dev_get(i);
        const auto type = ggml_backend_dev_type(dev);
        const auto* description = ggml_backend_dev_description(dev);
        if (!description) description = "unknown";
        if (type == GGML_BACKEND_DEVICE_TYPE_CPU) {
            auto* cpu = ggml_backend_dev_init(dev, nullptr);
            hw.devices.push_back({Backend::CPU, description, 0, cpu != nullptr, hw.available_bytes, hw.memory_bytes});
            if (cpu) ggml_backend_free(cpu);
            continue;
        }
        if (!include_gpu || (type != GGML_BACKEND_DEVICE_TYPE_GPU && type != GGML_BACKEND_DEVICE_TYPE_IGPU))
            continue;
        const int index = ordinal++;
        const std::string_view reg = ggml_backend_reg_name(ggml_backend_dev_backend_reg(dev));
        Backend backend;
        if (reg == "CUDA") backend = Backend::CUDA;
        else if (reg == "Metal") {
#ifdef ASR_USE_COREML
            backend = Backend::CoreML;
#else
            backend = Backend::Metal;
#endif
        } else continue;
        auto* instance = ggml_backend_dev_init(dev, nullptr);
        Device device{backend, description, index, instance != nullptr, {}, {}};
        if (instance) {
            size_t free = 0, total = 0;
            ggml_backend_dev_memory(dev, &free, &total);
            ggml_backend_free(instance);
            if (total) {
                device.total_bytes = total;
                device.free_bytes = free <= total ? free : 0;
            }
        }
        hw.devices.push_back(std::move(device));
    }
    return hw;
}

Selection whisper_device(std::string_view request, uint64_t weight_bytes) {
#ifdef ASR_USE_COREML
    // In this build whisper.cpp may load a Core ML encoder even with use_gpu=false.
    if (request != "auto") throw std::runtime_error("Device pinning requires a build without Core ML");
#endif
    const auto hardware = probe_whisper_hardware(request != "cpu");
#ifdef _WIN32
    if (request == "cuda") {
        bool ready = false;
        for (const auto& device : hardware.devices)
            if (device.backend == Backend::CUDA && device.ready) ready = true;
        if (!ready) {
            if (!std::filesystem::is_regular_file(asr::runtime::executable_directory() / L"ggml-cuda.dll"))
                throw std::runtime_error("Whisper CUDA plugin ggml-cuda.dll is missing. Use a CUDA package "
                                         "or build with -DASR_ENABLE_CUDA=ON. For CPU use --whisper-device cpu.");
            throw std::runtime_error("Whisper CUDA could not initialize. Check the NVIDIA driver, visible GPUs "
                                     "and cudart, cublas and cublasLt DLLs next to asr-tool.exe.");
        }
    }
#endif
    const auto selection = select_device(hardware, request, weight_bytes);
    std::fprintf(stderr, "[INFO] whisper.cpp: %s (%s)\n", name(selection.backend), selection.reason.c_str());
    return selection;
}
}  // namespace asr::inference
