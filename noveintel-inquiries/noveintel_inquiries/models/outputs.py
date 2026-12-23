"""
The bundle's ``outputs`` — every figure and chart of the report, by stable key, the CDA
domain's shape.

Every key is always present. An output the data cannot support is ``"status":
"absent"`` with an ``absence_reason`` and the ``data_notes`` that explain it — never a
missing key — and its ``chart`` is null. A chart is ``outputs[key].chart``: there is no
separate list, and each chart output's key is the chart's own (``ChartKey``), so a
section's ``charts`` names its outputs too.

What an output holds does not depend on ``options.sections``: a hidden section's
figures and charts are returned for the dashboard whatever the documents print. The
one exception is an output only the qualitative analysis produces, which does not run
for a hidden section (``not_computed``).
"""
from __future__ import annotations

from enum import StrEnum
from pydantic import BaseModel, Field

from .charts import ChartKey, ChartSpec
from .enums import ReportSection

__all__ = [
    "Breakdown", "BreakdownItem", "Denominator", "DenominatorBasis", "Figure", "OutputAbsence", "OutputKey",
    "OutputStatus", "ReportOutput", "FIGURE_OUTPUTS", "SECTION_OUTPUTS",
]


class OutputStatus(StrEnum):
    AVAILABLE = "available"
    ABSENT = "absent"


class OutputAbsence(StrEnum):
    """Why an output is absent."""

    NOT_SUPPLIED = "not_supplied"      # no record carries the column it needs, or the reference list was not sent
    NO_DATA = "no_data"                # the column was sent empty, or the data holds nothing to show
    NOT_CONFIGURED = "not_configured"  # a setting turned it off (root-cause extraction, agent-level reporting)
    NOT_COMPUTED = "not_computed"      # the analysis behind it did not run: its section was hidden
    NO_BASELINE = "no_baseline"        # a comparison, with no ``comparison`` baseline sent


class OutputKey(StrEnum):
    """Stable identifiers for the report's outputs: the headline figures, then one per
    chart of the shown sections (the chart's own key)."""

    # The headline figures (the cover)
    TOTAL_CASES = "total_cases"
    CLASSIFIED_PCT = "classified_pct"
    MAIN_SERVICES = "main_services"
    SUB_CLASSES = "sub_classes"
    CLOSED_CASES = "closed_cases"
    RECLASSIFICATION_RATE = "reclassification_rate"
    WITHIN_DEADLINE_PCT = "within_deadline_pct"
    DIGITAL_SHARE_PCT = "digital_share_pct"
    TOP_SERVICE = "top_service"
    INQ_PER_100_TX = "inq_per_100_tx"
    BUNDLES = "bundles"
    # Section 01
    MONTHLY_BAR = ChartKey.MONTHLY_BAR.value
    MAIN_SERVICE_BAR = ChartKey.MAIN_SERVICE_BAR.value
    SUB_SERVICE_BAR = ChartKey.SUB_SERVICE_BAR.value
    SERVICE_DISTRIBUTION = ChartKey.SERVICE_DISTRIBUTION.value
    INQ_PER_100_BAR = ChartKey.INQ_PER_100_BAR.value
    CHANNEL_DONUT = ChartKey.CHANNEL_DONUT.value
    CHANNEL_COMPARISON_BAR = ChartKey.CHANNEL_COMPARISON_BAR.value
    RECORDED_VS_TRUE_STACKED = ChartKey.RECORDED_VS_TRUE_STACKED.value
    TIMELINESS_DONUT = ChartKey.TIMELINESS_DONUT.value
    # Section 02
    FOCUS_1_MONTHLY_BAR = ChartKey.FOCUS_1_MONTHLY_BAR.value
    FOCUS_1_SUBCLASS_DONUT = ChartKey.FOCUS_1_SUBCLASS_DONUT.value
    FOCUS_1_BUNDLE_BAR = ChartKey.FOCUS_1_BUNDLE_BAR.value
    FOCUS_2_MONTHLY_BAR = ChartKey.FOCUS_2_MONTHLY_BAR.value
    FOCUS_2_SUBCLASS_DONUT = ChartKey.FOCUS_2_SUBCLASS_DONUT.value
    FOCUS_2_BUNDLE_BAR = ChartKey.FOCUS_2_BUNDLE_BAR.value
    FOCUS_3_MONTHLY_BAR = ChartKey.FOCUS_3_MONTHLY_BAR.value
    FOCUS_3_SUBCLASS_DONUT = ChartKey.FOCUS_3_SUBCLASS_DONUT.value
    FOCUS_3_BUNDLE_BAR = ChartKey.FOCUS_3_BUNDLE_BAR.value
    FOCUS_4_MONTHLY_BAR = ChartKey.FOCUS_4_MONTHLY_BAR.value
    FOCUS_4_SUBCLASS_DONUT = ChartKey.FOCUS_4_SUBCLASS_DONUT.value
    FOCUS_4_BUNDLE_BAR = ChartKey.FOCUS_4_BUNDLE_BAR.value
    FOCUS_5_MONTHLY_BAR = ChartKey.FOCUS_5_MONTHLY_BAR.value
    FOCUS_5_SUBCLASS_DONUT = ChartKey.FOCUS_5_SUBCLASS_DONUT.value
    FOCUS_5_BUNDLE_BAR = ChartKey.FOCUS_5_BUNDLE_BAR.value
    # Section 03
    BUNDLE_BAR = ChartKey.BUNDLE_BAR.value
    BUNDLE_SERVICE_HEATMAP = ChartKey.BUNDLE_SERVICE_HEATMAP.value
    TOP_ROOT_CAUSES_BAR = ChartKey.TOP_ROOT_CAUSES_BAR.value
    NEAR_OVER_BY_BUNDLE_BAR = ChartKey.NEAR_OVER_BY_BUNDLE_BAR.value
    # Section 04
    FAQ_COVERAGE_BAR = ChartKey.FAQ_COVERAGE_BAR.value
    HOWTO_BY_SERVICE_BAR = ChartKey.HOWTO_BY_SERVICE_BAR.value


