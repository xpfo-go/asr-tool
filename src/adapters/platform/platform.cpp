#include "src/adapters/platform/platform.hpp"

#include <ggml-backend.h>

#include <cstdio>
#include <mutex>

Backend detect_backend() {
#if defined(__linux__) || defined(_WIN32)
    static std::once_flag initialized;
    std::call_once(initialized, [] {
        const size_t before = ggml_backend_dev_count();
        ggml_backend_load_all();
        (void)fprintf(stderr, "[INFO] 后端加载: %zu -> %zu 个设备\n", before, ggml_backend_dev_count());
    });
#endif
#if defined(__APPLE__)
#if defined(ASR_USE_COREML)
    (void)fprintf(stderr, "[INFO] 加速方案: macOS（请求 GPU 路径，CoreML 由运行时决定）\n");
    return Backend::CoreML;
#else
    (void)fprintf(stderr, "[INFO] 加速方案: macOS Metal\n");
    return Backend::Metal;
#endif

#elif defined(__linux__)
    // Linux: 有可用 GPU backend 时使用 CUDA，否则回退 CPU。
    (void)fprintf(stderr, "[INFO] 检测加速方案: Linux — ");
    (void)fflush(stderr);

    if (ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_GPU) != nullptr ||
        ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_IGPU) != nullptr) {
        (void)fprintf(stderr, "检测到可用 GPU 后端\n");
        return Backend::CUDA;
    }
    (void)fprintf(stderr, "未检测到可用 GPU 后端，回退到 CPU 模式\n");
    return Backend::CPU;

#elif defined(_WIN32)
    // Windows: 有可用 GPU backend 时使用 CUDA，否则回退 CPU。
    (void)fprintf(stderr, "[INFO] 检测加速方案: Windows — ");
    (void)fflush(stderr);

    if (ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_GPU) != nullptr ||
        ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_IGPU) != nullptr) {
        (void)fprintf(stderr, "检测到可用 GPU 后端\n");
        return Backend::CUDA;
    }
    (void)fprintf(stderr, "未检测到可用 GPU 后端，回退到 CPU 模式\n");
    return Backend::CPU;

#else
    return Backend::CPU;
#endif
}

std::string backend_name(Backend b) {
    switch (b) {
        case Backend::CoreML: return "CoreML";
        case Backend::Metal:  return "Metal";
        case Backend::CUDA:   return "CUDA";
        case Backend::CPU:    return "CPU";
    }
    return "Unknown";
}
