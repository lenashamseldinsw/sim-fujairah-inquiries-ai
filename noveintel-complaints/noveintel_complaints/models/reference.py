"""
Reference lists and run history — the tables a run reads besides the cases.

The Domain Definition Sheet §7 routes these to Module 03's reference-list amendment
(OCL). Until that store exists the platform sends them on the request, like the
identity pack.

* **taxonomy** — the complaint categories (D2), a Module 03 reference list (BO ruling
  C-4). Either the list itself or the name of a built-in preset;
  ``"complaint_categories_v1"`` — the reference tenant's six categories — is the
  default content and is used when the request sends none. Each category can carry
  the rejection reason it implies (D11) and its digital-transformation potential (O13).
* **faq_catalogue** — optional. The tenant's published FAQs: with it each priority
  FAQ is marked published / not published; without it that column is omitted
  (BO ruling C-18).
* **vocabulary** — optional. Tenant wording overrides; omitted means the platform's
  neutral default list, sent as ``{}`` means none.
* **guidebook** — optional. The service guidebook the digital-gap analysis is checked
  against. Without it the gap table is omitted with a data note.
* **umbrellas** — optional. The tenant's confirmed umbrella set (X8), carried forward.

``history`` is the comparison basis (R9): the platform serves the stored snapshot of
an earlier run instead of a JSON upload. Every bundle returns a ``snapshot`` shaped
the same way, for the platform to store and send back next period.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "ComplaintCategory",
    "ComplaintTaxonomy",
    "FaqEntry",
    "GuidebookEntry",
    "Guidebook",
    "History",
    "PeriodSnapshot",
    "ReferenceLists",
    "RejectionReason",
    "TaxonomyExample",
    "TaxonomyPreset",
    "Umbrella",
    "UmbrellaSet",
    "VocabularyOverrides",
]

TaxonomyPreset = Literal["complaint_categories_v1"]
RejectionReason = Literal["duplicate", "out_of_jurisdiction"]


class ComplaintCategory(BaseModel):
    """D2 — one complaint category of the tenant's reference list."""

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
        description="D11: a rejected complaint in this category was rejected for this "
        "reason — 'duplicate' or 'out_of_jurisdiction'. The rule reads the category "
        "first, then the resolution keywords (X13).",
    )
    description_ar: str | None = Field(
        default=None, description="What the category holds, printed in the category table (O13)."
    )
    description_en: str | None = None
    transformability_ar: str | None = Field(
        default=None,
        description="The category's digital-transformation potential, printed beside it (O13).",
    )
    transformability_en: str | None = None
    crm_service_aliases: list[str] = Field(
        default_factory=list,
        description="Recorded services (U5) that settle this category in the rule chain — the "
        "category map keys on the service (BO v1.1 §3). A service listed nowhere goes to the "
        "signals and the model.",
    )
    status_values: list[str] = Field(
        default_factory=list,
        description="Recorded statuses (U12) that settle this category before anything else, "
        "e.g. a formal rejection for the duplicate category.",
    )
    markers: list[str] = Field(
        default_factory=list,
        description="Words in the resolution (U3) that settle this category on their own.",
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
    """One question the tenant has published (the optional FAQ catalogue, C-18)."""

    question_ar: str
    answer_ar: str | None = None
    question_en: str | None = None
    answer_en: str | None = None
    category: str | None = None
    keywords: list[str] = Field(default_factory=list)


class VocabularyOverrides(BaseModel):
    """Words to avoid → the tenant's required wording, per language."""

    ar: dict[str, str] = Field(default_factory=dict)
    en: dict[str, str] = Field(default_factory=dict)


class GuidebookEntry(BaseModel):
    """One service or section of the guidebook, in whatever shape it was exported."""

    model_config = ConfigDict(extra="allow")

    title: str
    text: str = ""
    section: str | None = None


class Guidebook(BaseModel):
    """The tenant's service guidebook (the digital-gap reference, O16).

    Accepts the generic shape (``entries``) or the extracted-guidebook shape
    (``document`` / ``sections`` / ``services`` / ``faq``) unchanged.
    """

    model_config = ConfigDict(extra="allow")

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


class ReferenceLists(BaseModel):
    """The tenant's reference lists for this run."""

    taxonomy: ComplaintTaxonomy | TaxonomyPreset | None = Field(
        default=None,
        description="The complaint categories, or the name of a built-in preset. Omitted: "
        "'complaint_categories_v1', the reference tenant's six categories (C-4).",
    )
    faq_catalogue: list[FaqEntry] | None = None
    vocabulary: VocabularyOverrides | None = Field(
        default=None,
        description="Omitted: the platform's default list. {}: no overrides.",
    )
    guidebook: Guidebook | None = None
    umbrellas: UmbrellaSet | None = None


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


class History(BaseModel):
    """Stored runs to compare against (R9). The platform serves these."""

    previous_period: PeriodSnapshot | None = None
    same_period_last_year: PeriodSnapshot | None = None
