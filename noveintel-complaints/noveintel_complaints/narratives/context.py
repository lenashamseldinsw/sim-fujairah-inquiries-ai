"""
The data context — the narrative writer's only input (Full Report Prompt §3).

The engine output is serialised into the user message so the model has every number
it may cite, under the keys the prompt names (``KPI``, ``MONTHLY``, ``CATEGORY``,
``OUTCOME``, ``REJECTION``, ``SLA_BY_CLASS``, …, ``previous_period``) and the analysis
keys (``JOURNEY_MAP``, ``VALIDATED_FAQS``, ``NOTIFICATION_OPPORTUNITIES``,
``PREVENTABLE``, ``INITIATIVE_SOURCES``). Labels are rendered in the run's language.

What is deliberately left out: case ids — the mis-routed contacts' included, which the
report lists itself — sample texts and evidence excerpts (the narrative writer never
sees a case — hard rule 10), and owner names (no individual callouts — hard rule 9).
"""
from __future__ import annotations

from typing import Any

from ..engine.localize import Localizer
from ..report.labels import CATEGORY, GAP_TYPE, GUIDEBOOK_STATUS, PRIORITY, PUBLISHED

__all__ = ["build_context"]


def _dist(block: dict | None, loc: Localizer, cap: int | None = None) -> dict | None:
    if not block:
        return None
    labels = loc.names(block.get("labels", []))
    out = {"labels": labels, "values": block.get("values", []), "pct": block.get("pct", [])}
    if cap:
        out = {k: v[:cap] for k, v in out.items()}
    return out


