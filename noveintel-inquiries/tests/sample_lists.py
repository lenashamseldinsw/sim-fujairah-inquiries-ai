"""
The BO's *Reference lists — test sample* (ADPF) turned into the contract.

``fixtures/reference_lists_sample_adpf.json`` is the BO's sample: the taxonomy as
names (``ar`` / ``en`` / ``sub``), the period's transaction volumes per service, the
crosswalk from those service names to taxonomy services, and a starting umbrella set.
``from_bo_sample()`` maps it onto ``reference_lists``. The names-only taxonomy is a
valid request; ADPF's full codebook (``fixtures/taxonomy_adpf_codebook_v1.json``) is
what ADPF sends to keep the measured accuracy.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def bo_sample() -> dict[str, Any]:
    return json.loads((FIXTURES / "reference_lists_sample_adpf.json").read_text(encoding="utf-8"))


def from_bo_sample(sample: dict[str, Any] | None = None) -> dict[str, Any]:
    sample = sample or bo_sample()
    return {
        "taxonomy": {"main_services": [
            {"name_ar": m["ar"], "name_en": m.get("en"),
             "sub_classifications": [{"name_ar": s["ar"], "name_en": s.get("en")} for s in m.get("sub", [])]}
            for m in sample["taxonomy"]
        ]},
        "transactions": [{"main_service": r["service"], "total_requests": r["total"]}
                         for r in sample["transactions"]["rows"]],
        "transaction_crosswalk": dict(sample.get("crosswalk", {})),
        "umbrellas": {"version": "bo-sample", "umbrellas": [
            {"id": u["id"], "name_ar": u["ar"], "name_en": u.get("en")} for u in sample.get("umbrellas", [])
        ]},
    }
