"""
Frozen labels — what an earlier run settled and the platform sent back.

Labels are frozen at compute and never overwritten (Prerequisites §1.B): a
re-classification is a new run. A record may arrive carrying some of the classification labels from an
earlier pass, and the classifier fills only what is missing. Frozen fields are
validated against the categories — a frozen category the reference list does not know
is kept as given but counted, so a stale label is visible rather than silently
remapped. The handling labels (SLA class, outcome, rejection reason, duplicate
marker) are rules and are never frozen.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..engine.compute import Umbrella
from ..engine.parse import Case
from ..engine.taxonomy import CategoryIndex
from ..engine.text import clean_label, fold_text
from ..engine.wording import contact_type_key

__all__ = ["FrozenReport", "UmbrellaRegistry", "apply_frozen", "provenance_key"]

_PROVENANCE_WORDS: list[tuple[str, tuple[str, ...]]] = [
    ("deep_review", ("معمقه", "يدوي", "مراجع", "human", "review", "manual", "deep")),
    ("auto_corrected", ("مصحح", "corrected")),
    ("auto", ("موثوق", "trusted", "قاعده", "rule", "auto", "duplicate", "مكرر")),
    ("draft", ("مسوده", "draft")),
    ("llm", ("نموذج", "model", "llm")),
]


def provenance_key(value: object) -> str | None:
    """The canonical provenance key for a recorded provenance label."""
    if value is None or not str(value).strip():
        return None
    folded = fold_text(value)
    for key, words in _PROVENANCE_WORDS:
        if any(fold_text(w) in folded for w in words):
            return key
    return None


class UmbrellaRegistry:
    """Umbrella ids by name: the carried-forward set plus any frozen names."""

    def __init__(self, carried: list[Umbrella]) -> None:
        self.umbrellas: list[Umbrella] = list(carried)
        self._by_name = {fold_text(u.name_ar): u for u in carried}
        self._by_name.update({fold_text(u.name_en): u for u in carried if u.name_en})

    def id_for(self, name: str, *, new: bool = False) -> str:
        key = fold_text(name)
        if key in self._by_name:
            return self._by_name[key].id
        taken = {u.id for u in self.umbrellas}
        n = len(self.umbrellas) + 1
        while f"u{n}" in taken:
            n += 1
        umbrella = Umbrella(id=f"u{n}", name_ar=clean_label(name), new=new)
        self.umbrellas.append(umbrella)
        self._by_name[key] = umbrella
        return umbrella.id

    def get(self, uid: str) -> Umbrella | None:
        return next((u for u in self.umbrellas if u.id == uid), None)


@dataclass
class FrozenReport:
    cases_with_frozen_labels: int = 0
    unknown_category: int = 0
    frozen_fields: dict[str, int] = field(default_factory=dict)


def apply_frozen(cases: list[Case], tax: CategoryIndex, registry: UmbrellaRegistry) -> FrozenReport:
    """Copy frozen labels onto each case. Returns what was found."""
    report = FrozenReport()
    for case in cases:
        frozen = case.frozen
        if not frozen:
            continue
        report.cases_with_frozen_labels += 1
        for key in frozen:
            report.frozen_fields[key] = report.frozen_fields.get(key, 0) + 1

        if "category" in frozen:
            name = tax.category(frozen["category"])
            if name is None:
                report.unknown_category += 1
                name = clean_label(frozen["category"])
            case.category = name
        if "contact_type" in frozen:
            case.contact_type = contact_type_key(frozen["contact_type"])
        if "reason" in frozen:
            case.reason = clean_label(frozen["reason"])
        if "confidence" in frozen:
            try:
                case.confidence = max(0.0, min(1.0, float(frozen["confidence"])))
            except (TypeError, ValueError):
                pass
        if "root_cause" in frozen:
            case.root_cause = clean_label(frozen["root_cause"])
        if "bundle" in frozen and str(frozen["bundle"]).strip():
            case.bundle = registry.id_for(str(frozen["bundle"]))
        case.provenance = provenance_key(frozen.get("provenance")) or (
            "deep_review" if case.category or case.contact_type else None
        )
    return report
