"""
Layer 1, second half — ``compute()``: every number the report prints.

Pure: the run's case set ``S`` (frozen labels and the handling labels on every case) in, a dict of
keys out. No model call. The narrative writer receives this and nothing else, and
every figure in its prose must equal a value here (numeric fidelity — hard gate).

**One denominator.** ``S`` is the recorded complaints after artefact rows and
duplicates — the parse log accounts for everything outside it. The handling outcome,
the SLA, the channels and the departments read all of ``S``. The category map
reads the in-scope cases — complaints, incidents and service requests — and the
mis-routed contacts (inquiries, suggestions, praise) are counted beside it, so the
cover total = Σ category table + mis-routed = Σ the workbook's category sheets and its
mis-routed sheet.

The outputs are the BO's (*Differences from the Inquiries Implementation* v1.1 §6):
total · closed/open · mis-routed · on-time closure, from the timestamps over closed
cases, with the CRM's own flag beside it · digital share · top category · actual
contact types · services · SLA bands per class · severity · channels · categories ·
departments · monthly · comparison · classification quality · root causes (with
root-cause extraction) · handling outcome · formal rejection rate · rejection reasons ·
duplicate indicator · SLA compliance by class · satisfaction. The preventable cases and
the FAQ and journey tables are summed from the analysis labels afterwards
(``preventable``).

Labels are canonical Arabic names; ``engine.localize`` renders them in English.
"""
from __future__ import annotations

import re as _re

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable

from ..models.period import Period
from ..models.reference import ComparisonBaseline, PeriodSnapshot, ReferenceLists
from ..models.settings import DigitalChannelDefinition, SlaUnit, TenantSettings
from .parse import Case, ParseLog
from .taxonomy import CategoryIndex
from .text import clean_label, fold_text
from .wording import (
    CONTACT_TYPE_AR,
    CONTACT_TYPES,
    MISROUTED_TYPES,
    OUTCOME_LABELS,
    OUTCOMES,
    PROVENANCE,
    REJECTION_REASON_LABELS,
    UNCLASSIFIED,
    channel_key,
    is_live_chat_or_self_service,
    is_phone_channel,
    is_walk_in_channel,
    month_name,
)

__all__ = [
    "ComputeInputs", "Umbrella", "compute", "pct", "preventable", "snapshot_of", "in_scope",
    "sla_target_label", "comparison_changes", "COMPARED",
]

UNSPECIFIED = "unspecified"  # SLA-class / outcome key for a value the registry or vocabulary does not name

_SEVERITY_RELABEL = {
    "طلب عادي": "طلب روتيني",
    "عادي": "روتيني",
    "طلب عاجل": "طلب حرج",
    "عاجل": "حرج",
}


_ARABIC = _re.compile(r"[\u0600-\u06FF]")

def pct(numerator: float, denominator: float) -> float | None:
    """A percentage to one decimal, rounded half-up — the way the reports print it."""
    if not denominator:
        return None
    value = Decimal(str(numerator * 100 / denominator))
    rounded = float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    if rounded == 100.0 and numerator < denominator:
        # 3,999 of 4,000 is not "100%": keep the second decimal so a short-fall the
        # parse log accounts for is not rounded out of sight.
        return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return rounded


@dataclass
class Umbrella:
    """One umbrella as the run uses it."""

    id: str
    name_ar: str
    name_en: str = ""
    meaning_ar: str = ""
    meaning_en: str = ""
    new: bool = False
    carried: bool = False


@dataclass
class ComputeInputs:
    cases: list[Case]
    settings: TenantSettings
    taxonomy: CategoryIndex
    period: Period
    parse_log: ParseLog
    reference: ReferenceLists
    comparison: ComparisonBaseline | None = None
    comparison_basis: str | None = None
    umbrellas: list[Umbrella] = field(default_factory=list)
    umbrella_set_version: str | None = None
    entity_name_ar: str = ""
    entity_name_en: str = ""


def _dist(counter: Counter, denominator: int, order: Iterable[str] | None = None) -> dict[str, Any]:
    items = (
        [(k, counter.get(k, 0)) for k in order]
        if order is not None
        else counter.most_common()
    )
    return {
        "labels": [k for k, _ in items],
        "values": [v for _, v in items],
        "pct": [pct(v, denominator) for _, v in items],
    }


def in_scope(case: Case) -> bool:
    """Analysed here: everything but the mis-routed contacts (unknown type counts in)."""
    return case.contact_type not in MISROUTED_TYPES


def _digital(channel: str, settings: TenantSettings) -> bool:
    if settings.digital_channels is not None:
        wanted = {fold_text(c) for c in settings.digital_channels}
        return fold_text(channel) in wanted
    if settings.digital_channel_definition is DigitalChannelDefinition.LIVE_CHAT_AND_SELF_SERVICE:
        return is_live_chat_or_self_service(channel)
    return not (is_phone_channel(channel) or is_walk_in_channel(channel))


