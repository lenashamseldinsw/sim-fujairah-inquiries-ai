"""
Rendering the engine's labels in the report language.

The engine works in canonical Arabic names. The English report prints a name only where
it has an English form, and **the engine never translates or transliterates a tenant
name** (platform ruling of 2026-11-24; Lena, 2026-12-18, in place of Domain 01's
whole-report rule). An English name comes from, in order:

* the **categories**' ``name_en`` (the complaint taxonomy);
* the **SLA registry**'s ``name_en`` (a class without one prints its key, the tenant's
  own identifier);
* the run's **umbrella** names in English (confirmed, discovered or translated);
* the **platform vocabulary** (contact types, outcomes, rejection reasons, SLA bands,
  provenance) fixed here;
* the run's **translations of AI-generated labels** (root causes, umbrella names) —
  these are not tenant names, so translating them is allowed;
* the tenant's **catalogue** (``entity.catalogue``, folded match);
* a **recorded value already in English**: the English half of "Information - معلومات",
  the English half recorded beside an Arabic value, a channel the platform recognises,
  or a value with no Arabic letter at all.

Anything else has no English: ``name`` returns ``None``, and the caller withholds the
table that would print it (``report.assemble``), leaves out the narrative block that
describes it, and gives the translator a stand-in for it inside free prose
(``STAND_INS``) — never the Arabic.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from ..models.catalogue import TenantCatalogue, fold
from .compute import Umbrella
from .parse import split_bilingual
from .taxonomy import CategoryIndex
from .wording import (
    CONTACT_TYPE_AR,
    CONTACT_TYPE_EN,
    NOT_PROVIDED,
    OUTCOME_LABELS,
    PROVENANCE,
    PROVENANCE_EN,
    REJECTION_REASON_LABELS,
    SLA_LABELS,
    UNCLASSIFIED,
    channel_label,
)

__all__ = ["Localizer", "MARK", "RECORDED_BLOCKS", "STAND_INS", "has_arabic", "unmark", "unnamed_in"]

_FIXED_EN = {
    UNCLASSIFIED["ar"]: UNCLASSIFIED["en"],
    NOT_PROVIDED["ar"]: NOT_PROVIDED["en"],
    "غير محدد": "Unspecified",
    "—": "—",
    **{PROVENANCE[k]: PROVENANCE_EN[k] for k in PROVENANCE},
    **{CONTACT_TYPE_AR[k]: CONTACT_TYPE_EN[k] for k in CONTACT_TYPE_AR},
    **{v["ar"]: v["en"] for v in OUTCOME_LABELS.values()},
    **{v["ar"]: v["en"] for v in REJECTION_REASON_LABELS.values()},
    **{v["ar"]: v["en"] for v in SLA_LABELS.values()},
}

_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")

#: Prefixes a name with no English in a narrative context built for detection
#: (``Localizer(mark=True)``): the English context keeps the label, marked, so the
#: pipeline can tell which blocks carry such a name. ``unmark`` takes it off again.
MARK = ""

#: Metric / context blocks whose labels are recorded values → the catalogue family.
RECORDED_BLOCKS: dict[str, str] = {
    "CHANNEL": "channels",
    "DEPARTMENT": "departments",
    "SEVERITY": "severities",
    "SERVICE": "services",
    "RECORDED_VS_TRUE": "services",
    "CRM_MAIN_SERVICE": "services",
    "AGENT": "staff",
}

#: What the translator sees in place of a name with no English, by family: the entry's
#: type, never a rendering of the name.
STAND_INS: dict[str, str] = {
    "main_services": "a main service",
    "sub_classifications": "a sub-classification",
    "categories": "a complaint category",
    "services": "a recorded service",
    "departments": "a department",
    "channels": "a channel",
    "statuses": "a status",
    "severities": "a severity level",
    "staff": "a staff member",
    "umbrellas": "a thematic bundle",
    "root_causes": "a root cause",
    "frictions": "a friction point",
    "notifications": "a notification",
    "faqs": "a frequently asked question",
    "gaps": "a guidebook gap",
    "names": "an entry",
}


def has_arabic(text: object) -> bool:
    return bool(_ARABIC.search(str(text or "")))


class Localizer:
    def __init__(self, lang: str, tax: CategoryIndex, umbrellas: list[Umbrella],
                 translations: dict[str, str] | None = None,
                 sla_classes: list | None = None, *,
                 catalogue: TenantCatalogue | None = None,
                 recorded: dict[str, str] | None = None,
                 ai: Iterable[str] = (),
                 mark: bool = False) -> None:
        self.lang = lang
        self.tax = tax
        self.umbrella_en = {u.name_ar: u.name_en for u in umbrellas if u.name_en}
        self.umbrella_names = {u.name_ar for u in umbrellas}
        self.sla_en = {c.name_ar: (c.name_en or c.key) for c in sla_classes or []}
        self.translations = translations or {}
        self.catalogue = catalogue.lookup() if catalogue is not None else {}
        #: Arabic value → the English half recorded beside it ("Information - معلومات").
        self.recorded = {k: v for k, v in (recorded or {}).items() if k and v}
        #: AI-generated labels sent for translation: unnamed only if it failed.
        self.ai = set(ai)
        self.mark = mark

    def name(self, label: object) -> str | None:
        """The label in the report language. In English, ``None`` when it has no English
        form (with ``mark``, the label behind ``MARK`` instead)."""
        if label is None:
            return ""
        text = str(label)
        if self.lang == "ar":
            # Recorded values can arrive in English («Phone», "Information - معلومات").
            en, ar = split_bilingual(text)
            if en and ar:
                return ar
            if en and not ar:
                channel = channel_label(text, "ar")
                if channel != text:
                    return channel
            return text
        english = self.english(text)
        if english is None and self.mark:
            return MARK + text
        return english

    def english(self, text: str) -> str | None:
        for lookup in (
            self.tax.en(text),
            self.umbrella_en.get(text),
            self.sla_en.get(text),
            _FIXED_EN.get(text),
            self.translations.get(text),
            self.catalogue.get(fold(text)) if self.catalogue else None,
        ):
            if lookup:
                return lookup
        en, ar = split_bilingual(text)
        if en and ar:
            return en
        if self.recorded.get(text):
            return self.recorded[text]
        channel = channel_label(text, "en")
        if channel != text:
            return channel
        return None if has_arabic(text) else text

    def names(self, labels: list) -> list[str | None]:
        return [self.name(x) for x in labels or []]

    def family(self, label: object, hint: str | None = None) -> str:
        """Where a label's English comes from — the warning's and the stand-in's key."""
        text = str(label)
        if text in self.tax.names:
            return "categories"
        if text in self.umbrella_names:
            return "umbrellas"
        if text in self.ai:
            return "root_causes"
        return hint or "names"

    def marked(self) -> "Localizer":
        """This localizer, marking a name with no English instead of returning None."""
        return _copy(self, mark=True)

    def with_names(self, pairs: dict[str, str]) -> "Localizer":
        """This localizer, also knowing these Arabic → English names (the analysis's own)."""
        return _copy(self, translations={**self.translations, **{k: v for k, v in pairs.items() if k and v}})


def _copy(loc: Localizer, **changes: Any) -> Localizer:
    new = object.__new__(Localizer)
    new.__dict__.update(loc.__dict__)
    new.__dict__.update(changes)
    return new


def unnamed_in(node: Any) -> set[str]:
    """The marked labels (names with no English) anywhere in ``node``."""
    found: set[str] = set()

    def walk(x: Any) -> None:
        if isinstance(x, str):
            if x.startswith(MARK):
                found.add(x[len(MARK):])
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(k)
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)

    walk(node)
    return found


def unmark(node: Any) -> Any:
    """``node`` with every mark taken off: the label as recorded, as before the rule."""
    if isinstance(node, str):
        return node[len(MARK):] if node.startswith(MARK) else node
    if isinstance(node, dict):
        return {unmark(k): unmark(v) for k, v in node.items()}
    if isinstance(node, list):
        return [unmark(v) for v in node]
    return node
