# Build the patched Whisper translation unit from a private copy so source
# overrides and other build trees can share the same pinned checkout.
find_program(ASR_PATCH_EXECUTABLE patch REQUIRED)
get_target_property(whisper_source_dir whisper SOURCE_DIR)
get_target_property(whisper_sources whisper SOURCES)
if(NOT "whisper.cpp" IN_LIST whisper_sources)
    message(FATAL_ERROR "The pinned Whisper target no longer lists whisper.cpp")
endif()

set(whisper_patch "${CMAKE_CURRENT_LIST_DIR}/whisper-reuse-language-encoder.patch")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${whisper_patch}")
set(whisper_patched_source "${CMAKE_CURRENT_BINARY_DIR}/whisper-reuse/whisper.cpp")
configure_file("${whisper_source_dir}/whisper.cpp" "${whisper_patched_source}.tmp" COPYONLY)
execute_process(
    COMMAND "${ASR_PATCH_EXECUTABLE}" -s -f "${whisper_patched_source}.tmp" -i "${whisper_patch}"
    RESULT_VARIABLE whisper_patch_result
)
if(NOT whisper_patch_result EQUAL 0)
    message(FATAL_ERROR "Could not apply the Apple Silicon language encoder reuse patch to Whisper")
endif()
configure_file("${whisper_patched_source}.tmp" "${whisper_patched_source}" COPYONLY)

list(REMOVE_ITEM whisper_sources "whisper.cpp")
list(APPEND whisper_sources "${whisper_patched_source}")
set_property(TARGET whisper PROPERTY SOURCES "${whisper_sources}")
