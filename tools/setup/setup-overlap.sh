#!/bin/bash
# Link existing local dependencies for manual, offline overlap review.
set -euo pipefail
if [[ $# != 4 || "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo 'Usage on Apple Silicon: bash tools/setup/setup-overlap.sh MLX_VENV QWEN_17_8BIT TORCH_VENV MOSSFORMER2_DIR' >&2
  exit 1
fi
umask 077
repo="$(cd "$(dirname "$0")/../.." && pwd)"
root="${ASR_OVERLAP_HOME:-$HOME/Library/Application Support/asr-tool/overlap}"
[[ "$root" == /* && ! -e "$root" && ! -L "$root" ]] || {
  echo 'Choose a new absolute ASR_OVERLAP_HOME directory.' >&2
  exit 1
}
mlx="$(cd "$1" && pwd -P)"
model="$(cd "$2" && pwd -P)"
torch="$(cd "$3" && pwd -P)"
separator="$(cd "$4" && pwd -P)"
offline=(/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)')
"${offline[@]}" "$mlx/bin/python" -I -B - "$repo/src/adapters/recognition/qwen" "$model" <<'PY'
from importlib.metadata import version
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from qwen_mlx import LARGE_HASH, fingerprint
from forced_qwen import FILES
model = Path(sys.argv[2])
if version("mlx-audio") != "0.6.12" or version("mlx") != "0.32.5":
    raise SystemExit("Expected mlx-audio 0.6.12 and mlx 0.32.5")
if not all((model/name).is_file() for name in FILES) or fingerprint(model/"model.safetensors") != LARGE_HASH:
    raise SystemExit("Expected local Qwen3-ASR 1.7B 8-bit")
PY
"${offline[@]}" "$torch/bin/python" -I -B - "$repo/src/adapters/recognition/qwen" "$separator" <<'PY'
from importlib.metadata import version
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from overlap_audio import load_separator
if version("torch") != "2.9.1" or version("modelscope") != "1.30.0":
    raise SystemExit("Expected torch 2.9.1 and modelscope 1.30.0")
load_separator(Path(sys.argv[2]), device="mps")
PY
mkdir -p "$(dirname "$root")"
mkdir "$root"
mkdir "$root/asr"
ln -s "$mlx" "$root/venv"
ln -s "$torch" "$root/torch"
ln -s "$model" "$root/model"
ln -s "$separator" "$root/separator"
cp "$repo/src/adapters/recognition/qwen/"{qwen_mlx,draft_archive,overlap_audio,overlap_review}.py "$root/asr/"
printf 'Local overlap review ready in %s\n' "$root"
