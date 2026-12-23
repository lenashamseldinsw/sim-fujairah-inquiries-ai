"""
Tenant settings — the context fields of the Complaints domain.

The Domain Admin fills these in the Builder's data home; the platform sends them on
every run. The domain is a configuration, not one tenant's product (BO v1.1 §0): every
tenant-specific value — the SLA classes with their targets and units, the status and
severity vocabulary, the working calendar — is a field here, and the reference
tenant's values are only the defaults.

What differs from Inquiries (BO, *Differences from the Inquiries Implementation* v1.1):

* **The deadline registry** — one class per severity group, each with its own target,
  unit and KPI target — is a reference list (``reference_lists.deadline_registry``).
* **The case-type scope is fixed** to recorded complaints; a Domain Admin cannot widen it.
* **The working calendar is required in substance** when any class counts working time; it has a UAE
  default (Monday–Friday) so it is never missing.
* **Three fields are new**: the duplicate marker, the satisfaction target and the
  acknowledgement target. The status values behind the handling outcome and the
  rejection-reason keywords are reference lists.

Nothing here is required: every field carries its default, and the report's
methodology section prints the values a run used. The deadline registry, the status
values and the rejection keywords are reference lists, not settings (BO, 2026-12-18),
and carry no client defaults.
"""
from __future__ import annotations

import re
from datetime import date, time
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

__all__ = [
    "ComparisonBasis",
    "DigitalChannelDefinition",
    "RecordedType",
    "SlaClass",
    "SlaUnit",
    "StatusVocabulary",
    "TenantSettings",
    "TimelinessFramework",
    "WorkingCalendar",
    "REQUIRED_SETTINGS",
]


class TimelinessFramework(StrEnum):
    """The framework the SLA registry comes from. It names the registry; the
    classes and targets themselves are the deadline registry."""

    ENTITY_METHODOLOGY = "entity_methodology"
    TAMM = "tamm"
    GSR = "gsr"
    OTHER = "other"


class DigitalChannelDefinition(StrEnum):
    """What counts as a digital channel."""

    ALL_NON_PHONE = "all_non_phone"
    LIVE_CHAT_AND_SELF_SERVICE = "live_chat_and_self_service"


class ComparisonBasis(StrEnum):
    """What a run is compared with."""

    PREVIOUS_PERIOD = "previous_period"
    SAME_PERIOD_LAST_YEAR = "same_period_last_year"


class RecordedType(StrEnum):
    """The canonical form of a CRM's recorded case type."""

    INQUIRY = "inquiry"
    SERVICE_REQUEST = "service_request"
    COMPLAINT = "complaint"
    INCIDENT = "incident"
    SUGGESTION = "suggestion"
    COMPLIMENT = "compliment"


class SlaUnit(StrEnum):
    """How an SLA class's target is counted (BO v1.1 §5 rule 2)."""

    CALENDAR_HOURS = "calendar_hours"
    WORKING_HOURS = "working_hours"
    WORKING_DAYS = "working_days"


class SlaClass(BaseModel):
    """One row of the SLA registry: a severity group and its target."""

    key: str = Field(min_length=1, description="Stable id, e.g. 'urgent'.")
    name_ar: str
    name_en: str | None = None
    severity_values: list[str] = Field(
        default_factory=list,
        description="The recorded severity values (``severity``) that belong to this class. Matched "
        "on the folded spelling. A value no class lists is reported as 'unspecified'.",
    )
    target: float = Field(gt=0, description="The resolution target, in ``unit``.")
    unit: SlaUnit
    kpi_target_pct: float = Field(
        default=100.0, gt=0, le=100,
        description="The share of cases that must close within the target.",
    )


class StatusVocabulary(BaseModel):
    """The status values behind the handling outcome and the rejection-reason keywords,
    as the run reads them — built from the request's reference lists
    (``ReferenceLists.status_vocabulary``). Empty means the tenant sent none."""

    approved: list[str] = Field(default_factory=list)
    rejected: list[str] = Field(default_factory=list)
    completed: list[str] = Field(default_factory=list)
    rejection_keywords: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Reason → keywords in the resolution. Keys 'duplicate' and "
        "'out_of_jurisdiction'; a rejected case matching none is 'other'.",
    )


