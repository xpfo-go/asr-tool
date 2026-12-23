#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
script_path="$repo_root/install.sh"

assert_eq() {
  local expected="$1"
  local actual="$2"
  if [[ "$expected" != "$actual" ]]; then
    echo "expected: $expected"
    echo "actual:   $actual"
    exit 1
  fi
}

[[ -f "$script_path" ]] || {
  echo "missing install.sh"
  exit 1
}

ASR_TOOL_INSTALL_SOURCE_ONLY=1 source "$script_path"
ASR_TOOL_INSTALL_SOURCE_ONLY=1 bash < "$script_path" >/dev/null

assert_eq "" "$(selected_skill_targets --cli-only)"
assert_eq "Codex|root one/skills" "$(CODEX_HOME='root one' selected_skill_targets --codex)"
assert_eq "Claude|root two/skills" "$(CLAUDE_CONFIG_DIR='root two' selected_skill_targets --claude)"
assert_eq "2" "$(selected_skill_targets --both | grep -c '|')"
if (selected_skill_targets --unknown) 2>/dev/null; then exit 1; fi
(
  resolve_latest_release_tag() { echo vtest; }
  ensure_path_configuration() { :; }
  ensure_ffmpeg() { :; }
  install_or_update_binary() { echo 'CLI installed'; }
  install_or_update_skill() { echo 'Unexpected skill'; exit 1; }
  main --cli-only
) | grep 'CLI installed' >/dev/null

stdin_home="$(mktemp -d "${TMPDIR:-/tmp}/asr-tool-stdin-home.XXXXXX")"
stdin_status=0
stdin_output="$(HOME="$stdin_home" ASR_TOOL_RELEASE_TAG=vtest bash < "$script_path" 2>&1)" || stdin_status=$?
rm -rf "$stdin_home"
assert_eq "1" "$stdin_status"
[[ "$stdin_output" == *'[INFO] Latest release: vtest'* ]] || {
  echo "stdin execution did not enter main"
  echo "$stdin_output"
  exit 1
}
[[ "$stdin_output" == *'No supported skill roots detected'* ]] || {
  echo "stdin execution did not reach skill-root detection"
  echo "$stdin_output"
  exit 1
}
[[ "$stdin_output" != *'Ensured PATH contains'* ]] || {
  echo "stdin execution continued after target detection failure"
  echo "$stdin_output"
  exit 1
}
[[ "$stdin_output" != *'unbound variable'* ]] || {
  echo "stdin execution hit an unbound variable after target detection failure"
  echo "$stdin_output"
  exit 1
}

legacy_root="$(mktemp -d "${TMPDIR:-/tmp}/asr-tool-legacy.XXXXXX")"
legacy_skill_dir="$legacy_root/asr-tool"
unrelated_dir="$legacy_root/unrelated"
mkdir -p "$legacy_skill_dir/src" "$unrelated_dir"
touch "$legacy_skill_dir/SKILL.md" "$legacy_skill_dir/README.md" "$legacy_skill_dir/CMakeLists.txt" "$legacy_skill_dir/src/main.cpp"
looks_like_legacy_skill_dir "$legacy_skill_dir"
! looks_like_legacy_skill_dir "$unrelated_dir"
legacy_backup_dir="$(backup_legacy_skill_dir "$legacy_skill_dir")"
[[ ! -e "$legacy_skill_dir" ]] || {
  echo "legacy skill dir was not moved away"
  exit 1
}
[[ -f "$legacy_backup_dir/SKILL.md" ]] || {
  echo "legacy skill backup missing expected contents"
  exit 1
}
rm -rf "$legacy_root"

assert_eq "asr-tool-macos-arm64.zip" "$(release_asset_name macOS arm64)"
assert_eq "asr-tool-linux-x86_64.zip" "$(release_asset_name Linux x86_64)"
assert_eq "asr-tool-windows-x86_64.zip" "$(release_asset_name Windows x86_64)"
assert_eq "asr-tool" "$(release_binary_name macOS)"
assert_eq "asr-tool.exe" "$(release_binary_name Windows)"

original_home="$HOME"
temp_home="$(mktemp -d "${TMPDIR:-/tmp}/asr-tool-home.XXXXXX")"
trap 'HOME="$original_home"; rm -rf "$temp_home"' EXIT
mkdir -p "$temp_home/.claude/skills" "$temp_home/.openclaw/skills" "$temp_home/.hermes/skills"
HOME="$temp_home"
detected_roots=()
while IFS= read -r detected_root; do
  detected_roots+=("$detected_root")