def sla_target_label(target: float, unit: SlaUnit | str, lang: str) -> str:
    """«24 ساعة» / «5 أيام عمل» / "15 working days"."""
    unit = SlaUnit(unit)
    whole = int(target) if float(target).is_integer() else target
    if lang == "en":
        noun = {"calendar_hours": "hour", "working_hours": "working hour", "working_days": "working day"}[unit.value]
        return f"{whole} {noun}{'s' if whole != 1 else ''}"
    if unit is SlaUnit.WORKING_DAYS:
        if whole == 1:
            return "يوم عمل واحد"
        if whole == 2:
            return "يوما عمل"
        return f"{whole} أيام عمل" if isinstance(whole, int) and whole <= 10 else f"{whole} يوم عمل"
    noun = "ساعة عمل" if unit is SlaUnit.WORKING_HOURS else "ساعة"
    return f"{whole} {noun}"


def compute(inputs: ComputeInputs) -> dict[str, Any]:
    """The engine output — every key the report, the dashboard and the prose read."""
    cases = inputs.cases
    settings = inputs.settings
    tax = inputs.taxonomy
    S = len(cases)
    scope_cases = [c for c in cases if in_scope(c)]
    L_cases = [c for c in scope_cases if c.category]
    L = len(L_cases)
    supplied = set(inputs.parse_log.columns_mapped)
    has = lambda col: col in supplied and col not in inputs.parse_log.columns_present_but_empty  # noqa: E731
    sla_classes = inputs.reference.sla_classes()
    statuses = inputs.reference.status_vocabulary()
    out: dict[str, Any] = {}
    umbrella_by_id = {u.id: u for u in inputs.umbrellas}
    with_roots = settings.root_cause_extraction or any(c.bundle for c in cases)

    # ── Mis-routed contacts and actual contact types ───────────────────────────
    misrouted = [c for c in cases if c.misrouted]
    by_type = Counter(c.contact_type for c in misrouted)
    out["MISROUTED"] = {
        "count": len(misrouted),
        "rate": pct(len(misrouted), S),
        "by_type": {t: by_type.get(t, 0) for t in ("inquiry", "suggestion", "compliment")},
        "by_type_ar": {CONTACT_TYPE_AR[t]: by_type.get(t, 0) for t in ("inquiry", "suggestion", "compliment")},
        "classified": sum(1 for c in cases if c.contact_type),
        "case_ids": sorted(c.case_id for c in misrouted),
        "types_by_id": {c.case_id: c.contact_type for c in misrouted},
    }
    type_counter = Counter(c.contact_type for c in cases if c.contact_type)
    order = [t for t in CONTACT_TYPES if type_counter.get(t)]
    actual = _dist(type_counter, S, order)
    actual["keys"] = actual["labels"]
    actual["labels"] = [CONTACT_TYPE_AR[k] for k in actual["keys"]]
    untyped = S - sum(actual["values"])
    if untyped:
        actual["labels"].append(UNCLASSIFIED["ar"])
        actual["keys"].append("unclassified")
        actual["values"].append(untyped)
        actual["pct"].append(pct(untyped, S))
    out["ACTUAL_TYPE"] = actual

    # ── Complaint categories over the in-scope cases ───────────────────────────
    scope_total = len(scope_cases)
    category_counter = Counter(c.category for c in L_cases)
    category = _dist(category_counter, scope_total)
    unclassified = scope_total - L
    if unclassified > 0:
        category["labels"].append(UNCLASSIFIED["ar"])
        category["values"].append(unclassified)
        category["pct"].append(pct(unclassified, scope_total))
    category["description_ar"] = [tax.describe(n, "ar")[0] for n in category["labels"]]
    category["description_en"] = [tax.describe(n, "en")[0] for n in category["labels"]]
    category["transformability_ar"] = [tax.describe(n, "ar")[1] for n in category["labels"]]
    category["transformability_en"] = [tax.describe(n, "en")[1] for n in category["labels"]]
    category["base"] = scope_total
    out["CATEGORY"] = category

    # ── Recorded services, and the CRM's main service ──────────────────────────
    if has("crm_service"):
        out["SERVICE"] = _dist(Counter((c.crm_service_ar or c.crm_service or "—") for c in cases), S)
        # The English recorded beside the value, else the value itself when it is not
        # Arabic, else none: the engine never translates a tenant name (the catalogue's
        # English, if any, is applied when the report is rendered).
        out["SERVICE"]["labels_en"] = [
            next((c.crm_service_en for c in cases if (c.crm_service_ar or c.crm_service) == label and c.crm_service_en),
                 None if _ARABIC.search(label) else label)
            for label in out["SERVICE"]["labels"]
        ]
    if has("crm_service_group"):
        out["CRM_MAIN_SERVICE"] = _dist(Counter(c.crm_service_group or "—" for c in cases), S)

    # ── Channels and the digital share ─────────────────────────────────────────
    has_channel = has("channel")
    channel_counter = Counter(c.channel or "—" for c in cases) if has_channel else Counter()
    channel = _dist(channel_counter, S)
    channel["digital"] = [_digital(label, settings) for label in channel["labels"]]
    channel["keys"] = [channel_key(label) for label in channel["labels"]]
    digital = sum(v for v, d in zip(channel["values"], channel["digital"]) if d)
    channel["digital_cases"] = digital
    out["CHANNEL"] = channel

    # ── Monthly ────────────────────────────────────────────────────────────────
    month_counter = Counter((c.opened.year, c.opened.month) for c in cases if c.opened)
    months = sorted(month_counter)
    monthly_values = [month_counter[m] for m in months]
    out["MONTHLY"] = {
        "months": [f"{y}-{m:02d}" for y, m in months],
        "labels": [month_name(m, "ar") for _, m in months],
        "labels_en": [month_name(m, "en") for _, m in months],
        "values": monthly_values,
        "pct": [pct(v, S) for v in monthly_values],
        "delta_pct": [None] + [
            pct(monthly_values[i] - monthly_values[i - 1], monthly_values[i - 1])
            for i in range(1, len(monthly_values))
        ],
        "undated": S - sum(monthly_values),
    }

    # ── Severity ───────────────────────────────────────────────────────────────
    has_severity = has("severity")
    if has_severity:
        out["SEVERITY"] = _dist(Counter(_SEVERITY_RELABEL.get(c.severity, c.severity) or "—" for c in cases), S)

    # ── Closed and open ────────────────────────────────────────────────────────
    has_closed = has("closed_datetime")
    closed_cases = [c for c in cases if c.is_closed]
    closed = len(closed_cases)
    out["CLOSED"] = {
        "available": has_closed,
        "closed_cases": closed,
        "open_cases": S - closed,
        "closure_rate": pct(closed, S) if has_closed else None,
        "open_pct": pct(S - closed, S) if has_closed else None,
    }

    # ── Handling outcome — exclusive, summing to S ─────────────────────────────
    has_status = has("status") and bool(statuses.approved or statuses.rejected or statuses.completed)
    outcome_counter = Counter(c.outcome or UNSPECIFIED for c in cases)
    outcome_keys = [k for k in OUTCOMES if k != UNSPECIFIED or outcome_counter.get(k)]
    out["OUTCOME"] = {
        "available": has_status,
        "keys": outcome_keys,
        "labels": [OUTCOME_LABELS[k]["ar"] for k in outcome_keys],
        "values": [outcome_counter.get(k, 0) for k in outcome_keys],
        "pct": [pct(outcome_counter.get(k, 0), S) for k in outcome_keys],
    }

    # ── Formal rejection rate — the status, open or not ────────────────────────
    rejected = [c for c in cases if c.status_rejected]
    duplicate_category = [c for c in cases if tax.rejection_reason(c.category) == "duplicate"]
    out["REJECTION"] = {
        "available": has_status,
        "rejected": len(rejected),
        "rate": pct(len(rejected), S) if has_status else None,
        "not_rejected_pct": pct(S - len(rejected), S) if has_status else None,
        "rejected_open": sum(1 for c in rejected if not c.is_closed),
        "rejected_closed": sum(1 for c in rejected if c.is_closed),
        "duplicate_category": len(duplicate_category),
        "duplicate_category_pct": pct(len(duplicate_category), S),
    }

    # ── Rejection reasons ──────────────────────────────────────────────────────
    reason_counter = Counter(c.rejection_reason for c in rejected if c.rejection_reason)
    reason_keys = [k for k in REJECTION_REASON_LABELS if reason_counter.get(k)] + [
        k for k in reason_counter if k not in REJECTION_REASON_LABELS
    ]
    out["REJECTION_REASONS"] = {
        "keys": reason_keys,
        "labels": [REJECTION_REASON_LABELS.get(k, {"ar": k})["ar"] for k in reason_keys],
        "values": [reason_counter[k] for k in reason_keys],
        "pct_of_rejected": [pct(reason_counter[k], len(rejected)) for k in reason_keys],
        "total": len(rejected),
    }

    # ── Duplicate indicator ────────────────────────────────────────────────────
    keyword = [c for c in cases if c.duplicate_flag]
    out["DUPLICATES"] = {
        "category_count": len(duplicate_category),
        "category_pct": pct(len(duplicate_category), S),
        "keyword_count": len(keyword),
        "keyword_pct": pct(len(keyword), S),
        "both": sum(1 for c in keyword if tax.rejection_reason(c.category) == "duplicate"),
        "keywords": list(settings.duplicate_keywords),
    }

    # ── Timeliness against the SLA registry ────────────────────────────────────
    out.update(_timeliness(cases, sla_classes, has_severity, has_closed, has("sla_status")))

    # ── Acknowledgement ────────────────────────────────────────────────────────
    if has("accepted_datetime") and settings.acknowledgement_target_hours:
        acknowledged = [c for c in cases if c.opened and c.accepted]
        within = sum(
            1 for c in acknowledged
            if (c.accepted - c.opened).total_seconds() <= settings.acknowledgement_target_hours * 3600
        )
        out["ACKNOWLEDGEMENT"] = {
            "available": bool(acknowledged),
            "target_hours": settings.acknowledgement_target_hours,
            "measured": len(acknowledged),
            "within": within,
            "within_pct": pct(within, len(acknowledged)),
        }
    else:
        out["ACKNOWLEDGEMENT"] = {"available": False, "target_hours": settings.acknowledgement_target_hours}

    # ── Satisfaction ───────────────────────────────────────────────────────────
    result, target = settings.satisfaction_result_pct, settings.satisfaction_target_pct
    out["SATISFACTION"] = {
        "measured": result is not None,
        "result_pct": result,
        "target_pct": target,
        "met": (result >= target) if result is not None and target is not None else None,
    }

    # ── Departments ────────────────────────────────────────────────────────────
    if has("department"):
        dept = _dist(Counter(c.department or "—" for c in cases), S)
        dept["dominant_category"] = {}
        for name in dept["labels"]:
            members = Counter(c.category for c in cases if (c.department or "—") == name and c.category)
            dept["dominant_category"][name] = _top(members)
        out["DEPARTMENT"] = dept

    # ── Root causes and umbrellas (root-cause extraction) ──────────────────────
    if with_roots:
        out.update(_root_causes(L_cases, inputs.umbrellas, inputs.umbrella_set_version, category, settings, L))

    # ── Late share per category (where the SLA misses concentrate) ─────────────
    if out["TIMELINESS"]["available"]:
        ranked = []
        for name in category["labels"]:
            members = [c for c in L_cases if c.category == name and c.on_time is not None]
            if len(members) >= 5:
                late = sum(1 for c in members if c.on_time is False)
                ranked.append((name, pct(late, len(members)), late))
        ranked.sort(key=lambda x: -(x[1] or 0))
        out["LATE_BY_CATEGORY"] = {
            "labels": [r[0] for r in ranked], "pct": [r[1] for r in ranked], "counts": [r[2] for r in ranked],
        }

    # ── Events ─────────────────────────────────────────────────────────────────
    out["EVENTS"] = _events(L_cases, umbrella_by_id, settings, with_roots)

    # ── Classification quality ─────────────────────────────────────────────────
    prov = Counter(c.provenance for c in cases if c.provenance)
    prov_items = prov.most_common()
    confidences = [c.confidence for c in cases if c.confidence is not None]
    low = [c for c in cases if c.low_confidence]
    out["CLASSIFICATION_QUALITY"] = {
        "provenance": {PROVENANCE.get(k, k): v for k, v in prov_items},
        "provenance_keys": [k for k, _ in prov_items],
        "provenance_pct": [pct(v, S) for _, v in prov_items],
        "mean_confidence": round(sum(confidences) / len(confidences), 3) if confidences else None,
        "pct_ge_threshold": pct(sum(1 for x in confidences if x >= settings.llm_threshold), len(confidences)) if confidences else None,
        "llm_threshold": settings.llm_threshold,
        "review_threshold": settings.review_threshold,
        "deep_reviewed": sum(1 for c in cases if c.deep_reviewed),
        "duplicates_reused": sum(1 for c in cases if c.duplicate_of),
        "low_confidence": len(low),
        "taxonomy": tax.label,
        "umbrella_set_version": inputs.umbrella_set_version,
        "unclassified": unclassified,
    }

    # ── Agents (agent-level reporting) ─────────────────────────────────────────
    if settings.agent_level_reporting and has("owner"):
        import re

        queue_re = re.compile(settings.queue_owner_pattern, re.IGNORECASE)
        people = defaultdict(list)
        for c in cases:
            if c.owner and not queue_re.search(c.owner):
                people[c.owner].append(c)
        out["AGENT"] = [
            {
                "owner": owner,
                "count": len(members),
                "pct": pct(len(members), S),
                "on_time_pct": pct(sum(1 for c in members if c.on_time), sum(1 for c in members if c.on_time is not None)),
            }
            for owner, members in sorted(people.items())
        ]

    # ── KPI ────────────────────────────────────────────────────────────────────
    top = next(((k, v) for k, v in category_counter.most_common() if k), None)
    timeliness = out["TIMELINESS"]
    out["KPI"] = {
        "total_cases": S,
        "in_scope_cases": scope_total,
        "classified": L,
        "classified_pct": pct(L, scope_total),
        "misrouted": len(misrouted),
        "misrouted_rate": out["MISROUTED"]["rate"],
        "closed_cases": closed if has_closed else None,
        "open_cases": (S - closed) if has_closed else None,
        "closure_rate": out["CLOSED"]["closure_rate"],
        "on_time_pct": timeliness["on_time_pct"],
        "crm_on_time_pct": timeliness["crm_flag"]["on_time_pct"],
        "formal_rejection_rate": out["REJECTION"]["rate"],
        "rejected": len(rejected) if has_status else None,
        "not_rejected_pct": out["REJECTION"]["not_rejected_pct"],
        "digital_share_pct": pct(digital, S) if has_channel else None,
        "digital_cases": digital if has_channel else None,
        "top_category": {"name": top[0], "count": top[1], "pct": pct(top[1], scope_total)} if top else None,
        "categories": len([k for k in category_counter if k]),
        "bundles": len(inputs.umbrellas) if with_roots else None,
        "report_period": inputs.period.label_ar,
        "report_period_en": inputs.period.label_en,
        "period_date_range": f"{inputs.period.start:%d/%m/%Y} – {inputs.period.end:%d/%m/%Y}",
        "granularity": inputs.period.granularity.value,
        "source_system": settings.source_system,
        "deep_reviewed": out["CLASSIFICATION_QUALITY"]["deep_reviewed"],
        "low_confidence_after_review": len(low),
        "entity": inputs.entity_name_ar,
        "entity_en": inputs.entity_name_en,
    }

    # ── The registry and calendar this run used (stamped in the methodology) ───
    out["SLA_REGISTRY"] = {
        "framework": settings.timeliness_framework.value,
        "classes": [
            {
                "key": c.key, "name_ar": c.name_ar, "name_en": c.name_en or c.key,
                "severity_values": list(c.severity_values), "target": c.target, "unit": c.unit.value,
                "target_ar": sla_target_label(c.target, c.unit, "ar"),
                "target_en": sla_target_label(c.target, c.unit, "en"),
                "kpi_target_pct": c.kpi_target_pct,
            }
            for c in sla_classes
        ],
        "working_calendar": settings.working_calendar.label(),
        "public_holidays": len(settings.working_calendar.holidays),
        "acknowledgement_target_hours": settings.acknowledgement_target_hours,
        "duplicate_keywords": list(settings.duplicate_keywords),
        "status_vocabulary": statuses.model_dump(),
    }

    # ── Comparison (against the baseline sent) ─────────────────────────────────
    snap = snapshot_of(out, inputs.period)
    if inputs.comparison is not None:
        out["COMPARISON"] = _comparison(inputs.comparison, inputs.comparison_basis, snap)

    out["PARSE_LOG"] = inputs.parse_log.as_dict()
    out["METRIC_GAPS"], out["DATA_NOTES"] = _gaps(inputs, out, has)
    out["DATA_GAPS"] = _data_gaps(inputs.parse_log, settings)
    out["_SNAPSHOT"] = snap.model_dump()
    return out


