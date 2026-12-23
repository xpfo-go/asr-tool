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

unset CI ASR_TOOL_ASSUME_YES CODEX_HOME CLAUDE_CONFIG_DIR ASR_SERVER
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
  ensure_uv() { :; }
  prepare_runtime() { [[ "$2" == skip ]]; }
  link_cli() { :; }
  install_or_update_binary() { echo 'CLI installed'; }
  install_or_update_skill() { echo 'Unexpected skill'; exit 1; }
  main --cli-only --skip-models
) | grep 'CLI installed' >/dev/null

stdin_home="$(mktemp -d "${TMPDIR:-/tmp}/asr-tool-stdin-home.XXXXXX")"
assert_eq "" "$(HOME="$stdin_home" selected_skill_targets "")"
HOME="$stdin_home" bash < "$script_path" -s -- --help | grep 'Usage: bash install.sh' >/dev/null
rm -rf "$stdin_home"

legacy_root="$(mktemp -d "${TMPDIR:-/tmp}/asr-tool-legacy.XXXXXX")"
legacy_skill_dir="$legacy_root/asr-tool"
unrelated_dir="$legacy_root/unrelated"
mkdir -p "$legacy_skill_dir/src" "$unrelated_dir"
touch "$legacy_skill_dir/SKILL.md" "$legacy_skill_dir/README.md" "$legacy_skill_dir/CMakeLists.txt" "$legacy_skill_dir/src/main.cpp"
looks_like_legacy_skill_dir "$legacy_skill_dir"
! looks_like_legacy_skill_dir "$unrelated_dir"
legacy_backup_dir="$(HOME="$legacy_root" backup_legacy_skill_dir "$legacy_skill_dir")"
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
assert_eq "3" "$(selected_skill_targets "" </dev/null | grep -c '|')"
mkdir -p "$temp_home/custom codex"
assert_eq "Codex|$temp_home/custom codex/skills" "$(
  CODEX_HOME="$temp_home/custom codex" selected_skill_targets "" | grep '^Codex|'
)"
(
  export HOME="$temp_home/first install"
  mkdir -p "$HOME/.hermes"
  resolve_latest_release_tag() { echo v3.9.0; }
  ensure_path_configuration() { :; }
  ensure_uv() { :; }
  link_cli() { :; }
  install_or_update_binary() { :; }
  install_skills() { echo "$*" >> "$HOME/clients"; }
  prepare_runtime() { echo "$2" >> "$HOME/modes"; return "${TEST_SETUP_EXIT:-0}"; }
  main </dev/null >/dev/null
  assert_eq "v3.9.0 Hermes|$HOME/.hermes/skills" "$(cat "$HOME/clients")"
  main --cli-only >/dev/null
  main --skip-models --cli-only >/dev/null
  main --cli-only --download-models >/dev/null
  main --remote-only >/dev/null
  ASR_SERVER=http://localhost main >/dev/null
  assert_eq $'auto\nauto\nskip\nnow\nremote\nremote' "$(cat "$HOME/modes")"
  if (main --download-models --skip-models) >/dev/null 2>&1; then exit 1; fi
  if (main --remote-only --download-models) >/dev/null 2>&1; then exit 1; fi
  if (main --uninstall --download-models) >/dev/null 2>&1; then exit 1; fi
  TEST_SETUP_EXIT=3 main --download-models --cli-only >"$HOME/log" 2>&1 && exit 1
  if grep -q 'CLI installed' "$HOME/log"; then exit 1; fi
)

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
  python3 "$repo_root/tools/packaging/package-skill.py" "$temp_home"
  package="$temp_home/asr-tool-skill.zip"
  python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest()," asr-tool-skill.zip")' "$package" > "$temp_home/SHA256SUMS"
  download_file() { cp "$temp_home/${1##*/}" "$2"; }
  new="$temp_home/new skills/asr-tool"
  other="$temp_home/second skills/asr-tool"
  for tag in v1 v2 v2; do
    ( git() { exit 1; }; install_skills "$tag" "Test|$temp_home/new skills" "Other|$temp_home/second skills" )
    for skill in "$new" "$other"; do
      cmp "$repo_root/SKILL.md" "$skill/SKILL.md"
      cmp "$repo_root/docs/05-usage/skill/examples.md" "$skill/docs/05-usage/skill/examples.md"
      [[ ! -e "$skill/.git" && ! -d "$skill/src" ]]
      grep -F "$tag" "$skill/.asr-tool-skill" >/dev/null
    done
  done
  echo 'user text' >> "$new/SKILL.md"
  if install_skills v3 "Test|$temp_home/new skills"; then exit 1; fi
  grep 'user text' "$new/SKILL.md" >/dev/null
  git init -q "$temp_home/old/asr-tool"
  git -C "$temp_home/old/asr-tool" remote add origin "$REPO_URL"
  install_skills v3 "Test|$temp_home/old"
  cmp "$repo_root/SKILL.md" "$temp_home/old/asr-tool/SKILL.md"
  test -d "$temp_home"/.local/share/asr-tool/backups/skill.*/asr-tool/.git
  echo invalid > "$temp_home/SHA256SUMS"
  if install_skills v4 "Other|$temp_home/second skills"; then exit 1; fi
  grep -F v2 "$other/.asr-tool-skill" >/dev/null

)
mkdir -p "$temp_home/.local/bin"
(
  detect_os_arch() { printf 'macOS arm64\n'; }
  install_dir="$(binary_install_dir)"
  mkdir -p "$install_dir"
  marker="$(binary_release_marker)"
  printf 'old binary\n' > "$install_dir/asr-tool"
  printf 'old notices\n' > "$install_dir/THIRD_PARTY_NOTICES.txt"
  printf 'vold\n' > "$marker"
  download_asset() { return 1; }
  if install_or_update_binary vnew; then
    echo 'failed download unexpectedly succeeded'
    exit 1
  fi
  assert_eq 'old binary' "$(cat "$install_dir/asr-tool")"
  assert_eq 'vold' "$(cat "$marker")"
  download_asset() {
    python3 - "$3" <<'PYTHON'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1], 'w') as archive:
    for path in ['asr-tool', 'THIRD_PARTY_NOTICES.txt', 'asr-resources/modelctl.py',
                 'asr-resources/resource.key', 'asr-resources/domains/models/registry/models.json']:
        text = 'new payload'
        if path == "asr-tool":
            text = """#!/bin/sh
if [ "$1" = "--version" ]; then echo asr-tool new
else echo '{"devices":[{"backend":"cpu","ready":true}]}'
fi
"""
        archive.writestr(path, text)
