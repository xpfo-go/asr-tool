#!/bin/bash
# Installed as asr-file beside a local trial. Preserve the caller's working
# directory so relative media paths have the same meaning for CLI and MCP.
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd -P)"
app="$root/ASR 文件转写.app"
cli="$app/Contents/MacOS/asr-tool"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
export ASR_QWEN_HOME="$root/qwen"
export PYTHONDONTWRITEBYTECODE=1
if [[ ! -x "$cli" || "$(/usr/bin/plutil -extract ASRFileDraftHome raw "$app/Contents/Info.plist")" != "$ASR_QWEN_HOME" ]]; then
    echo '请将文件试用目录放回构建时的位置，并保留应用与 qwen 目录。' >&2
    exit 1
fi
case "${1:-}" in
    task)
        exec "$cli" "$@"
        ;;
    mcp)
        shift
        exec uv run --offline --script "$root/apps/mcp/server.py" --asr "$cli" "$@"
        ;;
    verify)
        cd "$root"
        /usr/bin/codesign --verify --deep --strict "$app"
        for part in venv model aligner overlap-model; do
            if [[ "$part" == overlap-model && ! -e runtime/overlap-model && ! -L qwen/overlap-model ]]; then
                continue
            fi
            [[ -d "runtime/$part" && ! -L "runtime/$part" && "qwen/$part" -ef "runtime/$part" ]] || {
                echo "本地模型目录无效：qwen/$part" >&2
                exit 1
            }
        done
        /usr/bin/shasum -a 256 --check --quiet SHA256SUMS
        runtime/venv/bin/python -I -B -c 'import mlx.core, mlx_audio'
        ffmpeg -version >/dev/null
        ffprobe -version >/dev/null
        echo '文件试用版签名、清单、模型目录、MLX 与 FFmpeg 检查通过。'
        ;;
    *)
        echo 'Usage: asr-file verify | task ... | mcp [TRANSCRIPT ...] [--audio RECORDING] [--task ID]' >&2
        exit 2
        ;;
esac
