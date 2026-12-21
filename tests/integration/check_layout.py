"""Check local Markdown references, source boundaries and generated-file placement."""

from pathlib import Path
import re
import sys
import subprocess
import unicodedata
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"


def slug(heading):
    text = re.sub(r"\[([^]]*)\]\([^)]+\)", r"\1", heading.lower().strip())
    return "".join(c for c in text if c in "-_ " or unicodedata.category(c)[0] in "LMN").replace(" ", "-")


def body(path):
    fence = None
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if match := re.match(r"^\s*(`{3,}|~{3,})", line):
            if fence is None:
                fence = match[1]
            elif match[1].startswith(fence):
                fence = None
        elif fence is None:
            yield number, line


def references():
    files = [ROOT / "README.md", *DOCS.rglob("*.md"), *(ROOT / "src/apps").glob("*/README.md")]
    anchors = {}
    for file in files:
        ids = set()
        for _, line in body(file):
            if match := re.match(r"^#{1,6}\s+(.+)", line):
                key = slug(match[1])
                index, anchor = 0, key
                while anchor in ids:
                    index += 1
                    anchor = f"{key}-{index}"
                ids.add(anchor)
            ids.update(re.findall(r'<a id="([^"]+)"', line))
        anchors[file] = ids
    for file in files:
        for number, line in body(file):
            for link in re.findall(r"\]\(([^()\s]+)\)", line):
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                target = (file.parent / unquote(url.path)).resolve() if url.path else file
                fragment = unquote(url.fragment)
                generated = any(parent in target.parents for parent in (ROOT / ".cache", ROOT / "dist"))
                if (generated or not target.exists() or not target.is_relative_to(ROOT)
                        or (fragment and target in anchors and fragment not in anchors[target])):
                    yield f"{file.relative_to(ROOT)}:{number} -> {link}"


def boundaries():
    if sorted(p.name for p in DOCS.iterdir() if p.is_file() and not p.name.startswith(".")) != ["Index.md"]:
        yield "docs/Index.md must be the only document at the documentation root"
    if (ROOT / ".git").exists():
        tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
        for directory in ("build", "datasets", ".venv"):
            if subprocess.run(["git", "check-ignore", "-q", "--", directory + "/probe.py"], cwd=ROOT).returncode:
                yield f"Ignore the local development directory {directory}/"
        forbidden = {".safetensors", ".gguf", ".onnx", ".bin", ".pt", ".parquet", ".arrow",
                     ".flac", ".m4a", ".mp3", ".mp4", ".mov", ".webm", ".wav", ".sqlite3",
                     ".db", ".part", ".zip", ".gz", ".bz2", ".dmg", ".pyc", ".jsonl"}
        for name in filter(None, tracked):
            path = Path(name)
            if path.parts[0] in {"build", "datasets", ".venv"} or path.suffix.lower() in forbidden or set(path.parts) & {".cache", "dist", ".build", ".venv"}:
                yield f"Local artifacts cannot be shipped in Git: {name}"
            if path.suffix == ".json" and not (name.startswith("lab/datasets/manifests/") or name in {
                    "src/domains/models/registry/models.json", "lab/validation/exposed_sources.json",
                    "lab/validation/frozen_development.json"}):
                yield f"Check whether this JSON contains local data: {name}"
    for entry in ROOT.iterdir():
        if entry.name in {"CMakeCache.txt", "CMakeFiles"} or entry.name.startswith(("build-", "cmake-build-")):
            yield f"Use tools/dev path for generated output, found {entry.name}"
    for folder in ("domains", "contracts", "apps", "adapters"):
        for file in (ROOT / "src" / folder).rglob("*"):
            if ".build" in file.parts or file.suffix not in {".cpp", ".hpp", ".mm", ".py", ".swift"}:
                continue
            if re.search(r'^\s*(?:#include "|from |import )(?:lab)[./]', file.read_text(), re.M):
                yield f"Product code imports experiments in {file.relative_to(ROOT)}"


if __name__ == "__main__":
    problems = sorted([*references(), *boundaries()])
    if problems:
        sys.exit("\n".join(problems))
    print("Project layout and local documentation links passed.")
