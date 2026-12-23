"""
Reference lists and the comparison baseline — what a run reads besides the cases.

The Domain Definition Sheet §7 routes these to Module 03's reference-list amendment
(OCL). Until that store exists the platform sends them on the request, like the
identity pack. ``reference_lists`` is the tenant's whole configuration: the context
fields (``TenantSettings`` — the deadline registry, the timeliness framework, the
case-type scope, the thresholds, …), which it extends, and the lists below.

* **taxonomy** — *required*, per tenant. The service catalogue: main services and the
  sub-classifications under each, with assignment signals, edge cases, worked
  examples and recurring situations when the tenant has them. There are no built-in
  presets (BO, 2026-12-18): a tenant's codebook is its own taxonomy, sent as such.
* **faq_catalogue** — optional. Enables FAQ coverage; the priority FAQs are listed
  without it (BO, 2026-12-11: no catalogue required for now).
* **transactions** — optional, period-stamped. Enables inquiries per 100 transactions.
* **transaction_crosswalk** — optional. A transaction-volume service name → the
  taxonomy main service it counts under, for names that differ from the taxonomy's
  (BO, 2026-12-18).
* **guidebook** — optional. The service guidebook the digital-gap analysis is
  checked against. Without it the gap table is omitted with a data note.
* **umbrellas** — optional. The tenant's confirmed umbrella set, carried forward so
  the next period assigns to the same umbrellas first.

``comparison`` is the baseline a run is measured against (the CDA domain's shape): the
figures of the earlier period, pre-aggregated. Every bundle returns a ``snapshot`` of
exactly that shape, for the platform to store and send back as ``comparison`` next
period with ``options.comparison_basis`` saying what it is.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .settings import TenantSettings

__all__ = [
    "FaqEntry",
    "GuidebookEntry",
    "Guidebook",
    "ComparisonBaseline",
    "PeriodSnapshot",
    "ReferenceLists",
    "SubClassification",
    "MainService",
    "Taxonomy",
    "TaxonomyExample",
    "TransactionRow",
    "Umbrella",
    "UmbrellaSet",
]



class SubClassification(BaseModel):
    """N — one sub-classification under a main service."""

    name_ar: str
    name_en: str | None = None
    code: str | None = None
    signals: list[str] = Field(
        default_factory=list,
        description="Words or phrases in the description or resolution that point to "
        "this sub-classification. Feeds the rule chain and the model's codebook.",
    )


class MainService(BaseModel):
    """O — one main service family."""

    name_ar: str
    name_en: str | None = None
    code: str | None = None
    signals: list[str] = Field(default_factory=list)
    guidance: str | None = Field(
        default=None,
        description="One line for the classifier: when a case belongs here.",
    )
    crm_service_aliases: list[str] = Field(
        default_factory=list,
        description="Recorded CRM service tags (``crm_service``) that correspond to this main "
        "service — the catalogue crosswalk RECORDED_VS_TRUE is computed on.",
    )
    sub_classifications: list[SubClassification] = Field(min_length=1)


class TaxonomyExample(BaseModel):
    """A reviewed case, redacted — a worked example of the tenant's practice."""

    description: str
    resolution: str = ""
    main_service: str
    sub_classification: str
    root_cause: str | None = None


class RecurringSituation(BaseModel):
    """A situation the tenant's root-cause codebook words one way, every time."""

    situation: str = Field(description="What the situation is, in a few words (for the classifier).")
    root_cause: str = Field(description="The root cause the codebook writes for it, in Arabic.")


class Taxonomy(BaseModel):
    """The tenant's classification taxonomy: main services → sub-classifications."""

    id: str | None = None
    version: str | None = None
    main_services: list[MainService] = Field(min_length=1)
    crm_service_map: dict[str, str] = Field(
        default_factory=dict,
        description="Recorded CRM service tag → main service name. Merged with each "
        "main service's crm_service_aliases.",
    )
    edge_cases: list[str] = Field(
        default_factory=list,
        description="Codebook edge-case rules, given to the classifier verbatim.",
    )
    other_service: str | None = Field(
        default=None,
        description="The catch-all main service («أخرى»). Detected by name when omitted.",
    )
    examples: list[TaxonomyExample] = Field(
        default_factory=list,
        max_length=120,
        description="Reviewed, redacted cases given to the classifier as worked examples of "
        "the tenant's practice — the reviewers' decisions where the signals alone are "
        "ambiguous. Two or three per sub-classification is enough.",
    )
    recurring_situations: list[RecurringSituation] = Field(
        default_factory=list,
        description="The root-cause codebook's recurring situations, each with the wording "
        "the codebook gives it. Shown to the classifier when root causes are extracted.",
    )


