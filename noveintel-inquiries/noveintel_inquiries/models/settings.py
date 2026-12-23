"""
The Domain Definition Sheet's context fields — the single-value part of the reference lists.

The Domain Admin fills these in the Builder's data home; the platform sends them on
every run inside ``reference_lists``, beside the taxonomy and the other lists
(``ReferenceLists`` extends ``TenantSettings``; there is no separate ``settings`` object).
Four are **required** by the definition — the deadline registry, the timeliness
framework and the case-type scope here, and the taxonomy — and a request without them
is refused with ``missing_required_columns``, naming each one, exactly as a missing
required column is. The schema marks them optional only so that one check can name
every missing field in one answer rather than pydantic reporting them one by one.

Everything else carries the default the Prerequisites §2.3 states, so a request that
says nothing about, say, the digital-channel set gets the documented default and the
report says which basis it used.
"""
from __future__ import annotations

import re
from datetime import date, time, timedelta
from enum import StrEnum

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = [
    "CaseTypeScope",
    "ComparisonBasis",
    "DigitalChannelDefinition",
    "FrameworkId",
    "FrameworkSelection",
    "RecordedType",
    "TenantSettings",
    "TimelinessFramework",
    "Holiday",
    "Weekday",
    "WorkingCalendar",
    "WorkingHours",
    "REQUIRED_SETTINGS",
    "DEFAULT_DEFLECTABLE_BUNDLES",
    "SlaClass",
    "SlaUnit",
]


class TimelinessFramework(StrEnum):
    """Which framework the timeliness figures are reported against."""

    ENTITY_PROCESS_KPI = "entity_process_kpi"
    TAMM = "tamm"
    GSR = "gsr"
    OTHER = "other"


class CaseTypeScope(StrEnum):
    """Which recorded case types the report analyses."""

    INQUIRIES_AND_SERVICE_REQUESTS = "inquiries_and_service_requests"
    INQUIRIES_ONLY = "inquiries_only"
    ALL_RECORDED_TYPES = "all_recorded_types"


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


class FrameworkId(StrEnum):
    """The framework registry (Prerequisites §1.D)."""

    ENTITY_PROCESS_KPI = "entity_process_kpi"
    TAMM_CONTACT_CENTRE = "tamm_contact_centre"
    AD_GOV_CUSTOMER_SERVICE_GUIDE = "ad_gov_customer_service_guide"
    GSR = "gsr"


class FrameworkSelection(BaseModel):
    """One framework the Client Admin selected, with the targets they set.

    Targets are tenant values — the brief fixes none. Omitted targets take the
    registry default the entity's process document states (acceptance 120 minutes,
    classification 16 working hours); timeliness and resolution default to the
    deadline registry.
    """

    id: FrameworkId
    targets: dict[str, float] = Field(
        default_factory=dict,
        description=(
            "Per-indicator targets. Keys: acceptance_minutes, "
            "classification_working_hours, resolution_working_days, "
            "timeliness_working_days, pending_working_days."
        ),
    )


class SlaUnit(StrEnum):
    """How a deadline class's target is counted."""

    CALENDAR_HOURS = "calendar_hours"
    WORKING_HOURS = "working_hours"
    WORKING_DAYS = "working_days"



class SlaClass(BaseModel):
    """One row of the deadline registry: a severity group and its target — the
    complaints service's shape."""

    key: str = Field(min_length=1, description="Stable id, e.g. 'all' or 'urgent'.")
    name_ar: str
    name_en: str | None = None
    severity_values: list[str] = Field(
        default_factory=list,
        description="The recorded severity values (``severity``) that belong to this class, matched on the "
        "folded spelling. Left empty, the class takes every case no other class lists — so a one-row "
        "registry with none applies to every case (ADPF: one row, 2 working days). At most one class "
        "may leave it empty; with none, a severity no class lists has no deadline.",
    )
    target: float = Field(gt=0, description="The resolution target, in ``unit``.")
    unit: SlaUnit
    kpi_target_pct: float = Field(
        default=100.0, gt=0, le=100,
        description="The share of cases that must close within the target. Carried with the registry; "
        "the inquiries report prints no per-class compliance yet.",
    )

    def label(self, lang: str) -> str:
        """The target as the report prints it: «يومان عمل», «4 ساعة عمل», "2 working days"."""
        whole = int(self.target) if float(self.target).is_integer() else self.target
        if lang == "en":
            noun = {SlaUnit.CALENDAR_HOURS: "hour", SlaUnit.WORKING_HOURS: "working hour",
                    SlaUnit.WORKING_DAYS: "working day"}[self.unit]
            return f"{whole} {noun}{'s' if whole != 1 else ''}"
        if self.unit is SlaUnit.WORKING_DAYS:
            if whole == 1:
                return "يوم عمل واحد"
            if whole == 2:
                return "يومان عمل"
            return f"{whole} أيام عمل" if isinstance(whole, int) and whole <= 10 else f"{whole} يوم عمل"
        return f"{whole} {'ساعة عمل' if self.unit is SlaUnit.WORKING_HOURS else 'ساعة'}"


