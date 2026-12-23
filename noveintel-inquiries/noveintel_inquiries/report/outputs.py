"""
The bundle's ``outputs``: every headline figure and every chart of the report, by
stable key, with its status — the CDA domain's outputs layer.

A chart is the one the documents draw (``report.assemble``), taken from an assembly of
every section the run can produce, whatever ``options.sections`` shows, with a missing
value kept as null rather than the 0 Word draws. An output that is not there says why,
from the same facts the documents print their notes from: a column not supplied or
sent empty (``engine.gaps``), a setting that turns it off, a reference list or a
baseline not sent, an analysis that did not run because its section was hidden.
"""
from __future__ import annotations

from typing import Any, Callable

from ..engine.gaps import structural_gap_for
from ..engine.wording import TIMELINESS_LABELS, UNCLASSIFIED
from ..models.charts import ChartKey, ChartSeries, ChartSpec
from ..models.enums import ReportSection
from ..models.outputs import (
    FIGURE_OUTPUTS, SECTION_OUTPUTS, Breakdown, BreakdownItem, Denominator, DenominatorBasis, Figure, OutputAbsence,
    OutputKey, OutputStatus, ReportOutput,
)

__all__ = ["build_outputs", "collect_charts"]

K = OutputKey

#: The optional columns an output stands on — all of them missing leaves it absent.
_COLUMNS: dict[OutputKey, tuple[str, ...]] = {
    K.CLOSED_CASES: ("closed_datetime",),
    K.RECLASSIFICATION_RATE: ("case_type",),
    K.WITHIN_DEADLINE_PCT: ("sla_status", "status"),
    K.TIMELINESS_DONUT: ("sla_status", "status"),
    K.NEAR_OVER_BY_BUNDLE_BAR: ("sla_status", "status"),
    K.DIGITAL_SHARE_PCT: ("channel",),
    K.CHANNEL_DONUT: ("channel",),
    K.CHANNEL_COMPARISON_BAR: ("channel",),
    K.SERVICE_DISTRIBUTION: ("crm_service",),
    K.RECORDED_VS_TRUE_STACKED: ("crm_service",),
}

#: The table whose gap note explains an output's absence (``engine.gaps``).
_TABLES: dict[OutputKey, str] = {
    K.WITHIN_DEADLINE_PCT: "timeliness", K.TIMELINESS_DONUT: "timeliness",
    K.NEAR_OVER_BY_BUNDLE_BAR: "near_over_by_bundle",
    K.DIGITAL_SHARE_PCT: "channels", K.CHANNEL_DONUT: "channels", K.CHANNEL_COMPARISON_BAR: "channels",
    K.SERVICE_DISTRIBUTION: "recorded_vs_true", K.RECORDED_VS_TRUE_STACKED: "recorded_vs_true",
}

_ROOT_CAUSES = frozenset(SECTION_OUTPUTS[ReportSection.SERVICE_FOCUS] + SECTION_OUTPUTS[ReportSection.ROOT_CAUSES]
                         + (K.BUNDLES,))
_FAQ = frozenset({K.FAQ_COVERAGE_BAR, K.HOWTO_BY_SERVICE_BAR})

