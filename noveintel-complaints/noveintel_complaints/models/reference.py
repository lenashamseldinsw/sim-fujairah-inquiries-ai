"""
Reference lists and the comparison baseline — what a run reads besides the cases.

The Domain Definition Sheet §7 routes these to Module 03's reference-list amendment
(OCL). Until that store exists the platform sends them on the request, like the
identity pack. ``reference_lists`` is the tenant's whole configuration: the context
fields (``TenantSettings`` — the framework, the thresholds, the working calendar, …),
which it extends, and the lists below.

* **taxonomy** — the complaint categories, the tenant's own. There are no client
  presets (BO, 2026-12-18): a request that sends none is classified into the platform's
  neutral set (``engine.taxonomy.NEUTRAL_CATEGORIES``). Each category can carry the
  rejection reason it implies and its digital-transformation potential.
* **deadline_registry** — the SLA classes: severity values, target, unit, KPI target.
  Without it no deadline is computed and timeliness reads "not available".
* **status_values** — recorded status → approved / rejected / completed. Without it the
  handling outcome and the formal rejection rate read "not available".
* **rejection_keywords** — a keyword in the resolution → the rejection reason it
  implies, read after the category. Without it a rejection is "other" unless its
  category implies a reason.
* **faq_catalogue** — optional. The tenant's published FAQs: with it each priority
  FAQ is marked published / not published; without it that column is omitted
  (the BO's FAQ ruling).
* **guidebook** — optional. The service guidebook the digital-gap analysis is checked
  against. Without it the gap table is omitted with a data note.
* **umbrellas** — optional. The tenant's confirmed umbrella set (root-cause extraction), carried forward.

``comparison`` is the baseline a run is measured against (the CDA domain's shape): the
figures of the earlier period, pre-aggregated. Every bundle returns a ``snapshot`` of
exactly that shape, for the platform to store and send back as ``comparison`` next
period with ``options.comparison_basis`` saying what it is.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .settings import SlaClass, StatusVocabulary, TenantSettings

__all__ = [
    "ComplaintCategory",
    "ComplaintTaxonomy",
    "FaqEntry",
    "GuidebookEntry",
    "Guidebook",
    "ComparisonBaseline",
    "PeriodSnapshot",
    "ReferenceLists",
    "RejectionReason",
    "TaxonomyExample",
    "HandlingOutcome",
    "Umbrella",
    "UmbrellaSet",
]

HandlingOutcome = Literal["approved", "rejected", "completed"]
RejectionReason = Literal["duplicate", "out_of_jurisdiction"]


class ComplaintCategory(BaseModel):
    """One complaint category of the tenant's reference list."""

    name_ar: str
    name_en: str | None = None
    code: str | None = None
    signals: list[str] = Field(
        default_factory=list,
        description="Words or phrases in the description or resolution that point to "
        "this category. Feed the rule chain and the model's codebook.",
    )
    guidance: str | None = Field(
        default=None, description="One line for the classifier: when a complaint belongs here."
    )
    rejection_reason: RejectionReason | None = Field(
        default=None,
        description="The rejection reason: a rejected complaint in this category was rejected for this "
        "reason — 'duplicate' or 'out_of_jurisdiction'. The rule reads the category "
        "first, then the resolution keywords.",
    )
    description_ar: str | None = Field(
        default=None, description="What the category holds, printed in the category table."
    )
    description_en: str | None = None
    transformability_ar: str | None = Field(
        default=None,
        description="The category's digital-transformation potential, printed beside it.",
    )
    transformability_en: str | None = None
    crm_service_aliases: list[str] = Field(
        default_factory=list,
        description="Recorded services (``crm_service``) that settle this category in the rule chain — the "
        "category map keys on the service (BO v1.1 §3). A service listed nowhere goes to the "
        "signals and the model.",
    )
    status_values: list[str] = Field(
        default_factory=list,
        description="Recorded statuses (``status``) that settle this category before anything else, "
        "e.g. a formal rejection for the duplicate category.",
    )
    markers: list[str] = Field(
        default_factory=list,
        description="Words in the resolution (``resolution_text``) that settle this category on their own.",
    )


class TaxonomyExample(BaseModel):
    """A reviewed complaint, redacted — a worked example of the tenant's practice."""

    description: str
    resolution: str = ""
    category: str
    contact_type: str | None = None
    root_cause: str | None = None


