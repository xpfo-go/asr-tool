"""Exercise watch stability, literal paths and recursive selection without recording audio."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from apps.cli.batch import changes, inputs, parse, settings
from apps.cli.library import resolve, time_ms


def check(root):
    recording = root / "[audio].wav"
    child = root / "nested"
    child.mkdir()
    other = child / "other.mp3"
    recording.write_bytes(b"initial")
    other.write_bytes(b"nested")
    (root / "unrelated.txt").write_text("ignore")
    assert list(inputs([str(recording), str(root)], False)) == [recording]
    assert set(inputs([str(root)], True)) == {other, recording}
    assert settings(parse(["batch", str(root), "--scene", "interview"])) == ["--whisper"]
    assert time_ms("01:02:03.045") == 3723045
    row = {"id": "123456abcdef", "state": "succeeded"}
    assert resolve([row], "123456") == row
    args = SimpleNamespace(files=[str(root)], recursive=False, watch=True, interval=1)
    ticks = []

    def tick(_seconds):
        ticks.append(1)
        if len(ticks) in (1, 4):
            recording.write_bytes(b"continued" * len(ticks))
        if len(ticks) > 5:
            raise AssertionError("watch failed to notice a stable change")

    with patch("apps.cli.batch.time.sleep", tick):
        watch = changes(args)
        assert next(watch) == [recording] and len(ticks) == 2
        assert next(watch) == [recording] and len(ticks) == 5


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp).resolve())
