"""
NoveIntelligence — Complaints Analytics (Domain Analytics 02).

Turns a period's recorded complaints into an analysed report, in three layers
(Prerequisites §0) — the Inquiries service's structure with the complaints delta
(BO, *Differences from the Inquiries Implementation* v1.1):

1. **Parser + engine** (``engine/``) — cleans the cases, applies the handling rules
   (SLA class and timeliness against the tenant's registry, handling outcome,
   rejection reason, duplicate indicator) and computes every number, on frozen
   labels. Pure code.
2. **Classifier** (``classification/``) — labels each case (contact type, which says
   whether it is mis-routed, complaint category, and with root-cause extraction a root cause and
   umbrella) under the tenant's categories, with confidence and provenance; routes
   the uncertain ones to the deep review.
3. **Narrative writer** (``narratives/``) — writes prose around the engine's figures
   and never a figure of its own.

``analysis/`` finds the qualitative items the report tables — journey frictions,
proactive-notification opportunities (whose cases are the preventable count),
guidebook gaps, the priority FAQs — and the engine counts them. ``report/`` assembles the shown sections and renders the Word reports and the
companion workbook.

    from noveintel_complaints import generate_report, validate_records

    validate_records(request)        # parse only: no model call, no cost
    bundle = await generate_report(request, store=store)

    bundle.metrics["KPI"]            # the engine's figures
    bundle.narratives["ar"]          # the prose, per language
    bundle.documents.report["ar"]    # where the .docx was put

Over HTTP a run is asynchronous — ``POST /v1/complaints`` returns a job to poll.
"""
from __future__ import annotations

from typing import Any

__all__ = ["generate_report", "new_run_id", "validate_records"]


def __getattr__(name: str) -> Any:
    # Lazy, so importing the contract (``models``) never pulls in pandas or the
    # pipeline — a caller building a request needs neither.
    if name in __all__:
        from . import pipeline

        return getattr(pipeline, name)
    raise AttributeError(name)
