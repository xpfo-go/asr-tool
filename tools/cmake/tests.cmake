find_package(Threads REQUIRED)
# Tests compile product sources too. Use UTF-8 even on a GBK Windows host.
add_compile_options($<$<COMPILE_LANG_AND_ID:CXX,MSVC>:/utf-8>)
find_package(Python3 COMPONENTS Interpreter QUIET)
if(Python3_Interpreter_FOUND)
    add_test(NAME resident_lifetime COMMAND "${Python3_EXECUTABLE}" -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/resident_test.py")
    set_tests_properties(resident_lifetime PROPERTIES TIMEOUT 30)
    add_test(NAME portable_qwen COMMAND "${Python3_EXECUTABLE}" -B
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/portable_qwen_test.py")
    add_test(NAME cli_model_output COMMAND "${Python3_EXECUTABLE}"
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/cli_model_output.py" "$<TARGET_FILE:${ASR_TARGET_NAME}>")
    set_tests_properties(cli_model_output PROPERTIES TIMEOUT 30)
    # This suite spawns a fresh Python process for each simulated translation
    # worker. Keep the individual delivery deadlines separate from the suite budget.
    add_test(NAME live_translation COMMAND "${Python3_EXECUTABLE}" -u
        "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/live_translation_test.py" -v)
    set_tests_properties(live_translation PROPERTIES TIMEOUT 180)
endif()
if(TARGET asr_file_tasks)
    if(Python3_Interpreter_FOUND)
        add_test(NAME batch_watch COMMAND "${Python3_EXECUTABLE}" -B
            "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/batch_watch.py")
        add_test(NAME library_cli COMMAND "${Python3_EXECUTABLE}" -B
            "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/library_cli.py" "$<TARGET_FILE:${ASR_TARGET_NAME}>")
        set_tests_properties(library_cli PROPERTIES TIMEOUT 90)
    endif()
    add_executable(file_task_store_test src/domains/jobs/tests/file_task_store_test.cpp)
    target_link_libraries(file_task_store_test PRIVATE asr_file_tasks Threads::Threads)
    target_compile_options(file_task_store_test PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8> $<$<NOT:$<CXX_COMPILER_ID:MSVC>>:-Wall -Wextra -Wpedantic>)
    add_test(NAME file_task_store COMMAND file_task_store_test)
    set_tests_properties(file_task_store PROPERTIES TIMEOUT 20)
    if(APPLE AND Python3_Interpreter_FOUND)
        add_test(NAME live_capture_drain COMMAND "${Python3_EXECUTABLE}"
            "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/live_capture_drain.py")
        set_tests_properties(live_capture_drain PROPERTIES TIMEOUT 45)
        add_executable(qwen_live_test src/domains/dictation/tests/qwen_live_test.cpp src/adapters/recognition/qwen/qwen_live.cpp $<TARGET_OBJECTS:asr_rules>)
        target_include_directories(qwen_live_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
        target_compile_options(qwen_live_test PRIVATE -Wall -Wextra -Wpedantic)
        add_test(NAME qwen_live COMMAND qwen_live_test "${Python3_EXECUTABLE}"
            "${CMAKE_CURRENT_SOURCE_DIR}/src/adapters/recognition/qwen")
        set_tests_properties(qwen_live PROPERTIES TIMEOUT 15)
        add_test(NAME file_task_publication COMMAND "${Python3_EXECUTABLE}"
            "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/file_task_publication.py" "$<TARGET_FILE:${ASR_TARGET_NAME}>")
        set_tests_properties(file_task_publication PROPERTIES TIMEOUT 30)
    endif()
    if(Python3_Interpreter_FOUND)
        add_test(NAME file_task_subtitles COMMAND "${Python3_EXECUTABLE}"
            "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/file_task_subtitles.py" "$<TARGET_FILE:${ASR_TARGET_NAME}>")
        set_tests_properties(file_task_subtitles PROPERTIES TIMEOUT 20)
        add_test(NAME task_directory_init COMMAND "${Python3_EXECUTABLE}"
            "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/task_directory_init.py" "$<TARGET_FILE:${ASR_TARGET_NAME}>")
        set_tests_properties(task_directory_init PROPERTIES TIMEOUT 10)
        add_test(NAME portable_task_retry COMMAND "${Python3_EXECUTABLE}" -B
            "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/portable_task_retry.py" "$<TARGET_FILE:${ASR_TARGET_NAME}>")
        set_tests_properties(portable_task_retry PROPERTIES TIMEOUT 60)
    endif()
endif()
foreach(tool IN ITEMS curl unzip)
    add_executable(fake_${tool} tests/fixtures/fake_model_tool.cpp)
    set_target_properties(fake_${tool} PROPERTIES OUTPUT_NAME ${tool}
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/model-test-tools")
    target_compile_options(fake_${tool} PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8>)
endforeach()
add_executable(model_manager_test src/domains/models/tests/model_manager_test.cpp src/domains/models/model_manager.cpp)
target_include_directories(model_manager_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(model_manager_test PRIVATE Threads::Threads)
target_compile_options(model_manager_test PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_dependencies(model_manager_test fake_curl fake_unzip)
add_test(NAME model_manager COMMAND model_manager_test "$<TARGET_FILE_DIR:fake_curl>")
set_tests_properties(model_manager PROPERTIES TIMEOUT 30)
add_executable(fake_ffmpeg tests/fixtures/fake_ffmpeg.cpp)
set_target_properties(fake_ffmpeg PROPERTIES OUTPUT_NAME ffmpeg
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/audio-test-tools")
add_executable(audio_test src/domains/transcription/tests/audio_test.cpp src/adapters/media/audio.cpp)
target_include_directories(audio_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
foreach(target IN ITEMS fake_ffmpeg audio_test)
    target_compile_options(${target} PRIVATE
        $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
        $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
endforeach()
add_dependencies(audio_test fake_ffmpeg)
add_test(NAME audio COMMAND ${CMAKE_COMMAND}
    "-DAUDIO_TEST=$<TARGET_FILE:audio_test>"
    "-DFAKE_FFMPEG_DIRECTORY=$<TARGET_FILE_DIR:fake_ffmpeg>"
    -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/audio_validation.cmake")
add_executable(streaming_test src/domains/dictation/tests/streaming_test.cpp src/adapters/recognition/zipformer/streaming.cpp src/domains/dictation/live.cpp $<TARGET_OBJECTS:asr_rules>)
target_include_directories(streaming_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_include_directories(streaming_test SYSTEM PRIVATE ${sherpa_headers_SOURCE_DIR})
target_link_libraries(streaming_test PRIVATE Threads::Threads)
target_compile_options(streaming_test PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_test(NAME streaming COMMAND streaming_test)
set_tests_properties(streaming PROPERTIES TIMEOUT 15)
add_executable(whisper_decoder_test src/domains/transcription/tests/whisper_decoder_test.cpp src/adapters/recognition/whisper/whisper_decoder.cpp $<TARGET_OBJECTS:asr_rules>)
target_include_directories(whisper_decoder_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(whisper_decoder_test PRIVATE whisper)
add_test(NAME whisper_decoder COMMAND whisper_decoder_test)
add_executable(whisper_cancellation_test src/domains/transcription/tests/whisper_cancellation_test.cpp
    src/adapters/recognition/whisper/whisper_decoder.cpp $<TARGET_OBJECTS:asr_rules>)
target_include_directories(whisper_cancellation_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_definitions(whisper_cancellation_test PRIVATE
    whisper_pcm_to_mel=test_whisper_pcm_to_mel
    whisper_lang_auto_detect=test_whisper_lang_auto_detect
    whisper_full=test_whisper_full
    asr_whisper_full_retry_current_window=test_whisper_full_retry_current_window
    asr_whisper_full_reuse_language_encoder=test_whisper_full_reuse_language_encoder)
target_link_libraries(whisper_cancellation_test PRIVATE whisper)
add_test(NAME whisper_cancellation COMMAND whisper_cancellation_test)
add_executable(transcriber_decoder_test src/domains/transcription/tests/transcriber_decoder_test.cpp
    ${ASR_FILE_SOURCES})
target_include_directories(transcriber_decoder_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(transcriber_decoder_test PRIVATE whisper asr_sherpa Threads::Threads)
add_dependencies(transcriber_decoder_test fake_ffmpeg)
add_test(NAME transcriber_decoder COMMAND transcriber_decoder_test "$<TARGET_FILE_DIR:fake_ffmpeg>")
add_executable(firered_result_test lab/experiments/recognition/firered_result_test.cpp $<TARGET_OBJECTS:asr_rules>)
target_include_directories(firered_result_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
add_test(NAME firered_result COMMAND firered_result_test)
if(APPLE)
    add_executable(firered_transcriber_candidate EXCLUDE_FROM_ALL
        lab/experiments/recognition/firered_transcriber.cpp
        ${ASR_FILE_SOURCES} src/domains/transcripts/output.cpp)
    target_include_directories(firered_transcriber_candidate PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
    target_link_libraries(firered_transcriber_candidate PRIVATE whisper asr_sherpa Threads::Threads)
endif()
add_executable(speech_detector_test src/domains/transcription/tests/speech_detector_test.cpp src/domains/transcription/speech_detector.cpp src/domains/transcription/vad.cpp)
target_include_directories(speech_detector_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(speech_detector_test PRIVATE whisper asr_sherpa)
add_test(NAME speech_detector COMMAND speech_detector_test)
add_executable(live_test src/domains/dictation/tests/live_test.cpp src/domains/dictation/live.cpp $<TARGET_OBJECTS:asr_rules> src/domains/transcripts/output.cpp)
target_include_directories(live_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(live_test PRIVATE Threads::Threads)
target_compile_options(live_test PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_test(NAME live COMMAND live_test)
set_tests_properties(live PROPERTIES TIMEOUT 15)
include(tools/cmake/evaluation.cmake)
add_executable(meeting_test src/domains/transcripts/tests/meeting_test.cpp $<TARGET_OBJECTS:asr_rules> src/domains/transcripts/output.cpp src/domains/models/model_manager.cpp)
target_include_directories(meeting_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_options(meeting_test PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_test(NAME meeting COMMAND meeting_test "${CMAKE_CURRENT_BINARY_DIR}/test-output")
add_executable(speaker_refinement_test src/domains/meetings/tests/speaker_refinement_test.cpp src/domains/meetings/speaker_refinement.cpp)
target_include_directories(speaker_refinement_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_options(speaker_refinement_test PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall -Wextra -Wpedantic>
    $<$<CXX_COMPILER_ID:MSVC>:/W4 /utf-8>)
add_test(NAME speaker_refinement COMMAND speaker_refinement_test)
add_test(NAME cli_validation COMMAND ${CMAKE_COMMAND}
    "-DASR_BINARY=$<TARGET_FILE:${ASR_TARGET_NAME}>"
    "-DTEST_DIRECTORY=${CMAKE_CURRENT_BINARY_DIR}/cli-test-output"
    -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/cli_validation.cmake")

add_executable(file_request_test src/domains/jobs/tests/file_request_test.cpp)
target_include_directories(file_request_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
add_test(NAME file_request COMMAND file_request_test)

add_executable(inference_test src/domains/transcription/tests/inference_test.cpp)
target_include_directories(inference_test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
add_test(NAME inference_selection COMMAND inference_test)