# ── Timeliness ───────────────────────────────────────────────────────────────


def _timeliness(cases: list[Case], sla_classes: list, has_severity: bool, has_closed: bool,
                has_flag: bool) -> dict[str, Any]:
    """On-time closure (overall and per class), the SLA bands per class, SLA compliance by
    class, and the CRM flag as a separate figure over the same closed cases (the BO's
    CRM-flag ruling)."""
    available = has_severity and has_closed and bool(sla_classes)
    closed = [c for c in cases if c.is_closed]
    measured = [c for c in closed if c.on_time is not None]
    on_time = sum(1 for c in measured if c.on_time)
    open_cases = [c for c in cases if not c.is_closed]

    flagged = [c for c in closed if c.crm_on_time is not None]
    flag_on_time = sum(1 for c in flagged if c.crm_on_time)
    flag_vs_computed = {
        "flagged_on_time_computed_late": sum(1 for c in flagged if c.crm_on_time and c.on_time is False),
        "flagged_late_computed_on_time": sum(1 for c in flagged if c.crm_on_time is False and c.on_time),
    }

    classes = []
    keys = [c.key for c in sla_classes]
    present = Counter(c.sla_class for c in cases)
    if present.get(UNSPECIFIED):
        keys.append(UNSPECIFIED)
    by_key = {c.key: c for c in sla_classes}
    for key in keys:
        members = [c for c in cases if c.sla_class == key]
        cls = by_key.get(key)
        member_closed = [c for c in members if c.is_closed]
        member_measured = [c for c in member_closed if c.on_time is not None]
        member_on_time = sum(1 for c in member_measured if c.on_time)
        compliance = pct(member_on_time, len(member_measured))
        classes.append({
            "key": key,
            "name_ar": cls.name_ar if cls else "غير محدد",
            "name_en": (cls.name_en or cls.key) if cls else "Unspecified",
            "target_ar": sla_target_label(cls.target, cls.unit, "ar") if cls else "—",
            "target_en": sla_target_label(cls.target, cls.unit, "en") if cls else "—",
            "kpi_target_pct": cls.kpi_target_pct if cls else None,
            "cases": len(members),
            "closed": len(member_closed),
            "on_time": member_on_time,
            "late": len(member_measured) - member_on_time,
            "open": len(members) - len(member_closed),
            "overdue": sum(1 for c in members if c.overdue),
            "compliance_pct": compliance,
            "met": (compliance >= cls.kpi_target_pct) if cls and compliance is not None else None,
        })
    shown = [c for c in classes if c["cases"]]
    return {
        "TIMELINESS": {
            "available": available,
            "closed": len(closed),
            "measured": len(measured),
            "on_time": on_time,
            "late": len(measured) - on_time,
            "on_time_pct": pct(on_time, len(measured)) if available else None,
            "late_pct": pct(len(measured) - on_time, len(measured)) if available else None,
            "open": len(open_cases),
            "overdue": sum(1 for c in open_cases if c.overdue),
            "unspecified_class": present.get(UNSPECIFIED, 0),
            "basis": "closed cases, timestamps against the SLA registry",
            "crm_flag": {
                "available": has_flag and bool(flagged),
                "flagged": len(flagged),
                "on_time": flag_on_time,
                # Over the closed cases, like on-time closure: a closed case the CRM left unflagged
                # is not counted on time (Lena's ruling, 2026-11-16).
                "on_time_pct": pct(flag_on_time, len(closed)) if has_flag and flagged else None,
                "closed": len(closed),
                **flag_vs_computed,
            },
        },
        "SLA_BY_CLASS": classes,
        "SLA_BANDS": {
            "classes": [c["name_ar"] for c in shown],
            "keys": [c["key"] for c in shown],
            "on_time": [c["on_time"] for c in shown],
            "late": [c["late"] for c in shown],
            "open": [c["open"] for c in shown],
        },
    }


