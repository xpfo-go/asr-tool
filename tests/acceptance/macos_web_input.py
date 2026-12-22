"""Run on an interactive Mac after building the release Swift package with tools/dev.

Opens temporary WebKit and AppKit windows. Only the fixture PID may receive test input.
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
        let pid = Int32(CommandLine.arguments[1])!
        if CommandLine.arguments[2] == "--activate" {
            let app = AXUIElementCreateApplication(pid)
            guard AXUIElementSetAttributeValue(app, kAXFrontmostAttribute as CFString, kCFBooleanTrue) == .success
            else { exit(4) }
            return
        }
        let input = TextInsertion()
        input.begin(expectedPID: pid)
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
    subprocess.run(["swiftc", ROOT / "Tests/Fixtures/GroupedInputFixture.swift",
                    "-o", work / "GroupedInputFixture"], check=True)
    subprocess.run(["swiftc", ROOT / "Tests/Fixtures/WebInputFixture.swift",
                    "-o", binaries / "WebFixture"], check=True)
    subprocess.run(["codesign", "-s", "-", "-f", fixture], check=True)
    src = ROOT / "Sources/ASRDictation/Dictation"
    build = Path(subprocess.check_output([ROOT.parents[2] / "tools/dev", "path"], text=True).strip())
    release = build / "swift/release"
    # Old object files can remain after moving a source into a different target.
    outputs = json.loads((release / "DictationCore.build/output-file-map.json").read_text())
    objects = [entry["object"] for source, entry in outputs.items() if source]
    (work / "driver.swift").write_text(DRIVER)
    subprocess.run(["swiftc", "-parse-as-library", "-I", release / "Modules",
                    work / "driver.swift", src / "TextInsertion.swift", src / "DictationKeyboard.swift",
                    *objects,
                    "-o", work / "driver"], check=True)
    return fixture


def check(work, fixture, mode, expected):
    path = work / (mode + ".json")
    grouped = mode == "grouped"
    executable = work / "GroupedInputFixture" if grouped else fixture / "Contents/MacOS/WebFixture"
    process = subprocess.Popen([executable, path, "--" + mode])
    try:
        activated = False
        for _ in range(120):
            if process.poll() is not None:
                raise RuntimeError(f"Web fixture exited with {process.returncode}")
            if path.exists():
                initial = json.loads(path.read_text())
                assert initial["pid"] == process.pid
                if not initial["front"] and not activated:
                    subprocess.run([work / "driver", str(process.pid), "--activate"], check=True, timeout=5)
                    activated = True
                selection = ((initial["selection"], initial["length"]) if grouped
                             else (initial["anchor"], initial["focus"]))
                target = (5, 4) if grouped else (0, 0) if mode == "empty" else (5, 9)
                if initial["front"] and selection == target:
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
        assert final["clipboardChanges"] == initial["clipboardChanges"]
        assert reason == expected, (reason, expected)
        if grouped:
            assert final["text"] == initial["text"].replace("[填入]", TEXT)
            assert final["length"] == 0 and final["selection"] == 5 + len(TEXT.encode("utf-16-le")) // 2
            print(mode, reason, "selection and surrounding text intact")
            return
        assert final["other"] == "第二输入框", mode
        if mode in ("normal", "empty", "paragraph"):
            assert final["writes"] > 1
            inline = TEXT.replace("\n", " ")
            assert final["text"] == (inline if mode == "empty" else initial["text"].replace("[填入]", inline))
        else:
            assert final["writes"] == 1 and final["text"] == final["interruptedText"]
            if mode == "caret":
                assert final["anchor"] == final["focus"] == 0
        print(mode, reason, final["writes"], "DOM updates")
    finally:
        Path(str(path) + ".close").touch()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=3)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="asr-web-") as directory:
        folder = Path(directory)
        app = build(folder)
        for case, outcome in (("grouped", "completed"), ("normal", "completed"), ("empty", "completed"),
                              ("paragraph", "completed"), ("focus", "focus_changed"),
                              ("caret", "caret_changed"), ("edit", "document_changed")):
            check(folder, app, case, outcome)
