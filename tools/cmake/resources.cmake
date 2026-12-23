# Build the same runtime payload for CLI installs and both macOS apps.
set(resources "${CMAKE_CURRENT_BINARY_DIR}/asr-resources")
set(index "")
set(scripts library_cli.py apps/cli/library.py apps/cli/plan.py apps/cli/batch.py apps/cli/setup.py portable_qwen.py domains/models/portable.py agent.py apps/mcp/launch.sh modelctl.py live_translation.py
    adapters/translation/__init__.py adapters/translation/live_translation.py
    domains/translation/__init__.py domains/translation/delivery.py domains/translation/quality.py
    apps/__init__.py domains/__init__.py domains/transcripts/__init__.py
    adapters/__init__.py adapters/recognition/__init__.py
    adapters/model_sources/cache.py adapters/model_sources/migration.py
    domains/models/catalog.py domains/models/registry/models.json
    domains/transcripts/paragraph_audio.py domains/transcripts/search.py)
file(GLOB workers CONFIGURE_DEPENDS RELATIVE "${CMAKE_CURRENT_SOURCE_DIR}/src"
    "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/mcp/*.py"
    "${CMAKE_CURRENT_SOURCE_DIR}/src/adapters/remote/*.py"
    "${CMAKE_CURRENT_SOURCE_DIR}/src/adapters/recognition/qwen/*.py")
list(APPEND scripts ${workers})
foreach(script IN LISTS scripts)
    set(source "${CMAKE_CURRENT_SOURCE_DIR}/src/${script}")
    configure_file("${source}" "${resources}/${script}" COPYONLY)
    file(SHA256 "${source}" digest)
    string(APPEND index "${script}=${digest}\n")
endforeach()
string(SHA256 resource_id "${index}")
file(WRITE "${resources}/resource.key" "${resource_id}")
install(DIRECTORY "${resources}" DESTINATION bin
        PATTERN "__pycache__" EXCLUDE PATTERN ".DS_Store" EXCLUDE)
