"""
``ComplaintsBundle`` — everything one complaints run produces.

A run is three layers (Prerequisites §0): the **parser and engine** clean the cases
and compute every number; the **classifier** labels each case under the tenant's
taxonomy and the codebooks, with confidence and provenance, and routes the uncertain
ones to review; the **narrative writer** receives the engine's numbers and writes
prose only. The rule of thumb: the classifier may create labels, the engine alone
creates numbers, the narrative writer creates neither.

``metrics`` is the engine output — every Data Mapping key, with the complaints outputs — and is the ground
truth the prose is checked against. ``narratives`` is the prose, per language.
``report`` is both languages of the assembled report the Word documents were drawn
from, and ``sections`` what each section printed. ``documents`` carries references,
not content: artefacts go to storage and a storage failure is a warning, never a lost
run.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .basis import RevisionBasis
from .display import ReportSectionItems
from .documents import DocumentRef
from .enums import Language, ReportSection
from .narratives import ReportNarratives
from .period import Period
from .outputs import OutputKey, ReportOutput
from .reference import PeriodSnapshot
from .usage import RunUsage

__all__ = [
    "BundleWarning",
    "ClassificationSummary",
    "ComplaintsBundle",
    "DeepReview",
    "RunDocuments",
    "UmbrellaProposal",
]


class BundleWarning(BaseModel):
    """Something went wrong, or is worth knowing, that did not cost the run."""

    code: str = Field(
        description=(
            "Stable identifier — branch on this. "
            "'document_storage_failed': an artefact was built but not stored. "
            "'english_export_unavailable': no English report because the English translation did "
            "not complete (the Arabic report is unaffected; retrying is safe). Names with no "
            "English never cause it. "
            "'english_tables_withheld': the English report was produced, but the tables (with "
            "their charts and the narrative blocks describing them) that print a name with no "
            "English were withheld with a note; ``detail`` is ``{family: [names]}`` — a "
            "catalogue family (``entity.catalogue``), the taxonomy's names, or an "
            "AI-generated family whose translation failed. "
            "'pricing_not_configured': tokens counted, cost unknown. "
            "'low_confidence_after_review': cases still below the review threshold after the deep AI review; "
            "they are counted with their best labels and listed in ``classification.deep_review``. "
            "'umbrellas_pending_confirmation': umbrellas were proposed this run; the "
            "platform stores the set and sends it back next period (nothing for an admin to enter). "
            "'narrative_banned_term': a banned word survived the corrective retry; ``detail.fields`` "
            "names each field and the word as written. Blocking: reword before publishing. "
            "'narrative_unverified_figures': a figure in the prose did not match the "
            "engine output after a retry; it is listed in ``detail``. "
            "'narrative_incomplete': the model left out narrative fields even after a "
            "retry; they are empty in the report. In English, ``detail.language_check`` "
            "names the fields emptied because Arabic text survived the corrective retry. "
            "'chart_kind_not_supported': ``options.chart_kinds`` asked for a kind the "
            "chart's data cannot take; it is drawn as its default. ``detail`` is "
            "``{output, requested, returned, allowed}``, ``output`` the chart key. "
            "'section_omitted': an optional input was absent, so a section or "
            "subsection was left out with a data note. "
            "'metric_gap': an indicator could not be computed from this export; the "
            "report recommends the field instead of printing zero. "
            "'section_not_available': severity or status is missing, so "
            "timeliness or the handling outcome reads 'not available'."
        )
    )
    message: str
    detail: Any | None = None


class RunDocuments(BaseModel):
    """The artefacts one run filed in storage."""

    report: dict[Language, DocumentRef] = Field(
        default_factory=dict, description="The Word reports, keyed by language."
    )
    workbook: DocumentRef | None = Field(
        default=None,
        description="The companion workbook, in the layout the client accepted (the BO's "
        "workbook ruling): a summary, all cases, one sheet per complaint category, the mis-routed "
        "contacts and the deep-reviewed cases. Declared column order; no identity "
        "columns (identity never leaves ingest).",
    )
    report_data: dict[Language, DocumentRef] = Field(
        default_factory=dict,
        description="The report's JSON per language — what the Word document was drawn from.",
    )
    labels: DocumentRef | None = Field(
        default=None,
        description="Per-case labels (contact type, category, reason, root cause, umbrella, the handling labels, confidence, provenance, deep-review and "
        "low-confidence flags, duplicate source) as JSON — what the platform stores and "
        "sends back as frozen labels (the handling labels are recomputed every run).",
    )


class DeepReview(BaseModel):
    """The deep review: a second, higher-effort AI pass («آلي - مراجعة معمّقة»).

    Not a human queue. Cases the first pass was unsure of (below the review threshold, or with a broken
    rule) are re-classified by the reasoning model with more evidence.
    """

    reviewed: int = Field(ge=0, description="Cases that went through the deep review.")
    low_confidence: int = Field(ge=0, description="Cases still below the review threshold afterwards.")
    duplicates_reused: int = Field(
        ge=0, description="Cases whose labels were copied from an identical case («آلي - موثوق»)."
    )
    low_confidence_case_ids: list[str] = Field(
        default_factory=list,
        description="Up to the first 500 low-confidence ids; the labels document has all of them.",
    )
    truncated: bool = False


class UmbrellaProposal(BaseModel):
    """One umbrella as the discovery step left it."""

    id: str
    name_ar: str
    name_en: str
    meaning_ar: str = ""
    meaning_en: str = ""
    cases: int = Field(ge=0)
    new: bool = Field(description="Proposed this run, not in the set the request carried.")
    member_root_causes: list[str] = Field(
        default_factory=list, description="Its most frequent root causes, for the DA's review."
    )


class ClassificationSummary(BaseModel):
    """What the classification layer did, for the platform's review surfaces."""

    taxonomy: str = Field(description="Which taxonomy the run used.")
    llm_threshold: float
    review_threshold: float
    provenance: dict[str, int] = Field(description="Provenance split.")
    mean_confidence: float | None = None
    deep_review: DeepReview
    umbrella_set_version: str | None = None
    umbrellas: list[UmbrellaProposal] = Field(default_factory=list)


