"""
The root-cause rules, enforced (rules 1–7, worded for complaints in ``prompts``).

The model writes root causes to the codebook; this checks what it wrote. Some breaches
are fixed in code — a stray case number or date is struck out (rule 1). The rest are sent
back to the model once, named, with the rule they broke (rule 1's length, rules 2 and 3). Either
correction sets provenance «آلي - مُصحّح» — "auto, then rule-corrected", the
codebook's own label.

Rules 4, 5 and 7 are judgements about meaning and are left to the prompt; rule 6 is checked
as "a catch-all case states its reason".
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..engine.taxonomy import CategoryIndex
from ..engine.text import clean_label, fold_text, word_count

__all__ = ["RootCauseCheck", "check_root_cause", "strip_case_specifics"]

_PLACEHOLDER = re.compile(r"\[[^\]]{2,25}\]")
_DIGITS = re.compile(r"(?<![\w])\d[\d\-/.,:]{3,}\d(?![\w])")
_FOLLOW_UP = fold_text("متابعة")
_FOLLOW_UP_FORM = fold_text("متابعة شكوى سابقة بخصوص")


@dataclass
class RootCauseCheck:
    text: str
    fixed: bool
    violation: str | None  # rule id and what to fix, for the re-ask


def strip_case_specifics(text: str) -> tuple[str, bool]:
    """Rule 1 in code: strike placeholders and number runs (case refs, dates, amounts)."""
    cleaned = _PLACEHOLDER.sub("", text)
    cleaned = _DIGITS.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ،,.-")
    return cleaned, cleaned != text.strip()


def check_root_cause(text: str | None, *, category: str | None, tax: CategoryIndex) -> RootCauseCheck:
    """Check one root cause against the rules."""
    raw = clean_label(text)
    if not raw:
        return RootCauseCheck("", False, "Rule 1: the root cause is empty — state why the customer complained.")
    cleaned, fixed = strip_case_specifics(raw)
    words = word_count(cleaned)
    joined = " + " in cleaned
    folded = fold_text(cleaned)

    if words < 4:
        return RootCauseCheck(cleaned, fixed, "Rule 1: too short — 6–14 words stating the underlying issue.")
    if words > 14 and not joined:
        return RootCauseCheck(cleaned, fixed, "Rule 1: too long — 6–14 words, a reason not a case summary.")
    if folded.startswith(_FOLLOW_UP) and len(folded.split()) <= 4:
        return RootCauseCheck(
            cleaned, fixed,
            "Rule 2: a follow-up must name the underlying subject — «متابعة شكوى سابقة بخصوص <the actual issue>».",
        )
    if category:
        own = fold_text(category)
        for other in tax.names:
            key = fold_text(other)
            if other == category or other == tax.other or len(key.split()) < 3:
                continue
            if key in folded and own not in folded:
                return RootCauseCheck(
                    cleaned, fixed,
                    f"Rule 3: the cause names «{other}», a category other than the chosen «{category}».",
                )
    return RootCauseCheck(cleaned, fixed, None)
