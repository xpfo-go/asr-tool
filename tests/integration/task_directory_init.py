"""Verify first-run task directory creation without loading any model."""

import os
from pathlib import Path
import stat
import shutil
import subprocess
import sys
import tempfile


def run_unknown_task(binary, environment, task_directory):
    process = subprocess.run(
        [binary, "task", "status", "0" * 32],
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if process.returncode != 4 or "Unknown task ID" not in process.stderr:
        raise AssertionError((process.returncode, process.stdout, process.stderr))
    mode = stat.S_IMODE(task_directory.stat().st_mode)
    if os.name != "nt" and (mode != 0o700 or task_directory.stat().st_uid != os.getuid()):
        raise AssertionError((oct(mode), task_directory.stat().st_uid, os.getuid()))
    if not task_directory.is_dir():
        raise AssertionError("Task directory was not created")


def verify_rejected_directory(binary, task_directory):
    environment = dict(os.environ, ASR_TASK_DIRECTORY=str(task_directory))
    process = subprocess.run(
        [binary, "task", "status", "0" * 32],
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if process.returncode == 0 or "must be private" not in process.stderr:
        raise AssertionError((process.returncode, process.stdout, process.stderr))


def verify_rejected_parent(binary, parent, task_directory):
    environment = dict(os.environ, ASR_TASK_DIRECTORY=str(task_directory))
    process = subprocess.run(
        [binary, "task", "status", "0" * 32],
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if process.returncode != 4 or "not be writable by other users" not in process.stderr:
        raise AssertionError((process.returncode, process.stdout, process.stderr))
    if task_directory.exists():
        raise AssertionError("Task directory was created under an unprotected writable parent")


def _check_default_directories(binary, directory):
    home = Path(directory) / "empty home"
    default_directory = home / ("Library/Application Support/asr-tool" if sys.platform == "darwin"
        else ".local/share/asr-tool")
    environment = dict(os.environ)
    environment.pop("ASR_TASK_DIRECTORY", None)
    environment.pop("XDG_DATA_HOME", None)
    if sys.platform.startswith("linux"):
        environment["LD_LIBRARY_PATH"] = os.pathsep.join([str(binary.parent), str(binary.parent / "bin"),
                                                           str(binary.parent / "lib")])
    environment["HOME"] = str(home)
    checkout = Path(directory) / "开发 workspace"
    (checkout / "tools").mkdir(parents=True)
    (checkout / "tools/dev").touch()
    for location in ("build/cache/mac/release", "build/releases/v3/Files.app/Contents/MacOS"):
        dev = checkout / location / "asr-tool"
        dev.parent.mkdir(parents=True)
        shutil.copy2(binary, dev)
        run_unknown_task(dev, environment, checkout / "build/user-data/tasks")
        if default_directory.exists():
            raise AssertionError("Development binary wrote to the installed task store")
    installed = Path(directory) / "asr-tool"
    shutil.copy2(binary, installed)
    run_unknown_task(installed, environment, default_directory)


def verify(binary):
    with tempfile.TemporaryDirectory() as directory:
        task_directory = Path(directory) / "new home/Library/Application Support/asr-tool"
        environment = dict(os.environ, ASR_TASK_DIRECTORY=str(task_directory))
        run_unknown_task(binary, environment, task_directory)

        if os.name == "nt":
            assert (task_directory / "tasks.sqlite3").is_file()
            return
        _check_default_directories(binary, directory)

        permissive_directory = Path(directory) / "shared task directory"
        permissive_directory.mkdir(mode=0o755)
        permissive_directory.chmod(0o755)
        verify_rejected_directory(binary, permissive_directory)

        real_directory = Path(directory) / "real task directory"
        real_directory.mkdir(mode=0o700)
        linked_directory = Path(directory) / "linked task directory"
        linked_directory.symlink_to(real_directory, target_is_directory=True)
        verify_rejected_directory(binary, linked_directory)
        if list(real_directory.iterdir()):
            raise AssertionError("Following a task-directory symlink wrote into its target")

        shared_parent = Path(directory) / "shared parent"
        shared_parent.mkdir(mode=0o777)
        shared_parent.chmod(0o777)
        verify_rejected_parent(binary, shared_parent, shared_parent / "asr-tool")

        sticky_parent = Path(directory) / "sticky parent"
        sticky_parent.mkdir(mode=0o1777)
        sticky_parent.chmod(0o1777)
        sticky_directory = sticky_parent / "asr-tool"
        run_unknown_task(binary, dict(os.environ, ASR_TASK_DIRECTORY=str(sticky_directory)), sticky_directory)

        with tempfile.TemporaryDirectory(prefix="asr-task-sticky-", dir="/tmp") as system_sticky:
            system_sticky_directory = Path(system_sticky) / "asr-tool"
            run_unknown_task(
                binary,
                dict(os.environ, ASR_TASK_DIRECTORY=str(system_sticky_directory)),
                system_sticky_directory,
            )

        resolved_parent = Path(directory) / "resolved parent"
        resolved_parent.mkdir(mode=0o700)
        parent_alias = Path(directory) / "resolved parent alias"
        parent_alias.symlink_to(resolved_parent, target_is_directory=True)
        aliased_directory = parent_alias / "asr-tool"
        run_unknown_task(binary, dict(os.environ, ASR_TASK_DIRECTORY=str(aliased_directory)), aliased_directory)
        if not (resolved_parent / "asr-tool").is_dir():
            raise AssertionError("Canonical task parent was not used")

    print("Created private paths, allowed sticky and canonical parents, and rejected unsafe writable or linked paths")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(strict=True))
