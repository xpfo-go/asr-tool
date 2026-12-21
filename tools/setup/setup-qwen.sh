#!/bin/bash
# Connect an existing, dedicated local MLX runtime and weights to Mac file tasks or live review.
set -euo pipefail
mode=file
hints=""
if [[ "${1:-}" == --live ]]; then
  mode=live
  shift
elif [[ "${1:-}" == --overlap-hints ]]; then
  [[ $# == 5 && -n "$2" && -n "$5" ]] || {
    echo 'Usage: bash tools/setup/setup-qwen.sh --overlap-hints MOSS_DIR VENV MODEL_DIR ALIGNER_DIR' >&2
    exit 1
  }
  hints="$(cd "$2" && pwd -P)"
  shift 2
fi
if [[ $# -lt 2 || $# -gt 3 || ( "$mode" == live && $# != 2 ) || "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo 'Usage on Apple Silicon: bash tools/setup/setup-qwen.sh [--live] VENV MODEL_DIR [ALIGNER_DIR]' >&2
  exit 1
fi
umask 077
repo="$(cd "$(dirname "$0")/../.." && pwd)"
root="${ASR_QWEN_HOME:-$HOME/Library/Application Support/asr-tool/qwen}"
if [[ "$mode" == live ]]; then
  root="${ASR_QWEN_LIVE_HOME:-$HOME/Library/Application Support/asr-tool/qwen-live}"
fi
[[ "$root" == /* && ! -e "$root" && ! -L "$root" ]] || {
  echo "Choose an unused absolute Qwen directory. Existing files are never replaced." >&2
  exit 1
}
venv="$(cd "$1" && pwd -P)"
model="$(cd "$2" && pwd -P)"
aligner=""
if [[ $# == 3 ]]; then aligner="$(cd "$3" && pwd -P)"; fi
variant="$(/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$venv/bin/python" -I -B - "$repo/src/adapters/recognition/qwen" "$model" "$aligner" "$mode" "$hints" <<'PY'
from importlib.metadata import version
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from qwen_mlx import LARGE_HASH, Q8_HASH
from forced_qwen import FILES, digest, load_aligner
if version("mlx-audio") != "0.6.12" or version("mlx") != "0.32.5":
    raise SystemExit("Expected mlx-audio 0.6.12 and mlx 0.32.5")
model = Path(sys.argv[2])
if not all((model/name).is_file() for name in FILES):
    raise SystemExit("Incomplete local Qwen model")
weights = digest(model/"model.safetensors")
if sys.argv[4] == "live" and weights != Q8_HASH:
    raise SystemExit("Live review requires Qwen3-ASR 0.6B 8-bit")
if weights not in (LARGE_HASH, Q8_HASH):
    raise SystemExit("Expected local Qwen3-ASR 1.7B or 0.6B 8-bit weights")
if sys.argv[5]:
    from moss_meeting import verify_model
    if weights != LARGE_HASH:
        raise SystemExit("Overlap hints require Qwen3-ASR 1.7B 8-bit")
    verify_model(Path(sys.argv[5]))
if sys.argv[3]:
    load_aligner(sys.argv[3])
print("large" if weights == LARGE_HASH else "small")
PY
)"
mkdir -p "$(dirname "$root")"
mkdir "$root"
mkdir "$root/asr"
ln -s "$venv" "$root/venv"
ln -s "$model" "$root/model"
if [[ -n "$aligner" ]]; then ln -s "$aligner" "$root/aligner"; fi
cp "$repo/src/adapters/recognition/qwen/"{qwen_mlx,draft_archive,forced_qwen}.py "$root/asr/"
if [[ "$mode" == live ]]; then
  cp "$repo/src/adapters/recognition/qwen/qwen_live.py" "$root/asr/"
  printf 'Local Qwen live worker ready in %s\n' "$root"
  exit 0
fi
cp "$repo/src/domains/transcripts/paragraph_audio.py" "$root/asr/"
if [[ "$variant" == large ]]; then cp "$repo/src/adapters/recognition/qwen/bilingual.py" "$root/asr/"; fi
if [[ -n "$hints" ]]; then
  cp "$repo/src/adapters/recognition/qwen/"{moss_meeting,overlap_hints}.py "$root/asr/"
  ln -s "$hints" "$root/overlap-model"
fi
cp "$repo/src/adapters/recognition/qwen/"{qwen_task,speaker_draft,speaker_review,fact_review,compare_drafts}.py "$root/asr/"
printf 'Local Qwen draft worker ready in %s\n' "$root"
