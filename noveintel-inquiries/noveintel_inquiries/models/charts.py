"""
Renderer-agnostic chart specifications.

A spec carries data, bilingual titles and categories, and colours. It says nothing
about the renderer: the same spec becomes a Word chart in the .docx the pipeline
builds, an ECharts option in a dashboard, or an SVG in a front end. That is the point
— rendering belongs to the consumer, and this service does not pick one for it.

``ChartSpec``, ``ChartSeries`` and ``ChartKind`` are the shared shape, kept identical
to CDA's so one parser reads every NoveIntelligence module; ``stacked_bar`` and
``heatmap`` are this module's additions to the kinds. ``ChartKey`` is **not** shared:
each module defines its own enum of stable chart identifiers, and with it the kind each
chart is drawn as by default (``DEFAULT_KINDS``) and the kinds its data can take
(``ALLOWED_KINDS``).

``kind`` is the caller's choice, echoed back: the platform's admins decide which kinds
a chart may use, and ``options.chart_kinds`` carries the pick. A kind the chart's data
cannot take returns the default with a ``chart_kind_not_supported`` warning.

**Select charts by ``key``, never by position or by list length.** That is the
cross-module contract the BO adopted on 2026-08-27, and it exists because the number
of charts varies with the data — a tenant with no rejected requests gets no rejection
chart, and a consumer reading ``charts[3]`` then renders the wrong one under the
right heading.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

__all__ = ["ALLOWED_KINDS", "DEFAULT_KINDS", "ChartKey", "ChartKind", "ChartSeries", "ChartSpec", "HexColor"]

HexColor = Annotated[str, Field(pattern=r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")]


class ChartKind(StrEnum):
    """How a spec is meant to be drawn — the kind the report draws it as."""

    # CDA's vocabulary: ``bar`` is vertical columns, ``horizontal_bar`` lies down.
    DONUT = "donut"
    BAR = "bar"
    HORIZONTAL_BAR = "horizontal_bar"
    GAUGE = "gauge"
    LINE = "line"
    # This module's additions.
    PIE = "pie"
    STACKED_BAR = "stacked_bar"
    HEATMAP = "heatmap"


class ChartKey(StrEnum):
    """Stable identifiers for the charts a run can produce.

    The ADPF identities are Data Mapping §6's, verbatim; the Fujairah-native ones keep
    the names this API already published, except ``sla_compliance``, which is now
    Data Mapping's ``timeliness_donut`` (O10). A key absent from ``charts`` means the
    data did not support that chart, which is not an error. Select by key, never by
    position.
    """

    # Fujairah-native (S3)
    CLASSIFICATION_MIX = "classification_mix"          # O7 recorded vs actual type
    ACTUAL_TYPE_MIX = "actual_type_mix"                # O8
    SERVICE_DISTRIBUTION = "service_distribution"      # O9 recorded service tag
    SEVERITY_MIX = "severity_mix"                      # O11
    SUB_CLASS_BY_TYPE = "sub_class_by_type"            # O13
    DEPARTMENT_DISTRIBUTION = "department_distribution"  # O14
    CLASSIFICATION_QUALITY = "classification_quality"  # O21
    PERIOD_COMPARISON = "period_comparison"            # O20
    # Data Mapping §6
    MONTHLY_BAR = "monthly_bar"                        # O19
    MAIN_SERVICE_BAR = "main_service_bar"
    SUB_SERVICE_BAR = "sub_service_bar"
    CHANNEL_DONUT = "channel_donut"                    # O12
    CHANNEL_COMPARISON_BAR = "channel_comparison_bar"
    TIMELINESS_DONUT = "timeliness_donut"              # O10 (locked status colours)
    RECORDED_VS_TRUE_STACKED = "recorded_vs_true_stacked"
    INQ_PER_100_BAR = "inq_per_100_bar"                # O26
    BUNDLE_BAR = "bundle_bar"                          # O22
    BUNDLE_SERVICE_HEATMAP = "bundle_service_heatmap"  # O23
    NEAR_OVER_BY_BUNDLE_BAR = "near_over_by_bundle_bar"  # O25
    TOP_ROOT_CAUSES_BAR = "top_root_causes_bar"        # O24
    HOWTO_BY_SERVICE_BAR = "howto_by_service_bar"
    FAQ_COVERAGE_BAR = "faq_coverage_bar"
    FOCUS_1_MONTHLY_BAR = "focus_1_monthly_bar"
    FOCUS_1_SUBCLASS_DONUT = "focus_1_subclass_donut"
    FOCUS_1_BUNDLE_BAR = "focus_1_bundle_bar"
    FOCUS_2_MONTHLY_BAR = "focus_2_monthly_bar"
    FOCUS_2_SUBCLASS_DONUT = "focus_2_subclass_donut"
    FOCUS_2_BUNDLE_BAR = "focus_2_bundle_bar"
    FOCUS_3_MONTHLY_BAR = "focus_3_monthly_bar"
    FOCUS_3_SUBCLASS_DONUT = "focus_3_subclass_donut"
    FOCUS_3_BUNDLE_BAR = "focus_3_bundle_bar"
    FOCUS_4_MONTHLY_BAR = "focus_4_monthly_bar"
    FOCUS_4_SUBCLASS_DONUT = "focus_4_subclass_donut"
    FOCUS_4_BUNDLE_BAR = "focus_4_bundle_bar"
    FOCUS_5_MONTHLY_BAR = "focus_5_monthly_bar"
    FOCUS_5_SUBCLASS_DONUT = "focus_5_subclass_donut"
    FOCUS_5_BUNDLE_BAR = "focus_5_bundle_bar"


# What a chart's data can be drawn as. A split of the whole population takes any
# categorical kind; a ranked or truncated list (top N) and a rate per category are
# bars only — a pie of either would print shares that are not the table's; a monthly
# series also takes a line; several series side by side can also stack, never a pie;
# a matrix is a heatmap only (data, never drawn in Word).
_SPLIT = (ChartKind.BAR, ChartKind.HORIZONTAL_BAR, ChartKind.PIE, ChartKind.DONUT)
_RANKED = (ChartKind.BAR, ChartKind.HORIZONTAL_BAR)
_SEQUENCE = (ChartKind.BAR, ChartKind.LINE)
_MULTI_SERIES = (ChartKind.BAR, ChartKind.HORIZONTAL_BAR, ChartKind.STACKED_BAR)
# Two periods side by side: stacking the previous period on the current one means nothing.
_PERIODS = (ChartKind.BAR, ChartKind.HORIZONTAL_BAR)
_MATRIX = (ChartKind.HEATMAP,)

_FOCUS = range(1, 6)

# The kind each chart has always been drawn as, returned when none is requested.
DEFAULT_KINDS: dict[ChartKey, ChartKind] = {
    ChartKey.CLASSIFICATION_MIX: ChartKind.BAR,
    ChartKey.ACTUAL_TYPE_MIX: ChartKind.PIE,
    ChartKey.SERVICE_DISTRIBUTION: ChartKind.HORIZONTAL_BAR,
    ChartKey.SEVERITY_MIX: ChartKind.PIE,
    ChartKey.SUB_CLASS_BY_TYPE: ChartKind.BAR,
    ChartKey.DEPARTMENT_DISTRIBUTION: ChartKind.HORIZONTAL_BAR,
    ChartKey.CLASSIFICATION_QUALITY: ChartKind.PIE,
    ChartKey.PERIOD_COMPARISON: ChartKind.BAR,
    ChartKey.MONTHLY_BAR: ChartKind.BAR,
    ChartKey.MAIN_SERVICE_BAR: ChartKind.HORIZONTAL_BAR,
    ChartKey.SUB_SERVICE_BAR: ChartKind.HORIZONTAL_BAR,
    ChartKey.CHANNEL_DONUT: ChartKind.PIE,
    ChartKey.CHANNEL_COMPARISON_BAR: ChartKind.BAR,
    ChartKey.TIMELINESS_DONUT: ChartKind.PIE,
    ChartKey.RECORDED_VS_TRUE_STACKED: ChartKind.BAR,
    ChartKey.INQ_PER_100_BAR: ChartKind.HORIZONTAL_BAR,
    ChartKey.BUNDLE_BAR: ChartKind.HORIZONTAL_BAR,
    ChartKey.BUNDLE_SERVICE_HEATMAP: ChartKind.HEATMAP,
    ChartKey.NEAR_OVER_BY_BUNDLE_BAR: ChartKind.HORIZONTAL_BAR,
    ChartKey.TOP_ROOT_CAUSES_BAR: ChartKind.HORIZONTAL_BAR,
    ChartKey.HOWTO_BY_SERVICE_BAR: ChartKind.HORIZONTAL_BAR,
    ChartKey.FAQ_COVERAGE_BAR: ChartKind.HORIZONTAL_BAR,
    **{ChartKey(f"focus_{i}_monthly_bar"): ChartKind.BAR for i in _FOCUS},
    **{ChartKey(f"focus_{i}_subclass_donut"): ChartKind.PIE for i in _FOCUS},
    **{ChartKey(f"focus_{i}_bundle_bar"): ChartKind.HORIZONTAL_BAR for i in _FOCUS},
}

ALLOWED_KINDS: dict[ChartKey, tuple[ChartKind, ...]] = {
    ChartKey.CLASSIFICATION_MIX: _MULTI_SERIES,
    ChartKey.ACTUAL_TYPE_MIX: _SPLIT,
    ChartKey.SERVICE_DISTRIBUTION: _RANKED,           # top 15
    ChartKey.SEVERITY_MIX: _SPLIT,
    ChartKey.SUB_CLASS_BY_TYPE: _MULTI_SERIES,
    ChartKey.DEPARTMENT_DISTRIBUTION: _RANKED,        # top 12
    ChartKey.CLASSIFICATION_QUALITY: _SPLIT,
    ChartKey.PERIOD_COMPARISON: _PERIODS,
    ChartKey.MONTHLY_BAR: _SEQUENCE,
    ChartKey.MAIN_SERVICE_BAR: _SPLIT,
    ChartKey.SUB_SERVICE_BAR: _RANKED,                # top 15
    ChartKey.CHANNEL_DONUT: _SPLIT,
    ChartKey.CHANNEL_COMPARISON_BAR: _PERIODS,
    ChartKey.TIMELINESS_DONUT: _SPLIT,
    ChartKey.RECORDED_VS_TRUE_STACKED: _MULTI_SERIES,
    ChartKey.INQ_PER_100_BAR: _RANKED,                # a rate
    ChartKey.BUNDLE_BAR: _SPLIT,
    ChartKey.BUNDLE_SERVICE_HEATMAP: _MATRIX,
    ChartKey.NEAR_OVER_BY_BUNDLE_BAR: _RANKED,        # a rate
    ChartKey.TOP_ROOT_CAUSES_BAR: _RANKED,            # top N
    ChartKey.HOWTO_BY_SERVICE_BAR: _RANKED,           # top 12
    ChartKey.FAQ_COVERAGE_BAR: _RANKED,               # a rate
    **{ChartKey(f"focus_{i}_monthly_bar"): _SEQUENCE for i in _FOCUS},
    **{ChartKey(f"focus_{i}_subclass_donut"): _SPLIT for i in _FOCUS},
    **{ChartKey(f"focus_{i}_bundle_bar"): _RANKED for i in _FOCUS},  # top 5
}


class ChartSeries(BaseModel):
    """One data series. Single-series charts carry exactly one of these."""

    name_ar: str = Field(description="Series label in Arabic, for legends and tooltips.")
    name_en: str = Field(description="Series label in English, for legends and tooltips.")
    values: list[float | None] = Field(
        description=(
            "One value per category, in the same order as ChartSpec.categories. Null "
            "where the series has no value at that category — draw a gap, not a zero. "
            "This module sends 0 only when zero is the truth."
        )
    )
    colors: list[HexColor] = Field(
        default_factory=list,
        description=(
            "Per-value colours. Either empty (renderer picks), one colour applied to "
            "the whole series, or one per value — a pie's or donut's slices."
        ),
    )

    def name(self, lang: str) -> str:
        """Series label for the given language."""
        return self.name_ar if lang == "ar" else self.name_en


class ChartSpec(BaseModel):
    """A single chart: what it is, what it plots, and how it is coloured."""

    key: ChartKey = Field(
        description=(
            "Stable identifier for what this chart shows. Select on this — never on "
            "the chart's position in the list, which varies with the data."
        )
    )
    kind: ChartKind = Field(
        description=(
            "How the chart is drawn — the kind the caller asked for in "
            "``options.chart_kinds``, or the chart's default when none was asked for or "
            "its data cannot take the one asked for. The Word report draws this kind."
        )
    )
    title_ar: str = Field(description="Chart title in Arabic.")
    title_en: str = Field(description="Chart title in English.")
    categories_ar: list[str] = Field(
        description="Category labels in Arabic — along the primary axis, or slice labels."
    )
    categories_en: list[str | None] = Field(
        description=(
            "The same categories in English, in the same order. Platform vocabulary and "
            "taxonomy names carry their English; a tenant-recorded value takes its English "
            "from ``entity.catalogue`` (or its own English half) only — never a translation. "
            "A category with no English name is null: the English report does not draw the "
            "chart, and the bundle's ``english_tables_withheld`` warning names the values."
        )
    )
    series: list[ChartSeries] = Field(
        description=(
            "One entry per plotted series; pies and donuts carry exactly one. Every "
            "series has one value per category."
        )
    )
    value_suffix: str | None = Field(
        default=None,
        description="Unit to append when displaying values, e.g. '%'.",
    )
    highlight_index: int | None = Field(
        default=None,
        description="Index of the category the chart emphasises, for a renderer to annotate.",
    )
    center_value: float | None = Field(
        default=None,
        description="The number shown in the middle of a gauge. Gauges only.",
    )

    def title(self, lang: str) -> str:
        """Chart title for the given language."""
        return self.title_ar if lang == "ar" else self.title_en

    def categories(self, lang: str) -> list[str | None]:
        """Category labels for the given language."""
        return self.categories_ar if lang == "ar" else self.categories_en
