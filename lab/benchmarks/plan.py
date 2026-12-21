"""Pure experiment planning. No builds, network, or access to reference text."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
from itertools import product
import re

from lab.datasets.catalog import DATASETS

SUITES = {name: (name,) for name in DATASETS}
SUITES.update(smoke=("controls",), mandarin=("fleurs",), mixed=("ascend",),
              meeting=("alimeeting", "ami"), office=("fleurs", "ascend"),
              full=tuple(sorted(DATASETS)))
LANGUAGES = {"zh": "Chinese", "en": "English", "auto": "auto"}


@dataclass(frozen=True)
class Model:
    candidate: str
    profile: str
    folder: str
    mlx: bool = False


MODELS = {
    "qwen-1.7b-q8": Model("qwen3-mlx-1.7b-8bit", "qwen", "qwen/model", True),
    "qwen-0.6b-q8": Model("qwen3-mlx-8bit", "live-qwen", "qwen-live/model", True),
    "whisper-turbo": Model("whisper", "native", "native"),
}


@dataclass(frozen=True)
class Variant:
    name: str
    window: int | None = None
    language: str | None = None
    pipeline: str | None = None

    @property
    def label(self):
        if self.pipeline:
            return f"{self.pipeline}-{self.name}"
        if self.window:
            return f"{self.name}-{self.window}s-{self.language}"
        return self.name


def options(values, allowed):
    if not isinstance(values, list) or not values or any(
            type(v) is not type(next(iter(allowed))) or v not in allowed for v in values):
        raise ValueError(f"Expected a nonempty list drawn from {list(allowed)}")
    if len(set(values)) != len(values):
        raise ValueError("Duplicate experiment option")
    return values


def expand(spec, external=()):
    unknown = spec.keys() - {"name", "suite", "repeat", "models", "parameters", "pipeline", "case"}
    if unknown:
        raise ValueError(f"Unknown experiment fields: {sorted(unknown)}")
    suite = spec.get("suite")
    if suite not in SUITES:
        raise ValueError(f"Unknown suite: {suite}")
    if "case" in spec:
        case = spec["case"]
        datasets = SUITES[suite]
        if (len(datasets) != 1 or not re.fullmatch(r"[A-Za-z0-9_.-]+", case)
                or not fnmatchcase(case, DATASETS[datasets[0]]["cases"])):
            raise ValueError("Select an exact development case within a single dataset")
    repeat = spec.get("repeat", 1)
    if type(repeat) is not int or repeat < 1:
        raise ValueError("repeat must be a positive integer")
    parameters = spec.get("parameters", {})
    if not isinstance(parameters, dict) or parameters.keys() - {"window_seconds", "language"}:
        raise ValueError("Only window_seconds and language are supported in parameters")
    if "pipeline" in spec:
        pipeline = spec["pipeline"]
        if pipeline not in ("transcription", "meeting") or parameters or "models" in spec:
            raise ValueError("Select either a fixed file pipeline or model parameters")
        if "controls" in SUITES[suite]:
            raise ValueError("File delivery requires speech. Use --suite office or --suite meeting")
        if pipeline == "meeting" and not set(SUITES[suite]) <= {"ami", "alimeeting"}:
            raise ValueError("Meeting attribution requires labeled meetings")
        return [Variant("current", pipeline=pipeline)]
    for name in external:
        if name in MODELS or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", name):
            raise ValueError(f"Invalid or reserved adapter name: {name}")
    names = options(spec.get("models", ["qwen-1.7b-q8"]), [*MODELS, *external])
    variants = []
    for name in names:
        if name not in MODELS or not MODELS[name].mlx:
            if parameters:
                raise ValueError(f"{name} does not expose window or language overrides")
            variants.append(Variant(name))
            continue
        windows = options(parameters.get("window_seconds", [60]), [20, 60, 120])
        languages = options(parameters.get("language", ["zh"]), LANGUAGES)
        variants.extend(Variant(name, w, lang) for w, lang in product(windows, languages))
    return variants
