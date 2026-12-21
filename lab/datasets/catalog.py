"""Public source identities only. Machine-specific inputs stay outside the repository."""

import json
import os
from pathlib import Path

from src.adapters.model_sources.cache import cache_home, offline


def workspace():
    override = os.environ.get("ASR_LAB_HOME")
    return Path(override).expanduser().resolve() if override else cache_home() / "asr-tool/datasets"


DATASETS = {p.stem: json.loads(p.read_text()) for p in Path(__file__).with_name("manifests").glob("*.json")}
SOURCES = {name: (item["url"], item["sha256"])
           for dataset in DATASETS.values() for name, item in dataset["sources"].items()}
