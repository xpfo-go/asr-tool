#!/bin/bash
set -euo pipefail
repo_dir="$(cd "$(dirname "$0")/.." && pwd)"
build_dir="${1:-$repo_dir/build-macos-app}"
app_dir="$build_dir/ASR Dictation.app"
cmake -S "$repo_dir" -B "$build_dir" -DCMAKE_BUILD_TYPE=Release -DASR_ENABLE_CUDA=OFF
cmake --build "$build_dir" --target asr_desktop_service asr_tool --parallel 4
swift build --package-path "$repo_dir/macos" -c release
mkdir -p "$app_dir/Contents/MacOS" "$app_dir/Contents/Resources"
swift "$repo_dir/scripts/generate-macos-icon.swift" "$build_dir/AppIcon.iconset"
iconutil -c icns "$build_dir/AppIcon.iconset" -o "$app_dir/Contents/Resources/AppIcon.icns"
cp "$repo_dir/macos/.build/release/ASRDictation" "$app_dir/Contents/MacOS/ASRDictation"
cp "$build_dir/asr_desktop_service" "$app_dir/Contents/MacOS/asr-engine"
cp "$build_dir/asr-tool" "$app_dir/Contents/MacOS/asr-tool"
cp "$repo_dir/macos/Info.plist" "$app_dir/Contents/Info.plist"
cp "$repo_dir/docs/THIRD_PARTY_NOTICES.txt" "$app_dir/Contents/Resources/"
install -m 644 "$repo_dir/macos/.build/checkouts/TOMLDecoder/LICENSE.md" "$app_dir/Contents/Resources/TOMLDecoder-LICENSE.md"
chmod +x "$app_dir/Contents/MacOS/ASRDictation" "$app_dir/Contents/MacOS/asr-engine" "$app_dir/Contents/MacOS/asr-tool"
signing_identity="${ASR_CODESIGN_IDENTITY:-}"
if [[ -z "$signing_identity" ]]; then
    signing_identity="$(security find-identity -v -p codesigning | awk '/"Apple Development:/ { print $2; exit }')"
fi
signing_identity="${signing_identity:--}"
codesign --force --sign "$signing_identity" "$app_dir/Contents/MacOS/asr-engine"
codesign --force --sign "$signing_identity" "$app_dir/Contents/MacOS/asr-tool"
if [[ "$signing_identity" == "-" ]]; then
    codesign --force --sign - --identifier com.asrtool.dictation \
        --requirements '=designated => identifier "com.asrtool.dictation"' "$app_dir"
else
    codesign --force --sign "$signing_identity" --identifier com.asrtool.dictation "$app_dir"
fi
codesign --verify --deep --strict "$app_dir"
printf '%s\n' "$app_dir"
