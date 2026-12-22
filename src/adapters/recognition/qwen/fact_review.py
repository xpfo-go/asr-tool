"""Locate conflicting negation, numeric and mixed-language cues in two local ASR drafts."""

from bisect import bisect_left
from decimal import Decimal
from difflib import SequenceMatcher
import json
import math
import os
import re
import subprocess
import unicodedata

from draft_archive import letters, milliseconds, playback_tokens

# Keep an entire amount in one comparison token so "三十五" and "十五"
# cannot align on a shared suffix and lose the changed digit.
DIGITS = dict(zip("零一二三四五六七八九〇两兩", "0123456789022"))
SCALES = {"十": 10, "百": 100, "千": 1000, "万": 10000, "亿": 100000000}
HAN = r"[零一二三四五六七八九〇两兩十百千万亿]+"
SMALL = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split(), range(20)))
SMALL.update(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
SCALE = {"million", "billion", "trillion", "thousand", "hundred"}
PERIODS = {"year", "month", "week", "day", "hour", "minute", "second"}
UNITS = (SCALE | PERIODS | {word + "s" for word in PERIODS} |
         {"dollar", "dollars", "cent", "cents", "percent"} | set("元年月日号成分秒周天时"))
# Keep the original phrase together through alignment. Otherwise a common
# suffix such as "point five" can hide a changed amount.
ONES = "|".join(word for word, value in SMALL.items() if 0 < value < 10)
TENS = "|".join(word for word, value in SMALL.items() if value >= 20)
UNDER_100 = rf"(?:(?:{TENS})(?:[ -](?:{ONES}))?|{'|'.join(SMALL)})"
SPOKEN = re.compile(
    rf"(?<![a-z'])(?:(?:{ONES}) hundred(?: (?:and )?{UNDER_100})?|{UNDER_100})"
    rf"(?: point (?:zero|{ONES})(?: (?:zero|{ONES})){{0,8}}| and a half)?(?![a-z'])")
MONTHS = "january february march april may june july august september october november december".split()
CALENDAR = {name: index for index, month in enumerate(MONTHS, 1) for name in (month, month[:3])}
CALENDAR["sept"] = 9
WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
EN_DATES = {name: MONTHS[index-1] for name, index in CALENDAR.items()}
EN_DATES.update({name: day for day in WEEKDAYS for name in (day, day[:3])})
EN_DATES.update(tues="tuesday", thur="thursday", thurs="thursday",
                today="today", tomorrow="tomorrow", yesterday="yesterday")
AMBIGUOUS_DATES = {"may", "march", "mar", "sat", "sun"}
AMOUNT = re.compile(
    rf"(?P<sign>[-+负負]?)(?P<currency>[$£€¥]?)(?P<pct>百分之)?"
    rf"(?P<value>\d+(?:[.,]\d+)*|{HAN}(?:点[零一二三四五六七八九〇]+)?)"
    r"(?P<scale>[万亿千百]?)(?P<suffix>%?)")
# Keep the two fields of a date together. Otherwise swapping month and
# day can split a single difference into two unanchored one-token edits.
DATE_FIELD = r"(?:[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})"
MONTH_DAY = re.compile(rf"({DATE_FIELD})月({DATE_FIELD})[日号號]")
WEEKDAY = re.compile(r"(?:[上本这下])?(?:星期|礼拜|周|週)[一二三四五六日天]")
TIME_OF_DAY = {"上午", "下午", "晚上", "凌晨", "中午", "早上", "明天", "今天", "昨天", "后天"}
CURRENCIES = {
    "美元": "$", "美金": "$", "dollar": "$", "dollars": "$", "usd": "$",
    "欧元": "€", "歐元": "€", "euro": "€", "euros": "€", "eur": "€",
    "英镑": "£", "英鎊": "£", "gbp": "£", "人民币": "CNY", "人民币元": "CNY",
    "元": "CNY", "yuan": "CNY", "cny": "CNY", "rmb": "CNY",
    "日元": "JPY", "yen": "JPY", "jpy": "JPY", "港元": "HKD", "港币": "HKD", "hkd": "HKD",
}
HAN_UNITS = "|".join(sorted((w for w in TIME_OF_DAY | CURRENCIES.keys()
                             if not w.isascii()), key=lambda w: (-len(w), w)))
TOKEN = re.compile(rf"{MONTH_DAY.pattern}|{WEEKDAY.pattern}|{HAN_UNITS}|{AMOUNT.pattern}|"
                   rf"{SPOKEN.pattern}|[a-z]+(?:'[a-z]+)*|[\u3400-\u9fff]")
NEG = set("不没沒未无無勿别別非否") | {
    "no", "not", "never", "without", "cannot", "neither", "nor", "none",
    "nothing", "nobody", "nowhere",
}


def tokens(text):
    text = unicodedata.normalize("NFKC", text).lower().replace("’", "'").replace("−", "-")
    text = re.sub(r"([+-])\s+(?=[$£€¥]?\d)", r"\1", text)
    return [m[0] for m in TOKEN.finditer(text)]


def han_integer(text):
    """Standard cardinal or digit-by-digit reading. Leave ambiguous shorthand unresolved."""
    if all(c in DIGITS for c in text):
        return "".join(DIGITS[c] for c in text)
    for unit in ("亿", "万"):
        if unit in text:
            head, tail = text.split(unit, 1)
            if not head or unit in tail or (len(tail) == 1 and tail in DIGITS):
                return None
            high = han_integer(head)
            low = han_integer(tail) if tail else "0"
            if high and low and int(low) < SCALES[unit]:
                return str(int(high) * SCALES[unit] + int(low))
            return None
    total, previous, digit = 0, 10000, None
    for i, c in enumerate(text):
        if c in DIGITS:
            if digit:
                return None
            digit = int(DIGITS[c])
        elif SCALES[c] < previous and (digit or (c == "十" and not i)):
            previous = SCALES[c]
            total += (digit or 1) * previous
            digit = None
        else:
            return None
    if digit and previous > 10 and text[-2] not in "零〇":
        return None
    return str(total + (digit or 0))


def decimal_value(value):
    if len(value) > 22:
        return None
    if value[0].isdigit():
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", value):
            value = value.replace(",", "")
        if not re.fullmatch(r"\d+(?:\.\d+)?", value):
            return None
    else:
        integer, dot, fraction = value.partition("点")
        whole = han_integer(integer)
        if whole is None:
            return None
        value = whole + ("." if dot else "") + "".join(DIGITS[c] for c in fraction)
    return Decimal(value)


def spoken_value(phrase):
    whole, _, fraction = phrase.replace("-", " ").partition(" point ")
    half = whole.endswith(" and a half")
    total = 0
    for part in whole.removesuffix(" and a half").split():
        if part == "hundred":
            total *= 100
        elif part != "and":
            total += SMALL[part]
    digits = "".join(str(SMALL[d]) for d in fraction.split())
    return Decimal(f"{total}.{digits or ('5' if half else '0')}")


def calendar_key(word):
    if date := MONTH_DAY.fullmatch(word):
        fields = []
        for t in date.groups():
            number = decimal_value(t)
            fields.append(number if number is not None else t)
        return tuple(fields)
    if WEEKDAY.fullmatch(word) or word in TIME_OF_DAY:
        return re.sub("星期|礼拜|週", "周", word).replace("周天", "周日")
    return None


def numerical(words):
    result = []
    for i, word in enumerate(words):
        prev = words[i-1] if i else ""
        after = words[i+1] if i+1 < len(words) else ""
        if SPOKEN.fullmatch(word):
            value, sign, currency, percent = spoken_value(word), "", "", False
        elif match := AMOUNT.fullmatch(word):
            value = decimal_value(match["value"])
            sign, currency = match["sign"], match["currency"]
            percent = bool(match["pct"] or match["suffix"])
            if value is None:
                result.append(("", word, False, "", None, ""))
                continue
            value *= SCALES.get(match["scale"], 1)
        else:
            continue
        if prev in ("minus", "negative", "负", "負") or sign in ("负", "負"):
            sign = "-"
        if after in ("cent", "cents"):
            value /= 100
            currency = "$"
        else:
            currency = currency or CURRENCIES.get(after) or CURRENCIES.get(prev, "")
        unit = after if after in SCALE else ""
        if after.rstrip("s") in PERIODS:
            unit = after.rstrip("s")
        elif after in {"年", "月", "日", "号", "周", "天", "时", "秒", "分"}:
            unit = {"号": "日"}.get(after, after)
        elif after == "小" and words[i+2:i+3] == ["时"]:
            unit = "时"
        result.append((sign, value, percent or after == "percent", unit, CALENDAR.get(prev), currency))
    return result


def dates(words):
    for i, word in enumerate(words):
        if word not in EN_DATES:
            if (key := calendar_key(word)) is not None:
                yield key
            continue
        # A shared day can be the right anchor in "last Friday" vs
        # "next Friday". Ignore other unchanged edge words.
        if not i:
            continue
        prev = words[i-1]
        if prev in {"last", "next", "this"} and not (prev == "this" and word == "may"):
            yield (prev, EN_DATES[word])
            continue
        if i == len(words)-1:
            continue
        if word in AMBIGUOUS_DATES:
            if (prev not in {"on", "in", "since", "until", "by", "from"}
                    and not re.fullmatch(r"\d{1,2}|\d{4}", words[i+1])):
                continue
        yield EN_DATES[word]


def numeric_conflict(left, right):

    def currencies(words):
        return [CURRENCIES[w] for w in words if w in CURRENCIES]

    if list(dates(left)) != list(dates(right)):
        return True
    first, second = currencies(left), currencies(right)
    if first and second and first != second:
        return True
    a, b = numerical(left), numerical(right)
    if len(a) != len(b):
        # An isolated spoken digit may be part of a word, name or filler.
        # Still compare explicit values, dates and amounts on either side.
        longer = left if len(a) > len(b) else right
        inner = longer[1:-1]
        return any(re.search(r"\d", w) or (len(w) > 1 and AMOUNT.fullmatch(w)) or
                   (SPOKEN.fullmatch(w) and w not in SMALL) or
                   ((w in SMALL or w in DIGITS) and
                    (longer[i+1] in UNITS or longer[i+1:i+3] == ["小", "时"]))
                   for i, w in enumerate(inner, 1))
    # An omitted symbol is common. A bare yen/yuan sign cannot distinguish the two.
    for x, y in zip(a, b):
        if x[:-1] != y[:-1]:
            return True
        if x[-1] and y[-1] and x[-1] != y[-1]:
            if {x[-1], y[-1]} not in ({"¥", "CNY"}, {"¥", "JPY"}):
                return True
    return False


# Check explicit opposing qualifiers near a shared amount or date. Do not
# treat every occurrence of 上/下, 前/后 or 半 as a quantity.
UNIT_NAMES = {
    "公斤": "kg", "千克": "kg", "kilogram": "kg", "kilograms": "kg",
    "公里": "km", "千米": "km", "kilometer": "km", "kilometers": "km",
    "厘米": "cm", "毫米": "mm", "毫升": "ml", "毫秒": "ms",
    "兆字节": "mb", "吉字节": "gb",
}
UNIT_CODES = set(UNIT_NAMES.values()) | {"kb", "tb", "mg", "mhz", "ghz"}


def quantity_context(words, start, stop):
    """Read a single local unit, bound or clock change at the aligned gap."""
    before = words[max(0, start - 3):start]
    after = words[stop:stop + 2]
    gap = words[start:stop]
    if len(gap) > 3:
        return None
    prefix = "".join(before[-1:])
    edit = "".join(gap)
    if (prefix in ("至", "最") and edit in ("少", "多") and after
            and AMOUNT.fullmatch(after[0])):
        return "limit", edit
    if prefix in ("之", "以") and edit in ("上", "下", "前", "后"):
        for word in before[:-1]:
            if AMOUNT.fullmatch(word) or calendar_key(word) is not None:
                return "bound", edit
    if (prefix == "点" and edit in ("", "半") and len(before) >= 2
            and AMOUNT.fullmatch(before[-2])):
        return "clock", edit
    if not gap:
        return None
    for width in (0, 1, 2):
        if len(before) <= width or not AMOUNT.fullmatch(before[-width-1]):
            continue
        # Include a shared prefix or suffix, e.g. 公斤/公里 and 厘米/毫米.
        unit = "".join(before[len(before)-width:]) + edit
        for n in range(len(after) + 1):
            name = unit + "".join(after[:n])
            if name in UNIT_NAMES or name in UNIT_CODES:
                return "unit", UNIT_NAMES.get(name, name)
    return None


def changed_qualifier(left, i, j, right, k, m):
    a, b = quantity_context(left, i, j), quantity_context(right, k, m)
    return bool(a and b and a[0] == b[0] and a[1] != b[1])


def language_conflict(left, right):
    """Only flag aligned replacements of a phrase, never a bare insertion."""
    if min(len(left), len(right)) < 2:
        return False
    for han, english in ((left, right), (right, left)):
        if (all(re.fullmatch("[一-鿿]+", t) for t in han) and
                all(re.fullmatch("[a-z]+(?:'[a-z]+)*", t) for t in english) and
                any(not AMOUNT.fullmatch(t) for t in han) and
                any(not SPOKEN.fullmatch(t) for t in english)):
            return True
    return False


def negative(words):
    return sum(w in NEG or w.endswith("n't") for w in words)


def excerpt(words, start, stop, *, preserve_tokens=False):
    value = " ".join(words[max(0, start-4):min(stop+4, start+18)])
    if not preserve_tokens:
        value = re.sub(r"(?<=[一-鿿]) (?=[一-鿿])", "", value)
    return value[:160]


def playback_hints(draft):
    """Map comparison tokens to original ASR timing without searching for repeated text."""
    entries = draft.get("playback", {}).get("windows", [])
    windows = draft.get("windows", [])
    if not entries or len(entries) != len(windows):
        return {}
    source, times = [], []
    for i, (window, entry) in enumerate(zip(windows, entries)):
        text = letters(window["result"]["text"])
        source.append(text)
        if entry["window"] != i or entry["status"] not in ("aligned", "partial"):
            times.extend([None] * len(text))
            continue
        aligned, suffix = playback_tokens(window, entry)
        if not aligned:
            return {}
        for t in aligned:
            a, b = t["start"], t["end"]
            times.extend([(milliseconds(a), milliseconds(b))] * len(letters(t["text"])))
        times.extend([None] * len(suffix))
    source = "".join(source)
    cursor, hints = 0, {}
    for p in draft["paragraphs"]:
        text = letters(p["text"])
        if not source.startswith(text, cursor):
            return {}
        words = tokens(p["text"])
        if "".join(map(letters, words)) == text:
            spans = []
            for word in words:
                end = cursor + len(letters(word))
                if end == cursor or None in times[cursor:end]:
                    spans.append(None)
                else:
                    spans.append((times[cursor][0], times[end-1][1]))
                cursor = end
            hints[p["id"]] = spans
        else:
            cursor += len(text)
    return hints if cursor == len(source) else {}


def supported_anchor(words, block):
    if block.size != 1:
        return block.size >= 2
    # Compound dates and currency names now occupy one token. Keep the
    # original two-character support for these Chinese anchors.
    token = words[block.a]
    return (re.fullmatch(r"[一-鿿]{2,}", token) is not None
            and (calendar_key(token) is not None or token in CURRENCIES))


def _primary_context(groups, pos, hints, a, b):
    group = groups[pos]
    left, owners, times = [], [], []
    for p in group:
        words = tokens(p["text"])
        left.extend(words)
        owners.extend([p["id"]] * len(words))
        if hints:
            times.extend(hints.get(p["id"], [None] * len(words)))
    # Include short neighbouring spans as alignment anchors only. Each
    # difference belongs to the group containing its first primary token.
    own_start = 0
    if pos and a - groups[pos-1][-1]["end_ms"] <= 1500:
        prev = groups[pos-1][-1]
        prefix = tokens(prev["text"])[-16:]
        own_start = len(prefix)
        left[:0] = prefix
        owners[:0] = [prev["id"]] * own_start
        if hints and own_start:
            times[:0] = hints.get(prev["id"], [None] * own_start)[-own_start:]
    own_end = len(left)
    if pos+1 < len(groups) and groups[pos+1][0]["start_ms"] - b <= 1500:
        neighbour = groups[pos+1][0]
        suffix = tokens(neighbour["text"])[:16]
        left.extend(suffix)
        if hints:
            times.extend(hints.get(neighbour["id"], [None] * len(suffix))[:len(suffix)])
    return left, owners, times, own_start, own_end


def _difference_clip(times, owner, gap, bounds, start_ms, limit_ms):
    i, j = gap
    own_start, own_end = bounds
    # Include a neighbouring word on both sides, especially for a
    # missing primary word where i == j. Keep cross-cut context.
    spans = times[i-1:j+1]
    # A borrowed context word may come from an unaligned window.
    # Keep playback for a fully timed replacement in this group.
    # An omission has no span of its own and needs both anchors.
    if i < j:
        if i == own_start and times[i-1] is None:
            spans = spans[1:]
        if j == own_end and times[j] is None:
            spans = spans[:-1]
    if spans and None not in spans:
        a_ms = max(start_ms, spans[0][0] - 2000)
        b_ms = min(limit_ms, spans[-1][1] + 2000)
        if (0 < b_ms - a_ms <= 20000 and a_ms < owner["end_ms"]
                and b_ms > owner["start_ms"]):
            return dict(start_ms=a_ms, end_ms=b_ms)
    return None


def compare(paragraphs, other, *, hints=None, start_ms=0, limit_ms=0):
    """Bound alignment to nearby audio. Ignore unanchored tails and silence."""
    secondary = sorted((p["start_ms"], p["end_ms"], tokens(p["text"])) for p in other)
    starts = [p[0] for p in secondary]
    # Group neighbouring paragraphs to anchor differences spanning sentence cuts.
    groups = []
    for p in paragraphs:
        if not groups or p["start_ms"] - groups[-1][0]["start_ms"] >= 60000:
            groups.append([])
        groups[-1].append(p)
    for pos, group in enumerate(groups):
        a = group[0]["start_ms"]
        b = max(p["end_ms"] for p in group)
        left, owners, times, own_start, own_end = _primary_context(groups, pos, hints, a, b)
        right, intervals = [], []
        for start, end, words in secondary[max(0, bisect_left(starts, a-5000)-1):bisect_left(starts, b+5000)]:
            if end > a-5000:
                right.extend(words)
                intervals.extend([(start, end)] * len(words))
        if not left or not right:
            continue
        blocks = SequenceMatcher(None, left, right, autojunk=False).get_matching_blocks()
        for anchor, following in zip(blocks, blocks[1:]):
            i, j = anchor.a+anchor.size, following.a
            k, m = anchor.b+anchor.size, following.b
            if not own_start <= i < own_end or max(j-i, m-k) > 16:
                continue
            if not supported_anchor(left, anchor) or not supported_anchor(left, following):
                # A shared unit gives structure to short phrases like "付八十元".
                # Require a match on both sides and exactly one value in each gap.
                if not (following.size and j-i == m-k == 1
                        and (left[j] in UNITS or left[j] in CURRENCIES)
                        and AMOUNT.fullmatch(left[i]) and AMOUNT.fullmatch(right[k])):
                    continue
            # Matching phrases may recur far apart in the same minute.
            owner = paragraphs[owners[i]]
            start, end = intervals[k]
            if start > owner["end_ms"] + 5000 or end < owner["start_ms"] - 5000:
                continue
            kinds = []
            if negative(left[i:j]) != negative(right[k:m]):
                kinds.append("negation")
            if (numeric_conflict(left[i-1:j+1], right[k-1:m+1])
                    or changed_qualifier(left, i, j, right, k, m)):
                kinds.append("number")
            if language_conflict(left[i:j], right[k:m]):
                kinds.append("language")
            if not kinds:
                continue
            check = dict(kinds=kinds, primary=excerpt(left, i, j), alternate=excerpt(right, k, m))
            if check["primary"] == check["alternate"]:
                # Joining Chinese tokens can hide a different numeric grouping.
                check.update(primary=excerpt(left, i, j, preserve_tokens=True),
                             alternate=excerpt(right, k, m, preserve_tokens=True))
            if hints:
                clip = _difference_clip(times, owner, (i, j), (own_start, own_end), start_ms, limit_ms)
                if clip:
                    check["clip"] = clip
            yield owners[i], check


def attach(draft, second):
    if (second["source"]["sha256"] != draft["source"]["sha256"] or
            not math.isfinite(second["duration"]) or abs(second["duration"] - draft["duration"]) > .1):
        raise ValueError("Conflicting source for second recognition")
    model = second["model"]
    paragraphs = draft["paragraphs"]
    if paragraphs and not any(p["text"].strip() for p in second["paragraphs"]):
        raise ValueError("No secondary speech to compare")
    try:
        hints = playback_hints(draft)
    except (AttributeError, KeyError, ValueError, TypeError, OverflowError, IndexError):
        hints = {}
    items = list(compare(paragraphs, second["paragraphs"], hints=hints,
                         limit_ms=milliseconds(draft["duration"])))
    for index, check in items:
        paragraphs[index].setdefault("fact_checks", []).append(check)
    draft["fact_review"] = dict(model=model, count=len(items))


def review(draft, binary, audio, output, progress):
    target = output.with_name("facts.json")
    progress("checking_facts", 0, 1)
    try:
        subprocess.run([binary, audio, "--whisper", "--no-speakers", "-o", target],
                       env=dict(os.environ, ASR_INTERNAL_TASK_PARENT_PID=str(os.getpid())),
                       stdout=subprocess.DEVNULL, check=True)
        attach(draft, json.loads(target.read_text(encoding="utf-8")))
    finally:
        target.unlink(missing_ok=True)
