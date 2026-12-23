"""
What a report section shows, and what it is made of — CDA's ``SectionDisplay`` and
``ReportSectionItems``, with this module's absence reasons.

``SectionDisplay`` is one entry of ``options.sections``. Display only: a hidden section's
figures are still computed and stay in ``metrics``, because the sections that remain
draw on them; its narrative fields are not written and come back empty.

``ReportSectionItems`` is one entry of the bundle's ``sections``: every section the
service defines, whether or not this run printed it, with what it printed.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .charts import ChartKey
from .enums import Language, ReportSection

__all__ = ["AbsenceReason", "DISPLAY_FLAGS", "ReportSectionItems", "SectionDisplay", "SectionStatus"]


class SectionDisplay(BaseModel):
    """What one section of the report shows."""

    model_config = ConfigDict(extra="forbid")

    show: bool = Field(
        default=True,
        description="Print the section at all. False leaves it out of both Word reports and "
        "the report data, and returns its narrative fields empty; its figures stay in "
        "``metrics``. The cover and the methodology cannot be hidden.",
    )
    show_table: bool = Field(
        default=True,
        description="Print the section's tables, with the notes printed under them. Its "
        "paragraphs and data notes still print.",
    )
    show_chart: bool = Field(
        default=True,
        description="Draw the section's charts. Display only: ``outputs[key].chart`` is still "
        "returned for the dashboard.",
    )


#: The flags an ``options.sections`` entry may carry.
DISPLAY_FLAGS: tuple[str, ...] = tuple(SectionDisplay.model_fields)


class SectionStatus(StrEnum):
    """Whether the run printed the section."""

    AVAILABLE = "available"
    ABSENT = "absent"


class AbsenceReason(StrEnum):
    """Why a section is not in the report."""

    HIDDEN = "hidden"                                        # options.sections hid it, or an optional section was not switched on
    ROOT_CAUSE_EXTRACTION_OFF = "root_cause_extraction_off"  # a root-cause section, with root-cause extraction off
    NO_DATA = "no_data"                                      # the run had nothing for it (e.g. no bundles)


class ReportSectionItems(BaseModel):
    """What one report section is made of: its prose and what it printed this run."""

    section: ReportSection = Field(description="Stable identifier for this section.")
    title_ar: str = Field(description="The section's printed title, without its number.")
    title_en: str
    status: SectionStatus = Field(description="'available' when the run printed the section.")
    absence_reason: AbsenceReason | None = Field(
        default=None, description="Why the section is absent. Null when available."
    )
    narrative_fields: list[str] = Field(
        description="The narrative fields this section prints, in order. The text itself is "
        "in ``narratives[language]``; a hidden section's come back empty."
    )
    outputs: list[str] = Field(
        default_factory=list,
        description="The outputs this section displays, in order, by key in the bundle's ``outputs`` — "
        "the same whatever ``options.sections`` shows. The cover's are the headline figures.",
    )
    tables: list[str] = Field(
        default_factory=list,
        description="The tables the report prints in this section, in order, by stable table "
        "id. Empty when the section is absent or its tables are turned off.",
    )
    charts: list[ChartKey] = Field(
        default_factory=list,
        description="The charts the report draws in this section, in order — each is "
        "``outputs[key].chart`` under the same key. Empty when the section is absent or its "
        "charts are turned off.",
    )
    display: SectionDisplay = Field(
        default_factory=SectionDisplay,
        description="What the request asked this section to show: its ``options.sections`` "
        "entry, or the default.",
    )
    data_notes: dict[Language, list[str]] = Field(
        default_factory=dict,
        description="The data notes the report prints in this section, per language, in "
        "order — under the section, a subsection or a table.",
    )
    changes: dict[str, dict[str, Any]] | None = Field(
        default=None,
        description="Executive summary only, with a comparison baseline: each compared figure "
        "``{current, baseline, change, change_pct}`` — the figures the comparison paragraph "
        "quotes. Null without a baseline, and on every other section.",
    )
