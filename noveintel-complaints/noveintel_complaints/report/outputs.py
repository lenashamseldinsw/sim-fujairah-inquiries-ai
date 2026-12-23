"""
The bundle's ``outputs``: every headline figure and every chart of the report, by
stable key, with its status — the CDA domain's outputs layer.

A chart is the one the documents draw (``report.assemble``), taken from an assembly of
every section the run can produce — the optional sections too — whatever
``options.sections`` shows, with a missing value kept as null rather than the 0 Word
draws. An output that is not there says why, from the same facts the documents print
their notes from: a column not supplied or sent empty (``engine.gaps``), a reference
list not sent (the deadline registry, the status values), root-cause extraction off, a
baseline not sent, an analysis that did not run because no shown section needed it.
"""
from __future__ import annotations

from typing import Any, Callable

from ..engine.gaps import structural_gap_for
from ..engine.wording import CONTACT_TYPE_EN, OUTCOME_LABELS, UNCLASSIFIED
from ..models.charts import ChartKey, ChartSeries, ChartSpec
from ..models.enums import ReportSection
from ..models.outputs import (
    FIGURE_OUTPUTS, SECTION_OUTPUTS, Breakdown, BreakdownItem, Denominator, DenominatorBasis, Figure, OutputAbsence,
    OutputKey, OutputStatus, ReportOutput,
)

__all__ = ["build_outputs", "collect_charts"]

K = OutputKey

#: Outputs that stand on any one of these optional columns — all of them missing leaves the output absent.
_ANY_OF: dict[OutputKey, tuple[str, ...]] = {
    K.DIGITAL_SHARE_PCT: ("channel",), K.CHANNEL_DONUT: ("channel",), K.CHANNEL_COMPARISON_BAR: ("channel",),
    K.FORMAL_REJECTION_RATE: ("status",), K.OUTCOME_DONUT: ("status",),
    K.CLOSED_CASES: ("closed_datetime",), K.CRM_ON_TIME_PCT: ("sla_status",),
    K.SERVICE_DISTRIBUTION: ("crm_service",), K.CRM_MAIN_SERVICE_BAR: ("crm_service_group",),
    K.DEPARTMENT_DISTRIBUTION: ("department",),
}

#: Outputs that need every one of these: timeliness is the severity's deadline, measured
#: to the closure date — any one missing leaves the output absent.
_ALL_OF: dict[OutputKey, tuple[str, ...]] = {
    K.ON_TIME_PCT: ("severity", "closed_datetime"), K.SLA_BY_CLASS_STACKED: ("severity", "closed_datetime"),
    K.SEVERITY_MIX: ("severity", "closed_datetime"), K.LATE_BY_BUNDLE_BAR: ("severity", "closed_datetime"),
}

#: The table whose gap note explains an output's absence (``engine.gaps``).
_TABLES: dict[OutputKey, str] = {
    K.DIGITAL_SHARE_PCT: "channels", K.CHANNEL_DONUT: "channels", K.CHANNEL_COMPARISON_BAR: "channels",
    K.FORMAL_REJECTION_RATE: "outcomes", K.OUTCOME_DONUT: "outcomes",
    K.ON_TIME_PCT: "sla_by_class", K.SLA_BY_CLASS_STACKED: "sla_by_class", K.SEVERITY_MIX: "sla_by_class",
    K.LATE_BY_BUNDLE_BAR: "late_by_bundle", K.DEPARTMENT_DISTRIBUTION: "departments",
}

_TIMELINESS = frozenset(_ALL_OF)
_STATUS = frozenset({K.FORMAL_REJECTION_RATE, K.OUTCOME_DONUT})
_ROOT_CAUSES = frozenset(SECTION_OUTPUTS[ReportSection.CATEGORY_FOCUS] + SECTION_OUTPUTS[ReportSection.ROOT_CAUSES]
                         + (K.BUNDLES,))
_JOURNEY = frozenset({K.FRICTIONS_BAR, K.PREVENTABLE_BAR, K.PREVENTABLE_CASES})
_BASELINE = frozenset({K.CHANNEL_COMPARISON_BAR, K.PERIOD_COMPARISON})

