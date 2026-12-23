"""
The universal columns: what one case can carry, under one name each.

The Domain Definition Sheet §3 reconciles the real CRM exports onto the universal
columns; the complaints export is the same file family, so the mapping is the
Inquiries one. What differs is which columns are required and how they are used (BO,
*Differences from the Inquiries Implementation* v1.1 §3). This module is that table
as code. Each column has one canonical
snake_case name (the name in this API's contract), its Arabic and English
labels, and the header spellings it is recognised under.

**Mapping is the platform's job; recognising is ours.** In production the
NoveIntelligence data home maps a tenant's headers onto these names before a request
is sent, so a record normally arrives keyed by the canonical names. The aliases exist
so a record keyed by a known export header — «رقم الطلب», ``Case Number`` — still
lands, and so the Streamlit-era field names (``case_number``, ``case_details``) keep
working. Matching is by *folded* header (``engine.text.fold_header``): «الإداره
العامة», «الإدارة_العامة» and «الادارة العامه» are one column. That is
the Platformisation requirement on headers — normalisation, not a spelling list.

**Four kinds of key a record can carry:**

* a universal column (plus two captured-but-unused columns);
* a frozen label — classification an earlier run already settled and
  the platform stored, which the run must not overwrite. The handling labels are rules over the
  columns and are recomputed on every run, never frozen;
* a sensitive column — customer identity. Recognised so it can be *excluded at
  ingest* (BR-34/35; identity never leaves ingest): its values are used once, to redact the free text of the
  same row, and then dropped. They never reach a model, a sheet or a log;
* anything else — passed through, recorded in the parse log as unmapped, and never
  read by a section (header normalisation).

``(Do Not Modify) …`` system columns from Dynamics-style exports are dropped and
counted.

Pure: no pydantic, no pandas. The contract models and the parser both read it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from ..engine.text import fold_header

__all__ = [
    "ColumnKind",
    "ColumnSpec",
    "COLUMNS",
    "LABEL_COLUMNS",
    "SENSITIVE_COLUMNS",
    "REQUIRED_COLUMNS",
    "COLUMN_BY_NAME",
    "resolve_header",
    "is_system_column",
    "HeaderMatch",
]


class ColumnKind(StrEnum):
    """What a column holds, which decides how the parser reads it."""

    TEXT = "text"
    LONG_TEXT = "long_text"
    DATETIME = "datetime"
    FLAG = "flag"
    NUMBER = "number"


@dataclass(frozen=True)
class ColumnSpec:
    """One universal (or label, or sensitive) column."""

    name: str
    label_ar: str
    label_en: str
    kind: ColumnKind = ColumnKind.TEXT
    required: bool = False
    aliases: tuple[str, ...] = ()
    role: str = ""
    folded: frozenset[str] = field(default=frozenset(), compare=False)

    def all_spellings(self) -> tuple[str, ...]:
        return (self.name, self.label_ar, self.label_en, *self.aliases)


def _spec(name: str, label_ar: str, label_en: str, **kwargs) -> ColumnSpec:
    spec = ColumnSpec(name, label_ar, label_en, **kwargs)
    folded = frozenset(fold_header(s) for s in spec.all_spellings() if s)
    return ColumnSpec(**{**spec.__dict__, "folded": folded})


_T, _L, _D, _F, _N = (
    ColumnKind.TEXT,
    ColumnKind.LONG_TEXT,
    ColumnKind.DATETIME,
    ColumnKind.FLAG,
    ColumnKind.NUMBER,
)

# ── Universal columns (Definition Sheet §3) ───────────────────────────────────
COLUMNS: tuple[ColumnSpec, ...] = (
    _spec(
        "case_id", "رقم الطلب", "Case ID", required=True,
        aliases=("Case Number", "case_number", "رقم الحالة"),
        role="Dedup key; evidence ids. A row without one is an export artefact: dropped and counted.",
    ),
    _spec(
        "description", "تفاصيل الطلب", "Description", kind=_L, required=True,
        aliases=("case_details", "وصف الحالة"),
        role="What the customer complained about. Classification input H; redacted before any model sees it.",
    ),
    _spec(
        "resolution_text", "الحل", "Resolution", kind=_L, required=True,
        aliases=("Resolution Response", "resolution", "رد المعالجة"),
        role="What the entity did. Classification input I — outranks the description. Also the "
        "source of the duplicate marker and the rejection-reason keywords.",
    ),
    _spec(
        "case_type", "نوع المكالمة", "Recorded type",
        aliases=("Case Type", "contact_type", "نوع الحالة"),
        role="The CRM's own type label. Read only to confirm the scope: recorded complaints (the scope is fixed).",
    ),
    _spec(
        "crm_service", "الخدمة", "Recorded service",
        aliases=("Service Name", "service"),
        role="The CRM's service tag. The service distribution and the gap table key on it. "
             "Optional: without it the service distribution is not drawn and the category rules lean on the text.",
    ),
    _spec(
        "crm_service_group", "الخدمة الرئيسية", "Recorded main service",
        aliases=("Service Category", "main_service"),
        role="The CRM's service grouping. Classifier context and the main-service chart.",
    ),
    _spec(
        "severity", "شدة الطلب", "Severity",
        aliases=("Priority", "شدة الشكوى"),
        role="Severity distribution, and the SLA class through the deadline registry.",
    ),
    _spec(
        "channel", "قناة تقديم الخدمة", "Channel",
        aliases=("Case Channel", "service_channel", "قناه تقديم الخدمة", "القناة"),
        role="Channel mix and the digital-channel share.",
    ),
    _spec(
        "opened_datetime", "تاريخ الإنشاء", "Opened date-time", kind=_D, required=True,
        aliases=("Date Opened", "date_opened", "Created On"),
        role="Period anchor and the monthly distribution.",
    ),
    _spec(
        "closed_datetime", "تاريخ إغلاق الطلب", "Closed date-time", kind=_D,
        aliases=("date_closed", "تاريخ الإغلاق", "Date Closed"),
        role="Closed-cases count and the on-time computation. Blank means open.",
    ),
    _spec(
        "sla_status", "إغلاق الطلب خلال الوقت المحدد", "SLA status",
        aliases=("SLA Color", "sla_compliance", "سلا امتثال", "SLA Status"),
        role="The CRM's own on-time flag. Shown beside the computed on-time rate, never "
        "instead of it (the BO's CRM-flag ruling, re-ruled 2026-11-11).",
    ),
    _spec(
        "status", "الحالة", "Status",
        aliases=("Status", "الحالة SLA", "Case Status"),
        role="The handling outcome through the status vocabulary and the formal "
        "rejection rate.",
    ),
    _spec(
        "department", "الإدارة العامة", "Department",
        aliases=("general_administration", "إدارة عامة", "Department"),
        role="Department distribution (§3.4), with each department's dominant category.",
    ),
    _spec(
        "owner", "المالك", "Owner",
        aliases=("Owner",),
        role="A queue or a person; read only for agent-level reporting.",
    ),
    _spec(
        "sub_classification_hint", "التصنيف الفرعي", "Sub-classification hint",
        aliases=("sub_classification",),
        role="A hint for the rule chain when it names a complaint category.",
    ),
    _spec(
        "escalation_datetime", "موعد التصعيد", "Escalation date-time", kind=_D,
        aliases=("Next Escalation Date",),
        role="Carried. Escalation tracking needs a column the CRM does not export (the BO's escalation ruling).",
    ),
    _spec(
        "entity", "الإمارة", "Entity / emirate",
        aliases=("Entity", "الجهة"),
        role="Scoping a multi-entity export.",
    ),
    _spec(
        "accepted_datetime", "تاريخ القبول", "Accepted date-time", kind=_D,
        role="Acknowledgement time: accepted − opened.",
    ),
    _spec(
        "classified_datetime", "تاريخ التصنيف", "Classified date-time", kind=_D,
        role="Carried.",
    ),
    _spec(
        "first_response_datetime", "تاريخ أول رد", "First-response date-time", kind=_D,
        role="Carried.",
    ),
    _spec(
        "resolved_datetime", "تاريخ الحل", "Resolved date-time", kind=_D,
        aliases=("Resolved On",),
        role="Carried.",
    ),
    _spec(
        "customer_verdict", "رأي المتعامل", "Customer verdict",
        role="Carried.",
    ),
    _spec(
        "reopen_flag", "إعادة فتح", "Reopen flag", kind=_F,
        role="Carried.",
    ),
    _spec(
        "fcr_flag", "الحل من أول اتصال", "First-contact resolution flag", kind=_F,
        aliases=("FCR",),
        role="Carried.",
    ),
    _spec(
        "closure_reason", "سبب الإغلاق", "Closure reason",
        role="Carried.",
    ),
    _spec(
        "satisfaction_score", "درجة الرضا", "Satisfaction score", kind=_N,
        role="Carried. Satisfaction is reported from the survey figure.",
    ),
    # Captured but not used (Prerequisites §2.1.B).
    _spec(
        "crm_title", "عنوان الحالة", "Case title",
        aliases=("Case Title",),
        role="The CRM's auto-title. Never used as truth (codebook golden rule).",
    ),
    _spec(
        "updated_datetime", "تاريخ التحديث", "Updated date-time", kind=_D,
        aliases=("Updated Date",),
        role="Last touch. Not a closure proxy unless the tenant says so.",
    ),
)

# ── Frozen labels: classification already settled upstream ──────────────────
LABEL_COLUMNS: tuple[ColumnSpec, ...] = (
    _spec(
        "label_contact_type", "التصنيف الفعلي", "Actual contact type",
        aliases=("actual_contact_type", "نوع التواصل الفعلي"),
    ),
    _spec(
        "label_category", "نوع الشكوى", "Complaint category",
        aliases=("complaint_category", "category", "فئة الشكوى", "تصنيف الشكوى"),
    ),
    _spec(
        "label_reason", "سبب التصنيف", "Classification reason",
        aliases=("classification_reason",),
    ),
    _spec(
        "label_confidence", "ثقة النموذج", "Confidence", kind=_N,
        aliases=("ثقة التصنيف", "confidence"),
    ),
    _spec(
        "label_provenance", "مصدر التصنيف", "Provenance",
        aliases=("مصدر السبب الجذري", "provenance"),
    ),
    _spec(
        "label_root_cause", "السبب الجذري للشكوى", "Root cause",
        aliases=("root_cause", "السبب الجذري"),
    ),
    _spec(
        "label_bundle", "حزمة السبب الجذري", "Bundle",
        aliases=("الحزمة الموضوعية", "bundle", "umbrella"),
    ),
)

# ── Sensitive: never universal, excluded at ingest ────────────────────────────
SENSITIVE_COLUMNS: tuple[ColumnSpec, ...] = (
    _spec("customer_name", "اسم مقدم الطلب", "Customer",
          aliases=("applicant_name", "اسم المتعامل", "Customer Name")),
    _spec("nationality", "الجنسية", "Nationality"),
    _spec("national_id", "رقم الهوية", "ID number",
          aliases=("emirates_id", "id_number", "Emirates ID")),
    _spec("mobile", "الهاتف الجوال", "Mobile",
          aliases=("mobile_number", "phone", "رقم الهاتف", "Phone")),
    _spec("employee_number", "الرقم الوظيفي", "Employee number",
          aliases=("الرقم الوظيفى",)),
    _spec("created_by", "انشاء بواسطة", "Created by",
          aliases=("إنشاء بواسطة",)),
    _spec("email", "البريد الإلكتروني", "Email", aliases=("e-mail",)),
    # Resolved-by names a member of staff: excluded at ingest with the identity block, whatever agent-level reporting says.
    _spec("resolved_by", "تم الحل بواسطة", "Resolved by", aliases=("resolved_by_name",)),
)

REQUIRED_COLUMNS: tuple[ColumnSpec, ...] = tuple(c for c in COLUMNS if c.required)

COLUMN_BY_NAME: dict[str, ColumnSpec] = {
    c.name: c for c in (*COLUMNS, *LABEL_COLUMNS, *SENSITIVE_COLUMNS)
}

_SYSTEM_PREFIX = fold_header("(Do Not Modify)")


class HeaderMatch(StrEnum):
    UNIVERSAL = "universal"
    LABEL = "label"
    SENSITIVE = "sensitive"
    SYSTEM = "system"
    UNMAPPED = "unmapped"


def _index() -> dict[str, tuple[ColumnSpec, HeaderMatch]]:
    index: dict[str, tuple[ColumnSpec, HeaderMatch]] = {}
    groups = (
        (COLUMNS, HeaderMatch.UNIVERSAL),
        (LABEL_COLUMNS, HeaderMatch.LABEL),
        (SENSITIVE_COLUMNS, HeaderMatch.SENSITIVE),
    )
    for specs, kind in groups:
        for spec in specs:
            for folded in spec.folded:
                # First registration wins: a universal spelling is never shadowed
                # by a label or sensitive one that happens to fold the same.
                index.setdefault(folded, (spec, kind))
    return index


_HEADER_INDEX = _index()


def is_system_column(header: object) -> bool:
    """A Dynamics ``(Do Not Modify) …`` system column."""
    return fold_header(header).startswith(_SYSTEM_PREFIX)


def resolve_header(header: object) -> tuple[ColumnSpec | None, HeaderMatch]:
    """Which column a header names, and what kind of column it is."""
    if is_system_column(header):
        return None, HeaderMatch.SYSTEM
    hit = _HEADER_INDEX.get(fold_header(header))
    if hit is None:
        return None, HeaderMatch.UNMAPPED
    return hit