_DAYS = {
    "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
}
_CALENDAR_RE = re.compile(
    r"^\s*(?P<d1>[A-Za-z]{3})[a-z]*\s*[-–—]\s*(?P<d2>[A-Za-z]{3})[a-z]*\s+"
    r"(?P<h1>\d{1,2}):(?P<m1>\d{2})\s*[-–—]\s*(?P<h2>\d{1,2}):(?P<m2>\d{2})\s*$"
)


class WorkingCalendar(BaseModel):
    """The working calendar, parsed: which weekdays are worked and between which hours."""

    weekdays: list[int] = Field(description="Python weekday numbers, Monday = 0.")
    start: time
    end: time

    @classmethod
    def parse(cls, text: str) -> "WorkingCalendar":
        match = _CALENDAR_RE.match(text or "")
        if not match:
            raise ValueError(
                "working_calendar must read like 'Mon–Fri 07:30–15:30'."
            )
        first = _DAYS[match["d1"].lower()]
        last = _DAYS[match["d2"].lower()]
        days, day = [], first
        while True:
            days.append(day)
            if day == last:
                break
            day = (day + 1) % 7
        start = time(int(match["h1"]), int(match["m1"]))
        end = time(int(match["h2"]), int(match["m2"]))
        if end <= start:
            raise ValueError("working_calendar must end after it starts.")
        return cls(weekdays=days, start=start, end=end)