def build_context(
    metrics: dict[str, Any],
    lang: str,
    loc: Localizer,
    *,
    entity_name: str,
    vision: str | None,
    sections: list[str],
    initiative_sources: list[dict[str, Any]],
    initiatives_count: int = 6,
) -> dict[str, Any]:
    m = metrics
    L = lambda x: loc.name(x)  # noqa: E731
    pick = lambda item, field: item.get(f"{field}_{lang}") or item.get(f"{field}_ar") or ""  # noqa: E731

    kpi = dict(m["KPI"])
    if kpi.get("top_category"):
        kpi["top_category"] = {**kpi["top_category"], "name": L(kpi["top_category"]["name"])}
    kpi["report_period"] = kpi.pop("report_period_en") if lang == "en" else kpi["report_period"]
    kpi.pop("report_period_en", None)
    kpi.pop("entity", None)
    kpi.pop("entity_en", None)

    ctx: dict[str, Any] = {
        "ENTITY": {"name": entity_name, "vision": vision or ""},
        "REPORT_SECTIONS": sections,
        "KPI": kpi,
        "MONTHLY": {
            "labels": m["MONTHLY"]["labels_en" if lang == "en" else "labels"],
            "values": m["MONTHLY"]["values"],
            "pct": m["MONTHLY"]["pct"],
            "delta_pct": m["MONTHLY"]["delta_pct"],
        },
        "CATEGORY": _dist(m.get("CATEGORY"), loc),
        "ACTUAL_TYPE": _dist(m.get("ACTUAL_TYPE"), loc),
        "MISROUTED": {
            "count": m["MISROUTED"]["count"],
            "rate": m["MISROUTED"]["rate"],
            "by_type": {L(k): v for k, v in m["MISROUTED"]["by_type_ar"].items() if v},
        },
        "CLASSIFICATION_QUALITY": {
            **{k: v for k, v in m["CLASSIFICATION_QUALITY"].items() if k not in ("provenance", "provenance_keys")},
            "provenance": {L(k): v for k, v in m["CLASSIFICATION_QUALITY"]["provenance"].items()},
        },
        "PARSE_SUMMARY": {
            k: m["PARSE_LOG"].get(k) for k in (
                "records_received", "artefact_rows_dropped", "duplicates_removed",
                "entity_rows_excluded", "in_scope_total",
            )
        } | {"other_recorded_types_excluded": sum(m["PARSE_LOG"].get("scope_excluded", {}).values())},
        "SLA_REGISTRY": {
            "classes": [
                {"name": c["name_en"] if lang == "en" else c["name_ar"], "target": c[f"target_{lang}"],
                 "kpi_target_pct": c["kpi_target_pct"],
                 "severity_values": c["severity_values"]}
                for c in m["SLA_REGISTRY"]["classes"]
            ],
            "working_calendar": m["SLA_REGISTRY"]["working_calendar"],
        },
        "DUPLICATES": {k: v for k, v in m["DUPLICATES"].items() if k != "keywords"},
        "INITIATIVES_COUNT": initiatives_count,
        "METRIC_GAPS": [g[lang] for g in m.get("METRIC_GAPS", [])],
        "DATA_NOTES": [n[lang] for n in m.get("DATA_NOTES", [])],
        "INITIATIVE_SOURCES": [
            {"id": s["id"], "kind": s["kind"], "name": s[f"name_{lang}"] or s["name_ar"], "cases": s["cases"]}
            for s in initiative_sources
        ],
        "EVENTS": [
            {k: v for k, v in {**e, "cluster": L(e["cluster"]), "month": e["month_en"] if lang == "en" else e["month"]}.items() if k != "month_en"}
            for e in m.get("EVENTS", [])
        ],
    }

    if m.get("CHANNEL", {}).get("labels"):
        ctx["CHANNEL"] = {**_dist(m["CHANNEL"], loc), "digital": m["CHANNEL"]["digital"]}
        if m.get("COMPARISON"):
            ctx["CHANNEL"]["previous"] = {
                "labels": [L(c["label"]) for c in m["COMPARISON"]["channels"] if c["baseline_pct"] is not None],
                "pct": [c["baseline_pct"] for c in m["COMPARISON"]["channels"] if c["baseline_pct"] is not None],
            }
    if m.get("SERVICE"):
        ctx["SERVICE"] = _dist(m["SERVICE"], loc, cap=10)
    if m.get("SEVERITY"):
        ctx["SEVERITY"] = _dist(m["SEVERITY"], loc)
    if m["CLOSED"].get("available"):
        ctx["CLOSED"] = {k: v for k, v in m["CLOSED"].items() if k != "available"}
    if m["OUTCOME"].get("available"):
        ctx["OUTCOME"] = _dist(m["OUTCOME"], loc)
        ctx["REJECTION"] = {k: v for k, v in m["REJECTION"].items() if k != "available"}
        if m["REJECTION_REASONS"]["values"]:
            ctx["REJECTION_REASONS"] = {
                "labels": loc.names(m["REJECTION_REASONS"]["labels"]),
                "values": m["REJECTION_REASONS"]["values"],
                "pct_of_rejected": m["REJECTION_REASONS"]["pct_of_rejected"],
            }
    if m["TIMELINESS"].get("available"):
        ctx["TIMELINESS"] = {k: v for k, v in m["TIMELINESS"].items() if k not in ("available", "basis")}
        ctx["SLA_BY_CLASS"] = [
            {"class": c["name_en"] if lang == "en" else c["name_ar"], "target": c[f"target_{lang}"],
             **{k: c[k] for k in ("kpi_target_pct", "cases", "closed", "on_time", "late", "open", "overdue",
                                   "compliance_pct", "met")}}
            for c in m["SLA_BY_CLASS"] if c["cases"]
        ]
        if m.get("LATE_BY_CATEGORY"):
            ctx["LATE_BY_CATEGORY"] = {"labels": loc.names(m["LATE_BY_CATEGORY"]["labels"]),
                                       "pct": m["LATE_BY_CATEGORY"]["pct"]}
    if m.get("ACKNOWLEDGEMENT", {}).get("available"):
        ctx["ACKNOWLEDGEMENT"] = m["ACKNOWLEDGEMENT"]
    if m.get("SATISFACTION", {}).get("measured"):
        ctx["SATISFACTION"] = m["SATISFACTION"]
    if m.get("DEPARTMENT"):
        ctx["DEPARTMENT"] = {
            **_dist(m["DEPARTMENT"], loc, cap=12),
            "dominant_category": {L(k): L(v) for k, v in list(m["DEPARTMENT"]["dominant_category"].items())[:12]},
        }

    if m.get("BUNDLE"):
        ctx["BUNDLE"] = {**_dist(m["BUNDLE"], loc), "new": m["BUNDLE"]["new"], "ids": m["BUNDLE"]["ids"]}
        rct = m["ROOT_CAUSE_TOP"]
        ctx["ROOT_CAUSE_TOP"] = {
            "labels": loc.names(rct["labels"]), "values": rct["values"],
            "per_bundle": {L(k): {"labels": loc.names(v["labels"]), "values": v["values"]} for k, v in rct["per_bundle"].items()},
        }
        ctx["BUNDLE_BY_CATEGORY"] = {
            L(name): {L(b): n for b, n in row.items() if n}
            for name, row in m["BUNDLE_BY_CATEGORY"]["counts"].items()
        }
        if m.get("LATE_BY_BUNDLE"):
            ctx["LATE_BY_BUNDLE"] = {"labels": loc.names(m["LATE_BY_BUNDLE"]["labels"]), "pct": m["LATE_BY_BUNDLE"]["pct"]}
        ctx["CATEGORY_FOCUS"] = [
            {
                "category": L(f["category"]), "count": f["count"], "share_pct": f["share_pct"],
                "months": f["months_en"] if lang == "en" else f["months"],
                "peak_month": f["peak_month_en"] if lang == "en" else f["peak_month"],
                "on_time_pct": f["on_time_pct"],
                "bundles": {"labels": loc.names(f["bundles"]["labels"]), "pct": f["bundles"]["pct"]},
            }
            for f in m.get("CATEGORY_FOCUS", [])
        ]

    if m.get("COMPARISON"):
        from ..report.labels import comparison_name

        comp = m["COMPARISON"]
        changes = comp.get("changes") or {}
        # The CDA domain's block: what the baseline is, its figures for what this period
        # measured too, and each change worked out by the engine — never by the writer.
        ctx["previous_period"] = {
            "basis": comp.get("basis") or "previous_period",
            "name": comparison_name(lang, comp.get("basis"), m["KPI"].get("granularity") or ""),
            "label": comp["label_en"] if lang == "en" else comp["label"],
            **{key: change["baseline"] for key, change in changes.items()},
            "changes": changes,
            "categories": {L(c["label"]): c["baseline"] for c in comp["categories"]},
        }

    if m.get("JOURNEY_MAP"):
        ctx["JOURNEY_MAP"] = [
            {"id": f["id"], "name": pick(f, "name"),
             "root_cause_category": CATEGORY.get(f["root_cause_category"], {}).get(lang, f["root_cause_category"]),
             "cases": f["case_count"], "remedy": pick(f, "remedy")}
            for f in m["JOURNEY_MAP"]
        ]
    if m.get("GAP_TABLE"):
        ctx["GAP_TABLE"] = [
            {"id": g["id"], "topic": pick(g, "topic"), "cases": g["case_count"],
             "status": GUIDEBOOK_STATUS[g["guidebook_status"]][lang],
             "gap_type": GAP_TYPE.get(g["gap_type"], {}).get(lang, g["gap_type"]),
             "priority": PRIORITY[g["priority"]][lang], "recommendation": pick(g, "recommendation")}
            for g in m["GAP_TABLE"]
        ]
    if m.get("VALIDATED_FAQS"):
        # Questions only — the tool writes no FAQ answers (the BO's FAQ ruling).
        ctx["VALIDATED_FAQS"] = [
            {"id": q["id"], "question": pick(q, "question"), "category": L(q["category"]),
             "frequency": q["frequency"],
             **({"published": PUBLISHED[q["published"]][lang]} if q.get("published") else {})}
            for q in m["VALIDATED_FAQS"]
        ]
    if m.get("NOTIFICATION_OPPORTUNITIES"):
        ctx["NOTIFICATION_OPPORTUNITIES"] = [
            {"id": n["id"], "type": pick(n, "type"), "trigger": pick(n, "trigger"), "cases": n["cases_eliminated"]}
            for n in m["NOTIFICATION_OPPORTUNITIES"]
        ]
    if m.get("PREVENTABLE"):
        ctx["PREVENTABLE"] = {k: v for k, v in m["PREVENTABLE"].items() if k != "by_opportunity"}
    omitted = _omitted_topics(m.get("DATA_GAPS") or [], lang)
    if omitted:
        ctx["OMITTED_TOPICS"] = omitted
    return {k: v for k, v in ctx.items() if v not in (None, {}, [])}


def _omitted_topics(data_gaps: list[dict[str, Any]], lang: str) -> dict[str, list[str]]:
    """Per section title, the topics the report leaves out for want of their data: each
    table an optional column left empty, by its subsection's heading; a whole section
    left empty, by the section's title."""
    from .. import sections
    from ..engine.gaps import SECTION_TABLES
    from ..report.labels import GAP_TOPICS, t

    out: dict[str, list[str]] = {}
    for gap in data_gaps:
        scope = gap.get("scope")
        if scope in sections.SECTIONS:
            title = sections.SECTIONS[scope].title[lang]
            out.setdefault(title, []).append(title)
            continue
        section = next((s for s, tables in SECTION_TABLES.items() if scope in tables), None)
        topic = GAP_TOPICS.get(scope)
        if section and topic:
            names = out.setdefault(sections.SECTIONS[section].title[lang], [])
            if t(topic, lang) not in names:
                names.append(t(topic, lang))
    return out
