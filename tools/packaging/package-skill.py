"""Build the standalone agent Skill from the same source as the project install."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
FILES = ("SKILL.md", "docs/05-usage/skill/examples.md", "docs/05-usage/skill/transcription.zh-CN.md")


def package(output):
    output.mkdir(parents=True, exist_ok=True)
    target = output / "asr-tool-skill.zip"
    payload = {name: (ROOT / name).read_bytes() for name in FILES}
    if not all(payload.values()) or sum(map(len, payload.values())) >= 100_000:
        raise ValueError("Skill files must be nonempty and total less than 100 KB")
    with ZipFile(target, "w") as archive:
        for name, content in payload.items():
            entry = ZipInfo("asr-tool/" + name)
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content, compress_type=ZIP_DEFLATED)
    print(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