class TenantSettings(BaseModel):
    """The Complaints domain's context fields."""

    source_system: str | None = Field(
        default=None,
        description="Source system / نظام المصدر. Printed in the introduction and "
        "the methodology sources table.",
    )
    timeliness_framework: TimelinessFramework = Field(
        default=TimelinessFramework.ENTITY_METHODOLOGY,
        description="The framework the registry comes from; printed in the methodology.",
    )
    llm_threshold: float = Field(
        default=0.75, ge=0, le=1,
        description="Rule-chain confidence below this goes to the model.",
    )
    review_threshold: float = Field(
        default=0.65, ge=0, le=1,
        description="Confidence below this goes to the deep review — a second, "
        "higher-effort AI pass («آلي - مراجعة معمّقة»), not a person.",
    )
    digital_channel_definition: DigitalChannelDefinition = Field(
        default=DigitalChannelDefinition.ALL_NON_PHONE,
        description="Default: every channel except phone and walk-in.",
    )
    digital_channels: list[str] | None = Field(
        default=None,
        description="An explicit digital-channel list that overrides ``digital_channel_definition``, matched on "
        "the channel values as recorded.",
    )
    root_cause_extraction: bool = Field(
        default=False,
        description="On: a root cause per case, umbrella discovery, and Sections 02–03. "
        "Off by default for complaints: the journey frictions already carry a "
        "root-cause category (the BO's root-cause ruling).",
    )
    umbrella_count_range: str = Field(
        default="6–10",
        description="Target umbrella count for the discovery step.",
    )
    agent_level_reporting: bool = Field(
        default=False,
        description="Non-punitive per-owner figures. Queues excluded; never ranked.",
    )
    focus_categories_count: int = Field(
        default=2, ge=1, le=5, description="Focus categories in Section 02 (root-cause extraction)."
    )
    working_calendar: str = Field(
        default="Mon–Fri 07:30–15:30",
        description="The working week and hours the working-day and working-hour "
        "SLA classes are counted in. Default: the UAE federal working week.",
    )
    public_holidays: list[date] = Field(
        default_factory=list,
        description="Non-working dates, maintained by the Client Admin.",
    )
    duplicate_keywords: list[str] = Field(
        default_factory=lambda: ["مكرر"],
        description="Keywords in the resolution text that flag a duplicate — a "
        "data-quality indicator reported beside the formal duplicate category, never "
        "used to reclassify.",
    )
    satisfaction_target_pct: float | None = Field(
        default=None, gt=0, le=100,
        description="Post-resolution satisfaction target. Reported only with "
        "``satisfaction_result_pct``.",
    )
    satisfaction_result_pct: float | None = Field(
        default=None, ge=0, le=100,
        description="The period's satisfaction result, from the entity's survey. Absent: "
        "'not measured this period'.",
    )
    acknowledgement_target_hours: float | None = Field(
        default=24, gt=0,
        description="Time to acknowledge receipt, in calendar hours. Computed only "
        "when the export carries the accepted date-time (``accepted_datetime``).",
    )
    case_type_map: dict[str, RecordedType] | None = Field(
        default=None,
        description="Recorded case-type value → canonical type, for values the built-in "
        "recogniser does not know. The scope stays complaints (fixed).",
    )
    event_threshold_pct: float = Field(
        default=50.0, gt=0,
        description="EVENTS: a category's month-over-month rise that counts as an event.",
    )
    event_min_cases: int = Field(
        default=10, ge=1, description="EVENTS: the smallest month count that can be one."
    )
    top_root_causes: int = Field(default=12, ge=1, le=50)
    root_causes_per_bundle: int = Field(default=5, ge=1, le=20)
    near_duplicate_similarity: float = Field(
        default=0.95, ge=0.8, le=1.0,
        description="Classification: a case whose description and resolution embed at least "
        "this similar to an earlier case's copies its labels instead of being classified "
        "(«آلي - موثوق»). 1.0 turns it off (exact duplicates are always reused).",
    )
    topic_similarity: float = Field(
        default=0.70, ge=0.5, le=0.99,
        description="Journey analysis: inside a category, complaints whose subjects embed at "
        "least this similar form one topic group, the unit frictions and notification "
        "opportunities are assigned. Measured on the reference tenant's 2025 subjects: the "
        "median nearest-neighbour similarity is 0.72; at 0.80 nine cases in ten stand alone.",
    )
    faq_group_similarity: float = Field(
        default=0.70, ge=0.5, le=0.99,
        description="FAQ detection: complaints whose subjects embed at least this similar are "
        "grouped as one question. Measured on the reference 2025 subjects: 13 groups of three "
        "or more at 0.70, three at 0.85.",
    )
    frictions_count: int = Field(
        default=6, ge=1, le=12,
        description="Journey frictions asked for — a design constant (BO §9), not model output.",
    )
    priority_faqs: int = Field(
        default=6, ge=1, le=30,
        description="Priority FAQs listed, the largest question groups — a design constant.",
    )
    initiatives_count: int = Field(
        default=6, ge=1, le=12,
        description="Roadmap initiatives asked for — a design constant.",
    )
    faq_min_cases: int = Field(
        default=3, ge=1,
        description="The smallest question group that can be a priority FAQ.",
    )
    queue_owner_pattern: str = Field(
        default="SM-ND|queue|قائمة|فريق|إدارة",
        description="Regex. An owner matching it is a queue, not a person.",
    )

    @model_validator(mode="before")
    @classmethod
    def _basis_moved(cls, data: Any) -> Any:
        # Refused rather than ignored, so a caller still sending it learns where it went.
        if isinstance(data, dict) and "comparison_basis" in data:
            raise ValueError("settings.comparison_basis moved to options.comparison_basis, beside the "
                             "comparison baseline it describes.")
        return data

    @field_validator("umbrella_count_range")
    @classmethod
    def _range(cls, value: str) -> str:
        cls.parse_range(value)
        return value

    @field_validator("working_calendar")
    @classmethod
    def _calendar(cls, value: str) -> str:
        WorkingCalendar.parse(value)
        return value

    @field_validator("queue_owner_pattern")
    @classmethod
    def _pattern(cls, value: str) -> str:
        re.compile(value)
        return value

    @model_validator(mode="after")
    def _thresholds(self) -> "TenantSettings":
        if self.review_threshold > self.llm_threshold:
            raise ValueError(
                "review_threshold cannot exceed llm_threshold: a case below the review "
                "threshold is by definition below the model threshold."
            )
        return self

    @staticmethod
    def parse_range(value: str) -> tuple[int, int]:
        numbers = [int(n) for n in re.findall(r"\d+", value or "")]
        if len(numbers) != 2 or numbers[0] < 1 or numbers[0] > numbers[1]:
            raise ValueError("umbrella_count_range must read like '6–10'.")
        return numbers[0], numbers[1]

    def umbrella_range(self) -> tuple[int, int]:
        return self.parse_range(self.umbrella_count_range)

    def calendar(self) -> WorkingCalendar:
        return WorkingCalendar.parse(self.working_calendar)


# No context field is required: each has the default the BO document states, and the
# methodology section prints the values used. Kept as the one place that would say so.
REQUIRED_SETTINGS: dict[str, str] = {}