done < <(detect_skill_roots)
assert_eq "3" "${#detected_roots[@]}"
assert_eq "Claude|$temp_home/.claude/skills" "${detected_roots[0]}"
assert_eq "OpenClaw|$temp_home/.openclaw/skills" "${detected_roots[1]}"
assert_eq "Hermes|$temp_home/.hermes/skills" "${detected_roots[2]}"
selected_targets=()
while IFS= read -r selected_target; do
  selected_targets+=("$selected_target")
done < <(prompt_for_targets)
assert_eq "3" "${#selected_targets[@]}"

prompt_input_file="$(mktemp "${TMPDIR:-/tmp}/asr-tool-prompt-in.XXXXXX")"
prompt_output_file="$(mktemp "${TMPDIR:-/tmp}/asr-tool-prompt-out.XXXXXX")"
printf 'a\033[B \n' > "$prompt_input_file"
interactive_targets=()
while IFS= read -r interactive_target; do
  interactive_targets+=("$interactive_target")
done < <(
  ASR_TOOL_PROMPT_INPUT="$prompt_input_file" \
  ASR_TOOL_PROMPT_OUTPUT="$prompt_output_file" \
  prompt_for_targets
)
assert_eq "1" "${#interactive_targets[@]}"
assert_eq "OpenClaw|$temp_home/.openclaw/skills" "${interactive_targets[0]}"
grep -F 'Detected skill roots (default: all)' "$prompt_output_file" >/dev/null
grep -F 'Use Up/Down to move, Space to toggle, a to toggle all, Enter to confirm.' "$prompt_output_file" >/dev/null
rm -f "$prompt_input_file" "$prompt_output_file"

pty_capture_file="$(mktemp "${TMPDIR:-/tmp}/asr-tool-pty-capture.XXXXXX")"
SCRIPT_PATH="$script_path" TEST_HOME="$temp_home" PTY_CAPTURE_FILE="$pty_capture_file" python3 <<'PY'
import os
import errno
import pty
import select
import signal
import sys
import time

script_path = os.environ["SCRIPT_PATH"]
test_home = os.environ["TEST_HOME"]
capture_file = os.environ["PTY_CAPTURE_FILE"]
pid, master_fd = pty.fork()
if pid == 0:
    os.environ["HOME"] = test_home
    os.execvpe(
        "bash",
        ["bash", "-c", f'set -euo pipefail; source "{script_path}"; prompt_for_targets >/dev/null'],
        os.environ,
    )

output = bytearray()
sent = False
deadline = time.monotonic() + 10
eof = False
try:
    while time.monotonic() < deadline:
        rlist, _, _ = select.select([master_fd], [], [], 0.2)
        if master_fd not in rlist:
            continue
        try:
            chunk = os.read(master_fd, 4096)
        except OSError as error:
            # Linux PTY masters report EIO when the slave closes.
            if error.errno != errno.EIO:
                raise
            chunk = b""
        if not chunk:
            eof = True
            break
        output.extend(chunk)
        if (not sent) and b"Use Up/Down to move" in output:
            os.write(master_fd, b"\x1b[B\r")
            sent = True
finally:
    if not eof:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    _, status = os.waitpid(pid, 0)
    os.close(master_fd)

with open(capture_file, "wb") as fh:
    fh.write(output)
if not eof or not sent or not os.WIFEXITED(status) or os.WEXITSTATUS(status) != 0:
    sys.stderr.write("pty menu did not display and exit successfully\n")
    sys.exit(1)
PY
python3 - "$pty_capture_file" <<'PY'
import pathlib
import sys

capture = pathlib.Path(sys.argv[1]).read_bytes()
if b"^[[B" in capture:
    sys.stderr.write("pty menu unexpectedly echoed raw down-arrow sequences\n")
    sys.exit(1)
PY
rm -f "$pty_capture_file"

