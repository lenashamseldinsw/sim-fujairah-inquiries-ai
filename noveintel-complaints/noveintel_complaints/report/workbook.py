"""
The companion workbook — the run's cases, declared and identity-free (R3, R10).

The layout the client accepted (BO ruling C-9): a summary; every case; one sheet per
complaint category; and, after them, the mis-routed contacts, the cases without a
category and the deep-reviewed cases. Column order is declared: the universal columns
the tenant sent, in U-id order, then the derived columns D1–D12 and the audit fields.
No sensitive column exists here to write — identity was excluded at ingest — and the
free text is the redacted text the classifier saw.

Every in-scope case appears in exactly one category sheet (or the unclassified one),
and every mis-routed contact in the mis-routed sheet, so those sheets sum to the cover
total (R2).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..models.columns import COLUMN_BY_NAME
from ..engine.compute import in_scope
from ..engine.parse import Case
from ..engine.wording import CONTACT_TYPE_AR, OUTCOME_LABELS, PROVENANCE, REJECTION_REASON_LABELS
from .labels import PUBLISHED

__all__ = ["write_workbook", "WORKBOOK_DERIVED_COLUMNS"]

_UNIVERSAL_ATTR = {
    "case_id": "case_id", "description": "description", "resolution_text": "resolution_text",
    "case_type": "case_type_raw", "crm_service": "crm_service", "crm_service_group": "crm_service_group",
    "severity": "severity", "channel": "channel", "opened_datetime": "opened", "closed_datetime": "closed",
    "sla_status": "crm_on_time", "status": "status", "department": "department", "owner": "owner",
    "sub_classification_hint": "sub_hint", "escalation_datetime": "escalation",
    "entity": "entity", "accepted_datetime": "accepted", "classified_datetime": "classified_at",
    "first_response_datetime": "first_response", "resolved_datetime": "resolved_at",
    "customer_verdict": "customer_verdict", "reopen_flag": "reopen", "fcr_flag": "fcr",
    "closure_reason": "closure_reason", "satisfaction_score": "satisfaction", "crm_title": "crm_title",
    "updated_datetime": "updated",
}

WORKBOOK_DERIVED_COLUMNS: list[tuple[str, str]] = [
    ("D1", "نوع التواصل الفعلي"),
    ("D2", "نوع الشكوى"),
    ("D3", "سبب التصنيف"),
    ("D4", "وارد في غير مساره"),
    ("D5", "ثقة التصنيف"),
    ("D6", "مصدر التصنيف"),
    ("D7", "السبب الجذري"),
    ("D8", "الحزمة الموضوعية"),
    ("D9", "فئة مستوى الخدمة"),
    ("D10", "نتيجة المعالجة"),
    ("D11", "سبب الرفض"),
    ("D12", "ورد لفظ التكرار في الرد"),
    ("SLA", "أُغلقت ضمن المهلة (محتسبة)"),
    ("OVR", "متأخرة في نهاية الفترة"),
    ("FRC", "نقطة الاحتكاك"),
    ("NTF", "فرصة الإشعار الاستباقي"),
    ("FAQ", "السؤال الشائع ذو الأولوية"),
    ("FAQP", "منشور في الأسئلة المعتمدة"),
    ("REV", "خضعت للمراجعة المعمّقة"),
    ("LOW", "ثقة منخفضة بعد المراجعة"),
    ("DUP", "منسوخة من حالة مطابقة"),
    ("FIX", "التصحيحات الآلية"),
]

_YES, _NO = "نعم", "لا"


def _yn(value: bool | None) -> str:
    return "" if value is None else (_YES if value else _NO)


def _value(case: Case, column: str) -> Any:
    value = getattr(case, _UNIVERSAL_ATTR[column])
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, bool):
        return _yn(value)
    return value


def _derived(case: Case, umbrella_names: dict[str, str], class_names: dict[str, str]) -> list[Any]:
    return [
        CONTACT_TYPE_AR.get(case.contact_type or "", ""),
        case.category or "",
        case.reason or case.evidence or "",
        _yn(case.misrouted),
        round(case.confidence, 3) if case.confidence is not None else "",
        PROVENANCE.get(case.provenance or "", case.provenance or ""),
        case.root_cause or "",
        umbrella_names.get(case.bundle or "", case.bundle or ""),
        class_names.get(case.sla_class or "", "غير محدد"),
        OUTCOME_LABELS.get(case.outcome or "", {}).get("ar", ""),
        REJECTION_REASON_LABELS.get(case.rejection_reason or "", {}).get("ar", case.rejection_reason or ""),
        _yn(case.duplicate_flag),
        _yn(case.on_time),
        _yn(case.overdue) if case.closed is None else "",
        case.friction_id or "",
        case.notification_id or "",
        case.faq_id or "",
        PUBLISHED.get(case.faq_status or "", {}).get("ar", ""),
        _yn(case.deep_reviewed),
        _yn(case.low_confidence),
        case.duplicate_of or "",
        "؛ ".join(case.corrections),
    ]


_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")


def _sheet_title(name: str, taken: set[str]) -> str:
    title = _SHEET_CHARS.sub("", name).strip()[:31] or "—"
    base, n = title, 2
    while title in taken:
        suffix = f" ({n})"
        title = base[: 31 - len(suffix)] + suffix
        n += 1
    taken.add(title)
    return title


def write_workbook(path: Path, cases: list[Case], columns: list[str], metrics: dict[str, Any],
                   umbrella_names: dict[str, str], primary: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    header_fill = PatternFill("solid", fgColor=primary.lstrip("#").upper())
    header_font = Font(bold=True, color="FFFFFF")
    universal = [c for c in columns if c in _UNIVERSAL_ATTR]
    headers = [f"{COLUMN_BY_NAME[c].uid} {COLUMN_BY_NAME[c].label_ar}" for c in universal] + [
        f"{uid} {label}" for uid, label in WORKBOOK_DERIVED_COLUMNS
    ]
    class_names = {c["key"]: c["name_ar"] for c in metrics["SLA_REGISTRY"]["classes"]}

    wb = Workbook()
    summary = wb.active
    summary.title = "ملخص التصنيف"
    summary.sheet_view.rightToLeft = True
    taken = {summary.title}

    def add_sheet(title: str, rows: list[Case]) -> None:
        ws = wb.create_sheet(_sheet_title(title, taken))
        ws.sheet_view.rightToLeft = True
        ws.append(headers)
        for cell in ws[1]:
            cell.fill, cell.font = header_fill, header_font
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        for case in rows:
            ws.append([_value(case, c) for c in universal] + _derived(case, umbrella_names, class_names))
        ws.freeze_panes = "A2"
        for index, _ in enumerate(headers, 1):
            ws.column_dimensions[ws.cell(1, index).column_letter].width = 22

    kpi = metrics["KPI"]
    rows: list[tuple[Any, ...]] = [
        ("المؤشر", "القيمة"),
        ("إجمالي الشكاوى", kpi["total_cases"]),
        ("الشكاوى المغلقة", kpi.get("closed_cases") if kpi.get("closed_cases") is not None else "لم يُزوَّد"),
        ("الشكاوى قيد المعالجة", kpi.get("open_cases") if kpi.get("open_cases") is not None else "لم يُزوَّد"),
        ("نسبة الإغلاق ضمن المهلة % (محتسبة)", kpi.get("on_time_pct")),
        ("نسبة الإغلاق ضمن المهلة % (كما سجّلها النظام)", kpi.get("crm_on_time_pct")),
        ("نسبة الرفض الرسمي %", kpi.get("formal_rejection_rate")),
        ("نسبة القنوات الرقمية %", kpi.get("digital_share_pct")),
        ("تواصل وارد في غير مساره", kpi.get("misrouted")),
        ("حالات خضعت للمراجعة المعمّقة", kpi.get("deep_reviewed")),
        ("حالات بثقة منخفضة بعد المراجعة", kpi.get("low_confidence_after_review")),
        ("", ""),
        ("نوع الشكوى", "العدد"),
    ]
    rows += list(zip(metrics["CATEGORY"]["labels"], metrics["CATEGORY"]["values"]))
    rows += [("", ""), ("نتيجة المعالجة", "العدد")]
    rows += list(zip(metrics["OUTCOME"]["labels"], metrics["OUTCOME"]["values"]))
    if metrics.get("CHANNEL", {}).get("labels"):
        rows += [("", ""), ("قناة التقديم", "العدد")]
        rows += list(zip(metrics["CHANNEL"]["labels"], metrics["CHANNEL"]["values"]))
    prev = metrics.get("PREVENTABLE")
    if prev:
        rows += [("", ""), ("الإشعارات الاستباقية", ""),
                 ("فئات الإشعار المكتشفة", prev.get("opportunities", 0)),
                 ("حالات قابلة للتجنب بالإشعار الاستباقي", prev.get("count", 0))]
    rows += [("", ""), ("مصدر التصنيف", "العدد")]
    rows += list(metrics["CLASSIFICATION_QUALITY"]["provenance"].items())
    for row in rows:
        summary.append(list(row))
    for cell in summary[1]:
        cell.fill, cell.font = header_fill, header_font
    summary.column_dimensions["A"].width = 46
    summary.column_dimensions["B"].width = 18

    add_sheet("جميع الحالات", cases)
    scope = [c for c in cases if in_scope(c)]
    for name in metrics["CATEGORY"]["labels"]:
        members = [c for c in scope if c.category == name]
        if members:
            add_sheet(name, members)
    unlabelled = [c for c in scope if not c.category]
    if unlabelled:
        add_sheet("غير مصنف", unlabelled)
    misrouted = [c for c in cases if c.misrouted]
    if misrouted:
        add_sheet("تواصل وارد في غير مساره", misrouted)
    reviewed = [c for c in cases if c.deep_reviewed]
    if reviewed:
        add_sheet("المراجعة المعمّقة", reviewed)
    wb.save(path)
