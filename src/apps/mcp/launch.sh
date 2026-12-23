#!/bin/bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
export ASR_AGENT_ENTRY=mcp
if [[ "${3:-}" == --http ]]; then export ASR_AGENT_ENTRY=serve; fi
export PATH="${PATH:-}:/opt/homebrew/bin:/usr/local/bin"
command -v uv >/dev/null || { echo "Install uv before starting MCP or HTTP." >&2; exit 1; }
if [[ "${ASR_OFFLINE:-0}" == 1 || "${HF_HUB_OFFLINE:-0}" == 1 ]]; then export UV_OFFLINE=1; fi
script="$(cd "$(dirname "$0")/../.." && pwd -P)/agent.py"
dir="$(dirname "$script")"
while [[ "$dir" != "/" ]]; do
    if [[ "${dir##*/}" == build && -f "$dir/../tools/dev" ]]; then
        if command -v sha256sum >/dev/null; then
            key="$(sha256sum "$script" | cut -c1-16)"
        else
            key="$(shasum -a 256 "$script" | cut -c1-16)"
        fi
        env_dir="$dir/../.venv/mcp-$key"
        if [[ ! -x "$env_dir/bin/python" || ! -f "$env_dir/.ready" ]]; then
            uv venv --quiet --allow-existing --python 3.12 "$env_dir" >&2
            uv export --quiet --script "$script" --no-header | uv pip install --quiet --python "$env_dir/bin/python" -r - >&2
            touch "$env_dir/.ready"
        fi
        exec "$env_dir/bin/python" -B "$script" "$@"
    fi
    dir="$(dirname "$dir")"
done
exec uv run --quiet --python 3.12 --script "$script" "$@"
