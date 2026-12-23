"""
The context fields of the Complaints domain — the single-value part of the reference lists.

The Domain Admin fills these in the Builder's data home; the platform sends them on
every run inside ``reference_lists``, beside the categories and the other lists
(``ReferenceLists`` extends ``TenantSettings``; there is no separate ``settings`` object). The domain is a configuration, not one tenant's product (BO v1.1 §0): every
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
values and the rejection keywords are lists (BO, 2026-12-18) and carry no client
defaults.
"""
from __future__ import annotations

import re
from datetime import date, time, timedelta
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = [
    "ComparisonBasis",
    "DigitalChannelDefinition",
    "RecordedType",
    "SlaClass",
    "SlaUnit",
    "StatusVocabulary",
    "TenantSettings",
    "TimelinessFramework",
    "Holiday",
    "Weekday",
    "WorkingCalendar",
    "WorkingHours",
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


class Weekday(StrEnum):
    MON = "mon"
    TUE = "tue"
    WED = "wed"
    THU = "thu"
    FRI = "fri"
    SAT = "sat"
    SUN = "sun"

    @property
    def number(self) -> int:
        """Python's weekday number, Monday = 0."""
        return list(Weekday).index(self)

    @property
    def label(self) -> str:
        return self.value.capitalize()


class WorkingHours(BaseModel):
    """The hours worked on each working day."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    start: time = Field(default=time(7, 30), alias="from", description="Start of the working day, 'HH:MM'.")
    end: time = Field(default=time(15, 30), alias="to", description="End of the working day, 'HH:MM'.")

    @model_validator(mode="after")
    def _order(self) -> "WorkingHours":
        if self.end <= self.start:
            raise ValueError("working_calendar.working_hours must end after it starts.")
        return self


class Holiday(BaseModel):
    """A public holiday: one day, or a run of days, both ends included."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(min_length=1, description="As the Client Admin entered it, e.g. 'National Day'.")
    start: date = Field(alias="from", description="First day, ISO date.")
    end: date = Field(alias="to", description="Last day, ISO date — the same as 'from' for one day.")

    @model_validator(mode="after")
    def _order(self) -> "Holiday":
        if self.end < self.start:
            raise ValueError(f"Holiday '{self.name}' ends before it starts.")
        if (self.end - self.start).days > 366:
            raise ValueError(f"Holiday '{self.name}' spans more than a year.")
        return self

    def dates(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range((self.end - self.start).days + 1)]


class WorkingCalendar(BaseModel):
    """The entity calendar, as the client profile holds it: the weekend days, the public
    holidays, and the hours worked on the other days."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    weekend_days: list[Weekday] = Field(
        default_factory=lambda: [Weekday.SAT, Weekday.SUN],
        description="The days not worked each week. Default: Saturday and Sunday — the UAE "
        "federal working week, Monday to Friday.",
    )
    working_hours: WorkingHours = Field(
        default_factory=WorkingHours,
        description="The hours worked on a working day. Default 07:30–15:30.",
    )
    holidays: list[Holiday] = Field(
        default_factory=list, description="Public holidays, maintained by the Client Admin.",
    )

    @field_validator("weekend_days", mode="before")
    @classmethod
    def _days(cls, value: Any) -> Any:
        # 'Sat', 'sat' and 'Saturday' are the same day; a repeat is the same day too.
        if not isinstance(value, list):
            return value
        out: list[str] = []
        for item in value:
            day = str(item).strip().lower()
            day = next((d.value for d in Weekday if day in (d.value, _DAY_NAMES[d])), day)
            if day not in out:
                out.append(day)
        return out

    @model_validator(mode="after")
    def _a_working_day(self) -> "WorkingCalendar":
        if len(self.weekend_days) == len(Weekday):
            raise ValueError("working_calendar.weekend_days leaves no working day.")
        self.weekend_days = sorted(self.weekend_days, key=lambda d: d.number)
        return self

    @property
    def weekdays(self) -> list[int]:
        """The working weekdays, Python numbers (Monday = 0)."""
        off = {d.number for d in self.weekend_days}
        return [n for n in range(7) if n not in off]

    @property
    def start(self) -> time:
        return self.working_hours.start

    @property
    def end(self) -> time:
        return self.working_hours.end

    def holiday_dates(self) -> list[date]:
        """Every holiday date, each once, in order."""
        return sorted({d for h in self.holidays for d in h.dates()})

    def label(self) -> str:
        """The working week and hours, e.g. 'Mon–Fri 07:30–15:30'."""
        days = list(Weekday)
        work = set(self.weekdays)
        firsts = [n for n in sorted(work) if (n - 1) % 7 not in work]
        if len(work) == 7:
            week = "Mon–Sun"
        elif len(firsts) == 1:
            first, last = firsts[0], firsts[0]
            while (last + 1) % 7 in work:
                last = (last + 1) % 7
            week = days[first].label if first == last else f"{days[first].label}–{days[last].label}"
        else:
            week = ", ".join(days[n].label for n in sorted(work))
        return f"{week} {self.start:%H:%M}–{self.end:%H:%M}"


_DAY_NAMES = {
    Weekday.MON: "monday", Weekday.TUE: "tuesday", Weekday.WED: "wednesday", Weekday.THU: "thursday",
    Weekday.FRI: "friday", Weekday.SAT: "saturday", Weekday.SUN: "sunday",
}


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
    working_calendar: WorkingCalendar = Field(
        default_factory=WorkingCalendar,
        description="The entity calendar: weekend days, working hours and public holidays — "
        "what the working-day and working-hour SLA classes are counted in.",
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
            raise ValueError("comparison_basis moved to options.comparison_basis, beside the "
                             "comparison baseline it describes.")
        if isinstance(data, dict) and "public_holidays" in data:
            raise ValueError("public_holidays moved to reference_lists.working_calendar.holidays, as "
                             "{name, from, to} entries.")
        if isinstance(data, dict) and isinstance(data.get("working_calendar"), str):
            raise ValueError("reference_lists.working_calendar is an object: {weekend_days, working_hours, holidays} "
                             "— e.g. {\"weekend_days\": [\"sat\", \"sun\"]} for a Monday-to-Friday week.")
        return data

    @field_validator("umbrella_count_range")
    @classmethod
    def _range(cls, value: str) -> str:
        cls.parse_range(value)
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
        return self.working_calendar


# No context field is required: each has the default the BO document states, and the
# methodology section prints the values used. Kept as the one place that would say so.
REQUIRED_SETTINGS: dict[str, str] = {}
