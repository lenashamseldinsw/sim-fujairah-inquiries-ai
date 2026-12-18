"""
The platform's banned words — the publish gate's word check (ruling of 24 Nov 2026).

Every form of «هيمن», «طغى / طغيان» and «استأثر / استئثار»; dominate, predominant,
overwhelm, surge, skyrocket, plummet and their forms. «سيطر», «سيطرة» and «تفوّق» are
allowed. Words are matched by stem after folding (diacritics, tatweel, case), so
«وتهيمن» and "surged" are caught and "surgery", «ضغط» and «تأثير» are not.

Nothing is replaced: a hit goes to the narrative's corrective retry, and a word that
survives it is reported as written (``narrative_banned_term``), which the platform
treats as blocking publication. The prompts' word list is built from these constants
(``prompt_line``), so the instruction and the check cannot drift apart; no other prompt
line may carry a banned word.
"""
from __future__ import annotations

import re
from typing import Any

__all__ = ["APPROVED_REPLACEMENTS", "BANNED_STEMS", "BANNED_TERMS", "banned_in", "banned_words", "prompt_line"]

BANNED_TERMS: dict[str, tuple[str, ...]] = {
    "ar": (
        "هيمنت", "تهيمن", "تُهيمن", "يهيمن", "الهيمنة", "هيمنة",
        "طغى", "طغت", "يطغى", "تطغى", "طغيان", "الطغيان",
        "استأثر", "استأثرت", "يستأثر", "تستأثر", "استئثار", "الاستئثار",
    ),
    "en": (
        "dominate", "dominated", "dominant", "predominant", "predominantly",
        "predominance", "overwhelm", "overwhelmed", "surge", "surged",
        "skyrocket", "skyrocketed", "plummet", "plummeted",
    ),
}

APPROVED_REPLACEMENTS: dict[str, tuple[str, ...]] = {
    "ar": ("الغالبية", "النسبة الأكبر", "في المقام الأول", "استحوذت", "شكّلت النسبة الأكبر", "مثّلت الحصة الأكبر"),
    "en": ("most", "the majority", "the largest share", "mainly", "accounted for", "represented", "recorded",
           "reached", "constituted"),
}

BANNED_STEMS = tuple(re.compile(p) for p in (
    r"\w*هيمن\w*",
    r"\w*طغ[ىيوات]\w*",
    r"\w*طاغ\w*",
    r"\w*ست[أاإئ]ثا?ر\w*",
    r"(?:pre)?domina\w*",
    r"overwhelm\w*",
    r"surg(?:e|ed|es|ing)",
    r"skyrocket\w*",
    r"plummet\w*",
))

_MARKS = re.compile("[ً-ٰٟـ]")   # harakat, superscript alef, tatweel
_WORD = re.compile("[\\wً-ٰٟ]+")


def _normalise(word: str) -> str:
    return _MARKS.sub("", word).lower()


def banned_words(text: str) -> list[str]:
    """The banned words in a text, as written."""
    return [m.group(0) for m in _WORD.finditer(text or "")
            if any(stem.fullmatch(_normalise(m.group(0))) for stem in BANNED_STEMS)]


_KEEP = ("addresses_cases", "impact_cases", "bundle_ref", "source_ref", "horizon", "effort")


def banned_in(data: dict[str, Any]) -> dict[str, list[str]]:
    """Field → the banned words its text carries, as written. A list item is ``field[i]``."""
    found: dict[str, list[str]] = {}

    def walk(name: str, node: Any) -> None:
        if isinstance(node, str):
            words = banned_words(node)
            if words:
                found.setdefault(name, []).extend(words)
        elif isinstance(node, list):
            for i, item in enumerate(node):
                walk(f"{name}[{i}]", item)
        elif isinstance(node, dict):
            for key, value in node.items():
                if key not in _KEEP:
                    walk(f"{name}.{key}", value)

    for field, value in (data or {}).items():
        walk(field, value)
    return found


def prompt_line(lang: str) -> str:
    """The prompts' one line naming the banned words — built from the constants above."""
    if lang == "ar":
        return ("- الكلمات الممنوعة منعاً باتاً بجميع صيغها: " + "، ".join(f"«{w}»" for w in BANNED_TERMS["ar"])
                + "؛ استخدم بدلاً منها: " + "، ".join(f"«{w}»" for w in APPROVED_REPLACEMENTS["ar"])
                + "، وأفعالاً وصفية محايدة (أظهر، سجّل، بلغ، شكّل، مثّل).")
    return ("- Never use these words or any of their forms: " + ", ".join(f'"{w}"' for w in BANNED_TERMS["en"])
            + "; write instead: " + ", ".join(f'"{w}"' for w in APPROVED_REPLACEMENTS["en"])
            + ", and neutral descriptive verbs (showed, recorded, reached, formed, represented).")
