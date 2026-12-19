"""
Closed vocabularies for the Complaints Analytics API contract.

These are versioned, public option sets — named enums so callers can import the
constants and so the generated JSON Schema carries named components. Data-level
vocabularies (service name, department, channel, complaint category) are deliberately
NOT enums: they are open per-tenant sets the pipeline normalises downstream, and an
enum would reject a tenant that added a service last week.

``Language`` and ``PeriodGranularity`` are byte-identical to module 01's, on purpose.
``ReportSection`` and ``JobStatus`` are this module's own.
"""
from __future__ import annotations

from enum import StrEnum

__all__ = ["JobStatus", "Language", "METHODOLOGY", "METHODOLOGY_TITLES", "OPTIONAL_SECTIONS", "PeriodGranularity", "ReportSection", "SECTION_TITLES"]


class Language(StrEnum):
    """Output language of a generated document. One language per document."""

    AR = "ar"
    EN = "en"


class PeriodGranularity(StrEnum):
    """Reporting period granularity.

    Offered to the caller when the data spans several months. When omitted from the
    request, the granularity is derived from the span of the case dates.
    """

    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    SEMI_ANNUAL = "semi_annual"
    ANNUAL = "annual"


class ReportSection(StrEnum):
    """A section of the generated report, in report order.

    The five-section core is the Inquiries core (the BO's sections ruling): Section 01 general
    statistics — which carries the delivered report's §3, the complaint classification
    map with its handling and department subsections — 02 and 03 (root causes, with
    root-cause extraction only), 04 the digital-transformation plan (the priority FAQs and the
    proactive-notification opportunities) and 05 the roadmap, with the executive
    summary, the conclusion and the appendices. Since Lena's ruling of 2026-12-18 any of
    it may be hidden but the cover. The customer journey, the guidebook digital gaps and
    the AI use cases are optional sections a tenant switches on; the reference tenant
    has them on.

    Numbered sections are numbered by their place in the full report — the core and the
    optional sections switched on, less 02–03 when root-cause extraction is off — so a section hidden or
    without data leaves a gap and an optional one that is off leaves none. Match on
    these values, never on position.
    ``sections.SECTIONS`` says everything else about each one.
    """

    COVER = "cover"
    EXECUTIVE_SUMMARY = "executive_summary"
    STATISTICS = "statistics"                          # core — the classification map
    CATEGORY_FOCUS = "category_focus"                  # core, root-cause extraction
    ROOT_CAUSES = "root_causes"                        # core, root-cause extraction
    CUSTOMER_JOURNEY = "customer_journey"              # optional
    DIGITAL_GAPS = "digital_gaps"                      # optional
    DIGITAL_TRANSFORMATION = "digital_transformation"  # core — FAQs and notifications
    AI_USE_CASES = "ai_use_cases"                      # optional
    IMPROVEMENT_ROADMAP = "improvement_roadmap"        # core
    CONCLUSION = "conclusion"
    APPENDICES = "appendices"   # methodology · qualitative observations · journey friction points


# Each section's title as the report prints it. A request names sections by key or by
# either title.
SECTION_TITLES: dict[ReportSection, dict[str, str]] = {
    ReportSection.COVER: {"ar": "الغلاف والمؤشرات", "en": "Cover and indicators"},
    ReportSection.EXECUTIVE_SUMMARY: {"ar": "الملخص التنفيذي", "en": "Executive summary"},
    ReportSection.STATISTICS: {"ar": "الإحصاءات العامة وخريطة تصنيف الشكاوى",
                               "en": "General statistics and complaint classification map"},
    ReportSection.CATEGORY_FOCUS: {"ar": "تركيز فئات الشكاوى ذات الأولوية", "en": "Priority category focus"},
    ReportSection.ROOT_CAUSES: {"ar": "الأسباب الجذرية وارتباطها بفئات الشكاوى",
                                "en": "Root causes and their link to complaint categories"},
    ReportSection.CUSTOMER_JOURNEY: {"ar": "التحديات في رحلة المتعامل", "en": "Challenges in the customer journey"},
    ReportSection.DIGITAL_GAPS: {"ar": "تحليل الفجوات الرقمية", "en": "Digital gap analysis"},
    ReportSection.DIGITAL_TRANSFORMATION: {"ar": "خطة التحويل الرقمي", "en": "Digital transformation plan"},
    ReportSection.AI_USE_CASES: {"ar": "حالات الاستخدام المدعومة بالذكاء الاصطناعي", "en": "AI-powered use cases"},
    ReportSection.IMPROVEMENT_ROADMAP: {"ar": "خارطة الطريق التحسينية المقترحة", "en": "Proposed improvement roadmap"},
    ReportSection.CONCLUSION: {"ar": "الخلاصة — من البيانات إلى القرار", "en": "Conclusion — from data to decision"},
    ReportSection.APPENDICES: {"ar": "الملاحق", "en": "Appendices"},
}

#: The sections a tenant switches on (Module 06). Everything else is the core.
OPTIONAL_SECTIONS: frozenset[ReportSection] = frozenset({
    ReportSection.CUSTOMER_JOURNEY, ReportSection.DIGITAL_GAPS, ReportSection.AI_USE_CASES,
})

#: The methodology is the appendices' first part, not a section of its own, and it
#: always prints: with the appendices hidden it prints alone, after the last section. A
#: request may name it, by this key or its printed title, only to leave it shown.
METHODOLOGY = "methodology"
METHODOLOGY_TITLES: dict[str, str] = {"ar": "منهجية التحليل وطبيعة المصادر", "en": "Methodology and nature of sources"}


class JobStatus(StrEnum):
    """Where an analysis job has got to.

    A complaints run makes dozens of sequential model calls across its stages and does
    not fit the 230-second ceiling Azure puts on an HTTP response, so the work route
    accepts a job and answers immediately. This is what a poll gets back.

    ``QUEUED`` and ``RUNNING`` mean keep polling. ``SUCCEEDED``, ``FAILED`` and
    ``CANCELLED`` are terminal — the job will not change again, and a poll after one
    of those is wasted.
    """

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
