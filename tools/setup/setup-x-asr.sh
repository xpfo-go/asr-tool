#!/bin/bash
# Install the optional 480 ms bilingual streaming weights on macOS.
set -euo pipefail
umask 077
if [[ $# -gt 1 || "$(uname -s)" != Darwin ]]; then
  echo "Usage on macOS: bash tools/setup/setup-x-asr.sh [local-model.tar.bz2]" >&2
  exit 1
fi
root="${ASR_X_ASR_HOME:-$HOME/Library/Application Support/asr-tool/x-asr}"
[[ "$root" == /* && ! -e "$root" && ! -L "$root" ]] || {
  echo "Choose an unused absolute ASR_X_ASR_HOME. Existing files are never replaced." >&2
  exit 1
}
parent="$(dirname "$root")"
mkdir -p "$parent"
temp="$(mktemp -d "$parent/.x-asr.XXXXXXXX")"
trap 'rm -rf "$temp"' EXIT
model=sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05
if [[ $# -eq 1 ]]; then
  cp -- "$1" "$temp/model.tar.bz2"
else
  curl --fail --location --proto '=https' --retry 2 --output "$temp/model.tar.bz2" \
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$model.tar.bz2"
fi
(
  cd "$temp"
  echo 'fa5f63d618e5a01526e275a358bb7772e403f84808a4769fba52cffd8160bf74  model.tar.bz2' | shasum -a 256 -c -
  tar -xjf model.tar.bz2 "$model/encoder.int8.onnx" "$model/decoder.onnx" \
    "$model/joiner.int8.onnx" "$model/tokens.txt" "$model/README.md"
)
mv -n "$temp/$model" "$root"
echo "X-ASR ready at $root"
