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
    family: str = "whisper"
    languages: tuple = ("auto",)
    windows: tuple = ()
    timing: str = "segments"

    @property
    def mlx(self):
        return self.family in ("qwen", "cohere")

    def capabilities(self):
        from src.domains.models.catalog import MODELS as registry, required
        keys = required([self.profile])
        runtime = "transformers" if self.family == "transformers" else "mlx-audio" if self.mlx else "whisper.cpp"
        return dict(runtime=runtime,
                    language_options=self.languages, windows=self.windows, timestamps=self.timing,
                    warm_replay=self.mlx, streaming=False, speakers=False,
                    weights_bytes=sum(size for key in keys for name, (size, _) in registry[key]["files"].items()
                                      if name.endswith((".safetensors", ".bin", ".onnx", ".gguf"))),
                    resources=[dict(name=k, revision=registry[k].get("revision"),
                                    license=registry[k].get("license")) for k in keys])


def qwen(candidate, profile, folder):
    return Model(candidate, profile, folder, "qwen", ("zh", "auto", "en"), (60, 20, 120), "window")


MODELS = {
    **{name: Model(name, profile, name, "transformers", ("zh", "auto", "en"), (60,), "window")
       for name, profile in (("qwen-0.6b", "portable-small"), ("qwen-1.7b", "portable-large"))},
    "qwen-1.7b-q8": qwen("qwen3-mlx-1.7b-8bit", "qwen", "qwen/model"),
    "qwen-0.6b-q8": qwen("qwen3-mlx-8bit", "live-qwen", "qwen-live/model"),
    "cohere-2b-q8": Model("standard", "bench-cohere", "cohere-2-q8/model",
                          "cohere", ("zh", "auto", "en"), (35,), "optional_words"),
    "whisper-turbo": Model("whisper", "native", "native"),
}


@dataclass(frozen=True)
class Variant:
    name: str
    window: int | None = None
    language: str | None = None
    pipeline: str | None = None
    warm_runs: int = 0
    words: bool = False
    device: str | None = None

    @property
    def label(self):
        if self.pipeline:
            return f"{self.pipeline}-{self.name}"
        if self.device:
            suffix = f"-{self.language}" if self.language else ""
            return f"{self.name}-{self.device}{suffix}"
        if self.window:
            return (f"{self.name}-{self.window}s-{self.language}" + ("-words" if self.words else "")
                    + (f"-warm{self.warm_runs}" if self.warm_runs else ""))
        return self.name


def options(values, allowed):
    if not isinstance(values, list) or not values or any(
            type(v) is not type(next(iter(allowed))) or v not in allowed for v in values):
        raise ValueError(f"Expected a nonempty list drawn from {list(allowed)}")
    if len(set(values)) != len(values):
        raise ValueError("Duplicate experiment option")
    return values


def expand(spec, external=()):
    unknown = spec.keys() - {"name", "suite", "repeat", "models", "parameters",
        "pipeline", "case", "warm_runs", "word_timestamps"}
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
    if not isinstance(parameters, dict) or parameters.keys() - {"window_seconds", "language", "devices"}:
        raise ValueError("Expected window_seconds, language or devices")
    warm = spec.get("warm_runs", 0)
    words = spec.get("word_timestamps", False)
    if type(warm) is not int or warm < 0 or type(words) is not bool:
        raise ValueError("Expected a nonnegative warm_runs count and boolean word_timestamps")
    if "pipeline" in spec:
        if warm or words:
            raise ValueError("Warm runs and optional timestamps require a compatible model")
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
    if all(name in MODELS and MODELS[name].family == "transformers" for name in names):
        if words or warm or "window_seconds" in parameters:
            raise ValueError("Transformers uses the product's fixed 60-second windows")
        devices = options(parameters.get("devices", ["auto"]), ["cpu", "cuda", "auto"])
        languages = options(parameters.get("language", ["zh"]), LANGUAGES)
        return [Variant(name, 60, lang, device=device)
                for name, device, lang in product(names, devices, languages)]
    if "devices" in parameters:
        if names != ["whisper-turbo"] or len(parameters) != 1 or words or warm:
            raise ValueError("Device comparison requires whisper-turbo alone without MLX options")
        return [Variant(names[0], device=d)
                for d in options(parameters["devices"], ["cpu", "metal", "cuda", "auto"])]
    variants = []
    for name in names:
        if name in MODELS and MODELS[name].family == "transformers" and not (parameters or warm or words):
            variants.append(Variant(name, 60, "zh", device="auto"))
            continue
        if name not in MODELS or not MODELS[name].mlx:
            if parameters or warm or words:
                raise ValueError(f"{name} does not support these overrides")
            variants.append(Variant(name))
            continue
        model = MODELS[name]
        if words and model.timing != "optional_words":
            raise ValueError(f"{name} does not expose word timestamps in raw mode")
        windows = options(parameters.get("window_seconds", [model.windows[0]]), model.windows)
        languages = options(parameters.get("language", [model.languages[0]]), model.languages)
        variants.extend(Variant(name, w, lang, warm_runs=warm, words=words) for w, lang in product(windows, languages))
    return variants
