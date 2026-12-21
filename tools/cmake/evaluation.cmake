# Developer-only candidates and their tests.
add_executable(live_replay_candidate EXCLUDE_FROM_ALL lab/experiments/recognition/live_replay.cpp
    ${ASR_ENGINE_SOURCES})
target_include_directories(live_replay_candidate PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(live_replay_candidate PRIVATE whisper asr_sherpa Threads::Threads)
target_compile_options(live_replay_candidate PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_executable(vad_transcriber_candidate EXCLUDE_FROM_ALL lab/experiments/recognition/vad_transcriber.cpp
    ${ASR_FILE_SOURCES} src/domains/transcripts/output.cpp)
target_include_directories(vad_transcriber_candidate PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(vad_transcriber_candidate PRIVATE whisper asr_sherpa Threads::Threads)
target_compile_options(vad_transcriber_candidate PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
get_target_property(asr_sources ${ASR_TARGET_NAME} SOURCES)
get_target_property(asr_libraries ${ASR_TARGET_NAME} LINK_LIBRARIES)
foreach(candidate IN ITEMS whisper_vad_candidate whisper_no_history_candidate)
    add_executable(${candidate} EXCLUDE_FROM_ALL ${asr_sources})
    target_include_directories(${candidate} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
    target_link_libraries(${candidate} PRIVATE ${asr_libraries})
    target_compile_options(${candidate} PRIVATE
        $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
        $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
    target_compile_definitions(${candidate} PRIVATE ASR_VERSION="${ASR_APP_VERSION}")
endforeach()
target_compile_definitions(whisper_vad_candidate PRIVATE
    ASR_EXPERIMENT_VAD_THRESHOLD=0.3f)
target_compile_definitions(whisper_no_history_candidate PRIVATE ASR_EXPERIMENT_NO_HISTORY=1)
foreach(candidate IN ITEMS qwen_candidate qwen_short_candidate sensevoice_candidate
        funasr_nano_candidate funasr_nano_short_candidate funasr_nano_pause_candidate
        firered_ctc_candidate firered_aed_candidate firered_aed_gap_candidate
        firered_aed_restart_candidate)
    add_executable(${candidate} EXCLUDE_FROM_ALL
        lab/experiments/recognition/native_candidate.cpp src/adapters/media/audio.cpp $<TARGET_OBJECTS:asr_rules>)
    target_include_directories(${candidate} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
    target_link_libraries(${candidate} PRIVATE whisper asr_sherpa)
    target_compile_options(${candidate} PRIVATE
        $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
        $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
endforeach()
target_compile_definitions(qwen_short_candidate PRIVATE ASR_CANDIDATE_SHORT_WINDOWS=1)
target_compile_definitions(sensevoice_candidate PRIVATE ASR_CANDIDATE_SENSEVOICE=1)
target_compile_definitions(firered_ctc_candidate PRIVATE ASR_CANDIDATE_FIRERED_CTC=1)
target_compile_definitions(firered_aed_candidate PRIVATE ASR_CANDIDATE_FIRERED_AED=1)
target_compile_definitions(firered_aed_gap_candidate PRIVATE
    ASR_CANDIDATE_FIRERED_AED=1 ASR_CANDIDATE_GAP_WINDOWS=1)
target_compile_definitions(firered_aed_restart_candidate PRIVATE
    ASR_CANDIDATE_FIRERED_AED=1 ASR_CANDIDATE_RESTART_WINDOWS=1)
target_compile_definitions(funasr_nano_candidate PRIVATE ASR_CANDIDATE_FUNASR_NANO=1)
target_compile_definitions(funasr_nano_short_candidate PRIVATE
    ASR_CANDIDATE_FUNASR_NANO=1 ASR_CANDIDATE_SHORT_WINDOWS=1)
target_compile_definitions(funasr_nano_pause_candidate PRIVATE
    ASR_CANDIDATE_FUNASR_NANO=1 ASR_CANDIDATE_PAUSE_WINDOWS=1)
set(ASR_EVALUATION_ONNX_INCLUDE_DIR "" CACHE PATH "ONNX Runtime 1.28.2 headers for native beam experiments")
set(asr_evaluation_level_filter "dynaudnorm=f=500:g=31:p=0.95:m=10")
if(APPLE AND ASR_EVALUATION_ONNX_INCLUDE_DIR)
    foreach(profile IN ITEMS beam1 beam3 beam3_level beam3_fp32 beam3_restart)
        if(profile STREQUAL "beam1")
            set(width 1)
        else()
            set(width 3)
        endif()
        set(candidate firered_aed_${profile}_candidate)
        add_executable(${candidate} EXCLUDE_FROM_ALL lab/experiments/recognition/native_candidate.cpp
            lab/experiments/recognition/firered_beam.cpp src/adapters/media/audio.cpp $<TARGET_OBJECTS:asr_rules>)
        target_include_directories(${candidate} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
        target_include_directories(${candidate} SYSTEM PRIVATE ${ASR_EVALUATION_ONNX_INCLUDE_DIR})
        target_link_libraries(${candidate} PRIVATE whisper asr_sherpa)
        target_compile_definitions(${candidate} PRIVATE ASR_CANDIDATE_FIRERED_AED=1
            ASR_CANDIDATE_BEAM_SIZE=${width})
        if(profile STREQUAL "beam3_restart")
            target_compile_definitions(${candidate} PRIVATE ASR_CANDIDATE_RESTART_WINDOWS=1)
        else()
            target_compile_definitions(${candidate} PRIVATE ASR_CANDIDATE_GAP_WINDOWS=1)
        endif()
        target_compile_options(${candidate} PRIVATE -Wall -Wextra -Wpedantic)
        if(profile STREQUAL "beam3_level")
            target_compile_definitions(${candidate} PRIVATE
                ASR_EXPERIMENT_AUDIO_FILTER="${asr_evaluation_level_filter}")
        endif()
        if(profile STREQUAL "beam3_fp32")
            target_compile_definitions(${candidate} PRIVATE ASR_CANDIDATE_FIRERED_FP32=1)
        endif()
    endforeach()
endif()
add_executable(token_beam_test lab/experiments/recognition/token_beam_test.cpp)
target_compile_options(token_beam_test PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_test(NAME token_beam COMMAND token_beam_test)
add_executable(native_windows_test lab/experiments/recognition/native_windows_test.cpp)
target_include_directories(native_windows_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_options(native_windows_test PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_test(NAME native_windows COMMAND native_windows_test)
add_executable(sortformer_state_test
    lab/experiments/meetings/sortformer_state_test.cpp lab/experiments/meetings/sortformer_state.cpp)
target_compile_options(sortformer_state_test PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_test(NAME sortformer_state COMMAND sortformer_state_test)
add_executable(diarization_candidate EXCLUDE_FROM_ALL
    lab/experiments/meetings/diarization_candidate.cpp src/adapters/media/audio.cpp $<TARGET_OBJECTS:asr_rules>)
target_include_directories(diarization_candidate PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(diarization_candidate PRIVATE asr_sherpa)
target_compile_options(diarization_candidate PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
include(tools/cmake/speaker_experiments.cmake)
set(ASR_EVALUATION_NEMO_SDK "" CACHE PATH "Developer-only NeMo-Speech SDK prefix")
if(ASR_EVALUATION_NEMO_SDK)
    find_library(ASR_NEMO_C_LIBRARY NAMES nemo_speech_asr_c
        PATHS "${ASR_EVALUATION_NEMO_SDK}/lib" NO_DEFAULT_PATH REQUIRED)
    add_executable(nemotron_candidate EXCLUDE_FROM_ALL
        lab/experiments/recognition/nemotron_candidate.cpp src/adapters/media/audio.cpp)
    target_include_directories(nemotron_candidate PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
    target_include_directories(nemotron_candidate SYSTEM PRIVATE
        "${ASR_EVALUATION_NEMO_SDK}/include")
    target_link_libraries(nemotron_candidate PRIVATE ${ASR_NEMO_C_LIBRARY})
    target_compile_options(nemotron_candidate PRIVATE
        $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
        $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
endif()
foreach(candidate IN ITEMS vad_candidate vad_level_candidate)
    add_executable(${candidate} EXCLUDE_FROM_ALL
        lab/experiments/recognition/vad_candidate.cpp src/adapters/media/audio.cpp $<TARGET_OBJECTS:asr_rules> src/domains/transcription/vad.cpp)
    target_include_directories(${candidate} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
    target_link_libraries(${candidate} PRIVATE whisper asr_sherpa)
    target_compile_options(${candidate} PRIVATE
        $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
        $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
endforeach()
target_compile_definitions(vad_level_candidate PRIVATE
    ASR_EXPERIMENT_AUDIO_FILTER="${asr_evaluation_level_filter}")