_SOURCES: dict[OutputKey, str] = {
    K.TOTAL_CASES: "KPI.total_cases", K.CLASSIFIED_PCT: "KPI.classified_pct", K.MAIN_SERVICES: "KPI.main_services",
    K.SUB_CLASSES: "KPI.sub_classes", K.CLOSED_CASES: "KPI.closed_cases",
    K.RECLASSIFICATION_RATE: "KPI.reclassification_rate", K.WITHIN_DEADLINE_PCT: "KPI.within_deadline_pct",
    K.DIGITAL_SHARE_PCT: "KPI.digital_share_pct", K.TOP_SERVICE: "KPI.top_service",
    K.INQ_PER_100_TX: "KPI.inq_per_100_tx", K.BUNDLES: "KPI.bundles",
    K.MONTHLY_BAR: "MONTHLY", K.MAIN_SERVICE_BAR: "MAIN_SERVICE", K.SUB_SERVICE_BAR: "SUB_CLASS",
    K.SERVICE_DISTRIBUTION: "SERVICE", K.INQ_PER_100_BAR: "INQ_PER_100_TX", K.CHANNEL_DONUT: "CHANNEL",
    K.CHANNEL_COMPARISON_BAR: "COMPARISON.channels", K.RECORDED_VS_TRUE_STACKED: "RECORDED_VS_TRUE",
    K.TIMELINESS_DONUT: "TIMELINESS", K.BUNDLE_BAR: "BUNDLE", K.BUNDLE_SERVICE_HEATMAP: "BUNDLE_BY_SERVICE",
    K.TOP_ROOT_CAUSES_BAR: "ROOT_CAUSE_TOP", K.NEAR_OVER_BY_BUNDLE_BAR: "NEAR_OVER_BY_BUNDLE",
    K.FAQ_COVERAGE_BAR: "FAQ_COVERAGE", K.HOWTO_BY_SERVICE_BAR: "FAQ_COVERAGE",
    **{k: "SERVICE_FOCUS" for k in OutputKey if k.value.startswith("focus_")},
}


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


_PCT_CHARTS = {ChartKey.CHANNEL_COMPARISON_BAR.value, ChartKey.FAQ_COVERAGE_BAR.value,
               ChartKey.NEAR_OVER_BY_BUNDLE_BAR.value}


def build_outputs(
    metrics: dict[str, Any],
    charts: dict[str, ChartSpec],
    *,
    english: Callable[[Any], str | None],
    root_causes: bool,
    computed_faqs: bool,
    transactions_sent: bool,
) -> dict[OutputKey, ReportOutput]:
    """Every output, in key order. ``english`` names a label in English (None when no
    English is known); ``computed_faqs`` is whether FAQ detection ran this run."""
    log = metrics.get("PARSE_LOG") or {}
    supplied, empty = set(log.get("columns_mapped") or ()), set(log.get("columns_present_but_empty") or ())
    gaps = metrics.get("DATA_GAPS") or []
    kpi = metrics["KPI"]
    out: dict[OutputKey, ReportOutput] = {}
    for key in OutputKey:
        reason, notes = _absence(key, metrics, supplied, empty, gaps, root_causes, computed_faqs, transactions_sent)
        if key in FIGURE_OUTPUTS:
            value, figures = _figure(key, kpi)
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


def _absence(key, metrics, supplied, empty, gaps, root_causes, computed_faqs, transactions_sent):
    notes: list[str] = []
    table = _TABLES.get(key)
    gap = structural_gap_for(gaps, table) if table else None
    if gap:
        notes.append(gap["code"])
    columns = _COLUMNS.get(key)
    if columns and all(c not in supplied or c in empty for c in columns):
        return (OutputAbsence.NOT_SUPPLIED if all(c not in supplied for c in columns) else OutputAbsence.NO_DATA), notes
    if key in _ROOT_CAUSES and not root_causes:
        return OutputAbsence.NOT_CONFIGURED, notes
    if key in (K.INQ_PER_100_TX, K.INQ_PER_100_BAR) and not transactions_sent:
        return OutputAbsence.NOT_SUPPLIED, notes
    if key is K.CHANNEL_COMPARISON_BAR and not metrics.get("COMPARISON"):
        return OutputAbsence.NO_BASELINE, notes
    if key in _FAQ and not computed_faqs:
        return OutputAbsence.NOT_COMPUTED, notes
    return None, notes


def _cases(kpi: dict[str, Any]) -> Denominator:
    return Denominator(value=kpi["total_cases"], basis=DenominatorBasis.CASES)


