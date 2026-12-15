execute_process(
    COMMAND "${AUDIO_TEST}" "${FAKE_FFMPEG_DIRECTORY}"
    RESULT_VARIABLE status
    OUTPUT_VARIABLE output
    ERROR_VARIABLE diagnostics)
if(NOT status STREQUAL "0")
    message(FATAL_ERROR "Audio tests failed (${status}): ${diagnostics}")
endif()
if(NOT output STREQUAL "")
    message(FATAL_ERROR "Audio decoding wrote diagnostics to the result stream: ${output}")
endif()
