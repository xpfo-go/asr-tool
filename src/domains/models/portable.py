"""Memory budgets for official Qwen3-ASR Transformers checkpoints."""

from dataclasses import dataclass

GIB = 1024 ** 3


@dataclass(frozen=True)
class Choice:
    model: str
    device: str
    reason: str


def select(hardware, gpus, size="auto", device="auto"):
    """Use free memory, including the container limit. These are admission budgets, not benchmarks."""
    if device not in ("cpu", "cuda", "auto") or size not in ("0.6b", "1.7b", "auto"):
        raise ValueError("Use ASR_QWEN_DEVICE=auto|cpu|cuda and ASR_QWEN_SIZE=auto|0.6b|1.7b")
    available = hardware.get("available_bytes")
    total = hardware.get("memory_bytes")
    memory = min(available or 0, total) if total is not None else available or 0
    if device != "cpu" and gpus:
        free = max(gpus)
        for label, vram, ram in (("1.7b", 6, 5), ("0.6b", 3, 3)):
            if size in ("auto", label) and free >= vram * GIB and memory >= ram * GIB:
                return Choice("qwen-" + label, "cuda", "available_vram")
    if device != "cuda":
        for label, ram in (("1.7b", 12), ("0.6b", 6)):
            if size in ("auto", label) and memory >= ram * GIB:
                return Choice("qwen-" + label, "cpu", "available_ram")
    raise RuntimeError("Insufficient available memory or unavailable device for Qwen. Try --whisper.")
