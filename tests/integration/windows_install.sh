#!/usr/bin/env bash
# Exercise the real Windows installer without downloading files or editing the user's PATH.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
ASR_TOOL_INSTALL_SOURCE_ONLY=1 source ./install.sh
is_windows || die "Run in Git Bash"
archive="$1"
version="v$(python -c 'import re,sys; print(re.search(r"ASR_APP_VERSION:INTERNAL=(.+)", open(sys.argv[1], encoding="utf-8").read())[1])' "$2/CMakeCache.txt")"
mkdir -p build/cache
fixture="$(mktemp -d "$PWD/build/cache/windows-install.XXXXXX")"
echo "Isolated installer fixture: $fixture"
export HOME="$fixture/测试 用户"
public="$HOME/.local/bin"
private="$(binary_install_dir)"
mkdir -p "$public"
export PATH="$public:$PATH"
download_asset() { cp "$archive" "$3"; }
ensure_windows_user_path() {
  [[ "$1" == "$private" ]] || exit 1
}
for file in msvcp140.dll vcruntime140.dll onnxruntime.dll ggml-cpu.dll cublas64_12.dll; do
  printf 'third party %s' "$file" > "$public/$file"
done
digest() {
  python -I -c 'from pathlib import Path
import sys, hashlib
for p in sorted(Path(sys.argv[1]).iterdir()):
    print(p.name, hashlib.sha256(p.read_bytes()).hexdigest())' "$public"
}
before="$(digest)"
install_or_update_binary "$version"
[[ "$before" == "$(digest)" ]]
ensure_path_configuration
grep -Fqx 'export PATH="$HOME/.local/share/asr-tool/cli:$PATH"' "$HOME/.bashrc"
check_entry() {
  [[ "$(command -v asr-tool)" == "$private/asr-tool" || "$(command -v asr-tool)" == "$private/asr-tool.exe" ]]
  [[ "$(asr-tool --version | tr -d '\r')" == "asr-tool ${version#v}" ]]
  python -I -c 'import subprocess, sys, shutil, pathlib
assert pathlib.Path(shutil.which("asr-tool")).samefile(pathlib.Path(sys.argv[1]) / "asr-tool.exe")
for cmd in (["asr-tool", "--version"], ["cmd.exe", "/d", "/c", "asr-tool --version"],
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "asr-tool --version"]):
    assert subprocess.check_output(cmd, timeout=30).decode().strip() == "asr-tool " + sys.argv[2]' "$private" "${version#v}"
}
check_entry
( download_asset() { die "Repeat install attempted a download"; }; install_or_update_binary "$version" )
[[ "$before" == "$(digest)" ]]
# Simulate an older installer with a shared executable, shim and marker.
printf 'legacy' > "$public/asr-tool"
printf 'legacy' > "$public/asr-tool.exe"
printf 'v3.4.1' > "$public/.asr-tool-release"
before="$(digest)"
printf 'v3.4.1' > "$(binary_release_marker)"
if install_or_update_binary v0.0.0; then die "Accepted wrong package version"; fi
[[ "$(cat "$(binary_release_marker)")" == v3.4.1 ]]
check_entry
install_or_update_binary "$version"
check_entry
[[ "$before" == "$(digest)" ]]
[[ "$(cat "$(binary_release_marker)")" == "$version" ]]
# Keep failed runs for inspection. A successful run owns only this mktemp directory.
rm -r -- "$fixture"
echo "Windows private installation, repeat, failed upgrade and migration passed"
