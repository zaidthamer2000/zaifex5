"""Arabic letter shaping and right-to-left ordering, with no third-party packages.

PDF writers draw glyphs left to right, so text must be converted to its *visual* form first:
1. shape(): choose the isolated / initial / medial / final letter forms (and the Lam-Alef ligatures);
2. visual(): reorder mixed Arabic + Latin + digits for display.
The letter-form tables are derived from Python's Unicode database at import time.
"""
from __future__ import annotations

import unicodedata

_FORMS: dict[str, dict[str, str]] = {}
_LIGA: dict[tuple[str, str], dict[str, str]] = {}


def _build() -> None:
    for cp in list(range(0xFB50, 0xFE00)) + list(range(0xFE70, 0xFF00)):
        ch = chr(cp)
        d = unicodedata.decomposition(ch)
        if not d.startswith("<"):
            continue
        tag, _, rest = d.partition("> ")
        tag = tag[1:]
        if tag not in ("isolated", "initial", "medial", "final"):
            continue
        cps = [int(x, 16) for x in rest.split()]
        if len(cps) == 1:
            _FORMS.setdefault(chr(cps[0]), {}).setdefault(tag, ch)
        elif len(cps) == 2 and cps[0] == 0x0644:
            _LIGA.setdefault((chr(cps[0]), chr(cps[1])), {}).setdefault(tag, ch)


_build()
_DUAL = {c for c, f in _FORMS.items() if "initial" in f and "medial" in f} | {"\u0640"}
_RIGHT = {c for c, f in _FORMS.items() if "final" in f and "initial" not in f}
_LAM, _ALEFS = "\u0644", "\u0622\u0623\u0625\u0627"
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")


def is_mark(ch: str) -> bool:
    return unicodedata.category(ch) == "Mn"


def _jt(ch: str) -> str:
    if ch in _DUAL:
        return "D"
    if ch in _RIGHT:
        return "R"
    if is_mark(ch):
        return "T"
    return "U"


def has_arabic(text: str) -> bool:
    return any("\u0600" <= c <= "\u06FF" or "\u0750" <= c <= "\u077F" or "\uFB50" <= c <= "\uFEFF" for c in text)


def shape(text: str) -> str:
    """Logical text -> text using contextual presentation forms (still in logical order)."""
    if not has_arabic(text):
        return text
    chars = list(text)
    n = len(chars)
    out: list[str] = []
    i = 0

    def prev_base(idx):
        j = idx - 1
        while j >= 0 and _jt(chars[j]) == "T":
            j -= 1
        return j

    def next_base(idx):
        j = idx + 1
        while j < n and _jt(chars[j]) == "T":
            j += 1
        return j

    skip: set[int] = set()
    while i < n:
        if i in skip:
            i += 1
            continue
        c = chars[i]
        forms = _FORMS.get(c)
        jt = _jt(c)
        if forms is None or jt in ("T", "U"):
            out.append(c)
            i += 1
            continue
        p, nx = prev_base(i), next_base(i)
        joins_prev = p >= 0 and _jt(chars[p]) == "D"
        if c == _LAM and nx < n and chars[nx] in _ALEFS and (c, chars[nx]) in _LIGA:
            lig = _LIGA[(c, chars[nx])]
            out.append(lig.get("final" if joins_prev else "isolated") or lig.get("isolated") or c)
            out.extend(chars[i + 1:nx])                 # marks between Lam and Alef stay after the ligature
            skip.add(nx)
            i += 1
            continue
        joins_next = jt == "D" and nx < n and _jt(chars[nx]) in ("D", "R")
        if not joins_prev and jt == "R":
            joins_next = False
        if joins_prev and joins_next:
            form = "medial"
        elif joins_prev:
            form = "final"
        elif joins_next:
            form = "initial"
        else:
            form = "isolated"
        out.append(forms.get(form) or forms.get("isolated") or c)
        i += 1
    return "".join(out)


def char_class(ch: str) -> str:
    """'R' right-to-left letter, 'L' left-to-right letter/number, 'M' combining mark, 'N' neutral."""
    if is_mark(ch):
        return "M"
    b = unicodedata.bidirectional(ch)
    if b in ("R", "AL"):
        return "R"
    if b in ("L", "EN", "AN"):
        return "L"
    return "N"


def has_strong(text: str) -> bool:
    """True when the text contains at least one letter (so it has a direction of its own)."""
    return any(char_class(c) in ("R", "L") and c.isalpha() for c in text)


def direction_of(text: str) -> bool:
    """True when the first strong character is right-to-left."""
    for ch in text:
        c = char_class(ch)
        if c == "R":
            return True
        if c == "L" and ch.isalpha():
            return False
    return False


def _clusters(text: str) -> list[str]:
    out: list[str] = []
    for ch in text:
        if is_mark(ch) and out:
            out[-1] += ch
        else:
            out.append(ch)
    return out


def visual(text: str, base_rtl: bool) -> str:
    """Reorder one line of (already shaped) text into left-to-right drawing order."""
    cl = _clusters(text)
    if not cl:
        return text
    classes = []
    for c in cl:
        k = char_class(c[0])
        classes.append("N" if k == "M" else k)
    base = "R" if base_rtl else "L"
    n = len(cl)
    i = 0
    while i < n:                                   # resolve neutrals from their neighbours
        if classes[i] != "N":
            i += 1
            continue
        j = i
        while j < n and classes[j] == "N":
            j += 1
        left = classes[i - 1] if i > 0 else base
        right = classes[j] if j < n else base
        res = left if left == right else base
        for k in range(i, j):
            classes[k] = res
        i = j
    runs: list[tuple[str, list[str]]] = []
    for c, k in zip(cl, classes):
        if runs and runs[-1][0] == k:
            runs[-1][1].append(c)
        else:
            runs.append((k, [c]))
    ordered = reversed(runs) if base_rtl else runs
    out: list[str] = []
    for k, items in ordered:
        if k == "R":
            # drawn left-to-right: a combining mark must come BEFORE its base letter in this order
            out.extend((x[1:] + x[0]) if len(x) > 1 else x.translate(_MIRROR) for x in reversed(items))
        else:
            out.extend(items)
    return "".join(out)


def to_visual(word: str, base_rtl: bool) -> str:
    return visual(shape(word), base_rtl) if (base_rtl or has_arabic(word)) else word


def order_tokens(classes: list[str], base_rtl: bool) -> list[int]:
    """Visual left-to-right order of word tokens given each token's class (R, L or N)."""
    base = "R" if base_rtl else "L"
    cls = list(classes)
    n = len(cls)
    i = 0
    while i < n:
        if cls[i] != "N":
            i += 1
            continue
        j = i
        while j < n and cls[j] == "N":
            j += 1
        left = cls[i - 1] if i > 0 else base
        right = cls[j] if j < n else base
        res = left if left == right else base
        for k in range(i, j):
            cls[k] = res
        i = j
    runs: list[tuple[str, list[int]]] = []
    for idx, k in enumerate(cls):
        if runs and runs[-1][0] == k:
            runs[-1][1].append(idx)
        else:
            runs.append((k, [idx]))
    result: list[int] = []
    for k, idxs in (reversed(runs) if base_rtl else runs):
        result.extend(reversed(idxs) if k == "R" else idxs)
    return result


def token_class(word: str) -> str:
    kinds = {char_class(c) for c in word} - {"M"}
    if "R" in kinds:
        return "R"
    if "L" in kinds:
        return "L"
    return "N"
