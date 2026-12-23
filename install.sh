#!/usr/bin/env bash
set -euo pipefail

REPO_OWNER="xpfo-go"
REPO_NAME="asr-tool"
REPO_URL="https://github.com/${REPO_OWNER}/${REPO_NAME}.git"
LATEST_RELEASE_URL="https://github.com/${REPO_OWNER}/${REPO_NAME}/releases/latest"
LATEST_RELEASE_API="https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/releases/latest"
PATH_EXPORT_LINE='export PATH="$HOME/.local/bin:$PATH"'

log() {
  printf '[INFO] %s\n' "$*"
}

warn() {
  printf '[WARN] %s\n' "$*" >&2
}

error() {
  printf '[ERROR] %s\n' "$*" >&2
}

die() {
  error "$*"
  exit 1
}

command_exists() {
  command -v "$1" >/dev/null 2>&1
}

uname_s() {
  if [[ -n "${ASR_TOOL_TEST_OS:-}" ]]; then
    printf '%s\n' "$ASR_TOOL_TEST_OS"
    return
  fi
  uname -s
}

uname_m() {
  if [[ -n "${ASR_TOOL_TEST_ARCH:-}" ]]; then
    printf '%s\n' "$ASR_TOOL_TEST_ARCH"
    return
  fi
  uname -m
}

is_windows() {
  case "$(uname_s)" in
    MINGW*|MSYS*|CYGWIN*) return 0 ;;
    *) return 1 ;;
  esac
}

normalized_os() {
  case "$(uname_s)" in
    Darwin) printf '%s\n' 'macOS' ;;
    Linux) printf '%s\n' 'Linux' ;;
    MINGW*|MSYS*|CYGWIN*) printf '%s\n' 'Windows' ;;
    *) die "Unsupported operating system: $(uname_s)" ;;
  esac
}

normalized_arch() {
  case "$(uname_m)" in
    arm64|aarch64) printf '%s\n' 'arm64' ;;
    x86_64|amd64) printf '%s\n' 'x86_64' ;;
    *) printf '%s\n' "$(uname_m)" ;;
  esac
}

detect_os_arch() {
  local os_name arch_name
  os_name="$(normalized_os)"
  arch_name="$(normalized_arch)"

  case "${os_name}/${arch_name}" in
    macOS/arm64|Linux/x86_64|Windows/x86_64)
      printf '%s %s\n' "$os_name" "$arch_name"
      ;;
    *)
      die "Unsupported platform: ${os_name}/${arch_name}"
      ;;
  esac
}

release_asset_name() {
  case "$1/$2" in
    macOS/arm64) printf '%s\n' 'asr-tool-macos-arm64.zip' ;;
    Linux/x86_64) printf '%s\n' 'asr-tool-linux-x86_64.zip' ;;
    Windows/x86_64) printf '%s\n' 'asr-tool-windows-x86_64.zip' ;;
    *) die "No release asset available for $1/$2" ;;
  esac
}

release_binary_name() {
  case "$1" in
    Windows) printf '%s\n' 'asr-tool.exe' ;;
    *) printf '%s\n' 'asr-tool' ;;
  esac
}

binary_install_dir() {
  printf '%s\n' "$HOME/.local/share/asr-tool/cli"
}

binary_release_marker() {
  printf '%s\n' "$(binary_install_dir)/.asr-tool-release"
}

cache_root_dir() {
  local cache_root
  cache_root="${XDG_CACHE_HOME:-}"
  if [[ -z "$cache_root" ]]; then
    if is_windows && [[ -n "${USERPROFILE:-}" ]]; then
      cache_root="$USERPROFILE/.cache"
    else
      cache_root="$HOME/.cache"
    fi
  fi
  printf '%s\n' "${cache_root%/}"
}

model_cache_dir() {
  printf '%s/asr-tool/models\n' "$(cache_root_dir)"
}

hub_cache_dir() {
  local hf_home
  hf_home="${HF_HOME:-$(cache_root_dir)/huggingface}"
  printf '%s\n' "${HF_HUB_CACHE:-${HUGGINGFACE_HUB_CACHE:-${hf_home%/}/hub}}"
}

choose_shell_rc_file() {
  local shell_path shell_name
  shell_path="${1:-${SHELL:-/bin/bash}}"
  shell_name="$(basename "$shell_path")"

  case "$shell_name" in
    zsh) printf '%s\n' "$HOME/.zshrc" ;;
    bash) printf '%s\n' "$HOME/.bashrc" ;;
    *) printf '%s\n' "$HOME/.profile" ;;
  esac
}

path_contains_dir() {
  case ":${PATH:-}:" in
    *":$1:"*) return 0 ;;
    *) return 1 ;;
  esac
}

ensure_line_in_file() {
  local file_path line
  file_path="$1"
  line="$2"

  mkdir -p "$(dirname "$file_path")"
  touch "$file_path"
  if ! grep -Fqx "$line" "$file_path"; then
    printf '\n%s\n' "$line" >> "$file_path"
  fi
}

