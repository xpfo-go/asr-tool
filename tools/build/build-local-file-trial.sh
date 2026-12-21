#!/bin/bash
# Freeze a local file trial from a dedicated Qwen setup on the same Mac.
set -euo pipefail
umask 077
if [[ $# != 3 || "$(uname -s)-$(uname -m)" != Darwin-arm64 ]]; then
    echo "Usage on Apple Silicon: bash tools/build/build-local-file-trial.sh QWEN_HOME BUILD_DIR NEW_TRIAL_DIR" >&2
    exit 1
fi
repo="$(cd "$(dirname "$0")/../.." && pwd -P)"
src="$(cd "$1" && pwd -P)"
python="$src/venv/bin/python"
[[ -x "$python" && -f "$src/model/model.safetensors" && -f "$src/aligner/model.safetensors" ]] || {
    echo "Expected a dedicated Qwen environment, 1.7B model and aligner." >&2
    exit 1
}
# Keep the existing trial intact, including when the destination is a symlink.
mkdir "$3"
out="$(cd "$3" && pwd -P)"
data="$out/runtime"
mkdir "$data"
clone_tree() {
    local source
    source="$(cd "$1" && pwd -P)"
    if [[ "$out/" == "$source/"* || -n "$(find "$source" -type l -print -quit)" ]]; then
        echo "Use a separate destination and self-contained input directories: $source" >&2
        exit 1
    fi
    # APFS copy-on-write. Changes in the experiment tree cannot alter this copy.
    mkdir -p "$2"
    /bin/cp -cR "$source/." "$2/"
}

# Rebuild the entry points so they never invoke the old virtual environment.
"$python" -I -B -m venv --without-pip "$data/venv"
packages="$("$python" -I -B -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
target="$("$data/venv/bin/python" -I -B -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
[[ "$target" == "$data/venv/"* && "$target" == */site-packages ]]
[[ "$packages" == "$(cd "$src/venv" && pwd -P)/"* && "$packages" == */site-packages ]]
clone_tree "$packages" "$target"
clone_tree "$src/model" "$data/model"
clone_tree "$src/aligner" "$data/aligner"
args=("$data/venv" "$data/model" "$data/aligner")
if [[ -e "$src/overlap-model" || -L "$src/overlap-model" ]]; then
    clone_tree "$src/overlap-model" "$data/overlap-model"
    args=(--overlap-hints "$data/overlap-model" "${args[@]}")
fi
export ASR_QWEN_HOME="$out/qwen"
bash "$repo/tools/setup/setup-qwen.sh" "${args[@]}"
[[ -f "$out/qwen/asr/bilingual.py" ]] || { echo "Expected the 1.7B model." >&2; exit 1; }

ASR_FILE_TRIAL_QWEN_HOME="$out/qwen" bash "$repo/tools/build/build-macos-app.sh" "$2"
app="ASR 文件转写.app"
ditto "$2/$app" "$out/$app"
codesign --verify --deep --strict "$out/$app"
mkdir -p "$out/modules/transcripts"
cp "$repo/modules/__init__.py" "$out/modules/"
cp "$repo/modules/transcripts/"{__init__,search}.py "$out/modules/transcripts/"
mkdir -p "$out/apps/mcp" "$out/tools/transcripts"
cp "$repo/apps/mcp/"{server,playback,file_tasks}.py "$out/apps/mcp/"
cp "$repo/tools/transcripts/"{paragraph_audio.py,fact_listening.py,fact_listening.html} "$out/tools/transcripts/"
install -m 700 "$repo/tools/packaging/file-trial.sh" "$out/asr-file"
(
    cd "$out"
    ./runtime/venv/bin/python -I -B -c 'import sys, importlib.metadata as m
print(sys.version, sys.base_prefix)
print(*sorted(d.name+"=="+d.version for d in m.distributions()), sep="\n")' > versions.txt
    find "$app" apps modules tools runtime qwen versions.txt asr-file -type f -print0 |
        xargs -0 shasum -a 256 > SHA256SUMS
)
printf 'Local trial ready in %s\n' "$out"
