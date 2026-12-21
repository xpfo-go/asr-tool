"""Substitute a slow but cancellable live review in a native test binary."""

import json
import shlex
import subprocess
from pathlib import Path


def delay_live_review(build, target, work, link):
    source = Path(__file__).resolve().parents[2] / "src/domains/transcription/transcriber.cpp"
    text = source.read_text()
    call = "return transcribe_impl(samples, nullptr, cancelled, {}, {});"
    assert text.count(call) == 1, "Live review entry changed, check cancellation injection"
    delay = """for (int i = 0; i < 300; ++i) {
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
        check_cancelled(cancelled);
    }
    """
    instrumented = work / source.name
    instrumented.write_text("#include <thread>\n#include <chrono>\n" + text.replace(call, delay + call))
    commands = json.loads((build / "compile_commands.json").read_text())
    entry = next(item for item in commands if item["file"] == str(source)
                 and f"{target}.dir/" in item["command"])
    command = shlex.split(entry["command"])
    command.insert(1, "-I" + str(source.parent))
    command[command.index(str(source))] = str(instrumented)
    output = command.index("-o") + 1
    original = command[output]
    command[output] = str(work / "transcriber.o")
    subprocess.run(command, cwd=build, check=True)
    link[link.index(original)] = command[output]
