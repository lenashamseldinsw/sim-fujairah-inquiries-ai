"""
The bundle's ``outputs`` — every figure and chart of the report, by stable key, the CDA
domain's shape.

Every key is always present. An output the data cannot support is ``"status":
"absent"`` with an ``absence_reason`` and the ``data_notes`` that explain it — never a
missing key — and its ``chart`` is null. A chart is ``outputs[key].chart``: there is no
separate list, and each chart output's key is the chart's own (``ChartKey``), so a
section's ``charts`` names its outputs too.

What an output holds does not depend on ``options.sections``: a hidden section's
figures and charts — an optional section's too — are returned for the dashboard
whatever the documents print. The one exception is an output only the qualitative
analysis produces, which does not run when no shown section needs it
(``not_computed``).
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

    NOT_SUPPLIED = "not_supplied"      # no record carries a column it needs, or a reference list it needs (the deadline registry, the status values) was not sent
    NO_DATA = "no_data"                # the column was sent empty, or the data holds nothing to show
    NOT_CONFIGURED = "not_configured"  # a setting turned it off (root-cause extraction)
    NOT_COMPUTED = "not_computed"      # the analysis behind it did not run: no shown section needed it
    NO_BASELINE = "no_baseline"        # a comparison, with no ``comparison`` baseline sent


class OutputKey(StrEnum):
    """Stable identifiers for the report's outputs: the headline figures, then one per
    chart (the chart's own key)."""

    # The headline figures (the cover)
    TOTAL_CASES = "total_cases"
    DIGITAL_SHARE_PCT = "digital_share_pct"
    FORMAL_REJECTION_RATE = "formal_rejection_rate"
    ON_TIME_PCT = "on_time_pct"
    TOP_CATEGORY = "top_category"
    CLOSED_CASES = "closed_cases"
    PREVENTABLE_CASES = "preventable_cases"
    CRM_ON_TIME_PCT = "crm_on_time_pct"
    MISROUTED = "misrouted"
    BUNDLES = "bundles"
    # Section 01
    MONTHLY_BAR = ChartKey.MONTHLY_BAR.value
    CATEGORY_BAR = ChartKey.CATEGORY_BAR.value
    SERVICE_DISTRIBUTION = ChartKey.SERVICE_DISTRIBUTION.value
    CRM_MAIN_SERVICE_BAR = ChartKey.CRM_MAIN_SERVICE_BAR.value
    CHANNEL_DONUT = ChartKey.CHANNEL_DONUT.value
    CHANNEL_COMPARISON_BAR = ChartKey.CHANNEL_COMPARISON_BAR.value
    OUTCOME_DONUT = ChartKey.OUTCOME_DONUT.value
    SLA_BY_CLASS_STACKED = ChartKey.SLA_BY_CLASS_STACKED.value
    SEVERITY_MIX = ChartKey.SEVERITY_MIX.value
    DEPARTMENT_DISTRIBUTION = ChartKey.DEPARTMENT_DISTRIBUTION.value
    ACTUAL_TYPE_MIX = ChartKey.ACTUAL_TYPE_MIX.value
    # Section 02
    FOCUS_1_MONTHLY_BAR = ChartKey.FOCUS_1_MONTHLY_BAR.value
    FOCUS_1_BUNDLE_BAR = ChartKey.FOCUS_1_BUNDLE_BAR.value
    FOCUS_2_MONTHLY_BAR = ChartKey.FOCUS_2_MONTHLY_BAR.value
    FOCUS_2_BUNDLE_BAR = ChartKey.FOCUS_2_BUNDLE_BAR.value
    FOCUS_3_MONTHLY_BAR = ChartKey.FOCUS_3_MONTHLY_BAR.value
    FOCUS_3_BUNDLE_BAR = ChartKey.FOCUS_3_BUNDLE_BAR.value
    FOCUS_4_MONTHLY_BAR = ChartKey.FOCUS_4_MONTHLY_BAR.value
    FOCUS_4_BUNDLE_BAR = ChartKey.FOCUS_4_BUNDLE_BAR.value
    FOCUS_5_MONTHLY_BAR = ChartKey.FOCUS_5_MONTHLY_BAR.value
    FOCUS_5_BUNDLE_BAR = ChartKey.FOCUS_5_BUNDLE_BAR.value
    # Section 03
    BUNDLE_BAR = ChartKey.BUNDLE_BAR.value
    BUNDLE_CATEGORY_HEATMAP = ChartKey.BUNDLE_CATEGORY_HEATMAP.value
    TOP_ROOT_CAUSES_BAR = ChartKey.TOP_ROOT_CAUSES_BAR.value
    LATE_BY_BUNDLE_BAR = ChartKey.LATE_BY_BUNDLE_BAR.value
    # The customer journey (optional)
    FRICTIONS_BAR = ChartKey.FRICTIONS_BAR.value
    # Section 04
    PREVENTABLE_BAR = ChartKey.PREVENTABLE_BAR.value
    # The AI use cases (optional)
    PERIOD_COMPARISON = ChartKey.PERIOD_COMPARISON.value


#: The outputs that are a figure, not a chart.
FIGURE_OUTPUTS: tuple[OutputKey, ...] = (
    OutputKey.TOTAL_CASES, OutputKey.DIGITAL_SHARE_PCT, OutputKey.FORMAL_REJECTION_RATE, OutputKey.ON_TIME_PCT,
    OutputKey.TOP_CATEGORY, OutputKey.CLOSED_CASES, OutputKey.PREVENTABLE_CASES, OutputKey.CRM_ON_TIME_PCT,
    OutputKey.MISROUTED, OutputKey.BUNDLES,
)

_FOCUS = tuple(OutputKey(f"focus_{i}_{kind}") for i in range(1, 6) for kind in ("monthly_bar", "bundle_bar"))

#: The outputs each section displays, in display order — the same whatever
#: ``options.sections`` shows. The cover's tiles are the headline figures.
SECTION_OUTPUTS: dict[ReportSection, tuple[OutputKey, ...]] = {
    ReportSection.COVER: FIGURE_OUTPUTS,
    ReportSection.EXECUTIVE_SUMMARY: (),
    ReportSection.STATISTICS: (
        OutputKey.MONTHLY_BAR, OutputKey.CATEGORY_BAR, OutputKey.SERVICE_DISTRIBUTION, OutputKey.CRM_MAIN_SERVICE_BAR,
        OutputKey.CHANNEL_DONUT, OutputKey.CHANNEL_COMPARISON_BAR, OutputKey.OUTCOME_DONUT,
        OutputKey.SLA_BY_CLASS_STACKED, OutputKey.SEVERITY_MIX, OutputKey.DEPARTMENT_DISTRIBUTION,
        OutputKey.ACTUAL_TYPE_MIX,
    ),
    ReportSection.CATEGORY_FOCUS: _FOCUS,
    ReportSection.ROOT_CAUSES: (
        OutputKey.BUNDLE_BAR, OutputKey.BUNDLE_CATEGORY_HEATMAP, OutputKey.TOP_ROOT_CAUSES_BAR,
        OutputKey.LATE_BY_BUNDLE_BAR,
    ),
    ReportSection.CUSTOMER_JOURNEY: (OutputKey.FRICTIONS_BAR,),
    ReportSection.DIGITAL_GAPS: (),
    ReportSection.DIGITAL_TRANSFORMATION: (OutputKey.PREVENTABLE_BAR,),
    ReportSection.AI_USE_CASES: (OutputKey.PERIOD_COMPARISON,),
    ReportSection.IMPROVEMENT_ROADMAP: (),
    ReportSection.CONCLUSION: (),
    ReportSection.APPENDICES: (),
}


class DenominatorBasis(StrEnum):
    CASES = "cases"            # every case of the run — the run's one denominator
    IN_SCOPE = "in_scope"      # the complaints analysed (mis-routed contacts aside)
    CLASSIFIED = "classified"  # the complaints with a category
    CLOSED = "closed"          # the closed complaints
    MEASURED = "measured"      # the closed complaints whose timeliness could be measured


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