# ── Root causes (root-cause extraction) ────────────────────────────────────────


def _root_causes(L_cases, umbrellas, set_version, category, settings, L) -> dict[str, Any]:
    out: dict[str, Any] = {}
    bundle_counter = Counter(c.bundle for c in L_cases if c.bundle)
    ordered = sorted(umbrellas, key=lambda u: -bundle_counter.get(u.id, 0))
    out["BUNDLE"] = {
        "ids": [u.id for u in ordered],
        "labels": [u.name_ar for u in ordered],
        "values": [bundle_counter.get(u.id, 0) for u in ordered],
        "pct": [pct(bundle_counter.get(u.id, 0), L) for u in ordered],
        "new": [u.new for u in ordered],
        "set_version": set_version,
    }
    rc_counter = Counter(clean_label(c.root_cause) for c in L_cases if c.root_cause)
    top = rc_counter.most_common(settings.top_root_causes)
    per_bundle = {}
    for u in ordered:
        inner = Counter(clean_label(c.root_cause) for c in L_cases if c.bundle == u.id and c.root_cause)
        per_bundle[u.name_ar] = {
            "labels": [k for k, _ in inner.most_common(settings.root_causes_per_bundle)],
            "values": [v for _, v in inner.most_common(settings.root_causes_per_bundle)],
        }
    out["ROOT_CAUSE_TOP"] = {
        "labels": [k for k, _ in top],
        "values": [v for _, v in top],
        "distinct": len(rc_counter),
        "per_bundle": per_bundle,
    }
    matrix: dict[str, dict[str, int]] = {}
    row_pct: dict[str, dict[str, float | None]] = {}
    for name in category["labels"]:
        if name == UNCLASSIFIED["ar"]:
            continue
        members = [c for c in L_cases if c.category == name]
        counts = Counter(c.bundle for c in members if c.bundle)
        matrix[name] = {u.name_ar: counts.get(u.id, 0) for u in ordered}
        row_pct[name] = {u.name_ar: pct(counts.get(u.id, 0), len(members)) for u in ordered}
    out["BUNDLE_BY_CATEGORY"] = {"counts": matrix, "row_pct": row_pct}
    ranked = []
    for u in ordered:
        members = [c for c in L_cases if c.bundle == u.id and c.on_time is not None]
        if members:
            late = sum(1 for c in members if c.on_time is False)
            ranked.append((u.name_ar, pct(late, len(members)), late))
    ranked.sort(key=lambda x: -(x[1] or 0))
    out["LATE_BY_BUNDLE"] = {"labels": [r[0] for r in ranked], "pct": [r[1] for r in ranked],
                             "counts": [r[2] for r in ranked]}
    out["CATEGORY_FOCUS"] = _category_focus(L_cases, category, ordered, settings)
    return out


