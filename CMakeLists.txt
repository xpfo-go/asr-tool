# =============================================================================
# asr-tool — 本地语音转文字
#
# 说明: 只需编译一份二进制，运行时自动检测最佳加速方案。
#
#  macOS: 默认使用 Metal，可显式构建 Core ML 对照版本。
#
#  Linux/Win: 编译 CUDA 支持，运行时检测 NVIDIA GPU → 用 CUDA
#              否则回退 CPU（OpenBLAS）。
#
# 用法:
#   cmake -B build/cache/native -DCMAKE_BUILD_TYPE=Release
#   cmake --build build/cache/native -j$(nproc)
# =============================================================================

cmake_minimum_required(VERSION 3.18)
if(POLICY CMP0135)
    cmake_policy(SET CMP0135 NEW)
endif()
project(asr-tool VERSION 3.10.0 LANGUAGES C CXX)

if(APPLE)
    enable_language(OBJC OBJCXX)
endif()

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
set(ASR_TARGET_NAME asr_tool)
set(ASR_BINARY_NAME asr-tool)
set(ASR_APP_VERSION "${PROJECT_VERSION}" CACHE INTERNAL "Configured application version" FORCE)

message(STATUS "asr-tool version: ${ASR_APP_VERSION}")

# 平台检测
if(APPLE)
    set(PLATFORM_NAME "macOS")
elseif(WIN32)
    set(PLATFORM_NAME "Windows")
else()
    set(PLATFORM_NAME "Linux")
endif()

message(STATUS "Building for ${PLATFORM_NAME}")

# 构建选项
option(ASR_ENABLE_COREML "Enable CoreML acceleration (macOS only)" OFF)
option(ASR_ENABLE_CUDA "Enable CUDA acceleration (Linux/Windows)" ON)

if(UNIX AND NOT APPLE)
    set(CMAKE_INSTALL_RPATH "\$ORIGIN;\$ORIGIN/../lib")
endif()

# ============================================================
# whisper.cpp (FetchContent)
# ============================================================
include(FetchContent)

set(ASR_DEPENDENCIES "${CMAKE_CURRENT_SOURCE_DIR}/build/cache/deps")
# Prefer an explicit source, then a local versioned checkout. On an empty
# machine FetchContent retains its normal pinned download and hash checks.
function(asr_cached_dependency variable directory marker)
    if(NOT ${variable} AND EXISTS "${ASR_DEPENDENCIES}/${directory}/${marker}")
        set(${variable} "${ASR_DEPENDENCIES}/${directory}" CACHE PATH "Local ${directory}" FORCE)
    endif()
endfunction()

set(WHISPER_VERSION "v1.8.3")
asr_cached_dependency(FETCHCONTENT_SOURCE_DIR_WHISPER "whisper-${WHISPER_VERSION}" "src/whisper.cpp")
message(STATUS "Fetching whisper.cpp ${WHISPER_VERSION}...")

FetchContent_Declare(
    whisper
    GIT_REPOSITORY https://github.com/ggerganov/whisper.cpp
    GIT_TAG ${WHISPER_VERSION}
    GIT_SHALLOW TRUE
)

# whisper.cpp 构建选项
set(WHISPER_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)

# macOS: CoreML + Metal
if(APPLE)
    set(GGML_METAL ON CACHE BOOL "" FORCE)
    message(STATUS "Enabled GGML_METAL for Apple GPU")

    set(WHISPER_COREML ${ASR_ENABLE_COREML} CACHE BOOL "" FORCE)
    if(ASR_ENABLE_COREML)
        set(WHISPER_COREML_ALLOW_FALLBACK ON CACHE BOOL "" FORCE)
        add_compile_definitions(ASR_USE_COREML)
        message(STATUS "Enabled WHISPER_COREML")
    endif()
endif()

# Linux/Windows: CUDA
if((CMAKE_SYSTEM_NAME STREQUAL "Linux") OR WIN32)
    set(GGML_CUDA ${ASR_ENABLE_CUDA} CACHE BOOL "" FORCE)
endif()

# Linux/Windows: use dynamic backend loading so CUDA can be optional at runtime
# (load CUDA backend when available, fallback to CPU when unavailable).
if((CMAKE_SYSTEM_NAME STREQUAL "Linux") OR WIN32)
    set(BUILD_SHARED_LIBS ON CACHE BOOL "" FORCE)
    set(GGML_BACKEND_DL ON CACHE BOOL "" FORCE)
    # GGML_BACKEND_DL is incompatible with GGML_NATIVE in current ggml.
    set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
endif()

FetchContent_MakeAvailable(whisper)
include(tools/cmake/resources.cmake)
include(tools/cmake/sherpa.cmake)
if(APPLE AND SHERPA_ARCHITECTURE STREQUAL "arm64")
    include(tools/cmake/whisper_reuse.cmake)
endif()

