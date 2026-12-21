#!/bin/bash
set -euo pipefail
repo="$(cd "$(dirname "$0")/../.." && pwd -P)"
[[ $# == 2 && ! -e "$2" && ! -L "$2" ]] || { echo 'Expected BUILD_DIR and a new output directory' >&2; exit 1; }
export ASR_DISTRIBUTION_BUILD=1
ASR_FILES_ONLY=1 ASR_RUN_TESTS="${ASR_RUN_TESTS:-1}" bash "$repo/tools/build/build-macos-app.sh" "$1"
ASR_FILES_ONLY=0 ASR_RUN_TESTS=0 bash "$repo/tools/build/build-macos-app.sh" "$1"
bash "$repo/tools/packaging/stage-macos.sh" "$1" "$2"