_SOURCES: dict[OutputKey, str] = {
    K.TOTAL_CASES: "KPI.total_cases", K.DIGITAL_SHARE_PCT: "KPI.digital_share_pct",
    K.FORMAL_REJECTION_RATE: "KPI.formal_rejection_rate", K.ON_TIME_PCT: "KPI.on_time_pct",
    K.TOP_CATEGORY: "KPI.top_category", K.CLOSED_CASES: "KPI.closed_cases", K.PREVENTABLE_CASES: "PREVENTABLE",
    K.CRM_ON_TIME_PCT: "KPI.crm_on_time_pct", K.MISROUTED: "KPI.misrouted", K.BUNDLES: "KPI.bundles",
    K.MONTHLY_BAR: "MONTHLY", K.CATEGORY_BAR: "CATEGORY", K.SERVICE_DISTRIBUTION: "SERVICE",
    K.CRM_MAIN_SERVICE_BAR: "CRM_MAIN_SERVICE", K.CHANNEL_DONUT: "CHANNEL", K.CHANNEL_COMPARISON_BAR: "COMPARISON.channels",
    K.OUTCOME_DONUT: "OUTCOME", K.SLA_BY_CLASS_STACKED: "SLA_BANDS", K.SEVERITY_MIX: "SEVERITY",
    K.DEPARTMENT_DISTRIBUTION: "DEPARTMENT", K.ACTUAL_TYPE_MIX: "ACTUAL_TYPE", K.BUNDLE_BAR: "BUNDLE",
    K.BUNDLE_CATEGORY_HEATMAP: "BUNDLE_BY_CATEGORY", K.TOP_ROOT_CAUSES_BAR: "ROOT_CAUSE_TOP",
    K.LATE_BY_BUNDLE_BAR: "LATE_BY_BUNDLE", K.FRICTIONS_BAR: "JOURNEY_MAP", K.PREVENTABLE_BAR: "NOTIFICATION_OPPORTUNITIES",
    K.PERIOD_COMPARISON: "COMPARISON.changes",
    **{k: "CATEGORY_FOCUS" for k in OutputKey if k.value.startswith("focus_")},
}

_PCT_CHARTS = {ChartKey.CHANNEL_COMPARISON_BAR.value, ChartKey.LATE_BY_BUNDLE_BAR.value}


def collect_charts(report: dict[str, Any]) -> dict[str, ChartSpec]:
    """Every chart the report data places, by key, first occurrence — as drawn."""
    known = {k.value for k in ChartKey}
    out: dict[str, ChartSpec] = {}

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for chart in node.get("charts") or []:
                key = chart.get("key")
                if key in known and key not in out and not chart.get("withheld"):
                    out[key] = ChartSpec(
                        key=key, kind=chart["type"], title_ar=chart.get("title_ar", ""), title_en=chart.get("title_en", ""),
                        categories_ar=chart.get("categories_ar", []), categories_en=chart.get("categories_en", []),
                        series=[ChartSeries(name_ar=s.get("name_ar", ""), name_en=s.get("name_en", ""),
                                            values=[None if v is None else float(v) for v in s.get("data", [])],
                                            colors=s.get("colors", []))
                                for s in chart.get("series", [])],
                        value_suffix="%" if key in _PCT_CHARTS else None,
                    )
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(report)
    return out


