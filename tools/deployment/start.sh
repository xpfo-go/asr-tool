#!/usr/bin/env bash
# Run from a checkout. Docker owns the runtime and its cache, not the host.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if ! command -v docker >/dev/null; then
  echo 'Install Docker first: https://docs.docker.com/get-started/get-docker/' >&2
  exit 1
fi
docker compose version >/dev/null || { echo 'Install Docker Compose v2.' >&2; exit 1; }
docker info >/dev/null || { echo 'Start the Docker engine and retry.' >&2; exit 1; }
profile=cpu
prepare=0
for option in "$@"; do
  case "$option" in
    --nvidia) profile=nvidia ;;
    --download-models) prepare=1 ;;
    *) echo 'Usage: bash tools/deployment/start.sh [--nvidia] [--download-models]' >&2; exit 2 ;;
  esac
done
compose=(docker compose -f "$root/tools/deployment/compose.yaml" --profile "$profile")
image=$("${compose[@]}" config --images "$profile")
if ! docker image inspect "$image" >/dev/null 2>&1; then
  "${compose[@]}" build "$profile"
fi
if [[ "$profile" == nvidia ]]; then
  "${compose[@]}" run --rm -T --entrypoint nvidia-smi nvidia -L || {
    echo 'Check the NVIDIA driver and NVIDIA Container Toolkit on the Docker host.' >&2
    exit 1
  }
fi
if (( prepare )); then
  # Feed exactly the same setup and verification code to the service's Python.
  ASR_TOOL_INSTALL_SOURCE_ONLY=1 source "$root/install.sh"
  installer_python() {
    "${compose[@]}" run --rm -T --entrypoint python3 "$profile" -I -B - /opt/asr/bin/asr-tool now
  }
  prepare_runtime /opt/asr/bin/asr-tool now
  export ASR_OFFLINE=1
fi
"${compose[@]}" up -d --no-build --wait "$profile"