class ComplaintsBundle(BaseModel):
    """The complete output of a complaints analysis run."""

    run_id: str
    period: Period
    total_cases: int = Field(
        ge=0,
        description="|S| — the recorded complaints after artefact rows and duplicates "
        "(the fixed scope). The one denominator every section reads; mis-routed contacts are "
        "inside it, counted and listed, never analysed.",
    )
    metrics: dict[str, Any] = Field(
        description="The engine output: KPI, MONTHLY, CATEGORY, CHANNEL, OUTCOME, "
        "REJECTION, DUPLICATES, TIMELINESS, SLA_BY_CLASS, MISROUTED, DEPARTMENT, "
        "JOURNEY_MAP, GAP_TABLE, VALIDATED_FAQS, NOTIFICATION_OPPORTUNITIES, "
        "PREVENTABLE, … and PARSE_LOG — see docs/schema.md."
    )
    narratives: dict[Language, ReportNarratives] = Field(
        default_factory=dict, description="The narrative layer's output, per language."
    )
    classification: ClassificationSummary
    outputs: dict[OutputKey, ReportOutput] = Field(
        default_factory=dict,
        description="Every figure and chart of the report by stable key — always all of them: status, "
        "absence reason, the figure or the split with its denominator, data notes, and its chart "
        "(``outputs[key].chart``, null when absent). There is no separate chart list. Not changed by "
        "``options.sections``: a hidden section's outputs are returned for the dashboard.",
    )
    report: dict[Language, dict[str, Any]] = Field(default_factory=dict)
    sections: dict[ReportSection, ReportSectionItems] = Field(
        default_factory=dict,
        description="Every report section, keyed by section — always all of them: whether "
        "this run printed it and, when not, why ('hidden', 'root_cause_extraction_off', "
        "'no_data'); the narrative fields it prints; the tables, charts and data notes it "
        "printed; and the ``options.sections`` entry it was printed with (for an optional "
        "section not switched on, ``show`` false).",
    )
    documents: RunDocuments = Field(default_factory=RunDocuments)
    revision_basis: RevisionBasis | None = Field(
        default=None,
        description="What a section revision needs from this run besides ``metrics`` and "
        "``narratives``. Send the three back unchanged, with ``period``, in a "
        "``POST /v1/complaints/sections/revise`` request.",
    )
    snapshot: PeriodSnapshot = Field(
        description="This run's comparable figures. Store it and send it back as "
        "``comparison`` next period, with ``options.comparison_basis``."
    )
    usage: RunUsage
    warnings: list[BundleWarning] = Field(default_factory=list)
    primary_language: Language
