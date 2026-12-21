"""Reject incomplete, repetitive or unsupported translation candidates."""

import re
import unicodedata


def translation_complete(ids, eos_token_id, max_new_tokens):
    return len(ids) - 1 < max_new_tokens and ids[-1] == eos_token_id


def translation_repeats(source, translation):
    # Discard conspicuous decoding loops, without treating a repeated digit as one.
    compact = ''.join(translation.split())
    if any(match[0] not in ''.join(source.split()) for match in re.finditer(r'([^\w\s])\1{5,}', compact)):
        return True
    words = re.findall(r"[a-z]+(?:['’][a-z]+)*", translation.casefold())
    # At least four consecutive copies occupying at least twelve words.
    if len(words) >= 12:
        original = ' ' + ' '.join(re.findall(r"[a-z]+(?:['’][a-z]+)*", source.casefold())) + ' '
        for size in range(1, len(words) // 4 + 1):
            copies = max(4, (12 + size - 1) // size)
            for i in range(len(words) - copies * size + 1):
                run = words[i:i + size * copies]
                if run == run[:size] * copies and ' ' + ' '.join(run) + ' ' not in original:
                    return True
    source = ''.join(char for char in source if char.isalnum())
    translation = ''.join(char for char in translation if char.isalnum())
    return any(match.group(0) not in source
               for match in re.finditer(r'([\u4e00-\u9fff])\1{5,}', translation))


def unmatched_years(source, translation):
    """Request a review when an explicit four-digit 年 has no counterpart in the other text."""
    digits = str.maketrans('零〇一二三四五六七八九', '00123456789')
    left, right = (unicodedata.normalize('NFKC', text).translate(digits) for text in (source, translation))
    def missing(text, other):
        years = set(re.findall(r'(?<![0-9])([0-9]{4})\s*年', text))
        return years.difference(re.findall(r'(?<![0-9])[0-9]{4}(?![0-9])', other))
    return sorted(missing(left, right) | missing(right, left))


def unmatched_english_phrases(source, translation):
    """Quote adjacent English words absent from the output, without judging paraphrases."""
    if not re.search(r'[一-鿿]', source):
        return []
    word = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]+(?:['’][A-Za-z]+)*(?![A-Za-z0-9_])")

    def key(text):
        return text.lower().replace('’', "'")

    present = {key(m[0]) for m in word.finditer(translation)}
    spans = []
    for match in word.finditer(source):
        if key(match[0]) in present:
            continue
        if spans and source[spans[-1][1]:match.start()].isspace():
            spans[-1] = (spans[-1][0], match.end())
        else:
            spans.append(match.span())

    phrases = []
    for start, end in spans:
        phrase = source[start:end]
        words = phrase.split()
        if len(words) < 2:
            continue
        # A spelled-out abbreviation may appear as a single word in the translation.
        if all(len(w) == 1 for w in words) and key(''.join(words)) in present:
            continue
        phrases.append(phrase)
    return list(dict.fromkeys(phrases))