# ============================================================
# 主可执行文件
# ============================================================
# Only portable decisions and value types. Product and evaluation share these objects.
add_library(asr_rules OBJECT
    src/domains/dictation/live_review.cpp
    src/domains/correction/review.cpp
    src/domains/meetings/assignment.cpp
    src/domains/transcription/windows.cpp
    src/domains/transcripts/assembly.cpp
    src/domains/transcripts/text.cpp)
target_include_directories(asr_rules PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_options(asr_rules PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)

set(ASR_FILE_SOURCES
    src/adapters/media/audio.cpp
    src/domains/transcription/transcriber.cpp
    src/domains/transcription/speech_detector.cpp
    src/domains/transcription/vad.cpp
    src/adapters/recognition/whisper/whisper_decoder.cpp
    src/adapters/speakers/sherpa/diarizer.cpp
    src/domains/meetings/speaker_refinement.cpp
    $<TARGET_OBJECTS:asr_rules>)
set(ASR_ENGINE_SOURCES
    ${ASR_FILE_SOURCES}
    src/adapters/platform/platform.cpp
    src/domains/models/model_manager.cpp
    src/domains/transcripts/output.cpp
    src/domains/dictation/live.cpp
    src/adapters/recognition/zipformer/streaming.cpp)
add_executable(${ASR_TARGET_NAME} src/apps/cli/main.cpp ${ASR_ENGINE_SOURCES})

if(APPLE)
    target_sources(${ASR_TARGET_NAME} PRIVATE src/adapters/platform/live_capture.mm)
    set_source_files_properties(src/adapters/platform/live_capture.mm PROPERTIES COMPILE_OPTIONS "-fobjc-arc")
else()
    target_sources(${ASR_TARGET_NAME} PRIVATE src/adapters/platform/live_capture.cpp)
endif()

set_target_properties(${ASR_TARGET_NAME} PROPERTIES
    OUTPUT_NAME "${ASR_BINARY_NAME}"
)

target_include_directories(${ASR_TARGET_NAME} PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}
)

target_link_libraries(${ASR_TARGET_NAME} PUBLIC whisper asr_sherpa)
if(WIN32 AND ASR_ENABLE_CUDA)
    # ggml loads this plugin dynamically. Keep driver DLLs on the host, so the
    # same zip can still start on a machine without an NVIDIA driver.
    find_package(CUDAToolkit REQUIRED)
    set(asr_cuda_runtime "")
    foreach(component cudart cublas cublasLt)
        file(GLOB runtime "${CUDAToolkit_BIN_DIR}/${component}64_*.dll")
        if(NOT runtime)
            message(FATAL_ERROR "Missing ${component} runtime in ${CUDAToolkit_BIN_DIR}")
        endif()
        list(APPEND asr_cuda_runtime ${runtime})
    endforeach()
    add_custom_command(TARGET ${ASR_TARGET_NAME} POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different ${asr_cuda_runtime}
                "$<TARGET_FILE_DIR:${ASR_TARGET_NAME}>"
        COMMAND_EXPAND_LISTS VERBATIM)
    install(FILES ${asr_cuda_runtime} DESTINATION bin)
endif()
if(ASR_SHERPA_RUNTIME)
    add_custom_command(TARGET ${ASR_TARGET_NAME} POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ASR_SHERPA_RUNTIME}
                "$<TARGET_FILE_DIR:${ASR_TARGET_NAME}>"
        COMMAND_EXPAND_LISTS VERBATIM)
    install(FILES ${ASR_SHERPA_RUNTIME} DESTINATION bin)
