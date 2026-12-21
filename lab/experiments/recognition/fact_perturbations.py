"""Inject one controlled disagreement into a COPY of each existing ASR draft."""

from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src/adapters/recognition/qwen"))
try:
    from fact_review import compare
finally:
    sys.path.pop(0)


PAIRS = {
    "unit": [("十公斤", "十公里"), ("120厘米", "120毫米"), ("5 GB", "5 MB"), ("15 kg", "15 km")],
    "limit": [("至少三十台", "至多三十台"), ("最多三天", "最少三天"), ("五十元以上", "五十元以下")],
    "clock": [("下午八点半", "下午八点"), ("周三之前", "周三之后")],
    "amount": [("三万元", "三亿美元"), ("4.5%", "45%"), ("2027年", "2028年")],
    "negation": [("不能发货", "能发货"), ("does not ship", "does ship")],
    "control": [("5公里", "五千米"), ("5公斤", "5千克"), ("2 kg", "2 kilograms"),
                ("七点半", "七点三十分"), ("3万元", "三万元"), ("5 GB", "5 GB")],
}


def probe(doc):
    """Use surrounding real context without treating either transcript as reference."""
    p = next(p for p in doc["paragraphs"] if len(p["text"]) >= 10)
    counts = Counter()
    for kind, pairs in PAIRS.items():
        for x, y in pairs:
            def sample(value):
                return [dict(p, id=0, text=p["text"] + " 项目确认 " + value + " 安排发货。")]
            for a, b in ((x, y), (y, x)):
                counts[kind + "_pairs"] += 1
                counts[kind + "_detected"] += int(bool(list(compare(sample(a), sample(b)))))
    return counts


if __name__ == "__main__":
    total = Counter()
    for path in sys.argv[1:]:
        total.update(probe(json.loads(Path(path).read_bytes())))
    print(json.dumps(total, indent=2))