def _category_focus(L_cases, category, ordered_umbrellas, settings):
    focus = []
    names = [s for s in category["labels"] if s != UNCLASSIFIED["ar"]][: settings.focus_categories_count]
    L = len(L_cases)
    labels = {u.id: u.name_ar for u in ordered_umbrellas}
    for name in names:
        members = [c for c in L_cases if c.category == name]
        n = len(members)
        months = Counter((c.opened.year, c.opened.month) for c in members if c.opened)
        ordered_months = sorted(months)
        peak = max(ordered_months, key=lambda m: months[m]) if ordered_months else None
        bundles = Counter(c.bundle for c in members if c.bundle).most_common(5)
        measured = [c for c in members if c.on_time is not None]
        focus.append({
            "category": name,
            "count": n,
            "share_pct": pct(n, L),
            "months": {month_name(m, "ar"): months[(y, m)] for y, m in ordered_months},
            "months_en": {month_name(m, "en"): months[(y, m)] for y, m in ordered_months},
            "peak_month": month_name(peak[1], "ar") if peak else None,
            "peak_month_en": month_name(peak[1], "en") if peak else None,
            "on_time_pct": pct(sum(1 for c in measured if c.on_time), len(measured)),
            "bundles": {
                "labels": [labels.get(k, k) for k, _ in bundles],
                "values": [v for _, v in bundles],
                "pct": [pct(v, n) for _, v in bundles],
            },
        })
    return focus


