"""
The complaint categories (D2), indexed for the rule chain, the model and the engine.

The tenant's categories are a Module 03 reference list (BO ruling C-4): one flat list,
each category with its assignment signals, the rejection reason it implies (D11), and
the description and digital-transformation potential the category table prints (O13).
A request names a built-in preset or sends its own list; either way the run works from
one ``CategoryIndex``.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ..models.reference import ComplaintCategory, ComplaintTaxonomy
from .text import clean_label, fold_header, fold_text

__all__ = ["CategoryIndex", "DEFAULT_PRESET", "load_taxonomy", "PRESETS"]

_RESOURCES = Path(__file__).resolve().parent.parent / "resources"
PRESETS = {"complaint_categories_v1": _RESOURCES / "complaint_categories_v1.json"}
DEFAULT_PRESET = "complaint_categories_v1"

_OTHER_NAMES = {fold_text("أخرى"), fold_text("اخرى"), fold_text("other")}


@dataclass
class CategoryIndex:
    """Lookups over one category list."""

    taxonomy: ComplaintTaxonomy
    label: str
    names: list[str] = field(default_factory=list)
    english: dict[str, str] = field(default_factory=dict)
    signals: dict[str, list[str]] = field(default_factory=dict)
    by_name: dict[str, ComplaintCategory] = field(default_factory=dict)
    crosswalk: dict[str, str] = field(default_factory=dict)
    by_status: dict[str, str] = field(default_factory=dict)
    markers: list[tuple[str, str]] = field(default_factory=list)
    other: str | None = None
    _folded: dict[str, str] = field(default_factory=dict)

    @classmethod
    def build(cls, taxonomy: ComplaintTaxonomy, label: str) -> "CategoryIndex":
        index = cls(taxonomy=taxonomy, label=label)
        for category in taxonomy.categories:
            name = clean_label(category.name_ar)
            if name in index.by_name:
                continue
            index.names.append(name)
            index.by_name[name] = category
            index._folded[fold_text(name)] = name
            if category.name_en:
                index.english[name] = category.name_en
                index._folded.setdefault(fold_text(category.name_en), name)
            if category.code:
                index._folded.setdefault(fold_text(category.code), name)
            index.signals[name] = [fold_text(s) for s in category.signals if s]
            for alias in category.crm_service_aliases:
                index.crosswalk.setdefault(fold_header(alias), name)
            for status in category.status_values:
                index.by_status.setdefault(fold_text(status), name)
            index.markers += [(fold_text(m), name) for m in category.markers if m]
        other = taxonomy.other_category and index.category(taxonomy.other_category)
        if not other:
            other = next((n for n in index.names if any(o in fold_text(n) for o in _OTHER_NAMES)
                          and not index.by_name[n].rejection_reason), None)
        index.other = other
        return index

    # ── Lookups ───────────────────────────────────────────────────────────────
    def category(self, name: object) -> str | None:
        """The canonical category a label refers to (Arabic or English name, or code)."""
        if not name:
            return None
        return self._folded.get(fold_text(name))

    def codes(self) -> dict[str, str]:
        """Code → category, in list order: C1, C2, …"""
        return {f"C{i}": name for i, name in enumerate(self.names, 1)}

    def en(self, name: str) -> str | None:
        return self.english.get(name)

    def has_english(self, names: list[str]) -> bool:
        """Whether every name the report prints has an English rendering."""
        return all(self.english.get(n) for n in names if n)

    def rejection_reason(self, name: str | None) -> str | None:
        """D11's first step: the reason a category implies, if any."""
        category = self.by_name.get(name or "")
        return category.rejection_reason if category else None

    def describe(self, name: str, lang: str) -> tuple[str, str]:
        """(description, digital-transformation potential) for the category table."""
        category = self.by_name.get(name)
        if category is None:
            return "", ""
        if lang == "en":
            return category.description_en or "", category.transformability_en or ""
        return category.description_ar or "", category.transformability_ar or ""

    def from_service(self, recorded_service: object) -> str | None:
        """The category a recorded service settles, if the reference list maps it."""
        if not recorded_service:
            return None
        return self.crosswalk.get(fold_header(str(recorded_service)))

    def from_status(self, status: object) -> str | None:
        """The category a recorded status settles, if the reference list names it."""
        return self.by_status.get(fold_text(status)) if status else None

    def from_markers(self, folded_resolution: str) -> str | None:
        """The category whose marker words the (folded) resolution carries."""
        return next((name for marker, name in self.markers if marker and marker in folded_resolution), None)


@lru_cache(maxsize=4)
def _preset(name: str) -> ComplaintTaxonomy:
    data = json.loads(PRESETS[name].read_text(encoding="utf-8"))
    return ComplaintTaxonomy.model_validate(data)


def load_taxonomy(value: ComplaintTaxonomy | str | None) -> CategoryIndex:
    """Index a request's categories — a list, a preset's name, or the default preset."""
    if value is None:
        value = DEFAULT_PRESET
    if isinstance(value, str):
        if value not in PRESETS:
            raise ValueError(f"Unknown taxonomy preset {value!r}.")
        taxonomy = _preset(value)
        return CategoryIndex.build(taxonomy, label=f"{value} ({taxonomy.version or 'v1'})")
    label = value.id or "tenant categories"
    if value.version:
        label = f"{label} ({value.version})"
    return CategoryIndex.build(value, label=label)
