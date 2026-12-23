"""
The input payload for a complaints analysis run.

The request carries the data itself — mapping and file parsing happen upstream in the
platform's data home — plus the tenant's reference lists (its context fields and its
lists, in one object), the baseline the comparison reads, and the identity pack.

``missing_required_fields`` is the one place "required" is decided. For complaints the
required set is the four columns classification cannot run without — case id,
description, resolution and opened date-time; every other column is optional and
degrades the report instead (``engine.gaps``), and every reference list has a default. A missing column comes back as one ``missing_required_columns`` answer:

    The following input field(s) were missing or unmapped: case_id (رقم الطلب / Case ID),
    opened_datetime (تاريخ الإنشاء / Opened date-time).

Severity, the closure date and status carry timeliness and the handling outcome;
without them those subsections print a note in place of their tables and the run
goes on.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field, TypeAdapter, ValidationError, field_validator, model_validator

from .charts import ChartKey, ChartKind
from .columns import REQUIRED_COLUMNS
from .entity import EntityInfo
from .display import DISPLAY_FLAGS, SectionDisplay
from .enums import METHODOLOGY, METHODOLOGY_TITLES, OPTIONAL_SECTIONS, SECTION_TITLES, Language, PeriodGranularity, ReportSection
from .records import ComplaintRecord
from .reference import ComparisonBaseline, ReferenceLists
from .settings import REQUIRED_SETTINGS, ComparisonBasis

__all__ = [
    "AnalysisOptions",
    "GenerateComplaintsReportRequest",
    "MissingField",
    "missing_required_fields",
    "missing_fields_message",
    "settings_moved",
    "LARGE_RUN_RECORDS",
]

# Above this a run is long enough that a caller should be warned. Not a limit.
LARGE_RUN_RECORDS = 5000


class AnalysisOptions(BaseModel):
    """Run-level output options."""

    language: Language = Field(
        default=Language.AR,
        description="The primary report language. Echoed as the bundle's "
        "``primary_language``. The Arabic report is always produced.",
    )
    include_english: bool = Field(
        default=True,
        description="Whether to produce the English report. It is a translation of the "
        "finished Arabic narrative, made in the background, and is always produced when "
        "asked for: a table printing a name with no English (a taxonomy name without "
        "``name_en``, a recorded value ``entity.catalogue`` does not cover) is withheld with "
        "a note, and an ``english_tables_withheld`` warning lists the names.",
    )
    sections: dict[ReportSection, SectionDisplay] = Field(
        default_factory=dict,
        description="What each report section shows, keyed by section — the key "
        "(``executive_summary``, ``statistics``, ``category_focus``, ``root_causes``, "
        "``customer_journey``, ``digital_gaps``, ``digital_transformation``, "
        "``ai_use_cases``, ``improvement_roadmap``, ``conclusion``, ``appendices``) or its "
        "printed title in Arabic or English («التحديات في رحلة المتعامل», \"AI-powered use "
        "cases\"). Each entry is ``{show, show_table, show_chart}``, every flag true by "
        "default. A core section omitted is shown in full; the optional sections "
        "(``customer_journey``, ``digital_gaps``, ``ai_use_cases``) are off unless an entry "
        "shows them (``{\"customer_journey\": {\"show\": true}}``). Any section may be hidden "
        "but the cover and the methodology, which always print in full (asking otherwise is "
        "refused), and at least one other section must stay shown. With the appendices "
        "hidden the methodology prints alone. Numbered sections keep their numbers when one "
        "is hidden or has no data, so the gap shows. ``category_focus`` and ``root_causes`` "
        "also need root-cause extraction; shown without it they are left out with a "
        "``section_omitted`` warning. An unknown section or flag is refused.",
    )

    comparison_basis: ComparisonBasis | None = Field(
        default=None,
        description="What ``comparison`` is: 'previous_period' (the period just before) or "
        "'same_period_last_year'. It names the baseline and tells the writer what it means; "
        "it changes no figure. Required with ``comparison``. Sent without a baseline, the "
        "executive summary prints a note that no prior-period data was available and a "
        "'comparison_baseline_missing' warning says so. Omit both to leave the comparison out.",
    )
    granularity: PeriodGranularity | None = Field(
        default=None,
        description="Granularity to label the period at. Omit to derive it from the "
        "span of the opening dates. Relabels; never filters.",
    )
    chart_kinds: dict[ChartKey, ChartKind] = Field(
        default_factory=dict,
        description=(
            "The kind to draw each chart as, keyed by chart key — the pick the platform's "
            "admins allowed for it. Drawn and echoed in ``charts[].kind`` as asked when "
            "the chart's data can take that kind; otherwise the chart's default kind is "
            "drawn and a 'chart_kind_not_supported' warning says so. A chart the run does "
            "not draw is not warned about. Omit a chart, or the whole map, for its "
            "default kind. An unknown key or kind is refused."
        ),
    )

    @field_validator("chart_kinds", mode="before")
    @classmethod
    def _chart_kinds(cls, value):
        # Refused here, by name of the list, so the 422 never echoes what was sent:
        # pydantic would put an unknown key in the error's location.
        if not isinstance(value, dict):
            return value
        keys, kinds = {k.value for k in ChartKey}, {k.value for k in ChartKind}
        if any(str(getattr(k, "value", k)) not in keys for k in value):
            raise ValueError("chart_kinds names a chart this service does not produce. "
                             f"Known charts: {', '.join(sorted(keys))}.")
        if any(not isinstance(v, str) or str(getattr(v, "value", v)) not in kinds for v in value.values()):
            raise ValueError(f"chart_kinds asks for an unknown kind. Known kinds: {', '.join(k.value for k in ChartKind)}.")
        return value

    @field_validator("sections", mode="before")
    @classmethod
    def _section_display(cls, value):
        return _display_entries(value)

    @model_validator(mode="after")
    def _one_section_is_shown(self) -> "AnalysisOptions":
        """Any section may be hidden, but a report of the cover and the methodology alone is none."""
        if not any(self.section_display(s).show for s in ReportSection if s is not ReportSection.COVER):
            raise ValueError("At least one report section besides the cover and the methodology must be shown.")
        return self

    def section_display(self, section: ReportSection | str) -> SectionDisplay:
        """What a section shows — its entry in ``sections``; else everything for a core
        section, and nothing for an optional one (off unless switched on)."""
        key = ReportSection(str(getattr(section, "value", section)))
        return self.sections.get(key) or SectionDisplay(show=key not in OPTIONAL_SECTIONS)


# Refused before pydantic reads the map, with fixed messages: pydantic would put an
# unknown section or flag in the error's location, and the 422 never echoes what was sent.
_UNKNOWN_SECTION = "options.sections names a section this service does not produce. Known sections: {known}."
_ALWAYS_PRINTED = {ReportSection.COVER.value, METHODOLOGY}


def _display_entries(value):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("options.sections is an object keyed by section, each entry "
                         "{show, show_table, show_chart}.")
    by_name: dict[str, str] = {_fold(METHODOLOGY): METHODOLOGY}
    by_name.update({_fold(t): METHODOLOGY for t in METHODOLOGY_TITLES.values()})
    for section in ReportSection:
        by_name[_fold(section.value)] = section.value
        for title in SECTION_TITLES[section].values():
            by_name[_fold(title)] = section.value
    out: dict[str, dict[str, bool]] = {}
    for name, entry in value.items():
        key = by_name.get(_fold(str(getattr(name, "value", name))))
        if key is None:
            known = ", ".join([s.value for s in ReportSection] + [METHODOLOGY])
            raise ValueError(_UNKNOWN_SECTION.format(known=known))
        if key in out:
            raise ValueError("options.sections names one section twice, by its key and a title or by both titles.")
        flags = _flags(entry)
        if key in _ALWAYS_PRINTED and not all(flags.values()):
            raise ValueError("The cover and the methodology always print in full: they cannot be hidden, "
                             "and their tables and charts cannot be turned off.")
        out[key] = flags
    out.pop(METHODOLOGY, None)
    return out


def _flags(entry) -> dict[str, bool]:
    if isinstance(entry, SectionDisplay):
        return entry.model_dump()
    if entry is None:
        entry = {}
    if not isinstance(entry, dict):
        raise ValueError("Each options.sections entry is an object of display flags: "
                         f"{', '.join(DISPLAY_FLAGS)}.")
    if any(str(flag) not in DISPLAY_FLAGS for flag in entry):
        raise ValueError(f"options.sections has an unknown display flag. Known flags: {', '.join(DISPLAY_FLAGS)}.")
    try:
        return {flag: _BOOL.validate_python(entry.get(flag, True)) for flag in DISPLAY_FLAGS}
    except ValidationError:
        raise ValueError("options.sections display flags are true or false.") from None


_BOOL = TypeAdapter(bool)


def _fold(text: str) -> str:
    """Case, spacing, hyphens, underscores and Arabic diacritics do not matter in a name."""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", text.strip().lower())
    return re.sub(r"[\s_\-—–]+", " ", text).strip()


class GenerateComplaintsReportRequest(BaseModel):
    """The full input payload for a complaints analysis run."""

    records: list[ComplaintRecord] = Field(
        min_length=1,
        description="The period's cases, one object per row, keyed by the universal "
        "column names (or a recognised header spelling — see the schema docs).",
    )
    reference_lists: ReferenceLists = Field(
        default_factory=ReferenceLists,
        description="The tenant's reference lists: its context fields and its lists, in one object. "
        "Each has its documented default; without ``taxonomy`` the run uses the platform's "
        "neutral categories.",
    )
    comparison: ComparisonBaseline | None = Field(
        default=None,
        description="The period to compare against: a previous run's ``snapshot``, sent back "
        "as it came, with ``options.comparison_basis`` saying what it is.",
    )
    options: AnalysisOptions = Field(default_factory=AnalysisOptions)
    entity: EntityInfo = Field(
        description="Identity and branding of the organisation the report is for. "
        "Required, with no tenant defaults."
    )

    @model_validator(mode="before")
    @classmethod
    def _history_replaced(cls, data):
        # Refused rather than ignored: an old caller would otherwise lose its comparison silently.
        if isinstance(data, dict) and "history" in data:
            raise ValueError("history was replaced by comparison (a previous run's snapshot, sent back as it came) "
                             "and options.comparison_basis.")
        return settings_moved(data)

    @model_validator(mode="after")
    def _baseline_has_basis(self) -> "GenerateComplaintsReportRequest":
        if self.comparison is not None and self.options.comparison_basis is None:
            raise ValueError("A comparison baseline needs options.comparison_basis: 'previous_period' or "
                             "'same_period_last_year'.")
        return self

    @property
    def comparison_unavailable(self) -> bool:
        """A comparison asked for (``options.comparison_basis``) with no baseline to make it."""
        return self.comparison is None and self.options.comparison_basis is not None

    @property
    def is_large(self) -> bool:
        return len(self.records) >= LARGE_RUN_RECORDS


@dataclass(frozen=True)
class MissingField:
    """One required input that did not arrive."""

    field: str
    label: str

    def describe(self) -> str:
        return f"{self.field} ({self.label})"


def missing_required_fields(request: GenerateComplaintsReportRequest) -> list[MissingField]:
    """Every required input the request lacks, columns first.

    A column counts as present when any record carries it — a blank cell is
    present-but-empty, which degrades rather than refuses.
    """
    supplied: set[str] = set()
    for record in request.records:
        supplied |= record.supplied_columns()

    missing = [
        MissingField(spec.name, f"{spec.label_ar} / {spec.label_en}")
        for spec in REQUIRED_COLUMNS
        if spec.name not in supplied
    ]
    for name, label in REQUIRED_SETTINGS.items():
        if getattr(request.reference_lists, name) is None:
            missing.append(MissingField(f"reference_lists.{name}", label))
    return missing


def settings_moved(data):
    """Refuse the old ``settings`` object, naming where its fields went — refused rather
    than ignored, so a caller still sending it is not run on defaults."""
    if isinstance(data, dict) and "settings" in data:
        raise ValueError("settings moved into reference_lists: send its fields there, beside the "
                         "taxonomy (e.g. reference_lists.root_cause_extraction).")
    return data


def missing_fields_message(missing: list[MissingField]) -> str:
    return (
        "The following input field(s) were missing or unmapped: "
        + ", ".join(m.describe() for m in missing)
        + "."
    )