def _top(counter: Counter) -> str:
    return counter.most_common(1)[0][0] if counter else ""


# ── Preventable cases — summed from the analysis labels ────────────────────────


def preventable(cases: list[Case], notifications: list[dict[str, Any]]) -> dict[str, Any]:
    """The preventable cases — the distinct cases a proactive notification would have prevented: the cases
    carrying a notification label, counted once (the BO's preventable-count ruling, closed 2026-11-11). The model
    assigned case groups to opportunities; this counts."""
    S = len(cases)
    labelled = [c for c in cases if c.notification_id]
    per = Counter(c.notification_id for c in labelled)
    return {
        "count": len(labelled),
        "pct": pct(len(labelled), S),
        "opportunities": len([n for n in notifications if per.get(n.get("id"))]),
        "by_opportunity": {k: per[k] for k in sorted(per)},
    }


def _events(L_cases, umbrellas, settings: TenantSettings, with_roots: bool) -> list[dict[str, Any]]:
    clusters: dict[str, Counter] = defaultdict(Counter)
    for c in L_cases:
        if not c.opened:
            continue
        key = (umbrellas[c.bundle].name_ar if c.bundle in umbrellas else c.bundle) if with_roots and c.bundle else c.category
        if key:
            clusters[key][(c.opened.year, c.opened.month)] += 1
    theta = settings.event_threshold_pct / 100
    events = []
    for cluster, counts in clusters.items():
        months = sorted(counts)
        for prev, cur in zip(months, months[1:]):
            before, after = counts[prev], counts[cur]
            if after >= (1 + theta) * before and after >= settings.event_min_cases:
                events.append({
                    "cluster": cluster,
                    "month": month_name(cur[1], "ar"),
                    "month_en": month_name(cur[1], "en"),
                    "from": before,
                    "to": after,
                    "delta_pct": pct(after - before, before) if before else None,
                })
    events.sort(key=lambda e: -(e["to"] - e["from"]))
    return events[:8]