def _figure(key: OutputKey, kpi: dict[str, Any]) -> tuple[Figure | None, dict[str, Figure]]:
    count = lambda v: Figure(value=v, unit="count")  # noqa: E731
    share = lambda v: Figure(value=v, unit="pct", denominator=_cases(kpi))  # noqa: E731
    if key is K.TOTAL_CASES:
        return count(kpi["total_cases"]), {}
    if key is K.CLASSIFIED_PCT:
        return share(kpi.get("classified_pct")), {"classified": count(kpi.get("classified"))}
    if key in (K.MAIN_SERVICES, K.SUB_CLASSES, K.CLOSED_CASES, K.BUNDLES):
        return count(kpi.get(key.value)), {}
    if key is K.RECLASSIFICATION_RATE:
        return share(kpi.get("reclassification_rate")), {"reclassified": count(kpi.get("reclassified"))}
    if key in (K.WITHIN_DEADLINE_PCT, K.DIGITAL_SHARE_PCT):
        return share(kpi.get(key.value)), {}
    if key is K.TOP_SERVICE:
        top = kpi.get("top_service")
        if not top:
            return None, {}
        classified = Denominator(value=kpi.get("classified") or 0, basis=DenominatorBasis.CLASSIFIED)
        return Figure(value=top["name"], unit="label"), {
            "pct": Figure(value=top.get("pct"), unit="pct", denominator=classified), "count": count(top.get("count"))}
    if key is K.INQ_PER_100_TX:
        return Figure(value=kpi.get("inq_per_100_tx"), unit="per_100"), {}
    return None, {}


def _breakdown(key: OutputKey, m: dict[str, Any], english: Callable[[Any], str | None]) -> Breakdown | None:
    kpi = m["KPI"]
    classified = Denominator(value=kpi.get("classified") or 0, basis=DenominatorBasis.CLASSIFIED)

    def split(block: dict | None, denominator: Denominator, en: list[str | None] | None = None) -> Breakdown | None:
        if not block or not block.get("labels"):
            return None
        pcts = block.get("pct") or [None] * len(block["labels"])
        names = en or [english(x) for x in block["labels"]]
        return Breakdown(items=[BreakdownItem(label_ar=str(a), label_en=e, value=float(v), pct=p)
                                for a, e, v, p in zip(block["labels"], names, block["values"], pcts)],
                         denominator=denominator)

    if key is K.MONTHLY_BAR:
        return split(m.get("MONTHLY"), _cases(kpi), (m.get("MONTHLY") or {}).get("labels_en"))
    if key in (K.MAIN_SERVICE_BAR, K.SUB_SERVICE_BAR):
        block = m.get("MAIN_SERVICE" if key is K.MAIN_SERVICE_BAR else "SUB_CLASS")
        names = [UNCLASSIFIED["en"] if x == UNCLASSIFIED["ar"] else english(x) for x in (block or {}).get("labels", [])]
        return split(block, classified, names)
    if key is K.SERVICE_DISTRIBUTION and m.get("SERVICE"):
        sv = m["SERVICE"]
        return split(sv, _cases(kpi), [en or english(x) for x, en in zip(sv["labels"], sv.get("labels_en") or [None] * len(sv["labels"]))])
    if key is K.CHANNEL_DONUT:
        return split(m.get("CHANNEL"), _cases(kpi))
    if key is K.TIMELINESS_DONUT and (m.get("TIMELINESS") or {}).get("available"):
        tl = m["TIMELINESS"]
        keys = [k for k in ("within", "near", "over", "unspecified") if tl.get(k) or k != "unspecified"]
        return Breakdown(items=[BreakdownItem(label_ar=TIMELINESS_LABELS[k]["ar"], label_en=TIMELINESS_LABELS[k]["en"],
                                              value=float(tl[k]), pct=tl.get(f"{k}_pct")) for k in keys],
                         denominator=_cases(kpi))
    if key is K.BUNDLE_BAR:
        return split(m.get("BUNDLE"), classified)
    if key is K.TOP_ROOT_CAUSES_BAR:
        return split(m.get("ROOT_CAUSE_TOP"), classified)
    return None
