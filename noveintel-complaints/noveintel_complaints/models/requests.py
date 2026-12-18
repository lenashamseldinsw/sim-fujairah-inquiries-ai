"""
The input payload for a complaints analysis run.

The request carries the data itself — mapping and file parsing happen upstream in the
platform's data home — plus the tenant's settings (X1–X16), its reference lists, the
stored history the comparison reads, and the identity pack.

``missing_required_fields`` is the one place "required" is decided. For complaints the
required set is the columns U1 · U2 · U3 · U5 · U9 (BO v1.1 §3); every setting and
reference list has a default. A missing column comes back as one
``missing_required_columns`` answer:

    The following input field(s) were missing or unmapped: case_id (U1 · رقم الطلب),
    crm_service (U5 · الخدمة / Recorded service).

Severity (U7) and status (U12) are required in substance for timeliness and the
handling outcome; without them those subsections say "not available" and the run
goes on.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field, field_validator

from .charts import ChartKey, ChartKind
from .columns import REQUIRED_COLUMNS
from .entity import EntityInfo
from .enums import OPTIONAL_SECTIONS, SECTION_TITLES, Language, PeriodGranularity, ReportSection
from .records import ComplaintRecord
from .reference import History, ReferenceLists
from .settings import REQUIRED_SETTINGS, TenantSettings

__all__ = [
    "AnalysisOptions",
    "GenerateComplaintsReportRequest",
    "MissingField",
    "missing_required_fields",
    "missing_fields_message",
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
        "finished Arabic narrative, made in the background, and needs English names in "
        "the taxonomy — without them the English export is unavailable and a warning "
        "says so (Domain 01 ruling).",
    )
    sections: list[ReportSection] | None = Field(
        default=None,
        description="The optional sections the tenant switches on (Module 06), by name, in "
        "any order — the report keeps its own order: ``customer_journey``, "
        "``digital_gaps``, ``ai_use_cases``, or their printed titles in Arabic or English "
        "(«التحديات في رحلة المتعامل», \"AI-powered use cases\"). The core — cover, "
        "executive summary, Sections 01–05, conclusion, appendices — is always produced "
        "(BO ruling C-12); naming a core section is accepted and changes nothing. "
        "``category_focus`` and ``root_causes`` are core but need root-cause extraction "
        "(X8). Omit for the core alone. An unknown name is refused.",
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
    def _section_names(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            value = [value]
        by_name: dict[str, str] = {}
        for section in ReportSection:
            by_name[_fold(section.value)] = section.value
            for title in SECTION_TITLES[section].values():
                by_name[_fold(title)] = section.value
        out = []
        for item in value:
            key = _fold(str(getattr(item, "value", item)))
            if key not in by_name:
                known = ", ".join(s.value for s in ReportSection if s in OPTIONAL_SECTIONS)
                raise ValueError(f"Unknown report section {item!r}. Known sections: {known}.")
            out.append(by_name[key])
        return out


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
    settings: TenantSettings = Field(
        default_factory=TenantSettings,
        description="The tenant's context fields X1–X16. Each has its documented default.",
    )
    reference_lists: ReferenceLists = Field(
        default_factory=ReferenceLists,
        description="The tenant's reference lists. Without ``taxonomy`` the run uses the "
        "platform's neutral categories.",
    )
    history: History | None = Field(
        default=None,
        description="Stored snapshots of earlier runs, for the period comparison.",
    )
    options: AnalysisOptions = Field(default_factory=AnalysisOptions)
    entity: EntityInfo = Field(
        description="Identity and branding of the organisation the report is for. "
        "Required, with no tenant defaults."
    )

    @property
    def is_large(self) -> bool:
        return len(self.records) >= LARGE_RUN_RECORDS


@dataclass(frozen=True)
class MissingField:
    """One required input that did not arrive."""

    field: str
    uid: str
    label: str

    def describe(self) -> str:
        return f"{self.field} ({self.uid} · {self.label})"


def missing_required_fields(request: GenerateComplaintsReportRequest) -> list[MissingField]:
    """Every required input the request lacks, columns first.

    A column counts as present when any record carries it — a blank cell is
    present-but-empty, which degrades rather than refuses.
    """
    supplied: set[str] = set()
    for record in request.records:
        supplied |= record.supplied_columns()

    missing = [
        MissingField(spec.name, spec.uid, f"{spec.label_ar} / {spec.label_en}")
        for spec in REQUIRED_COLUMNS
        if spec.name not in supplied
    ]
    for name, (uid, label) in REQUIRED_SETTINGS.items():
        if getattr(request.settings, name) is None:
            missing.append(MissingField(f"settings.{name}", uid, label))
    return missing


def missing_fields_message(missing: list[MissingField]) -> str:
    return (
        "The following input field(s) were missing or unmapped: "
        + ", ".join(m.describe() for m in missing)
        + "."
    )
