"""
The narrative layer's output — prose only, never a figure the engine did not give.

``ComplaintsReportNarratives`` is the Inquiries schema with the BO's complaints delta
(*Differences from the Inquiries Implementation* v1.1 §8): the reclassification,
requests and recurring-inquiries fields go; the handling-outcome, departments,
mis-routed and rejection-reasons fields come in; the conclusion gains the three
transformation axes and the KPI summary; Section 04 (the transformation plan) has
its FAQ and preventable-notification prose. Strict structured output has no optional
fields — a conditional field is returned empty when its input is absent.

``SectionNarratives`` carries the prose of the optional sections a tenant switches on
(the customer journey, the guidebook digital gaps, the AI use cases). Which section
prints which field is ``sections.SECTIONS``.

Every count printed beside these — an initiative's ``addresses_cases``, a use case's
impact — is filled in by the engine from the reference the model chose, never taken
from the model's own number.
"""
from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

__all__ = [
    "AiUseCase",
    "Axis",
    "BundleNarrative",
    "CategoryFocusNarrative",
    "ComplaintsReportNarratives",
    "Effort",
    "Horizon",
    "Initiative",
    "ReportNarratives",
    "SectionNarratives",
    "TransformationAxis",
]


class Horizon(StrEnum):
    IMMEDIATE = "immediate"   # 30 days
    SHORT = "short"           # 1–3 months
    MEDIUM = "medium"         # 3–6 months


class Effort(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Axis(StrEnum):
    """The conclusion's three transformation axes."""

    ACCURACY = "accuracy"
    AVAILABILITY = "availability"
    INTELLIGENCE = "intelligence"


class CategoryFocusNarrative(BaseModel):
    category: str
    overview: str
    why_this_category: str
    bundle_narrative: str


class BundleNarrative(BaseModel):
    bundle: str
    narrative: str


class Initiative(BaseModel):
    title: str
    horizon: Horizon
    bundle_ref: str = Field(
        description="The reference this initiative addresses — a friction, notification, "
        "FAQ or gap id from the context's INITIATIVE_SOURCES, or an umbrella id with X8."
    )
    addresses_cases: int = Field(
        ge=0, description="Filled from the referenced item's count by the engine."
    )
    description: str
    expected_impact: str = Field(description="One sentence; any count is the reference's own.")
    effort: Effort


class TransformationAxis(BaseModel):
    axis: Axis
    items: list[str] = Field(description="Short items drawn from the frictions, initiatives and AI use cases.")


class ComplaintsReportNarratives(BaseModel):
    """The core report's fields — the Inquiries schema with the complaints delta."""

    intro_statement: str
    executive_summary: str
    comparative_analysis: str = Field(description="Empty when there is no previous period.")
    statistics_intro: str
    monthly_narrative: str
    category_narrative: str
    channel_narrative: str
    handling_outcome_narrative: str = Field(description="Empty without a status column (U12).")
    rejection_reasons_narrative: str = Field(description="Empty when no complaint was formally rejected.")
    timeliness_narrative: str = Field(description="Empty without severity (U7) or closure dates (U10).")
    departments_narrative: str = Field(description="Empty without a department column (U13).")
    misrouted_narrative: str
    category_focus_narratives: list[CategoryFocusNarrative]
    root_causes_intro: str
    bundle_distribution_narrative: str
    bundle_by_category_narrative: str
    bundle_narratives: list[BundleNarrative]
    top_root_causes_narrative: str
    timeliness_by_bundle_narrative: str
    digital_transformation_narrative: str
    notifications_narrative: str
    roadmap_intro: str
    initiatives: list[Initiative]
    key_findings: list[str]
    recommendations: list[str]
    closing_statement: str
    transformation_axes: list[TransformationAxis]
    kpi_summary: list[str] = Field(
        description="Three items, in order: volume reduction · handling quality · preventable."
    )
    methodology_note: str
    event_narratives: list[str]
    friction_points: list[str]
    top_category_short: str


class AiUseCase(BaseModel):
    title: str
    function: str
    source_ref: str = Field(description="An id from the context's INITIATIVE_SOURCES.")
    effort: Effort
    impact_cases: int = Field(
        default=0, ge=0, description="Filled from the referenced item by the engine."
    )


class SectionNarratives(BaseModel):
    """Prose of the optional sections a tenant switches on."""

    journey_narrative: str = Field(description="The customer-journey frictions.")
    digital_gaps_narrative: str = Field(description="Empty without a guidebook.")
    gap_root_causes_narrative: str = Field(description="Empty without a guidebook.")
    ai_use_cases_intro: str
    ai_use_cases: list[AiUseCase]


class ReportNarratives(BaseModel):
    """Both parts, for one language."""

    report: ComplaintsReportNarratives
    sections: SectionNarratives