#: The outputs that are a figure, not a chart.
FIGURE_OUTPUTS: tuple[OutputKey, ...] = (
    OutputKey.TOTAL_CASES, OutputKey.CLASSIFIED_PCT, OutputKey.MAIN_SERVICES, OutputKey.SUB_CLASSES,
    OutputKey.CLOSED_CASES, OutputKey.RECLASSIFICATION_RATE, OutputKey.WITHIN_DEADLINE_PCT,
    OutputKey.DIGITAL_SHARE_PCT, OutputKey.TOP_SERVICE, OutputKey.INQ_PER_100_TX, OutputKey.BUNDLES,
)

_FOCUS = tuple(OutputKey(f"focus_{i}_{kind}") for i in range(1, 6) for kind in ("monthly_bar", "subclass_donut", "bundle_bar"))

#: The outputs each section displays, in display order — the same whatever
#: ``options.sections`` shows. The cover's tiles are the headline figures.
SECTION_OUTPUTS: dict[ReportSection, tuple[OutputKey, ...]] = {
    ReportSection.COVER: FIGURE_OUTPUTS,
    ReportSection.EXECUTIVE_SUMMARY: (),
    ReportSection.STATISTICS: (
        OutputKey.MONTHLY_BAR, OutputKey.MAIN_SERVICE_BAR, OutputKey.SUB_SERVICE_BAR, OutputKey.SERVICE_DISTRIBUTION,
        OutputKey.INQ_PER_100_BAR, OutputKey.CHANNEL_DONUT, OutputKey.CHANNEL_COMPARISON_BAR,
        OutputKey.RECORDED_VS_TRUE_STACKED, OutputKey.TIMELINESS_DONUT,
    ),
    ReportSection.SERVICE_FOCUS: _FOCUS,
    ReportSection.ROOT_CAUSES: (
        OutputKey.BUNDLE_BAR, OutputKey.BUNDLE_SERVICE_HEATMAP, OutputKey.TOP_ROOT_CAUSES_BAR,
        OutputKey.NEAR_OVER_BY_BUNDLE_BAR,
    ),
    ReportSection.DIGITAL_CONTENT_OPPORTUNITIES: (OutputKey.FAQ_COVERAGE_BAR, OutputKey.HOWTO_BY_SERVICE_BAR),
    ReportSection.IMPROVEMENT_ROADMAP: (),
    ReportSection.CONCLUSION: (),
    ReportSection.APPENDICES: (),
}


class DenominatorBasis(StrEnum):
    CASES = "cases"            # the in-scope cases — the run's one denominator
    CLASSIFIED = "classified"  # the classified cases


class Denominator(BaseModel):
    value: float
    basis: DenominatorBasis


class Figure(BaseModel):
    """One headline value."""

    value: bool | int | float | str | None = None
    unit: str | None = Field(default=None, description="'count', 'pct' or 'label'.")
    denominator: Denominator | None = Field(default=None, description="Present on every percentage.")


class BreakdownItem(BaseModel):
    label_ar: str
    label_en: str | None = Field(
        default=None, description="Null where no English name is known — never a translation.")
    value: float
    pct: float | None = None


class Breakdown(BaseModel):
    """A split, in full — a chart may draw only its first entries."""

    items: list[BreakdownItem] = Field(default_factory=list)
    denominator: Denominator


class ReportOutput(BaseModel):
    """One figure or chart of the report."""

    key: OutputKey
    status: OutputStatus
    absence_reason: OutputAbsence | None = Field(default=None, description="Null when available.")
    value: Figure | None = Field(default=None, description="The headline figure; null for a chart output.")
    figures: dict[str, Figure] = Field(default_factory=dict, description="Supporting figures, named after metrics keys.")
    breakdown: Breakdown | None = Field(default=None, description="The split a chart draws, when it is one split.")
    data_notes: list[str] = Field(
        default_factory=list,
        description="Why the output is absent or thin: 'table_not_supplied' / 'table_empty' (a column it "
        "needs was not supplied, or was sent empty) and their section-wide forms.",
    )
    source: str = Field(default="", description="Where in ``metrics`` it is read from.")
    chart: ChartSpec | None = Field(default=None, description="Its chart, as the documents draw it; null when absent.")

