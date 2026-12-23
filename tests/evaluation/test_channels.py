"""Generate distribution metadata from disposable payloads without network access."""
import base64
import csv
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from tools.packaging import channels


class Channels(unittest.TestCase):
    def test_installer_and_manifest_use_release_checksums(self):
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work)
            for name in channels.PLATFORMS:
                with zipfile.ZipFile(dest / f"asr-tool-{name}.zip", "w") as archive:
                    archive.writestr("asr-tool.exe" if name.startswith("windows") else "asr-tool", name)
            (dest / "asr-tool-skill.zip").write_bytes(b"fixture")
            channels.generate(dest, "v3.5.0", tap=dest / "tap")
            self.assertEqual((dest / "tap/Formula/asr-tool.rb").read_bytes(), (dest / "asr-tool.rb").read_bytes())
            script = (dest / "install.ps1").read_text()
            winget = (dest / "xpfo-go.asr-tool.yaml").read_text()
            windows = channels.checksum(dest / "asr-tool-windows-x86_64.zip")
            self.assertIn(windows.upper(), winget)
            self.assertIn(windows, script)
            self.assertIn(channels.checksum(dest / "asr-tool-skill.zip"), script)
            self.assertNotRegex(script, r"@[A-Z_]+@")
            self.assertIn("[switch]$DownloadModels", script)
            self.assertIn("[switch]$SkipModels", script)
            self.assertNotIn("setup --ask", script)
            self.assertIn('[string]$Client = "Auto"', script)
            self.assertIn("[switch]$RemoteOnly", script)
            self.assertIn("Offline transcription verified", script)
            self.assertIn(channels.checksum(dest / "asr-tool-macos-arm64.zip"), (dest / "asr-tool.rb").read_text())
            self.assertEqual(len(list(dest.glob("*.whl"))), len(channels.PLATFORMS) + 1)
            for wheel in dest.glob("*.whl"):
                with zipfile.ZipFile(wheel) as payload:
                    name = wheel.name.split("-")[0]
                    info = name + "-3.5.0.dist-info/"
                    if name == "asr_tool_client":
                        self.assertIn(b"Requires-Dist: httpx", payload.read(info + "METADATA"))
                        self.assertIn("asr_tool_client/sdk.py", payload.namelist())
                        self.assertNotIn("asr_tool/bin/asr-tool", payload.namelist())
                    record = payload.read(info + "RECORD").decode()
                    for path, digest, size in csv.reader(io.StringIO(record)):
                        if path.endswith("/RECORD"):
                            continue
                        data = payload.read(path)
                        sha = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
                        self.assertEqual(digest, "sha256=" + sha)
                        self.assertEqual(int(size), len(data))

    def test_invalid_tag_cannot_enter_generated_scripts(self):
        with self.assertRaises(ValueError):
            channels.generate(Path("."), "v1.0.0' extra")
