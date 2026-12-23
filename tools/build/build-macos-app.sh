#!/bin/bash
set -euo pipefail
repo_dir="$(cd "$(dirname "$0")/../.." && pwd)"
build_dir="${1:-$(python3 "$repo_dir/tools/dev" path)}"
scratch="$build_dir/swift"
export CCACHE_DIR="${CCACHE_DIR:-$repo_dir/build/cache/ccache}"
mkdir -p "$build_dir"
app_dir="$build_dir/ASR Dictation.app"
bundle_id=com.asrtool.dictation
files_only="${ASR_FILES_ONLY:-0}"
if [[ "$files_only" == 1 ]]; then
    app_dir="$build_dir/ASR 文件转写.app"
    bundle_id=com.asrtool.files
fi
cmake_args=(-S "$repo_dir" -B "$build_dir" -DCMAKE_BUILD_TYPE=Release -DASR_ENABLE_CUDA=OFF)
if [[ -n "${ASR_SHERPA_ROOT:-}" ]]; then
    [[ -d "$ASR_SHERPA_ROOT" ]] || {
        echo "ASR_SHERPA_ROOT must point to an existing static sherpa-onnx directory." >&2
        exit 1
    }
    cmake_args+=("-DASR_SHERPA_ROOT=$(cd "$ASR_SHERPA_ROOT" && pwd -P)")
fi
if [[ -n "${ASR_WHISPER_SOURCE_DIR:-}" ]]; then
    [[ -d "$ASR_WHISPER_SOURCE_DIR" ]] || {
        echo "ASR_WHISPER_SOURCE_DIR must point to an existing whisper.cpp source directory." >&2
        exit 1
    }
    cmake_args+=("-DFETCHCONTENT_SOURCE_DIR_WHISPER=$(cd "$ASR_WHISPER_SOURCE_DIR" && pwd -P)")
fi
if [[ -n "${ASR_SHERPA_HEADERS_SOURCE_DIR:-}" ]]; then
    [[ -d "$ASR_SHERPA_HEADERS_SOURCE_DIR" ]] || {
        echo "ASR_SHERPA_HEADERS_SOURCE_DIR must point to an existing sherpa-onnx headers directory." >&2
        exit 1
    }
    cmake_args+=("-DFETCHCONTENT_SOURCE_DIR_SHERPA_HEADERS=$(cd "$ASR_SHERPA_HEADERS_SOURCE_DIR" && pwd -P)")
fi
if [[ "${ASR_OFFLINE_BUILD:-0}" == 1 ]]; then
    cmake_args+=(-DFETCHCONTENT_FULLY_DISCONNECTED=ON -DFETCHCONTENT_UPDATES_DISCONNECTED=ON)
fi
cmake "${cmake_args[@]}"
if [[ "${ASR_RUN_TESTS:-0}" == 1 ]]; then
    # A package can pass its own signature and manifest checks while the CTest
    # executables are still absent. Build the complete tree before running the
    # test gate so a release candidate cannot silently skip native coverage.
    cmake --build "$build_dir" --parallel 4
    registered_tests="$(ctest --test-dir "$build_dir" --show-only=json-v1 | python3 -c 'import json,sys; print(len(json.load(sys.stdin).get("tests", [])))')"
    if [[ ! "$registered_tests" =~ ^[1-9][0-9]*$ ]]; then
        echo "ASR_RUN_TESTS=1 requires at least one registered CTest test in $build_dir." >&2
        exit 1
    fi
    ctest --test-dir "$build_dir" --output-on-failure -j2
    # The desktop engine is intentionally excluded from the default target.
    # Build the two shipped helpers explicitly after the test gate.
    cmake --build "$build_dir" --target asr_desktop_service asr_tool --parallel 4
    swift test --scratch-path "$scratch" --package-path "$repo_dir/src/apps/macos" --configuration release
else
    cmake --build "$build_dir" --target asr_desktop_service asr_tool --parallel 4
fi
# The app ships neither sherpa nor ONNX Runtime as dynamic libraries.
for helper in "$build_dir/asr_desktop_service" "$build_dir/asr-tool"; do
    dependencies="$(otool -L "$helper")"
    if grep -E '^[[:space:]]+([^[:space:]]*/)?lib(sherpa-onnx|onnxruntime)[^/]*\.dylib ' <<< "$dependencies" >&2; then
        echo "Cannot package $helper with external ASR libraries. Use the pinned static ASR_SHERPA_ROOT." >&2
        exit 1
    fi
