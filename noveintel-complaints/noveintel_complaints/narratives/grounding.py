"""
The combined-figures check: a sentence that adds figures into a sum the engine did not
return is held, even when the sum happens to land on a registered figure ("Wednesday and
Tuesday together accounted for 46.6%").

Two kinds of word, as the platform's Forecasting migration settled them:

* **Joining words** — together, combined, «معاً», «مجتمعة / مجتمعين». The sentence passes
  only when the total's parts are written out beside it and sum to it exactly.
* **Totalling words** — in total, altogether, «إجمالاً», «بمجموع». These also pass on a
  single registered count beside figures that cannot be added to it (percentages).

"combined with" and "taken together" join clauses, not figures, and are not read. Only
figures within a few words of the combining word are read ("this combined approach" in a
sentence that mentions 17 cases elsewhere adds nothing up). Dates,
years and numbers that are part of a name in the context («الربع الثاني 2026») are not
figures here. A held sentence goes to the narrative's corrective retry; one that
survives is reported in ``narrative_unverified_figures.detail.combined``.
"""
from __future__ import annotations

import re
from typing import Any

from ..engine.text import to_western_digits

__all__ = ["COMBINING_WORDS", "combined_sentences"]

JOINING = {"en": ("together", "combined"), "ar": ("معا", "مجتمعة", "مجتمعين", "مجتمعتين")}
TOTALLING = {"en": ("in total", "altogether"), "ar": ("إجمالا", "اجمالا", "بمجموع")}
COMBINING_WORDS = {lang: JOINING[lang] + TOTALLING[lang] for lang in ("en", "ar")}
NOT_COMBINING = ("combined with", "taken together")

_MARKS = re.compile("[ً-ٰٟـ]")
_SENTENCE_END = re.compile(r"(?<=[.!?؟؛;])\s+|\n+")
_NUMBER = re.compile(r"\d[\d,٬]*(?:[.٫]\d+)?\s*[%٪]?")
_YEAR = re.compile(r"^(?:19|20)\d\d$")
_WINDOW = 8   # words either side of a combining word where a figure counts as combined


def _words(words: tuple[str, ...], ar: bool) -> re.Pattern:
    alternatives = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in words)
    prefix = r"[وف]?" if ar else ""
    return re.compile(rf"(?<![\w]){prefix}(?:{alternatives})(?![\w])", re.IGNORECASE)


_JOIN = [_words(JOINING["en"], False), _words(JOINING["ar"], True)]
_TOTAL = [_words(TOTALLING["en"], False), _words(TOTALLING["ar"], True)]
_NOT = re.compile("|".join(re.escape(w).replace(r"\ ", r"\s+") for w in NOT_COMBINING), re.IGNORECASE)


def _value(token: str) -> tuple[float, bool] | None:
    pct = token.rstrip().endswith(("%", "٪"))
    digits = to_western_digits(token.rstrip(" %٪")).replace("٬", "").replace(",", "").replace("٫", ".")
    try:
        return float(digits), pct
    except ValueError:
        return None


def _label_numbers(context: Any) -> set[str]:
    """Numbers that are part of a name or label in the context, not figures."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, str):
            if re.search(r"[^\d\s.,٫٬%٪]", node):   # a name carrying digits, not a bare number
                found.update(m.strip(" %٪") for m in _NUMBER.findall(to_western_digits(node)))
        elif isinstance(node, dict):
            for k, v in node.items():
                walk(k)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(context)
    return found


def _parts_sum(values: list[float]) -> bool:
    """One figure is the exact sum of the others (at least two parts)."""
    if len(values) < 3:
        return False
    total = sum(values)
    return any(abs(v - (total - v)) < 0.051 for v in values)


def combined_sentences(texts: list[str], context: dict, allowed: set[str]) -> list[str]:
    """The sentences that add figures into a sum the context does not give."""
    labels = _label_numbers(context)
    held: list[str] = []
    for text in texts:
        for sentence in _SENTENCE_END.split(text or ""):
            plain = to_western_digits(_NOT.sub(" ", _MARKS.sub("", sentence)))
            joining = any(p.search(plain) for p in _JOIN)
            totalling = any(p.search(plain) for p in _TOTAL)
            if not (joining or totalling):
                continue

            def word_at(pos: int) -> int:
                return len(plain[:pos].split())

            anchors = [word_at(m.start()) for p in _JOIN + _TOTAL for m in p.finditer(plain)]
            figures = []
            for match in _NUMBER.finditer(plain):
                if not any(abs(word_at(match.start()) - a) <= _WINDOW for a in anchors):
                    continue
                token = match.group(0)
                bare = token.strip(" %٪")
                if bare in labels or _YEAR.match(bare):
                    continue
                parsed = _value(token)
                if parsed:
                    figures.append((bare, *parsed))
            if not figures:
                continue
            if _parts_sum([v for _, v, _ in figures]):
                continue
            counts = [(b, v) for b, v, pct in figures if not pct]
            if totalling and not joining and len(counts) == 1 and _norm(counts[0][0]) in allowed:
                continue   # a registered total beside shares that cannot be added to it
            held.append(sentence.strip())
    return held


def _norm(token: str) -> str:
    token = token.replace(",", "").replace("٬", "")
    if "." in token:
        token = token.rstrip("0").rstrip(".")
    return token
