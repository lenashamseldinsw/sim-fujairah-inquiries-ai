"""
The reference lists the tests send, and the BO's test sample turned into the contract.

``fujairah_lists()`` is what the reference-period tests send: Fujairah's categories and
the deadline registry, status values and rejection keywords the service used as defaults
before the BO ruled out client presets (2026-12-18). ``from_bo_sample()`` maps the BO's
*Reference lists — test sample* (``fixtures/reference_lists_sample_fujairah.json``) onto
``reference_lists``: its ``taxonomy`` names, ``deadline_registry`` (``class`` → name,
``severity_value`` → ``severity_values``, ``hours`` → calendar hours, ``kpi_target`` →
``kpi_target_pct``), ``status_values`` and ``rejection_keywords`` as they are, and the
guidebook's document fields.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures"

_UNITS = {"hours": "calendar_hours", "calendar_hours": "calendar_hours", "working_hours": "working_hours",
          "working_days": "working_days", "days": "working_days"}
_KEYS = {"Urgent": "urgent", "Normal": "normal", "Complex": "complex"}


def _read(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def fujairah_categories() -> dict[str, Any]:
    return _read("complaint_categories_fujairah.json")


def fujairah_catalogue() -> dict[str, Any]:
    """The reference tenant's value names: its export records one channel by the system's
    English acronym, «NCRM», which its Arabic report prints as it is — the name a Domain
    Admin would enter on the value-names screen."""
    return {"channels": {"NCRM": {"ar": "NCRM"}}}


def fujairah_lists(*, taxonomy: bool = True) -> dict[str, Any]:
    lists = {k: v for k, v in _read("reference_lists_fujairah.json").items() if not k.startswith("_")}
    if taxonomy:
        lists["taxonomy"] = fujairah_categories()
    return lists


def bo_sample() -> dict[str, Any]:
    return _read("reference_lists_sample_fujairah.json")


def from_bo_sample(sample: dict[str, Any] | None = None) -> dict[str, Any]:
    sample = sample or bo_sample()
    registry = []
    for row in sample.get("deadline_registry", []):
        name = row["class"]
        registry.append({
            "key": _KEYS.get(name.get("en"), (name.get("en") or name["ar"]).lower().replace(" ", "_")),
            "name_ar": name["ar"], "name_en": name.get("en"),
            "severity_values": [row["severity_value"]] if isinstance(row.get("severity_value"), str) else list(row.get("severity_values", [])),
            "target": row["target"], "unit": _UNITS[row["unit"]], "kpi_target_pct": row.get("kpi_target", 100),
        })
    out: dict[str, Any] = {
        "taxonomy": {"categories": [{"name_ar": c["ar"], "name_en": c.get("en")} for c in sample.get("taxonomy", [])]},
        "deadline_registry": registry,
        "status_values": dict(sample.get("status_values", {})),
        "rejection_keywords": dict(sample.get("rejection_keywords", {})),
    }
    return out