# ── Snapshot and comparison ────────────────────────────────────────────────────


def snapshot_of(out: dict[str, Any], period: Period) -> PeriodSnapshot:
    kpi = out.get("KPI", {})
    channel = out.get("CHANNEL", {})
    bundle = out.get("BUNDLE", {})
    category = out.get("CATEGORY", {})
    outcome = out.get("OUTCOME", {})
    return PeriodSnapshot(
        label_ar=period.label_ar,
        label_en=period.label_en,
        total_cases=kpi.get("total_cases", 0),
        closed_cases=kpi.get("closed_cases"),
        on_time_pct=kpi.get("on_time_pct"),
        digital_share_pct=kpi.get("digital_share_pct"),
        formal_rejection_rate=kpi.get("formal_rejection_rate"),
        misrouted_rate=kpi.get("misrouted_rate"),
        preventable_cases=(out.get("PREVENTABLE") or {}).get("count"),
        channel_pct=dict(zip(channel.get("labels", []), channel.get("pct", []))),
        category_counts=dict(zip(category.get("labels", []), category.get("values", []))),
        outcome_counts=dict(zip(outcome.get("keys", []), outcome.get("values", []))),
        bundle_counts=dict(zip(bundle.get("labels", []), bundle.get("values", []))),
    )


#: The figures a comparison measures, in order — those both periods measured.
COMPARED: tuple[str, ...] = ("total_cases", "on_time_pct", "digital_share_pct", "formal_rejection_rate", "misrouted_rate")