class FaqEntry(BaseModel):
    """One question in the tenant's FAQ catalogue."""

    question_ar: str
    answer_ar: str | None = None
    question_en: str | None = None
    answer_en: str | None = None
    main_service: str | None = None
    keywords: list[str] = Field(default_factory=list)


class TransactionRow(BaseModel):
    """Service transaction volumes for the period (the optional second dataset)."""

    main_service: str
    sub_service: str | None = None
    service_code: str | None = None
    total_requests: float = Field(ge=0)
    completed_requests: float | None = None
    rejected_requests: float | None = None
    taxonomy_main_service: str | None = Field(
        default=None,
        description="The taxonomy main service this row joins to, when its own name "
        "differs. Defaults to a name match.",
    )
    taxonomy_sub_classification: str | None = Field(
        default=None,
        description="The taxonomy sub-classification this row joins to.",
    )
    counts_in_denominator: bool = Field(
        default=True,
        description="Open item 2: whether this service counts in the overall "
        "inquiries-per-100-transactions denominator.",
    )


class GuidebookEntry(BaseModel):
    """One service or section of the guidebook, in whatever shape it was exported."""

    model_config = ConfigDict(extra="allow")

    title: str
    text: str = ""
    section: str | None = None


class Guidebook(BaseModel):
    """The tenant's service guidebook (the digital-gap analysis's reference).

    Accepts the generic shape (``entries``) or the Fujairah ``guidebook_final.json``
    shape (``document`` / ``sections`` / ``services`` / ``faq``) unchanged.
    """

    model_config = ConfigDict(extra="allow")

    file: str | None = Field(default=None, description="The uploaded document's file name.")
    document_type: str | None = Field(default=None, description="The document type the platform filed it under.")
    edition: str | None = None
    document_date: str | None = Field(default=None, description="The edition's date, e.g. '2025-10'.")
    language: str | None = Field(default=None, description="The document's language, e.g. 'ar'.")
    title: str | None = None
    pages: int | None = None
    year: str | None = None
    topics: list[str] = Field(default_factory=list)
    entries: list[GuidebookEntry] = Field(default_factory=list)
    document: dict[str, Any] | None = None
    sections: list[dict[str, Any]] | None = None
    services: list[dict[str, Any]] | None = None
    faq: list[dict[str, Any]] | None = None


class Umbrella(BaseModel):
    """One confirmed umbrella (thematic bundle)."""

    id: str
    name_ar: str
    name_en: str | None = None
    meaning_ar: str | None = None
    meaning_en: str | None = None


class UmbrellaSet(BaseModel):
    """The tenant's confirmed umbrella set, carried forward."""

    version: str | None = None
    umbrellas: list[Umbrella] = Field(default_factory=list)


class ReferenceLists(TenantSettings):
    """The tenant's reference lists for this run: the context fields (``TenantSettings``)
    and the lists, in one object."""

    taxonomy: Taxonomy | None = Field(
        default=None,
        description="**Required.** The tenant's classification taxonomy. There are no "
        "built-in presets.",
    )
    faq_catalogue: list[FaqEntry] | None = None
    transactions: list[TransactionRow] | None = None
    transaction_crosswalk: dict[str, str] | None = Field(
        default=None,
        description="Transaction service name → taxonomy main service, matched on the folded "
        "spelling. A row's own taxonomy_main_service wins; then this; then a name match.",
    )
    guidebook: Guidebook | None = None
    umbrellas: UmbrellaSet | None = None


class PeriodSnapshot(BaseModel):
    """The comparable figures of one run, as stored by the platform."""

    model_config = ConfigDict(extra="allow")

    label_ar: str
    label_en: str | None = None
    total_cases: int = Field(ge=0)
    classified: int | None = None
    within_deadline_pct: float | None = None
    digital_share_pct: float | None = None
    reclassification_rate: float | None = None
    channel_pct: dict[str, float] = Field(default_factory=dict)
    bundle_counts: dict[str, int] = Field(default_factory=dict)
    contact_type_counts: dict[str, int] = Field(default_factory=dict)
    main_service_counts: dict[str, int] = Field(default_factory=dict)


class ComparisonBaseline(PeriodSnapshot):
    """The period this run is compared against: a previous run's ``snapshot``, sent back
    as it came. Pre-aggregated — the service keeps no history and never recomputes it.
    ``label_ar`` and ``total_cases`` are required; a figure the earlier run did not
    measure is null or left out, and is then not compared. Unknown keys are accepted
    and ignored, so a stored snapshot can be sent whole."""