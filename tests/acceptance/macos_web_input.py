"""Run on an interactive Mac with Accessibility access after swift build --package-path macos.

Opens temporary WebKit windows. Only the fixture PID may receive test input.
No microphone, model, remote page, global hotkeys or clipboard writes.
"""
import json
from pathlib import Path
import plistlib
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2] / "src/apps/macos"
# Force multiple keyboard deliveries, a space at the chunk boundary and a joined emoji.
TEXT = "一" * 19 + " ASR 项目进度👩🏽‍💻\n请确认下周三下午的会议地点和时间。"
DRIVER = """
import AppKit
import DictationCore

@main struct Verify {
    @MainActor static func main() async throws {
        _ = NSApplication.shared
        let input = TextInsertion()
        input.begin(expectedPID: Int32(CommandLine.arguments[1])!)
        guard input.isAttached else { print(input.detachReason); exit(2) }
        input.update(CommandLine.arguments[2])
        for _ in 0..<200 where input.isUpdating { try await Task.sleep(nanoseconds: 20_000_000) }
        guard !input.isUpdating else { exit(3) }
        print(input.isAttached ? "completed" : input.detachReason)
    }
}
"""


def build(work):
    fixture = work / "WebFixture.app"
    binaries = fixture / "Contents/MacOS"
    binaries.mkdir(parents=True)
    (fixture / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleExecutable": "WebFixture", "CFBundlePackageType": "APPL",
        "CFBundleIdentifier": "local.asrtool.test.webfixture", "CFBundleName": "ASR Web Fixture"}))
    subprocess.run(["swiftc", ROOT / "Tests/Fixtures/WebInputFixture.swift",
                    "-o", binaries / "WebFixture"], check=True)
    subprocess.run(["codesign", "-s", "-", "-f", fixture], check=True)
    src = ROOT / "Sources/ASRDictation/Dictation"
    debug = ROOT / ".build/debug"
    # Old object files can remain after moving a source into a different target.
    outputs = json.loads((debug / "DictationCore.build/output-file-map.json").read_text())
    objects = [entry["object"] for source, entry in outputs.items() if source]
    (work / "driver.swift").write_text(DRIVER)
    subprocess.run(["swiftc", "-parse-as-library", "-I", debug / "Modules",
                    work / "driver.swift", src / "TextInsertion.swift", src / "DictationKeyboard.swift",
                    *objects,
                    "-o", work / "driver"], check=True)
    return fixture


def check(work, fixture, mode, expected):
    path = work / (mode + ".json")
    subprocess.run(["open", "-n", fixture, "--args", path, "--" + mode], check=True)
    try:
        for _ in range(120):
            if path.exists():
                initial = json.loads(path.read_text())
                if initial["front"] and (initial["anchor"], initial["focus"]) == (5, 9):
                    break
            time.sleep(0.05)
        else:
            raise AssertionError("Web fixture did not acquire focus")
        reason = subprocess.check_output([work / "driver", str(initial["pid"]), TEXT],
                                         text=True, timeout=10).strip()
        # Allow already-posted key events to land and the 100 ms DOM snapshot to refresh.
        time.sleep(0.35)
        final = json.loads(path.read_text())
        assert final["pid"] == initial["pid"] and final["front"]
        assert final["other"] == "第二输入框", mode
        assert final["clipboardChanges"] == initial["clipboardChanges"]
        assert reason == expected, (reason, expected)
        if mode == "normal":
            assert final["writes"] > 1
            assert final["text"] == initial["text"].replace("[填入]", TEXT.replace("\n", " "))
        else:
            assert final["writes"] == 1 and final["text"] == final["interruptedText"]
            if mode == "caret":
                assert final["anchor"] == final["focus"] == 0
        print(mode, reason, final["writes"], "DOM updates")
    finally:
        Path(str(path) + ".close").touch()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="asr-web-") as directory:
        folder = Path(directory)
        app = build(folder)
        for case, outcome in (("normal", "completed"), ("focus", "focus_changed"),
                              ("caret", "caret_changed"), ("edit", "document_changed")):
            check(folder, app, case, outcome)
