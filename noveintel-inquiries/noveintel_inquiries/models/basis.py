"""
``RevisionBasis`` — what a section revision needs from a run beyond its figures and prose.

A revision is grounded in the run it revises, not in a second run: re-analysing the
records would re-classify the cases, re-discover the umbrellas and re-detect the FAQs —
minutes of model calls, and figures that could differ from the report being revised.
So the bundle carries what the report was built from — ``metrics`` (every figure),
``narratives`` (the prose) and this block (everything else the report printed from) —
and a revision request sends the three back unchanged. Nothing is stored between the
two calls.

Plain data, all of it produced by the run: the sections it printed, the umbrellas and
the English it found for the AI-generated labels, the references an initiative may
cite, and the methodology's counts. No case, no case id and no identity.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .enums import ReportSection

__all__ = ["RevisionBasis", "RevisionUmbrella"]


class RevisionUmbrella(BaseModel):
    """One umbrella as the report printed it."""

    id: str
    name_ar: str
    name_en: str = ""
    meaning_ar: str = ""
    meaning_en: str = ""
    new: bool = False
    carried: bool = False


class RevisionBasis(BaseModel):
    """Send it back unchanged in a revision request, with the bundle's ``period``,
    ``metrics`` and ``narratives``."""

    sections: list[ReportSection] = Field(
        description="The sections the report printed, in report order — the ones a "
        "revision may name. The methodology prints with the appendices or alone."
    )
    umbrellas: list[RevisionUmbrella] = Field(
        default_factory=list, description="The run's umbrellas, with the English it printed for each."
    )
    label_translations: dict[str, str] = Field(
        default_factory=dict,
        description="The run's English for its AI-generated labels (root causes, umbrella "
        "names, event clusters) — never a recorded value.",
    )
    ai_labels: list[str] = Field(
        default_factory=list, description="The AI-generated labels the English report prints."
    )
    recorded_english: dict[str, str] = Field(
        default_factory=dict,
        description="The English halves recorded beside Arabic service values in the export.",
    )
    initiative_sources: list[dict[str, Any]] = Field(
        default_factory=list,
        description="What an initiative may cite, each with its count — the counts a "
        "revised initiative is given.",
    )
    method: dict[str, Any] = Field(
        default_factory=dict, description="The counts the methodology prints."
    )
    sources_meta: dict[str, Any] = Field(
        default_factory=dict, description="The reference lists the methodology describes."
    )
    umbrella_meta: list[dict[str, Any]] = Field(
        default_factory=list, description="Each umbrella's order and meaning, as Section 03 prints them."
    )
