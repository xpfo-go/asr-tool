"""Public source identities only. Local inputs live in the ignored datasets directory."""

import json
import os
from pathlib import Path

from src.adapters.model_sources.cache import offline


__all__ = ["DATASETS", "SOURCES", "offline", "workspace"]


def workspace():
    override = os.environ.get("ASR_LAB_HOME")
    return Path(override).expanduser().resolve() if override else Path(__file__).resolve().parents[2] / "datasets"


DATASETS = {p.stem: json.loads(p.read_text()) for p in Path(__file__).with_name("manifests").glob("*.json")}
SOURCES = {name: (item["url"], item["sha256"])
           for dataset in DATASETS.values() for name, item in dataset["sources"].items()}
