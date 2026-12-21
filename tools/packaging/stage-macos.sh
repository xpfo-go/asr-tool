#!/bin/bash
set -euo pipefail
repo="$(cd "$(dirname "$0")/../.." && pwd -P)"
build="$1"
out="$2"
mkdir -p "$(dirname "$out")"
mkdir "$out"
for app in "ASR 文件转写.app" "ASR Dictation.app"; do
    ditto "$build/$app" "$out/$app"
    codesign --verify --deep --strict "$out/$app"
    "$out/$app/Contents/MacOS/asr-tool" --version
done
install -m 755 "$repo/tools/packaging/asr-file" "$out/asr-file"
cd "$out"
if [[ -n "$(find . \( -name '*.safetensors' -o -name '*.onnx' -o -name '*.bin' -o -name '*.gguf' -o -name pyvenv.cfg -o -name '*.wav' -o -name '*.sqlite3' \) -print -quit)" ]]; then
    echo 'Refusing to distribute weights or local data' >&2
    exit 1
fi
find "ASR 文件转写.app" asr-file -type f ! -name .DS_Store -print0 | xargs -0 shasum -a 256 > SHA256SUMS
find "ASR Dictation.app" -type f ! -name .DS_Store -print0 | xargs -0 shasum -a 256 > DICTATION.SHA256