release_download_url() {
  local release_tag asset_name
  release_tag="$1"
  asset_name="$2"
  printf 'https://github.com/%s/%s/releases/download/%s/%s\n' \
    "$REPO_OWNER" "$REPO_NAME" "$release_tag" "$asset_name"
}

resolve_latest_release_tag() {
  local effective_url tag_name

  if [[ -n "${ASR_TOOL_RELEASE_TAG:-}" ]]; then
    printf '%s\n' "$ASR_TOOL_RELEASE_TAG"
    return
  fi

  effective_url="$({ curl -fsSIL -o /dev/null -w '%{url_effective}' "$LATEST_RELEASE_URL"; } 2>/dev/null || true)"
  tag_name="${effective_url##*/}"
  if [[ -n "$tag_name" && "$tag_name" == v* ]]; then
    printf '%s\n' "$tag_name"
    return
  fi

  tag_name="$({
    curl -fsSL "$LATEST_RELEASE_API" |
      sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' |
      head -n 1
  } 2>/dev/null || true)"

  [[ -n "$tag_name" ]] || die "Failed to resolve the latest release tag"
  printf '%s\n' "$tag_name"
}

detect_skill_roots() {
  local candidates entry
  candidates=(
    "Claude|$HOME/.claude/skills"
    "Codex|$HOME/.codex/skills"
    "Agents|$HOME/.agents/skills"
    "Gemini|$HOME/.gemini/skills"
    "OpenClaw|$HOME/.openclaw/skills"
    "Hermes|$HOME/.hermes/skills"
  )

  for entry in "${candidates[@]}"; do
    if [[ -d "${entry#*|}" ]]; then
      printf '%s\n' "$entry"
    fi
  done
}

prompt_input_path() {
  if [[ -n "${ASR_TOOL_PROMPT_INPUT:-}" ]]; then
    printf '%s\n' "$ASR_TOOL_PROMPT_INPUT"
    return
  fi

  if { true < /dev/tty; } 2>/dev/null; then
    printf '%s\n' '/dev/tty'
  fi
}

prompt_output_path() {
  if [[ -n "${ASR_TOOL_PROMPT_OUTPUT:-}" ]]; then
    printf '%s\n' "$ASR_TOOL_PROMPT_OUTPUT"
    return
  fi

  if { true > /dev/tty; } 2>/dev/null; then
    printf '%s\n' '/dev/tty'
  fi
}

all_selected_indexes() {
  local count index selected
  count="$1"
  selected=","

  for ((index = 0; index < count; index++)); do
    selected="${selected}${index},"
  done

  printf '%s\n' "$selected"
}

selection_contains() {
  local index selected_indexes
  index="$1"
  selected_indexes="$2"
  [[ "$selected_indexes" == *",$index,"* ]]
}

toggle_selection_index() {
  local index selected_indexes
  index="$1"
  selected_indexes="$2"

  if selection_contains "$index" "$selected_indexes"; then
    selected_indexes="${selected_indexes//,$index,/,}"
    printf '%s\n' "$selected_indexes"
    return
  fi

  printf '%s%s,\n' "$selected_indexes" "$index"
}

toggle_all_selection_indexes() {
  local count selected_indexes
  count="$1"
  selected_indexes="$2"

  if [[ "$selected_indexes" == "$(all_selected_indexes "$count")" ]]; then
    printf '%s\n' ','
    return
  fi

  all_selected_indexes "$count"
}