def build_outputs(
    metrics: dict[str, Any],
    charts: dict[str, ChartSpec],
    *,
    english: Callable[[Any], str | None],
    root_causes: bool,
    computed: dict[str, bool],
    reference: Any,
) -> dict[OutputKey, ReportOutput]:
    """Every output, in key order. ``english`` names a label in English (None when no
    English is known); ``computed`` is which qualitative analyses ran this run;
    ``reference`` the run's reference lists."""
    log = metrics.get("PARSE_LOG") or {}
    supplied, empty = set(log.get("columns_mapped") or ()), set(log.get("columns_present_but_empty") or ())
    gaps = metrics.get("DATA_GAPS") or []
    out: dict[OutputKey, ReportOutput] = {}
    for key in OutputKey:
        reason, notes = _absence(key, metrics, supplied, empty, gaps, root_causes, computed, reference)
        if key in FIGURE_OUTPUTS:
            value, figures = _figure(key, metrics)
            if reason is None and (value is None or value.value is None):
                reason = OutputAbsence.NO_DATA
            out[key] = _output(key, reason, notes, value=value, figures=figures)
            continue
        chart = charts.get(key.value)
        if reason is None and chart is None:
            reason = OutputAbsence.NO_DATA
        out[key] = _output(key, reason, notes, chart=chart, breakdown=_breakdown(key, metrics, english))
    return out


def _output(key: OutputKey, reason: OutputAbsence | None, notes: list[str], **parts: Any) -> ReportOutput:
    if reason is not None:
        return ReportOutput(key=key, status=OutputStatus.ABSENT, absence_reason=reason, data_notes=notes,
                            source=_SOURCES.get(key, ""))
    return ReportOutput(key=key, status=OutputStatus.AVAILABLE, data_notes=notes, source=_SOURCES.get(key, ""),
                        **{k: v for k, v in parts.items() if v is not None})


def _absence(key, metrics, supplied, empty, gaps, root_causes, computed, reference):
    notes: list[str] = []
    table = _TABLES.get(key)
    gap = structural_gap_for(gaps, table) if table else None
    if gap:
        notes.append(gap["code"])
    missing = lambda c: c not in supplied or c in empty  # noqa: E731
    columns = _ANY_OF.get(key)
    if columns and all(missing(c) for c in columns):
        return (OutputAbsence.NOT_SUPPLIED if all(c not in supplied for c in columns) else OutputAbsence.NO_DATA), notes
    columns = tuple(c for c in _ALL_OF.get(key, ()) if missing(c))
    if columns:
        return (OutputAbsence.NOT_SUPPLIED if all(c not in supplied for c in columns) else OutputAbsence.NO_DATA), notes
    if key in _TIMELINESS and not reference.deadline_registry:
        return OutputAbsence.NOT_SUPPLIED, notes
    if key in _STATUS and not reference.status_values:
        return OutputAbsence.NOT_SUPPLIED, notes
    if key in _ROOT_CAUSES and not root_causes:
        return OutputAbsence.NOT_CONFIGURED, notes
    if key in _BASELINE and not metrics.get("COMPARISON"):
        return OutputAbsence.NO_BASELINE, notes
    if key in _JOURNEY and not computed.get("journey"):
        return OutputAbsence.NOT_COMPUTED, notes
    return None, notes


def _figure(key: OutputKey, m: dict[str, Any]) -> tuple[Figure | None, dict[str, Figure]]:
    kpi, tl = m["KPI"], m.get("TIMELINESS") or {}
    cases = Denominator(value=kpi["total_cases"], basis=DenominatorBasis.CASES)
    count = lambda v: Figure(value=v, unit="count")  # noqa: E731
    share = lambda v, d=cases: Figure(value=v, unit="pct", denominator=d)  # noqa: E731
    if key is K.TOTAL_CASES:
        return count(kpi["total_cases"]), {"in_scope_cases": count(kpi.get("in_scope_cases"))}
    if key is K.DIGITAL_SHARE_PCT:
        return share(kpi.get("digital_share_pct")), {"digital_cases": count(kpi.get("digital_cases"))}
    if key is K.FORMAL_REJECTION_RATE:
        return share(kpi.get("formal_rejection_rate")), {"rejected": count(kpi.get("rejected"))}
    if key is K.ON_TIME_PCT:
        measured = Denominator(value=tl.get("measured") or 0, basis=DenominatorBasis.MEASURED)
        return share(kpi.get("on_time_pct"), measured), {"on_time": count(tl.get("on_time"))}
    if key is K.CRM_ON_TIME_PCT:
        closed = Denominator(value=tl.get("closed") or 0, basis=DenominatorBasis.CLOSED)
        return share(kpi.get("crm_on_time_pct"), closed), {}
    if key is K.TOP_CATEGORY:
        top = kpi.get("top_category")
        if not top:
            return None, {}
        in_scope = Denominator(value=kpi.get("in_scope_cases") or 0, basis=DenominatorBasis.IN_SCOPE)
        return Figure(value=top["name"], unit="label"), {
            "pct": Figure(value=top.get("pct"), unit="pct", denominator=in_scope), "count": count(top.get("count"))}
    if key is K.CLOSED_CASES:
        return count(kpi.get("closed_cases")), {"closure_rate": share(kpi.get("closure_rate"))}
    if key is K.PREVENTABLE_CASES:
        prev = m.get("PREVENTABLE")
        if not prev:
            return None, {}
        return count(prev.get("count")), {"pct": share(prev.get("pct"))}
    if key is K.MISROUTED:
        return count(kpi.get("misrouted")), {"misrouted_rate": share(kpi.get("misrouted_rate"))}
    if key is K.BUNDLES:
        return count(kpi.get("bundles")), {}
    return None, {}