done
swift build --scratch-path "$scratch" --package-path "$repo_dir/src/apps/macos" -c release
# Build a fresh bundle so retired payloads cannot enter a later release.
previous=""
if [[ -e "$app_dir" || -L "$app_dir" ]]; then
    previous="$(mktemp -d "$build_dir/previous-app.XXXXXXXX")"
    mv "$app_dir" "$previous/"
fi
mkdir -p "$app_dir/Contents/MacOS" "$app_dir/Contents/Resources"
swift "$repo_dir/tools/build/generate-macos-icon.swift" "$build_dir/AppIcon.iconset"
iconutil -c icns "$build_dir/AppIcon.iconset" -o "$app_dir/Contents/Resources/AppIcon.icns"
cp "$scratch/release/ASRDictation" "$app_dir/Contents/MacOS/ASRDictation"
cp "$build_dir/asr_desktop_service" "$app_dir/Contents/MacOS/asr-engine"
cp "$build_dir/asr-tool" "$app_dir/Contents/MacOS/asr-tool"
cp "$repo_dir/src/apps/macos/Info.plist" "$app_dir/Contents/Info.plist"
plist="$app_dir/Contents/Info.plist"
version="$(sed -n 's/^ASR_APP_VERSION:INTERNAL=//p' "$build_dir/CMakeCache.txt")"
[[ "$version" =~ ^([0-9]+\.[0-9]+\.[0-9]+)(-rc\.([0-9]+))?($|-) ]] || {
    echo "Unexpected ASR version: $version" >&2
    exit 1
}
short_version="${BASH_REMATCH[1]}"
build_number="${BASH_REMATCH[3]:-1}"
plutil -replace CFBundleShortVersionString -string "$short_version" "$plist"
plutil -replace CFBundleVersion -string "$build_number" "$plist"
plutil -insert ASRVersion -string "$version" "$plist"
if [[ "${ASR_DISTRIBUTION_BUILD:-0}" != 1 ]]; then
    bundle_id="$bundle_id.dev"
fi
plutil -replace CFBundleIdentifier -string "$bundle_id" "$plist"
if [[ "$files_only" == 1 ]]; then
    plutil -replace CFBundleDisplayName -string 'ASR 文件转写' "$plist"
    plutil -replace CFBundleName -string 'ASR 文件转写' "$plist"
    plutil -insert ASRFilesOnly -bool true "$plist"
    plutil -remove LSUIElement "$plist"
    plutil -remove NSMicrophoneUsageDescription "$plist"
fi
resources="$app_dir/Contents/Resources/asr-resources"
ditto "$build_dir/asr-resources" "$resources"
cp "$repo_dir/docs/06-licensing/THIRD_PARTY_NOTICES.txt" "$app_dir/Contents/Resources/"
install -m 644 "$scratch/checkouts/TOMLDecoder/LICENSE.md" "$app_dir/Contents/Resources/TOMLDecoder-LICENSE.md"
chmod +x "$app_dir/Contents/MacOS/ASRDictation" "$app_dir/Contents/MacOS/asr-engine" "$app_dir/Contents/MacOS/asr-tool"
signing_identity="${ASR_CODESIGN_IDENTITY:-}"
if [[ -z "$signing_identity" ]]; then
    signing_identity="$(security find-identity -v -p codesigning | awk '/"Apple Development:/ { print $2; exit }')"
fi
signing_identity="${signing_identity:--}"
sign_flags=(--timestamp=none)
if [[ "$signing_identity" == "Developer ID Application:"* ]]; then
    sign_flags=(--timestamp --options runtime)
fi
codesign --force "${sign_flags[@]}" --sign "$signing_identity" "$app_dir/Contents/MacOS/asr-engine"
codesign --force "${sign_flags[@]}" --sign "$signing_identity" "$app_dir/Contents/MacOS/asr-tool"
if [[ "$signing_identity" == "-" ]]; then
    codesign --force --sign - --identifier "$bundle_id" \
        --requirements "=designated => identifier \"$bundle_id\"" "$app_dir"
else
    codesign --force "${sign_flags[@]}" --sign "$signing_identity" --identifier "$bundle_id" "$app_dir"
fi
codesign --verify --deep --strict "$app_dir"
env -u DYLD_LIBRARY_PATH -u DYLD_FALLBACK_LIBRARY_PATH "$app_dir/Contents/MacOS/asr-tool" --version >/dev/null
if [[ -n "${previous:-}" ]]; then
    rm -rf -- "$previous"
fi
printf '%s\n' "$app_dir"
