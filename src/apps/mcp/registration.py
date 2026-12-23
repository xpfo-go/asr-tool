"""Use client-supported commands to grant a narrow, persistent stdio scope."""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

NAME = "asr-tool"
CLIENTS = ("codex", "claude")


def registration(client, binary):
    cmd = [client, "mcp", "get", NAME]
    if client == "codex":
        cmd.append("--json")
    result = subprocess.run(cmd, capture_output=True, encoding="utf-8", timeout=45)
    if result.returncode:
        if "No MCP server named" in result.stderr + result.stdout:
            return "absent"
        raise RuntimeError(f"Cannot inspect {client}. Check {client} mcp get {NAME}.")
    if client == "codex":
        transport = json.loads(result.stdout).get("transport", {})
        command = transport.get("command")
        owned = command and (transport.get("args") or [])[:1] == ["mcp"]
    else:
        fields = dict(re.findall(r"^\s*(Command|Args|Scope): (.+)$", result.stdout, re.M))
        command = fields.get("Command")
        owned = (command and fields.get("Args", "").startswith("mcp ")
                 and fields.get("Scope", "").lower().startswith("local"))
    if not owned or Path(command) != binary:
        return "different registration"
    return "registered"


def scope(args):
    if args.task:
        if not re.fullmatch("[a-f0-9]{32}", args.task):
            raise ValueError("Use a full task ID from asr-tool task list.")
        return ["--task", args.task]
    if args.audio:
        path = args.audio.expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError("Select a regular audio or video file.")
        return ["--audio", str(path)]
    inbox = args.inbox or Path.home() / ".local/share/asr-tool/inbox"
    inbox = inbox.expanduser().absolute()
    if inbox.is_symlink():
        raise ValueError("Select a directory, not a symbolic link.")
    if args.inbox is None:
        inbox.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(inbox.iterdir()):
            raise ValueError(f"Confirm access to the existing directory with --inbox \"{inbox}\".")
    if not inbox.is_dir():
        raise ValueError("Create the inbox directory first.")
    return ["--inbox", str(inbox.resolve())]


def manage(binary, args, client):
    if not shutil.which(client):
        if args.action == "status":
            print(f"{client}: client not installed")
            return
        raise RuntimeError(f"Install {client} and make it available on PATH.")
    state = registration(client, binary)
    if args.action == "status":
        print(f"{client}: {state}")
        return
    if state == "different registration":
        raise RuntimeError(f"{client} already has a different {NAME} entry. Inspect it before making changes.")
    cmd = [client, "mcp"]
    local = ["--scope", "local"] if client == "claude" else []
    if args.action == "remove":
        if state == "registered":
            subprocess.run([*cmd, "remove", *local, NAME], check=True, timeout=30)
        return
    if state == "registered":
        raise RuntimeError(f"Already registered. To change access, run asr-tool mcp remove {client} first.")
    flags = ["--transport", "stdio"] if client == "claude" else []
    access = scope(args)
    subprocess.run([*cmd, "add", *local, *flags, NAME, "--", str(binary), "mcp", *access],
                   check=True, timeout=30)
    if access[0] == "--inbox":
        print("Shared inbox (current and future recordings):", access[1])
    print("Start a new session to use the registration.")


def main(binary, argv):
    parser = argparse.ArgumentParser(prog="asr-tool mcp")
    commands = parser.add_subparsers(dest="action", required=True)
    install = commands.add_parser("install")
    install.add_argument("client", choices=CLIENTS)
    access = install.add_mutually_exclusive_group()
    access.add_argument("--audio", type=Path)
    access.add_argument("--inbox", type=Path)
    access.add_argument("--task")
    commands.add_parser("status").add_argument("client", choices=CLIENTS, nargs="?")
    commands.add_parser("remove").add_argument("client", choices=CLIENTS)
    args = parser.parse_args(argv)
    try:
        for client in ([args.client] if args.client else CLIENTS):
            manage(Path(binary).resolve(), args, client)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f"MCP configuration failed: {exc}")