class ComplaintTaxonomy(BaseModel):
    """The tenant's complaint categories."""

    id: str | None = None
    version: str | None = None
    categories: list[ComplaintCategory] = Field(min_length=1)
    edge_cases: list[str] = Field(
        default_factory=list,
        description="Codebook edge-case rules, given to the classifier verbatim.",
    )
    other_category: str | None = Field(
        default=None,
        description="The catch-all category. Detected by name («أخرى») when omitted.",
    )
    examples: list[TaxonomyExample] = Field(
        default_factory=list,
        max_length=120,
        description="Reviewed, redacted complaints given to the classifier as worked examples.",
    )


class FaqEntry(BaseModel):
    """One question the tenant has published (the optional FAQ catalogue)."""

    question_ar: str
    answer_ar: str | None = None
    question_en: str | None = None
    answer_en: str | None = None
    category: str | None = None
    keywords: list[str] = Field(default_factory=list)


class GuidebookEntry(BaseModel):
    """One service or section of the guidebook, in whatever shape it was exported."""

    model_config = ConfigDict(extra="allow")

    title: str
    text: str = ""
    section: str | None = None


class Guidebook(BaseModel):
    """The tenant's service guidebook (the digital-gap reference).

    Accepts the generic shape (``entries``) or the extracted-guidebook shape
    (``document`` / ``sections`` / ``services`` / ``faq``) unchanged.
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

    taxonomy: ComplaintTaxonomy | None = Field(
        default=None,
        description="The tenant's complaint categories. Omitted: the platform's neutral set "
        "(service quality, delay in completion, staff conduct, digital channels and systems, "
        "policies and fees, other). There are no client presets.",
    )
    deadline_registry: list[SlaClass] | None = Field(
        default=None, min_length=1,
        description="The SLA classes: one per severity group, each with its target, unit and "
        "KPI target. Omitted: no deadline is computed; timeliness reads 'not available'.",
    )
    status_values: dict[str, HandlingOutcome] | None = Field(
        default=None,
        description="Recorded status → 'approved', 'rejected' or 'completed'. Matched after "
        "folding (direction marks and spacing ignored). Omitted: the handling outcome and the "
        "formal rejection rate read 'not available'.",
    )
    rejection_keywords: dict[str, RejectionReason] | None = Field(
        default=None,
        description="A keyword in the resolution → the rejection reason it implies "
        "('duplicate' or 'out_of_jurisdiction'), read after the category's own reason.",
    )
    faq_catalogue: list[FaqEntry] | None = None
    guidebook: Guidebook | None = None
    umbrellas: UmbrellaSet | None = None

    @field_validator("deadline_registry")
    @classmethod
    def _unique_classes(cls, value: list[SlaClass] | None) -> list[SlaClass] | None:
        keys = [c.key for c in value or []]
        if len(set(keys)) != len(keys):
            raise ValueError("deadline_registry: each class needs its own key.")
        return value

    def sla_classes(self) -> list[SlaClass]:
        """The deadline registry, or none."""
        return list(self.deadline_registry or [])

    def status_vocabulary(self) -> StatusVocabulary:
        """The status values and rejection keywords, grouped the way the rules read them."""
        groups: dict[str, list[str]] = {"approved": [], "rejected": [], "completed": []}
        for value, outcome in (self.status_values or {}).items():
            groups[outcome].append(value)
        keywords: dict[str, list[str]] = {}
        for word, reason in (self.rejection_keywords or {}).items():
            keywords.setdefault(reason, []).append(word)
        return StatusVocabulary(**groups, rejection_keywords=keywords)


class PeriodSnapshot(BaseModel):
    """The comparable figures of one run, as stored by the platform."""

    model_config = ConfigDict(extra="allow")

    label_ar: str
    label_en: str | None = None
    total_cases: int = Field(ge=0)
    closed_cases: int | None = None
    on_time_pct: float | None = None
    digital_share_pct: float | None = None
    formal_rejection_rate: float | None = None
    misrouted_rate: float | None = None
    preventable_cases: int | None = None
    channel_pct: dict[str, float] = Field(default_factory=dict)
    category_counts: dict[str, int] = Field(default_factory=dict)
    outcome_counts: dict[str, int] = Field(default_factory=dict)
    bundle_counts: dict[str, int] = Field(default_factory=dict)


class ComparisonBaseline(PeriodSnapshot):
    """The period this run is compared against: a previous run's ``snapshot``, sent back
    as it came. Pre-aggregated — the service keeps no history and never recomputes it.
    ``label_ar`` and ``total_cases`` are required; a figure the earlier run did not
    measure is null or left out, and is then not compared. Unknown keys are accepted
    and ignored, so a stored snapshot can be sent whole."""