endif()
if(WIN32 OR CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set(asr_plugins ggml-cpu ggml-cuda)
    if(WIN32)
        list(APPEND asr_plugins whisper ggml ggml-base)
    endif()
    foreach(runtime IN LISTS asr_plugins)
        if(TARGET ${runtime})
            add_dependencies(${ASR_TARGET_NAME} ${runtime})
            add_custom_command(TARGET ${ASR_TARGET_NAME} POST_BUILD
                COMMAND ${CMAKE_COMMAND} -E copy_if_different "$<TARGET_FILE:${runtime}>"
                        "$<TARGET_FILE_DIR:${ASR_TARGET_NAME}>"
                VERBATIM)
            install(FILES "$<TARGET_FILE:${runtime}>" DESTINATION bin)
        endif()
    endforeach()
endif()

# Keep runtime search path local on Linux so bundled .so files are discovered.
if(UNIX AND NOT APPLE)
    set_target_properties(${ASR_TARGET_NAME} PROPERTIES
        BUILD_RPATH "\$ORIGIN"
        INSTALL_RPATH "\$ORIGIN;\$ORIGIN/../lib"
    )
endif()

# macOS 系统框架
if(APPLE)
    target_link_libraries(${ASR_TARGET_NAME} PUBLIC
        "-framework CoreML"
        "-framework Metal"
        "-framework MetalKit"
        "-framework Accelerate"
        "-framework AVFoundation"
        "-framework CoreAudio"
    )
endif()

# 编译器警告
target_compile_options(${ASR_TARGET_NAME} PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>
)
target_compile_definitions(${ASR_TARGET_NAME} PRIVATE ASR_VERSION="${ASR_APP_VERSION}")

# 安装目标
install(TARGETS ${ASR_TARGET_NAME} RUNTIME DESTINATION bin)
if(MSVC)
    # ONNX Runtime initializes before main(), even for --version. An older
    # system VC runtime can prevent both applications from starting.
    set(CMAKE_INSTALL_SYSTEM_RUNTIME_DESTINATION bin)
    include(InstallRequiredSystemLibraries)
    set(ASR_PACKAGE_MSVC_RUNTIME ON CACHE INTERNAL "Package the app-local VC runtime")
endif()
install(FILES docs/06-licensing/THIRD_PARTY_NOTICES.txt DESTINATION bin)

if(APPLE)
    add_executable(asr_desktop_service EXCLUDE_FROM_ALL
        src/apps/engine/desktop_service.cpp src/adapters/recognition/qwen/qwen_live.cpp src/adapters/platform/live_capture.mm
        ${ASR_ENGINE_SOURCES})
    target_include_directories(asr_desktop_service PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
    target_link_libraries(asr_desktop_service PRIVATE whisper asr_sherpa
        "-framework CoreML" "-framework Metal" "-framework MetalKit"
        "-framework Accelerate" "-framework AVFoundation" "-framework CoreAudio")
    target_compile_options(asr_desktop_service PRIVATE -Wall -Wextra -Wpedantic)
endif()

if(WIN32)
    # Keep Windows SDK macros out of std::min and std::max in CLI translation units.
    target_compile_definitions(${ASR_TARGET_NAME} PRIVATE NOMINMAX)
    add_executable(asr_windows_dictation WIN32
        src/apps/windows/dictation.cpp src/domains/dictation/live.cpp
        src/domains/models/model_manager.cpp src/adapters/recognition/zipformer/streaming.cpp
        $<TARGET_OBJECTS:asr_rules>)
    install(TARGETS asr_windows_dictation RUNTIME DESTINATION bin)
    target_include_directories(asr_windows_dictation PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
    target_link_libraries(asr_windows_dictation PRIVATE asr_sherpa winmm shell32 user32)
    target_compile_options(asr_windows_dictation PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
    add_custom_command(TARGET asr_windows_dictation POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different ${ASR_SHERPA_RUNTIME}
            "$<TARGET_FILE_DIR:asr_windows_dictation>"
        COMMAND_EXPAND_LISTS VERBATIM)
endif()

include(CTest)
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    find_package(OpenSSL REQUIRED COMPONENTS Crypto)
    target_link_libraries(${ASR_TARGET_NAME} PRIVATE OpenSSL::Crypto)
endif()
if(APPLE OR WIN32 OR CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_compile_definitions(${ASR_TARGET_NAME} PRIVATE ASR_FILE_TASKS)
    if(WIN32)
        asr_cached_dependency(FETCHCONTENT_SOURCE_DIR_ASR_SQLITE "sqlite-amalgamation-3500400" "sqlite3.c")
        FetchContent_Declare(asr_sqlite URL https://www.sqlite.org/2025/sqlite-amalgamation-3500400.zip
            URL_HASH SHA256=1d3049dd0f830a025a53105fc79fd2ab9431aea99e137809d064d8ee8356b032)
        FetchContent_MakeAvailable(asr_sqlite)
        add_library(asr_sqlite3 STATIC "${asr_sqlite_SOURCE_DIR}/sqlite3.c")
        target_include_directories(asr_sqlite3 PUBLIC "${asr_sqlite_SOURCE_DIR}")
        add_library(SQLite::SQLite3 ALIAS asr_sqlite3)
        target_link_libraries(${ASR_TARGET_NAME} PRIVATE bcrypt advapi32)
        if(MSVC)
            target_sources(${ASR_TARGET_NAME} PRIVATE src/apps/windows/utf8.manifest)
            target_sources(asr_windows_dictation PRIVATE src/apps/windows/utf8.manifest)
        endif()
    else()
        find_package(SQLite3 3.38 REQUIRED)
    endif()
    add_library(asr_file_tasks STATIC src/adapters/persistence/sqlite/file_task_store.cpp)
    target_include_directories(asr_file_tasks PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
    target_link_libraries(asr_file_tasks PRIVATE SQLite::SQLite3)
    target_compile_options(asr_file_tasks PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8> $<$<NOT:$<CXX_COMPILER_ID:MSVC>>:-Wall -Wextra -Wpedantic>)
    target_sources(${ASR_TARGET_NAME} PRIVATE src/apps/cli/file_task_command.cpp
        src/apps/engine/file_task_runner.cpp src/adapters/platform/worker_process.cpp)
    target_link_libraries(${ASR_TARGET_NAME} PRIVATE asr_file_tasks)
endif()
if(BUILD_TESTING)
    include(tools/cmake/tests.cmake)
endif()