def _round1(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def comparison_changes(current: PeriodSnapshot, baseline: PeriodSnapshot) -> dict[str, dict[str, Any]]:
    """Each compared figure: ``{current, baseline, change, change_pct}``.

    A figure either period did not measure is left out, never compared with nothing.
    ``change`` is the difference (complaints, or percentage points for a ``_pct`` or rate
    figure); ``change_pct`` is the change relative to the baseline, null when the
    baseline is zero. Both are computed here, so no writer works one out.
    """
    out: dict[str, dict[str, Any]] = {}
    for key in COMPARED:
        now, before = getattr(current, key, None), getattr(baseline, key, None)
        if now is None or before is None:
            continue
        change = int(now) - int(before) if key == "total_cases" else _round1(float(now) - float(before))
        out[key] = {"current": now, "baseline": before, "change": change,
                    "change_pct": pct(float(now) - float(before), float(before)) if before else None}
    return out


def _comparison(baseline: ComparisonBaseline, basis: str | None, current: PeriodSnapshot) -> dict[str, Any]:
    channels = [
        {"label": label, "baseline_pct": baseline.channel_pct.get(label), "current_pct": current.channel_pct.get(label)}
        for label in dict.fromkeys([*current.channel_pct, *baseline.channel_pct])
    ]
    categories = [
        {"label": label, "baseline": baseline.category_counts.get(label, 0), "current": current.category_counts.get(label, 0)}
        for label in dict.fromkeys([*current.category_counts, *baseline.category_counts])
    ]
    return {
        "basis": basis,
        "label": baseline.label_ar,
        "label_en": baseline.label_en or baseline.label_ar,
        "changes": comparison_changes(current, baseline),
        "channels": channels,
        "categories": categories,
    }


# ── Metric gaps and data notes ───────────────────────────────────────────────

_GAP_TEXT = {
    "severity": (
        "تفعيل حقل شدة الطلب في التصدير لتحديد فئة مستوى الخدمة لكل شكوى وقياس الالتزام بالمهلة.",
        "Enable the severity field in the export to assign each complaint its SLA class and measure timeliness.",
    ),
    "status": (
        "تفعيل حقل حالة الطلب في التصدير لقياس نتائج المعالجة ونسبة الرفض الرسمي.",
        "Enable the status field in the export to measure handling outcomes and the formal rejection rate.",
    ),
    "closed_datetime": (
        "تفعيل حقل تاريخ إغلاق الطلب في التصدير لقياس الإغلاق والالتزام بالمهلة.",
        "Enable the closure date in the export to measure closure and timeliness.",
    ),
    "channel": (
        "تفعيل حقل قناة تقديم الخدمة في التصدير لقياس حصة القنوات الرقمية.",
        "Enable the channel field in the export to measure the digital-channel share.",
    ),
    "satisfaction": (
        "تزويد نتيجة استبيان رضا المتعاملين بعد المعالجة لقياس مؤشر الرضا مقابل المستهدف.",
        "Supply the post-resolution satisfaction survey result to measure satisfaction against its target.",
    ),
    "acknowledgement": (
        "تفعيل حقل تاريخ القبول في التصدير لقياس الالتزام بزمن الإقرار باستلام الشكوى.",
        "Enable the accepted date-time in the export to measure the acknowledgement time.",
    ),
    "escalation": (
        "تفعيل حقل التصعيد في التصدير لمتابعة تصعيد الشكاوى المتأخرة؛ يُكتفى حالياً بعدد الحالات المتأخرة.",
        "Enable an escalation field in the export to track escalated overdue complaints; overdue counts only for now.",
    ),
}


def _data_gaps(log: ParseLog, settings: TenantSettings) -> list[dict[str, Any]]:
    """The tables (or whole sections) an optional column left with nothing to show."""
    from ..models.columns import COLUMNS
    from .gaps import missing_columns, structural_gaps

    optional = [c.name for c in COLUMNS if not c.required]
    absent, empty = missing_columns(log.columns_mapped, log.columns_present_but_empty, optional)
    return [g.as_dict() for g in structural_gaps(absent, empty, owners=bool(settings.agent_level_reporting))]


def _gaps(inputs: ComputeInputs, out: dict[str, Any], has) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    metric: list[dict[str, str]] = []

    def gap(key: str) -> None:
        metric.append({"key": key, "ar": _GAP_TEXT[key][0], "en": _GAP_TEXT[key][1]})

    if not has("severity"):
        gap("severity")
    if not has("status"):
        gap("status")
    if not has("closed_datetime"):
        gap("closed_datetime")
    if not has("channel"):
        gap("channel")
    if not out["SATISFACTION"]["measured"]:
        gap("satisfaction")
    if not out["ACKNOWLEDGEMENT"]["available"]:
        gap("acknowledgement")
    if not has("escalation_datetime"):
        gap("escalation")
    notes: list[dict[str, str]] = []
    from ..models.columns import COLUMN_BY_NAME

    for column in inputs.parse_log.columns_present_but_empty:
        spec = COLUMN_BY_NAME[column]
        notes.append({
            "column": column,
            "ar": f"حقل «{spec.label_ar}» موجود في التصدير لكنه فارغ في جميع الحالات (لم يُزوَّد).",
            "en": f"The '{spec.label_en}' column is present in the export but empty on every case (not provided).",
        })
    timeliness = out["TIMELINESS"]
    if timeliness["unspecified_class"]:
        n = timeliness["unspecified_class"]
        notes.append({
            "column": "severity",
            "ar": f"{n} حالة بشدة طلب لا تقابل أي فئة في سجل مستويات الخدمة، فصُنِّفت «غير محدد».",
            "en": f"{n} case(s) carry a severity no SLA class lists, so they are reported as 'unspecified'.",
        })
    flag = timeliness["crm_flag"]
    if flag["available"] and flag["flagged_on_time_computed_late"]:
        n = flag["flagged_on_time_computed_late"]
        notes.append({
            "column": "sla_status",
            "ar": f"سجّل النظام {n} حالة «ضمن الوقت المحدد» بينما تُظهر تواريخ الإنشاء والإغلاق تجاوزها مهلة فئتها.",
            "en": f"The CRM flags {n} case(s) as on time that the opening and closure timestamps show past their class target.",
        })
    if not inputs.settings.working_calendar.holidays and any(
        c.unit.value != "calendar_hours" for c in inputs.reference.sla_classes()
    ):
        notes.append({
            "column": "public_holidays",
            "ar": "لم تُزوَّد قائمة العطل الرسمية؛ احتُسبت أيام العمل على أساس أيام الأسبوع وحدها.",
            "en": "No public-holiday list was supplied; working days were counted on the working week alone.",
        })
    return metric, notes