assert_eq "$temp_home/model cache/asr-tool/models" "$(XDG_CACHE_HOME="$temp_home/model cache/" model_cache_dir)"
assert_eq "$temp_home/.cache/asr-tool/models" "$(XDG_CACHE_HOME= model_cache_dir)"
assert_eq "$temp_home/windows user/.cache/asr-tool/models" "$(
  is_windows() { return 0; }
  XDG_CACHE_HOME= USERPROFILE="$temp_home/windows user" model_cache_dir
)"
(
  unset HF_HOME HF_HUB_CACHE HUGGINGFACE_HUB_CACHE XDG_CACHE_HOME
  assert_eq "$temp_home/.cache/huggingface/hub" "$(hub_cache_dir)"
  export XDG_CACHE_HOME="$temp_home/space here/"
  assert_eq "$temp_home/space here/huggingface/hub" "$(hub_cache_dir)"
  export HF_HOME="$temp_home/custom/"
  assert_eq "$temp_home/custom/hub" "$(hub_cache_dir)"
  export HUGGINGFACE_HUB_CACHE="$temp_home/older"
  assert_eq "$temp_home/older" "$(hub_cache_dir)"
  assert_eq "$temp_home/preferred" "$(HF_HUB_CACHE="$temp_home/preferred" hub_cache_dir)"
  REPO_URL="$temp_home/source"
  git init -q "$REPO_URL"
  git -C "$REPO_URL" config user.email test@example.org
  git -C "$REPO_URL" config user.name test
  echo first > "$REPO_URL/SKILL.md"
  git -C "$REPO_URL" add SKILL.md
  git -C "$REPO_URL" commit -qm first
  git -C "$REPO_URL" tag -a v1 -m release
  git -C "$REPO_URL" commit --allow-empty -qm second
  git -C "$REPO_URL" tag v2
  managed_remote_matches() { [[ "$1" == "$REPO_URL" ]]; }
  for tag in v1 v2 v2; do
    install_or_update_skill Test "$temp_home/new skills" "$tag" 2>"$temp_home/log"
    assert_eq "$(git -C "$REPO_URL" rev-parse "$tag^{commit}")" "$(git -C "$temp_home/new skills/asr-tool" rev-parse HEAD)"
    if grep -i 'warning:' "$temp_home/log"; then exit 1; fi
  done
)
mkdir -p "$temp_home/.local/bin"
(
  detect_os_arch() { printf 'macOS arm64\n'; }
  install_dir="$(binary_install_dir)"
  marker="$(binary_release_marker)"
  printf 'old binary\n' > "$install_dir/asr-tool"
  printf 'old notices\n' > "$install_dir/THIRD_PARTY_NOTICES.txt"
  printf 'vold\n' > "$marker"
  download_file() { return 1; }
  if install_or_update_binary vnew; then
    echo 'failed download unexpectedly succeeded'
    exit 1
  fi
  assert_eq 'old binary' "$(cat "$install_dir/asr-tool")"
  assert_eq 'vold' "$(cat "$marker")"
  download_file() {
    python3 - "$2" <<'PYTHON'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1], 'w') as archive:
    for path in ['asr-tool', 'THIRD_PARTY_NOTICES.txt', 'asr-resources/modelctl.py',
                 'asr-resources/resource.key', 'asr-resources/domains/models/registry/models.json']:
        archive.writestr(path, 'new payload')
PYTHON
  }
  install_or_update_binary vnew
  assert_eq 'new payload' "$(cat "$install_dir/asr-tool")"
  assert_eq 'vnew' "$(cat "$marker")"
  : > "$install_dir/asr-resources/resource.key"
  install_or_update_binary vnew
  assert_eq 'new payload' "$(cat "$install_dir/asr-resources/resource.key")"
  : > "$install_dir/THIRD_PARTY_NOTICES.txt"
  install_or_update_binary vnew
  assert_eq 'new payload' "$(cat "$install_dir/THIRD_PARTY_NOTICES.txt")"
  download_file() { : > "$2"; }
  if install_or_update_binary vempty; then
    echo 'empty payload unexpectedly succeeded'
    exit 1
  fi
  assert_eq 'new payload' "$(cat "$install_dir/asr-tool")"
  assert_eq 'vnew' "$(cat "$marker")"
)

assert_eq "$temp_home/.zshrc" "$(choose_shell_rc_file /bin/zsh)"
assert_eq "$temp_home/.bashrc" "$(choose_shell_rc_file /bin/bash)"
ensure_line_in_file "$temp_home/.zshrc" "$PATH_EXPORT_LINE"
grep -F 'export PATH="$HOME/.local/bin:$PATH"' "$temp_home/.zshrc" >/dev/null

grep -En 'install\.sh' "$repo_root/.github/workflows/release-from-artifacts.yml" >/dev/null
grep -En 'fetch-depth:[[:space:]]*0' "$repo_root/.github/workflows/release-from-artifacts.yml" >/dev/null
grep -En 'curl -fsSL .*install\.sh \| bash' "$repo_root/README.md" >/dev/null
grep -En 'curl -fsSL .*install\.sh \| bash' "$repo_root/docs/05-usage/README_en.md" >/dev/null