prompt_for_targets() {
  local -a detected=()
  local selection prompt_in prompt_out current_index key key_2 key_3
  local selected_indexes status_message='' menu_lines
  local label root_dir marker cursor_prefix
  local index prompt_tty_state

  while IFS= read -r selection; do
    detected+=("$selection")
  done < <(detect_skill_roots)
  if (( ${#detected[@]} == 0 )); then
    log "No Skill folders found. Installing the CLI only." >&2
    return 0
  fi

  if [[ "${ASR_TOOL_ASSUME_YES:-0}" == "1" || -n "${CI:-}" ]]; then
    printf '%s\n' "${detected[@]}"
    return
  fi

  prompt_in="$(prompt_input_path)"
  prompt_out="$(prompt_output_path)"
  if [[ -z "$prompt_in" || -z "$prompt_out" ]]; then
    printf '%s\n' "${detected[@]}"
    return
  fi

  current_index=0
  selected_indexes="$(all_selected_indexes "${#detected[@]}")"
  menu_lines=$((${#detected[@]} + 2))

  prompt_tty_state="$(stty -g < "$prompt_in" 2>/dev/null || true)"
  exec 3< "$prompt_in"
  exec 4> "$prompt_out"
  if [[ -n "$prompt_tty_state" ]]; then
    stty -echo -icanon -echoctl min 1 time 0 < "$prompt_in"
  fi

  while true; do
    printf '\r' >&4
    printf '\033[J' >&4
    printf 'Detected skill roots (default: all)\n' >&4
    for index in "${!detected[@]}"; do
      label="${detected[index]%%|*}"
      root_dir="${detected[index]#*|}"
      if selection_contains "$index" "$selected_indexes"; then
        marker='x'
      else
        marker=' '
      fi
      if (( index == current_index )); then
        cursor_prefix='>'
      else
        cursor_prefix=' '
      fi
      printf '%s [%s] %s (%s)\n' "$cursor_prefix" "$marker" "$label" "$root_dir" >&4
    done
    if [[ -n "$status_message" ]]; then
      printf '%s\n' "$status_message" >&4
    else
      printf 'Use Up/Down to move, Space to toggle, a to toggle all, Enter to confirm.\n' >&4
    fi

    if ! IFS= read -r -s -n1 -u 3 key; then
      break
    fi

    status_message=''
    case "$key" in
      ''|$'\n'|$'\r')
        if [[ "$selected_indexes" == ',' ]]; then
          status_message='Select at least one target before confirming.'
        else
          break
        fi
        ;;
      ' ')
        selected_indexes="$(toggle_selection_index "$current_index" "$selected_indexes")"
        ;;
      'a'|'A')
        selected_indexes="$(toggle_all_selection_indexes "${#detected[@]}" "$selected_indexes")"
        ;;
      'j')
        current_index=$(((current_index + 1) % ${#detected[@]}))
        ;;
      'k')
        current_index=$(((current_index + ${#detected[@]} - 1) % ${#detected[@]}))
        ;;
      $'\033')
        if IFS= read -r -s -n1 -u 3 key_2 && [[ "$key_2" == '[' ]] && \
          IFS= read -r -s -n1 -u 3 key_3; then
          case "$key_3" in
            'A') current_index=$(((current_index + ${#detected[@]} - 1) % ${#detected[@]})) ;;
            'B') current_index=$(((current_index + 1) % ${#detected[@]})) ;;
          esac
        fi
        ;;
    esac

    printf '\033[%dA' "$menu_lines" >&4
  done

  if [[ -n "$prompt_tty_state" ]]; then
    stty "$prompt_tty_state" < "$prompt_in" 2>/dev/null || true
  fi
  printf '\n' >&4
  exec 3<&-
  exec 4>&-

  for index in "${!detected[@]}"; do
    if selection_contains "$index" "$selected_indexes"; then
      printf '%s\n' "${detected[index]}"
    fi
  done
}

managed_remote_matches() {
  case "$1" in
    "https://github.com/${REPO_OWNER}/${REPO_NAME}"|\
    "https://github.com/${REPO_OWNER}/${REPO_NAME}.git"|\
    "git@github.com:${REPO_OWNER}/${REPO_NAME}.git"|\
    "ssh://git@github.com/${REPO_OWNER}/${REPO_NAME}.git")
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

ensure_clean_managed_repo() {
  local repo_dir remote_url
  repo_dir="$1"

  git -C "$repo_dir" rev-parse --is-inside-work-tree >/dev/null 2>&1 || \
    die "$repo_dir exists but is not a git repository"

  remote_url="$(git -C "$repo_dir" remote get-url origin 2>/dev/null || true)"
  managed_remote_matches "$remote_url" || \
    die "$repo_dir exists but origin is not ${REPO_URL}"

  git -C "$repo_dir" update-index -q --refresh || die "Check local changes in $repo_dir before upgrading."
  if [[ -n "$(git -C "$repo_dir" status --porcelain)" ]]; then
    die "$repo_dir has local changes; please clean it before running install.sh"
  fi
}

looks_like_legacy_skill_dir() {
  local skill_dir
  skill_dir="$1"

  [[ -f "$skill_dir/SKILL.md" ]] || return 1
  [[ -f "$skill_dir/README.md" ]] || return 1
  [[ -f "$skill_dir/CMakeLists.txt" ]] || return 1
  [[ -d "$skill_dir/src" || -d "$skill_dir/bin" ]] || return 1
  return 0
}

backup_legacy_skill_dir() {
  local skill_dir="$1" backup_dir
  mkdir -p "$HOME/.local/share/asr-tool/backups"
  backup_dir="$(mktemp -d "$HOME/.local/share/asr-tool/backups/skill.XXXXXX")/asr-tool"
  mv "$skill_dir" "$backup_dir"
  printf '%s\n' "$backup_dir"
}

# Reuse a previous bootstrap without changing the system Python installation.
use_private_tools() {
  local root="$HOME/.local/share/asr-tool/bootstrap" scripts=bin
  if is_windows; then scripts=Scripts; fi
  local dir
  for dir in "$root/bin" "$root/python/$scripts"; do
    if [[ -d "$dir" ]] && ! path_contains_dir "$dir"; then export PATH="$dir:$PATH"; fi
  done
}

offline_install() {
  local flag
  for flag in "${ASR_OFFLINE:-}" "${HF_HUB_OFFLINE:-}" "${UV_OFFLINE:-}"; do
    case "$(printf '%s' "$flag" | tr '[:lower:]' '[:upper:]')" in 1|TRUE|ON|YES) return 0 ;; esac
  done
  return 1
}

# Pinned official archives from github.com/astral-sh/uv/releases/tag/0.14.0.
fetch_private_uv() (
  local dest="$HOME/.local/share/asr-tool/bootstrap/bin" file hash tmp actual exe=uv
  case "$(detect_os_arch)" in
    "macOS arm64")
      file=uv-aarch64-apple-darwin.tar.gz
      hash=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
    "Linux x86_64")
      file=uv-x86_64-unknown-linux-gnu.tar.gz
      hash=5ef099434875a9c9178db4c6d058b829f9b0619aaf9258ee38dec848acc216b9 ;;
    "Windows x86_64")
      file=uv-x86_64-pc-windows-msvc.zip
      hash=4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f
      exe=uv.exe ;;
    *) return 1 ;;
  esac
  mkdir -p "$dest" || return 1
  tmp="$(mktemp -d "$dest/tmp.XXXXXX")" || return 1
  trap 'rm -rf "$tmp"' EXIT
  log "Downloading $file for asr-tool"
  download_file "https://github.com/astral-sh/uv/releases/download/0.14.0/$file" "$tmp/$file" || return 1
  cd "$tmp" || return 1
  if command_exists sha256sum; then
    actual="$(sha256sum "$file")" || return 1
  else
    actual="$(shasum -a 256 "$file")" || return 1
  fi
  [[ "${actual%% *}" == "$hash" ]] || { error "SHA-256 verification failed: $file"; return 1; }
  if is_windows; then
    "$(cygpath -u "${SYSTEMROOT:-C:/Windows}")/System32/tar.exe" -xf "$file" "$exe" || return 1
  else
    tar -xzf "$file" --strip-components=1 "${file%.tar.gz}/uv" || return 1
  fi
  chmod +x "$exe" && mv "$exe" "$dest/$exe"
)

ensure_uv() {
  if command_exists uv; then return 0; fi
  if offline_install || ! fetch_private_uv; then
    error 'Install uv and retry: https://docs.astral.sh/uv/getting-started/installation/'
    return 1
  fi
  use_private_tools
  if [[ -f "$(binary_release_marker)" ]]; then persist_bootstrap; fi
  uv --version
}

python_ready() {
  local python=python3
  if is_windows; then python=python; fi
  command_exists "$python" && installer_python -c 'import sys; sys.exit(sys.version_info < (3, 11))' </dev/null 2>/dev/null
}

ensure_python() {
  use_private_tools
  if python_ready; then return 0; fi
  if offline_install; then die 'Offline install requires Python 3.11 or later.'; fi
  ensure_uv || die 'Python 3.11+ or uv is required to install asr-tool.'
  log 'Preparing a private Python 3.12 environment'
  uv venv --no-project --python 3.12 "$HOME/.local/share/asr-tool/bootstrap/python" </dev/null ||
    die 'Could not prepare Python. Install Python 3.11 or later and retry.'
  use_private_tools
  python_ready || die 'Could not start Python 3.11 or later.'
}

prepare_local_tools() {
  local binary="$1"
  if offline_install || [[ ! -s "$(binary_release_marker)" ]]; then return 0; fi
  if ! command_exists uv; then
    local need
    need="$("$binary" setup --dry-run --json | installer_python -c 'import json,sys; print(any("Install uv" in reason for reason in json.load(sys.stdin)["blockers"]))')" ||
      { error 'Could not check local dependencies. Run asr-tool doctor.'; return 1; }
    if [[ "$need" == True ]]; then
      ensure_uv || return 1
    elif [[ "$(normalized_os)" != macOS ]] && "$binary" models plan portable 2>/dev/null |
        installer_python -c 'import json,sys; sys.exit(0 if json.load(sys.stdin)["runtime_ready"] is False else 1)' 2>/dev/null; then
      ensure_uv || return 1
    fi
  fi
  ensure_ffmpeg
}

installer_python() {
  if is_windows; then python -I -X utf8 -B "$@"; else python3 -I -X utf8 -B "$@"; fi
}

download_asset() {
  local tag="$1" asset="$2" target="$3"
  download_file "$(release_download_url "$tag" "$asset")" "$target" || return 1
  download_file "$(release_download_url "$tag" SHA256SUMS)" "$target.sha256" || return 1
  installer_python - "$target" "$asset" <<'PY'
import hashlib
from pathlib import Path
import sys
path, name = Path(sys.argv[1]), sys.argv[2]
lines = Path(str(path) + ".sha256").read_text().splitlines()
expected = [row.split()[0] for row in lines if row.split()[1:] == [name]]
with path.open("rb") as source:
    if expected != [hashlib.file_digest(source, "sha256").hexdigest()]:
        sys.exit(f"SHA-256 verification failed: {name}")
PY
}

install_or_update_skill() {
  local label="$1" root_dir="$2" release_tag="$3" package="$4"
  local skill_dir="$root_dir/$REPO_NAME" backup_dir
  [[ ! -L "$skill_dir" ]] || die "Refusing to overwrite a linked Skill: $skill_dir"
  if [[ -d "$skill_dir/.git" ]]; then
    command_exists git || die "Move your old Git checkout aside before installing: $skill_dir"
    ensure_clean_managed_repo "$skill_dir"
  fi
  if [[ -d "$skill_dir/.git" ]] || looks_like_legacy_skill_dir "$skill_dir"; then
    backup_dir="$(backup_legacy_skill_dir "$skill_dir")" || return 1
    log "Previous Skill saved at $backup_dir"
  fi
  if ! installer_python - "$package" "$skill_dir" "$release_tag" <<'PY'
from pathlib import Path
import hashlib, json, sys, tempfile, zipfile

package, folder, tag = sys.argv[1:]
dest = Path(folder)
dest.parent.mkdir(parents=True, exist_ok=True)
marker = ".asr-tool-skill"
names = ["SKILL.md", "docs/05-usage/skill/examples.md", "docs/05-usage/skill/transcription.zh-CN.md"]


def contents(folder):
    files = list(folder.rglob("*"))
    if any(f.is_symlink() or not (f.is_dir() or f.is_file()) for f in files):
        sys.exit(f"Linked or special file in {folder}")
    return {f.relative_to(folder).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in files if f.is_file() and f != folder / marker}


with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
    stage = Path(tmp) / "new"
    prefix = "asr-tool/"
    if tag.startswith("v3.4."):
        names = ["SKILL.md"]
        prefix = f"asr-tool-{tag}/"
    with zipfile.ZipFile(package) as archive:
        if prefix == "asr-tool/" and sorted(archive.namelist()) != sorted("asr-tool/" + n for n in names):
            sys.exit("Unexpected Skill package contents")
        for name in names:
            data = archive.read(prefix + name)
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    stamp = dict(tag=tag, files=contents(stage))
    (stage / marker).write_text(json.dumps(stamp))
    previous = Path(tmp) / "previous"
    if dest.exists():
        record = dest / marker
        if not record.is_file() or record.is_symlink():
            sys.exit(f"Unmanaged Skill left untouched: {dest}")
        saved = json.loads(record.read_text())
        if saved.get("files") != contents(dest):
            sys.exit(f"Local changes found. Back up your edited Skill first: {dest}")
        if saved == stamp:
            sys.exit(0)
        dest.rename(previous)
    try:
        stage.rename(dest)
    except OSError:
        if previous.exists():
            previous.rename(dest)
        raise
PY
  then
    if [[ -n "${backup_dir:-}" && ! -e "$skill_dir" ]]; then mv "$backup_dir" "$skill_dir"; fi
    return 1
  fi
  log "$label Skill $release_tag: $skill_dir"
}

install_skills() (
  local tag="$1" tmp entry
  shift
  [[ $# -gt 0 ]] || return 0
  tmp="$(mktemp -d "${TMPDIR:-/tmp}/asr-tool-skill.XXXXXX")"
  trap 'rm -rf "$tmp"' EXIT
  local archive=asr-tool-skill.zip
  if [[ "$tag" == v3.4.* ]]; then archive="asr-tool-$tag-source.zip"; fi
  download_asset "$tag" "$archive" "$tmp/skill.zip" || return 1
  for entry in "$@"; do
    install_or_update_skill "${entry%%|*}" "${entry#*|}" "$tag" "$tmp/skill.zip" || return 1
  done
)

download_file() {
  local url destination
  url="$1"
  destination="$2"

  command_exists curl || die 'curl is required to download installer assets'
  curl --fail --location --retry 3 --silent --show-error \
    -o "$destination" "$url"
}

to_windows_path() {
  if command_exists cygpath; then
    cygpath -w "$1"
    return
  fi

  case "$1" in
    /[A-Za-z]/*)
      printf '%s\n' "$(printf '%s' "$1" | sed -E 's#^/([A-Za-z])/#\1:/#; s#/#\\\\#g')"
      ;;
    *)
      die "Unable to convert path to Windows format: $1"
      ;;
  esac
}

install_payload() {
  # Keep staging and rollback on the destination volume. Windows may lock a running EXE.
  installer_python - "$1" "$2" "$3" <<'PY'
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

archive, destination, tag = sys.argv[1:]
target = Path(destination)
target.parent.mkdir(parents=True, exist_ok=True)
marker = ".asr-tool-release"
if target.is_symlink() or (target.exists() and not (target / marker).is_file()):
    sys.exit(f"Refusing to replace unmanaged installation: {target}")
with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
    stage = Path(tmp) / "payload"
    if not zipfile.is_zipfile(archive):
        sys.exit("Invalid CLI archive")
    with zipfile.ZipFile(archive) as package:
        package.extractall(stage)
    win = sys.platform == "win32"
    exe = stage / ("asr-tool.exe" if win else "asr-tool")
    required = [exe.name, "THIRD_PARTY_NOTICES.txt", "asr-resources/modelctl.py",
                "asr-resources/resource.key", "asr-resources/domains/models/registry/models.json"]
    if win:
        required.append("asr_windows_dictation.exe")
    for name in required:
        if not (stage / name).is_file() or not (stage / name).stat().st_size:
            sys.exit(f"Incomplete package: {name}")
    env = dict(os.environ, ASR_OFFLINE="1")
    if win:
        env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
    else:
        exe.chmod(0o755)
    def run(command):
        return subprocess.check_output([exe, command], cwd=stage, env=env, timeout=60, stderr=subprocess.PIPE)
    if run("--version").decode().strip() != "asr-tool " + tag.removeprefix("v"):
        sys.exit("Package version mismatch")
    if not any(d["backend"] == "cpu" and d["ready"] for d in json.loads(run("hardware"))["devices"]):
        sys.exit("CPU backend unavailable")
    (stage / marker).write_bytes((tag + "\n").encode())
    def digest(path):
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()
    files = {p.relative_to(stage).as_posix(): digest(p) for p in stage.rglob("*") if p.is_file()}
    (stage / ".asr-tool-files").write_text(json.dumps(dict(files=files)))
    # Keep the previous tree outside the temporary directory, even if rollback fails.
    backup = target.with_name("previous-" + Path(tmp).name)
    if target.exists():
        target.rename(backup)
    try:
        stage.rename(target)
    except BaseException:
        if backup.exists():
            backup.rename(target)
        raise
    if backup.exists():
        print(f"Previous installation retained at {backup}")
PY
}

link_cli() {
  local link="$HOME/.local/bin/asr-tool" target="$(binary_install_dir)/asr-tool"
  mkdir -p "$HOME/.local/bin"
  local launcher="$HOME/.local/share/asr-tool/bootstrap/asr-tool"
  if [[ -L "$link" ]]; then
    case "$(readlink "$link")" in
      "$target"|"$launcher") return 0 ;;
      *) die "Unrelated link at $link" ;;
    esac
  fi
  if [[ -e "$link" ]]; then
    [[ -f "$link" && -f "$HOME/.local/bin/.asr-tool-release" ]] || die "Move the existing $link aside first"
    mkdir -p "$HOME/.local/share/asr-tool/backups"
    mv "$link" "$(mktemp -d "$HOME/.local/share/asr-tool/backups/cli.XXXXXX")/asr-tool"
  fi
  ln -s "$target" "$link"
}

# The released binary starts Python by name. Only asr-tool needs this PATH.
persist_bootstrap() {
  local root="$HOME/.local/share/asr-tool/bootstrap" link="$HOME/.local/bin/asr-tool" tmp
  [[ -x "$root/bin/uv" || -x "$root/python/bin/python3" || -x "$root/python/Scripts/python.exe" ]] || return 0
  if is_windows; then
    if [[ -d "$root/bin" ]]; then ensure_windows_user_path "$root/bin"; fi
    if [[ -d "$root/python/Scripts" ]]; then ensure_windows_user_path "$root/python/Scripts"; fi
    return 0
  fi
  # During Python bootstrap the CLI link has not been installed yet.
  [[ -L "$link" && "$(readlink "$link")" == "$(binary_install_dir)/asr-tool" ]] || return 0
  tmp="$(mktemp "$root/launcher.XXXXXX")" || return 1
  cat > "$tmp" <<'SH'
#!/bin/sh
base="$HOME/.local/share/asr-tool"
export PATH="$base/bootstrap/python/bin:$base/bootstrap/bin:$PATH"
exec "$base/cli/asr-tool" "$@"
SH
  chmod 755 "$tmp" && mv "$tmp" "$root/asr-tool" && ln -sfn "$root/asr-tool" "$link"
}

uninstall_cli() {
  local roots=() entry
  while IFS= read -r entry; do roots+=("${entry#*|}/asr-tool"); done < <(detect_skill_roots)
  installer_python - "$(binary_install_dir)" "$HOME/.local/bin/asr-tool"     "${CODEX_HOME:-$HOME/.codex}/skills/asr-tool" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/asr-tool"     ${roots[@]+"${roots[@]}"} <<'PY'
import hashlib, json, sys
from pathlib import Path

cli, link, *skills = map(Path, sys.argv[1:])
for folder in dict.fromkeys([cli, *skills]):
    marker = folder / (".asr-tool-files" if folder == cli else ".asr-tool-skill")
    if folder.is_symlink() or marker.is_symlink() or not marker.is_file():
        continue
    files = json.loads(marker.read_text())["files"]
    kept = []
    # Walk the actual installation. Never follow file links or delete paths from a manifest.
    for path in sorted(folder.rglob("*"), reverse=True):
        if path.is_symlink() or path == marker:
            continue
        if path.is_dir():
            if not any(path.iterdir()):
                path.rmdir()
            continue
        expected = files.get(path.relative_to(folder).as_posix())
        if expected and path.is_file():
            with path.open("rb") as f:
                actual = hashlib.file_digest(f, "sha256").hexdigest()
            # Windows requires the checksum handle to be closed before deletion.
            if actual == expected:
                path.unlink()
                continue
        kept.append(path)
    if not kept:
        marker.unlink()
        if not any(folder.iterdir()):
            folder.rmdir()
    else:
        print("Preserved user files:", *kept)
    if (folder == cli and link.is_symlink() and not (cli / "asr-tool").exists()
            and link.readlink() in (cli / "asr-tool", cli.parent / "bootstrap/asr-tool")):
        link.unlink()
print("Uninstall complete. Recordings, transcripts, model caches and backups retained.")
PY
}

install_or_update_binary() (
  local os_name arch_name asset_name binary_name install_dir marker_path marker_tag
  local temp_dir archive_path

  read -r os_name arch_name < <(detect_os_arch)
  asset_name="$(release_asset_name "$os_name" "$arch_name")"
  binary_name="$(release_binary_name "$os_name")"
  install_dir="$(binary_install_dir)"
  marker_path="$(binary_release_marker)"
  marker_tag="$(cat "$marker_path" 2>/dev/null || true)"

  if [[ ! -L "$install_dir" && "$marker_tag" == "$1" && -f "$install_dir/$binary_name" &&
        -s "$install_dir/asr-resources/modelctl.py" &&
        -s "$install_dir/asr-resources/domains/models/registry/models.json" &&
        -s "$install_dir/asr-resources/resource.key" && -s "$install_dir/THIRD_PARTY_NOTICES.txt" ]]; then
    if [[ "$os_name" != Windows ]] ||
       { [[ -s "$install_dir/asr_windows_dictation.exe" ]] &&
         [[ "$("$install_dir/$binary_name" --version | tr -d '\r')" == "asr-tool ${1#v}" ]] &&
         "$install_dir/$binary_name" hardware >/dev/null; }; then
      log "Shared binary already at $1"
      return
    fi
  fi

  temp_dir="$(mktemp -d "${TMPDIR:-/tmp}/asr-tool-installer.XXXXXX")"
  trap 'rm -rf "$temp_dir"' EXIT

  archive_path="$temp_dir/$asset_name"
  log "Downloading ${asset_name}"
  download_asset "$1" "$asset_name" "$archive_path" || return 1
  install_payload "$archive_path" "$install_dir" "$1" || return 1
  log "Installed shared binary into $install_dir"
)

run_with_privilege() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
    return
  fi

  if command_exists sudo; then
    sudo "$@"
    return
  fi

  "$@"
}

install_ffmpeg_macos() {
  command_exists brew || return 1
  brew install ffmpeg
}

install_ffmpeg_linux() {
  if command_exists apt-get; then
    run_with_privilege apt-get update
    run_with_privilege env DEBIAN_FRONTEND=noninteractive apt-get install -y ffmpeg
    return
  fi

  if command_exists apt; then
    run_with_privilege apt update
    run_with_privilege env DEBIAN_FRONTEND=noninteractive apt install -y ffmpeg
    return
  fi

  return 1
}

install_ffmpeg_windows() {
  if command_exists winget; then
    winget install --id Gyan.FFmpeg -e \
      --accept-package-agreements --accept-source-agreements
    return
  fi

  if command_exists choco; then
    choco install ffmpeg -y
    return
  fi

  return 1
}

ensure_ffmpeg() {
  local os_name arch_name
  if command_exists ffmpeg && command_exists ffprobe; then
    log 'FFmpeg and ffprobe already installed'
    return
  fi

  read -r os_name arch_name < <(detect_os_arch)
  log 'ffmpeg not found; attempting automatic installation'
  case "$os_name" in
    macOS)
      install_ffmpeg_macos || \
        warn 'Unable to install ffmpeg automatically. Please install it manually.'
      ;;
    Linux)
      install_ffmpeg_linux || \
        warn 'Unable to install ffmpeg automatically. Please install it manually.'
      ;;
    Windows)
      install_ffmpeg_windows || \
        warn 'Unable to install ffmpeg automatically. Please install it manually.'
      ;;
  esac

  if command_exists ffmpeg && command_exists ffprobe; then
    log 'ffmpeg is ready'
  else
    warn 'Install FFmpeg including ffprobe before local transcription.'
  fi
}

ensure_windows_user_path() {
  local install_dir windows_install_dir
  install_dir="$1"
  windows_install_dir="$(to_windows_path "$install_dir")"

  if ! command_exists powershell.exe; then
    warn 'powershell.exe not found; cannot persist PATH for Windows shells'
    return
  fi

  ASR_TOOL_WINDOWS_BIN_DIR="$windows_install_dir" \
    powershell.exe -NoProfile -NonInteractive -Command '
      $bin = $env:ASR_TOOL_WINDOWS_BIN_DIR
      $current = [Environment]::GetEnvironmentVariable("Path", "User")
      $parts = @()
      if ($current) {
        $parts += ($current -split ";")
      }
      if (-not $parts.Count -or $parts[0] -ne $bin) {
        $newPath = (@($bin) + @($parts | Where-Object { $_ -ne $bin })) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
      }
    '

}

ensure_path_configuration() {
  local install_dir rc_file
  install_dir="$(binary_install_dir)"

  if ! is_windows; then install_dir="$HOME/.local/bin"; fi
  if ! path_contains_dir "$install_dir"; then
    export PATH="$install_dir:${PATH:-}"
  fi

  if is_windows; then
    ensure_line_in_file "$HOME/.bashrc" 'export PATH="$HOME/.local/share/asr-tool/cli:$PATH"'
    ensure_windows_user_path "$install_dir"
    log "Windows CLI directory: $install_dir"
    return
  fi

  rc_file="$(choose_shell_rc_file)"
  ensure_line_in_file "$rc_file" "$PATH_EXPORT_LINE"
  log "Ensured PATH contains ~/.local/bin via $rc_file"
}

selected_skill_targets() {
  case "$1" in
    --codex) printf 'Codex|%s/skills\n' "${CODEX_HOME:-$HOME/.codex}" ;;
    --claude) printf 'Claude|%s/skills\n' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}" ;;
    --both) selected_skill_targets --codex; selected_skill_targets --claude ;;
    --cli-only) return 0 ;;
    "") prompt_for_targets ;;
    *) die "Unknown option. Use --codex, --claude, --both or --cli-only." ;;
  esac
}

prepare_install_models() {
  local binary="$1" mode="$2" tag="$3" input output
  if [[ "$mode" == remote ]]; then
    ensure_uv || return 3
    echo 'Remote client ready. Set ASR_SERVER or use --server to select your server.'
    return 0
  fi
  if [[ "$tag" == v3.4.* ]]; then
    if [[ "$mode" == now ]]; then
      local profile=portable
      if [[ "$(normalized_os)" == macOS ]]; then profile=transcription; fi
      "$binary" models download "$profile" || {
        error "CLI installed. Retry with asr-tool models download $profile."
        return 3
      }
    else
      echo '  Missing models will download when you transcribe a file.'
    fi
    return
  fi

  if [[ "$mode" == auto && "$tag" != v3.[5-8].* && -z "${CI:-}" &&
        "${ASR_TOOL_ASSUME_YES:-0}" != 1 ]]; then
    input="$(prompt_input_path)"
    output="$(prompt_output_path)"
    if [[ -n "$input" && -n "$output" && ( -t 1 || -n "${ASR_TOOL_PROMPT_OUTPUT:-}" ) ]]; then
      prepare_local_tools "$binary" || return 3
      # With curl | bash, stdin contains the installer, not the user's reply.
      "$binary" setup --ask < "$input" > "$output" && return 0
      error "CLI installed. Retry model setup with asr-tool setup."
      return 3
    fi
  fi
  if [[ "$mode" == now ]]; then
    prepare_local_tools "$binary" || return 3
    "$binary" setup || {
      error "CLI installed. Retry model setup with asr-tool setup."
      return 3
    }
  else
    echo 'Skipped local setup. To prepare local transcription, rerun with --download-models.'
  fi
}

main() {
  local latest_tag prompt_output target_entry binary client="" models=auto option
  local -a targets=()
  for option in "$@"; do
    case "$option" in
      --help|-h)
        echo 'Usage: bash install.sh [--codex | --claude | --both | --cli-only] [--download-models | --skip-models | --remote-only]'
        echo 'First interactive install asks whether to download the default transcription models.'
        echo 'Press Enter to defer. Upgrades and unattended installs defer unless --download-models is set.'
        echo '--skip-models skips local setup. --remote-only prepares the remote CLI client without FFmpeg or models.'
        echo 'Run bash install.sh --uninstall to remove the CLI and Skills.'
        return 0 ;;
      --uninstall)
        [[ $# -eq 1 ]] || die "Use --uninstall on its own."
        use_private_tools
        python_ready || die "Uninstall requires Python 3.11 or later."
        uninstall_cli
        return ;;
      --download-models|--skip-models|--remote-only)
        [[ "$models" == auto ]] || die "Choose one model download option."
        case "$option" in
          --download-models) models=now ;;
          --remote-only) models=remote ;;
          --skip-models) models=skip ;;
        esac ;;
      --codex|--claude|--both|--cli-only)
        [[ -z "$client" ]] || die "Use --both for Codex and Claude Code."
        client="$option" ;;
      *) die "Unknown option: $option. Run bash install.sh --help." ;;
    esac
  done

  command_exists curl || die 'curl is required to download release assets'

  latest_tag="$(resolve_latest_release_tag)"
  log "Latest release: $latest_tag"

  prompt_output="$(selected_skill_targets "$client")"
  while IFS= read -r target_entry; do
    [[ -n "$target_entry" ]] || continue
    targets+=("$target_entry")
  done <<< "$prompt_output"
  detect_os_arch >/dev/null
  ensure_python
  if ! is_windows; then ensure_path_configuration; fi

  binary="$(binary_install_dir)/$(release_binary_name "$(normalized_os)")"
  if [[ "$models" == auto && -n "${ASR_SERVER:-}" ]]; then models=remote; fi
  if [[ "$models" == auto && -f "$binary" ]]; then models=skip; fi
  install_or_update_binary "$latest_tag"
  if ! is_windows; then link_cli; fi
  install_skills "$latest_tag" ${targets[@]+"${targets[@]}"}
  if is_windows; then ensure_path_configuration; fi
  persist_bootstrap

  printf '\nCLI installed.\n'
  printf '  Skills installed: %d\n' "${#targets[@]}"
  printf '  Shared binary: %s\n' "$binary"
  printf '  Hugging Face Hub: %s\n' "$(hub_cache_dir)"
  printf '  Other sources and legacy models: %s\n' "$(model_cache_dir)"
  printf 'Open a new terminal or source your shell rc file if the PATH change is not visible yet.\n'
  prepare_install_models "$binary" "$models" "$latest_tag"
}

if [[ -z "${ASR_TOOL_INSTALL_SOURCE_ONLY:-}" ]]; then
  if ! (return 0 2>/dev/null); then
    main "$@"
  fi
fi