PYTHON
  }
  install_or_update_binary vnew
  assert_eq 'asr-tool new' "$("$install_dir/asr-tool" --version)"
  assert_eq 'vnew' "$(cat "$marker")"
  : > "$install_dir/asr-resources/resource.key"
  install_or_update_binary vnew
  assert_eq 'new payload' "$(cat "$install_dir/asr-resources/resource.key")"
  : > "$install_dir/THIRD_PARTY_NOTICES.txt"
  install_or_update_binary vnew
  assert_eq 'new payload' "$(cat "$install_dir/THIRD_PARTY_NOTICES.txt")"
  download_asset() { : > "$3"; }
  if install_or_update_binary vempty; then
    echo 'empty payload unexpectedly succeeded'
    exit 1
  fi
  assert_eq 'asr-tool new' "$("$install_dir/asr-tool" --version)"
  assert_eq 'vnew' "$(cat "$marker")"
  link_cli
  echo unrelated > "$HOME/.local/bin/libggml.so"
  echo custom > "$install_dir/user.txt"
  echo edited > "$install_dir/asr-resources/modelctl.py"
  mkdir -p "$HOME/.cache/huggingface/hub"
  touch "$HOME/.cache/huggingface/hub/model" "$HOME/.local/share/asr-tool/tasks.sqlite"
  CODEX_HOME="$HOME/.codex" CLAUDE_CONFIG_DIR="$HOME/.claude" main --uninstall
  [[ ! -e "$install_dir/asr-tool" && ! -L "$HOME/.local/bin/asr-tool" ]]
  [[ -f "$HOME/.cache/huggingface/hub/model" && -f "$HOME/.local/share/asr-tool/tasks.sqlite" ]]
  [[ -f "$HOME/.local/bin/libggml.so" && -f "$install_dir/user.txt" ]]
  assert_eq 'edited' "$(cat "$install_dir/asr-resources/modelctl.py")"
  [[ ! -e "$install_dir/asr-resources/resource.key" ]]
)

assert_eq "$temp_home/.zshrc" "$(choose_shell_rc_file /bin/zsh)"
assert_eq "$temp_home/.bashrc" "$(choose_shell_rc_file /bin/bash)"
ensure_line_in_file "$temp_home/.zshrc" "$PATH_EXPORT_LINE"
grep -F 'export PATH="$HOME/.local/bin:$PATH"' "$temp_home/.zshrc" >/dev/null

grep -En 'install\.sh' "$repo_root/.github/workflows/release-from-artifacts.yml" >/dev/null
grep -En 'fetch-depth:[[:space:]]*0' "$repo_root/.github/workflows/release-from-artifacts.yml" >/dev/null
grep -En 'curl -fsSL .*install\.sh \| bash' "$repo_root/README.md" >/dev/null
grep -En 'curl -fsSL .*install\.sh \| bash' "$repo_root/README.zh-CN.md" >/dev/null
