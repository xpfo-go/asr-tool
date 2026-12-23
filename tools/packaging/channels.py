"""Derive package manager inputs from a release directory without publishing."""
import argparse
import base64
from contextlib import contextmanager
import csv
import hashlib
import io
from pathlib import Path
import re
import zipfile

HERE = Path(__file__).resolve().parent
PROJECT = "https://github.com/xpfo-go/asr-tool"
PLATFORMS = {"windows-x86_64": "win_amd64", "macos-arm64": "macosx_15_0_arm64",
             "linux-x86_64": "linux_x86_64", "linux-arm64": "linux_aarch64"}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def powershell(dest, tag, windows):
    template = (HERE / "install.ps1.in").read_text()
    script = (HERE.parents[1] / "install.sh").read_text()
    for token, name in (("INSTALL_PAYLOAD", "install_payload"), ("INSTALL_SKILL", "install_or_update_skill"),
                        ("UNINSTALL_CLI", "uninstall_cli"), ("PREPARE_RUNTIME", "prepare_runtime")):
        code = script.split(name + "() {", 1)[1].split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        compile(code, name, "exec")
        if not code.isascii():
            raise ValueError("PowerShell 5 installer code must be ASCII")
        template = template.replace("@" + token + "@", code)
    template = template.replace("@TAG@", tag).replace("@CLI_SHA@", checksum(windows))
    template = template.replace("@SKILL_SHA@", checksum(dest / "asr-tool-skill.zip"))
    (dest / "install.ps1").write_text(template, encoding="ascii")


def winget(dest, version, archive):
    manifest = f"""PackageIdentifier: xpfo-go.asr-tool
PackageVersion: {version}
PackageLocale: en-US
Publisher: xpfo-go
PackageName: asr-tool
PackageUrl: {PROJECT}
License: MIT
LicenseUrl: {PROJECT}/blob/v{version}/LICENSE
ShortDescription: Local speech recognition and subtitles with Qwen3-ASR and Whisper
InstallerType: zip
NestedInstallerType: portable
NestedInstallerFiles:
  - RelativeFilePath: asr-tool.exe
    PortableCommandAlias: asr-tool
Dependencies:
  PackageDependencies:
    - PackageIdentifier: Python.Python.3.12
    - PackageIdentifier: Gyan.FFmpeg
    - PackageIdentifier: astral-sh.uv
Installers:
  - Architecture: x64
    InstallerUrl: {PROJECT}/releases/download/v{version}/{archive.name}
    InstallerSha256: {checksum(archive).upper()}
ManifestType: singleton
ManifestVersion: 1.9.0
"""
    (dest / "xpfo-go.asr-tool.yaml").write_text(manifest)


def homebrew(dest, version, archive, tap=None):
    formula = f'''class AsrTool < Formula
  desc "Transcribe audio and video with Qwen3-ASR and Whisper"
  homepage "{PROJECT}"
  url "{PROJECT}/releases/download/v{version}/{archive.name}"
  version "{version}"
  sha256 "{checksum(archive)}"
  license "MIT"

  depends_on arch: :arm64
  depends_on "ffmpeg"
  depends_on macos: :sequoia
  depends_on "python@3.12"
  depends_on "uv"

  def install
    libexec.install Dir["*"]
    chmod 0755, libexec/"asr-tool"
    (bin/"asr-tool").write_env_script libexec/"asr-tool",
      PATH: "#{{Formula["python@3.12"].opt_libexec}}/bin:$PATH"
  end

  test do
    assert_match version.to_s, shell_output("#{{bin}}/asr-tool --version")
    assert_match "native-meeting", shell_output("#{{bin}}/asr-tool models list")
  end
end
'''
    (dest / "asr-tool.rb").write_text(formula)
    if tap is not None:
        folder = tap / "Formula"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "asr-tool.rb").write_text(formula)


@contextmanager
def package(dest, version, name, tag, dependencies=""):
    dist = name.replace("-", "_") + "-" + version
    info = dist + ".dist-info/"
    record = io.StringIO()
    rows = csv.writer(record, lineterminator="\n")
    with zipfile.ZipFile(dest / f"{dist}-{tag}.whl", "w") as out:
        def write(name, content, executable=False):
            member = zipfile.ZipInfo(name)
            member.create_system = 3
            member.external_attr = (0o100755 if executable else 0o100644) << 16
            out.writestr(member, content, compress_type=zipfile.ZIP_DEFLATED)
            digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode().rstrip("=")
            rows.writerow((name, "sha256=" + digest, len(content)))

        yield write, info
        metadata = (f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
                    f"Requires-Python: >=3.11\nLicense: MIT\n{dependencies}")
        write(info + "METADATA", metadata.encode())
        pure = "true" if tag.endswith("-any") else "false"
        write(info + "WHEEL", f"Wheel-Version: 1.0\nGenerator: asr-tool\nRoot-Is-Purelib: {pure}\nTag: {tag}\n".encode())
        write(info + "LICENSE", (HERE.parents[1] / "LICENSE").read_bytes())
        rows.writerow((info + "RECORD", "", ""))
        out.writestr(info + "RECORD", record.getvalue())


def sdk(dest, version):
    source = HERE.parents[1] / "src/adapters/remote"
    with package(dest, version, "asr-tool-client", "py3-none-any", "Requires-Dist: httpx>=0.27,<1\n") as (write, _):
        for file in ("client.py", "sdk.py"):
            write("asr_tool_client/" + file, (source / file).read_bytes())
        write("asr_tool_client/__init__.py", b"from .sdk import Client\n")


def wheel(dest, version, archive, platform):
    """Wrap the exact CLI payload in a platform wheel for uv tool and pipx."""
    tag = "py3-none-" + PLATFORMS[platform]
    entry = b'''import os
from pathlib import Path
import subprocess
import sys


def main():
    executable = Path(__file__).parent / "bin" / ("asr-tool.exe" if os.name == "nt" else "asr-tool")
    args = [str(executable), *sys.argv[1:]]
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    if os.name == "nt":
        return subprocess.call(args)
    os.execv(executable, args)
'''
    with zipfile.ZipFile(archive) as source, package(dest, version, "asr-tool", tag) as (write, info):
        if ("asr-tool.exe" if platform.startswith("windows") else "asr-tool") not in source.namelist():
            raise ValueError("Missing CLI")
        for path in source.namelist():
            write("asr_tool/bin/" + path, source.read(path), path == "asr-tool")
        write("asr_tool/__init__.py", entry)
        write(info + "entry_points.txt", b"[console_scripts]\nasr-tool = asr_tool:main\n")


def generate(dest, tag, tap=None):
    if not re.fullmatch(r"v\d+\.\d+\.\d+(-rc(\.\d+)?)?", tag):
        raise ValueError("Invalid release tag")
    version = tag[1:]
    normalized = version.replace("-rc", "rc").replace("rc.", "rc")
    sdk(dest, normalized)
    for platform in PLATFORMS:
        archive = dest / f"asr-tool-{platform}.zip"
        if not archive.is_file():
            continue
        wheel(dest, normalized, archive, platform)
        if platform == "windows-x86_64":
            powershell(dest, tag, archive)
            winget(dest, version, archive)
        if platform == "macos-arm64":
            homebrew(dest, version, archive, tap)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("tag")
    parser.add_argument("--tap", type=Path, help="Also write Formula/asr-tool.rb to a local Homebrew tap")
    args = parser.parse_args()
    generate(args.dest, args.tag, args.tap)