def _breakdown(key: OutputKey, m: dict[str, Any], english: Callable[[Any], str | None]) -> Breakdown | None:
    kpi = m["KPI"]
    cases = Denominator(value=kpi["total_cases"], basis=DenominatorBasis.CASES)

    def split(block: dict | None, denominator: Denominator, en: list[str | None] | None = None) -> Breakdown | None:
        if not block or not block.get("labels"):
            return None
        pcts = block.get("pct") or [None] * len(block["labels"])
        names = en or [english(x) for x in block["labels"]]
        return Breakdown(items=[BreakdownItem(label_ar=str(a), label_en=e, value=float(v), pct=p)
                                for a, e, v, p in zip(block["labels"], names, block["values"], pcts)],
                         denominator=denominator)

    if key is K.MONTHLY_BAR:
        return split(m.get("MONTHLY"), cases, (m.get("MONTHLY") or {}).get("labels_en"))
    if key is K.CATEGORY_BAR:
        cat = m.get("CATEGORY") or {}
        names = [UNCLASSIFIED["en"] if x == UNCLASSIFIED["ar"] else english(x) for x in cat.get("labels", [])]
        return split(cat, Denominator(value=cat.get("base") or 0, basis=DenominatorBasis.IN_SCOPE), names)
    if key is K.SERVICE_DISTRIBUTION and m.get("SERVICE"):
        sv = m["SERVICE"]
        return split(sv, cases, [en or english(x) for x, en in zip(sv["labels"], sv.get("labels_en") or [None] * len(sv["labels"]))])
    if key is K.CRM_MAIN_SERVICE_BAR:
        return split(m.get("CRM_MAIN_SERVICE"), cases)
    if key is K.CHANNEL_DONUT:
        return split(m.get("CHANNEL"), cases)
    if key is K.OUTCOME_DONUT and (m.get("OUTCOME") or {}).get("available"):
        oc = m["OUTCOME"]
        return split(oc, cases, [OUTCOME_LABELS.get(k, {}).get("en") for k in oc["keys"]])
    if key is K.SEVERITY_MIX:
        return split(m.get("SEVERITY"), cases)
    if key is K.DEPARTMENT_DISTRIBUTION:
        return split(m.get("DEPARTMENT"), cases)
    if key is K.ACTUAL_TYPE_MIX:
        at = m.get("ACTUAL_TYPE") or {}
        names = [UNCLASSIFIED["en"] if k == "unclassified" else CONTACT_TYPE_EN.get(k) for k in at.get("keys", [])]
        return split(at, cases, names)
    if key is K.BUNDLE_BAR:
        return split(m.get("BUNDLE"), Denominator(value=kpi.get("classified") or 0, basis=DenominatorBasis.CLASSIFIED))
    if key is K.TOP_ROOT_CAUSES_BAR:
        return split(m.get("ROOT_CAUSE_TOP"), Denominator(value=kpi.get("classified") or 0, basis=DenominatorBasis.CLASSIFIED))
    return None