# Prerequisites §2.3: Procedures · Eligibility · Values · Payment dates · Locations.
# Umbrellas are AI-generated per tenant, so this default only bites when a tenant's
# umbrellas carry these names — ADPF's do. A tenant overrides it by name.
DEFAULT_DEFLECTABLE_BUNDLES: tuple[str, ...] = (
    "طلب إجراءات ومتطلبات الخدمة",
    "شروط الاستحقاق والأهلية",
    "قيم ومبالغ وآلية الاحتساب",
    "مواعيد الصرف والمستحقات المالية",
    "مواقع وقنوات التواصل",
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
    """The Domain Definition Sheet's context fields."""

    source_system: str | None = Field(
        default=None,
        description="Source system / نظام المصدر, e.g. 'TAMM CRM'. Printed in the "
        "introduction and the methodology sources table.",
    )
    deadline_registry: list[SlaClass] | None = Field(
        default=None, min_length=1,
        description="**Required.** The deadline classes: one per severity group, each with its target, "
        "unit and KPI target (ADPF: one row for every case, 2 working days). The printed timeliness "
        "target, and the framework indicators measured from timestamps.",
    )
    timeliness_framework: TimelinessFramework | None = Field(
        default=None,
        description="**Required.** The framework timeliness is reported against.",
    )
    case_type_scope: CaseTypeScope | None = Field(
        default=None,
        description="**Required.** Which recorded case types are analysed. "
        "Excluded types are counted and reported in the scope note.",
    )
    llm_threshold: float = Field(
        default=0.75, ge=0, le=1,
        description="Rule-chain confidence below this goes to the model.",
    )
    review_threshold: float = Field(
        default=0.65, ge=0, le=1,
        description="Confidence below this goes to the deep review — a second, "
        "higher-effort AI pass («آلي - مراجعة معمّقة»), not a person. A tenant may set both thresholds equal "
        "(ADPF ran a single 0.90 gate).",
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
        description="On: a root cause per case (the root-cause codebook's rules), "
        "umbrella discovery, and Sections 02–03.",
    )
    umbrella_count_range: str = Field(
        default="6–10",
        description="Target umbrella count for the discovery step.",
    )
    agent_level_reporting: bool = Field(
        default=False,
        description="Non-punitive per-owner figures. Queues excluded; never ranked.",
    )
    focus_services_count: int = Field(
        default=2, ge=1, le=5, description="Focus services in Section 02."
    )
    working_calendar: WorkingCalendar = Field(
        default_factory=WorkingCalendar,
        description="The entity calendar: weekend days, working hours and public holidays. "
        "Used only where a framework indicator is measured from timestamps in working time.",
    )
    frameworks: list[FrameworkSelection] = Field(
        default_factory=list,
        description="The framework registry selections (Prerequisites §1.D). Empty "
        "means the ``timeliness_framework`` alone, at its registry defaults.",
    )
    deflectable_bundles: list[str] | None = Field(
        default=None,
        description="Umbrellas the tenant marks self-service-able (DEFLECTABLE_PCT). "
        "Default: procedures, eligibility, values, payment dates, locations.",
    )
    event_threshold_pct: float = Field(
        default=50.0, gt=0,
        description="EVENTS: a cluster's month-over-month rise that counts as an event.",
    )
    event_min_cases: int = Field(
        default=30, ge=1, description="EVENTS: the smallest month count that can be one."
    )
    top_root_causes: int = Field(default=12, ge=1, le=50)
    root_causes_per_bundle: int = Field(default=5, ge=1, le=20)
    near_duplicate_similarity: float = Field(
        default=0.95, ge=0.8, le=1.0,
        description="Classification: a case whose description and resolution embed at least this "
        "similar to an earlier case's copies its labels instead of being classified («آلي - موثوق»). "
        "On the ADPF Q2 file, 10.6% of cases had such a neighbour, and the human-reviewed labels of "
        "the pair agreed 95.3% of the time. 1.0 turns it off (exact duplicates are always reused).",
    )
    faq_group_similarity: float = Field(
        default=0.88, ge=0.5, le=0.99,
        description="FAQ detection: root causes whose embeddings are at least this similar "
        "(cosine) are grouped as one question. Calibrated on the ADPF Q2 master: 0.85 "
        "merges a request's follow-up into how to apply for it; 0.90 splits paraphrases.",
    )
    priority_faqs: int = Field(
        default=8, ge=1, le=30,
        description="Section 04: how many priority FAQs (the largest question groups) are listed.",
    )
    faq_min_cases: int = Field(
        default=3, ge=1,
        description="Section 04: the smallest question group that can be a priority FAQ.",
    )
    queue_owner_pattern: str = Field(
        default="SM-ND|queue|قائمة|فريق",
        description="Regex. An owner matching it is a queue, not a person.",
    )
    case_type_map: dict[str, RecordedType] | None = Field(
        default=None,
        description="Recorded case-type value → canonical type, for values the "
        "built-in recogniser does not know.",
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
        if isinstance(data, dict) and "timeliness_target_working_days" in data:
            raise ValueError("timeliness_target_working_days was replaced by reference_lists.deadline_registry: "
                             "[{\"key\": \"all\", \"name_ar\": \"جميع الحالات\", \"target\": 2, "
                             "\"unit\": \"working_days\"}] is the same 2-working-day target for every case.")
        return data

    @field_validator("deadline_registry")
    @classmethod
    def _registry(cls, value: list[SlaClass] | None) -> list[SlaClass] | None:
        keys = [c.key for c in value or []]
        if len(set(keys)) != len(keys):
            raise ValueError("deadline_registry: each class needs its own key.")
        if sum(1 for c in value or [] if not c.severity_values) > 1:
            raise ValueError("deadline_registry: only one class may leave severity_values empty "
                             "(it takes every case no other class lists).")
        return value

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

    def selected_frameworks(self) -> list[FrameworkSelection]:
        """The registry selections, defaulting to the ``timeliness_framework``."""
        if self.frameworks:
            return list(self.frameworks)
        mapping = {
            TimelinessFramework.ENTITY_PROCESS_KPI: FrameworkId.ENTITY_PROCESS_KPI,
            TimelinessFramework.TAMM: FrameworkId.TAMM_CONTACT_CENTRE,
            TimelinessFramework.GSR: FrameworkId.GSR,
        }
        chosen = mapping.get(self.timeliness_framework or TimelinessFramework.OTHER)
        return [FrameworkSelection(id=chosen)] if chosen else []

    def deadline_label(self, lang: str) -> str:
        """The registry's targets as the report prints them: one class alone, several by name."""
        registry = self.deadline_registry or []
        if len(registry) == 1:
            return registry[0].label(lang)
        sep = ", " if lang == "en" else "، "
        return sep.join(f"{(c.name_en or c.key) if lang == 'en' else c.name_ar}: {c.label(lang)}" for c in registry)

    def deflectable(self) -> list[str]:
        if self.deflectable_bundles is not None:
            return list(self.deflectable_bundles)
        return list(DEFAULT_DEFLECTABLE_BUNDLES)


# The required context fields, by field name → label.
REQUIRED_SETTINGS: dict[str, str] = {
    "deadline_registry": "Deadline registry / سجل المهل",
    "timeliness_framework": "Timeliness framework / إطار الالتزام الزمني",
    "case_type_scope": "Case-type scope / نطاق أنواع الحالات",
}
