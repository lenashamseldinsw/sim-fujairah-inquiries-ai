"""
The bundle's ``outputs``, the CDA domain's shape: every figure and chart by stable key,
always all of them, an absent one with its reason; a chart is ``outputs[key].chart`` —
there is no separate chart list — and the display flags never change it.
"""
from __future__ import annotations

import pytest

from noveintel_complaints.models import ChartKey, ComplaintsBundle, GenerateComplaintsReportRequest, OutputKey
from noveintel_complaints.models.outputs import FIGURE_OUTPUTS, SECTION_OUTPUTS

from .test_pipeline import _request, _run, charts_of


def test_every_chart_is_an_output_and_the_list_is_gone():
    assert {k.value for k in ChartKey} <= {k.value for k in OutputKey}
    assert "charts" not in ComplaintsBundle.model_fields and "outputs" in ComplaintsBundle.model_fields
    listed = [k for keys in SECTION_OUTPUTS.values() for k in keys]
    assert set(listed) == set(OutputKey) and set(FIGURE_OUTPUTS) <= set(listed)


@pytest.fixture
def bundle(reference_2025, gateway, tmp_path):
    body = _request(reference_2025, english=False).model_dump(mode="json", exclude_none=True)
    # A channel only the baseline had: this period's share of it is a gap, not a zero.
    body["comparison"]["channel_pct"]["قناة سابقة"] = 5.0
    return _run(GenerateComplaintsReportRequest.model_validate(body), tmp_path)[0]


def test_every_key_is_always_there(bundle):
    assert list(bundle.outputs) == list(OutputKey)
    for key, output in bundle.outputs.items():
        assert output.key is key
        assert (output.status == "available") == (output.absence_reason is None), key
        if output.status == "absent":
            assert output.chart is None and output.value is None


def test_figures_and_charts(bundle):
    total = bundle.outputs[OutputKey.TOTAL_CASES]
    assert total.value.value == bundle.total_cases and total.source == "KPI.total_cases"
    on_time = bundle.outputs[OutputKey.ON_TIME_PCT]
    assert on_time.value.unit == "pct" and on_time.value.denominator.basis == "measured"
    category = bundle.outputs[OutputKey.CATEGORY_BAR]
    assert category.chart.key is ChartKey.CATEGORY_BAR
    assert sum(i.value for i in category.breakdown.items) == category.breakdown.denominator.value


def test_the_reasons(bundle):
    # Root-cause extraction is off in this request; no FAQ catalogue gives nothing a reason.
    assert bundle.outputs[OutputKey.BUNDLE_BAR].absence_reason == "not_configured"
    assert bundle.outputs[OutputKey.FOCUS_1_MONTHLY_BAR].absence_reason == "not_configured"
    assert bundle.outputs[OutputKey.PERIOD_COMPARISON].status == "available"   # an optional section's chart, still returned


def test_a_missing_value_is_null_not_zero(bundle):
    chart = bundle.outputs[OutputKey.CHANNEL_COMPARISON_BAR].chart
    i = chart.categories_ar.index("قناة سابقة")
    assert chart.series[1].values[i] is None and chart.series[0].values[i] == 5.0
    drawn = next(c for c in _walk_charts(bundle.report["ar"]) if c["key"] == "channel_comparison_bar")
    assert drawn["series"][1]["data"][i] == 0.0   # what Word draws


def _walk_charts(node):
    if isinstance(node, dict):
        yield from node.get("charts") or []
        for value in node.values():
            yield from _walk_charts(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_charts(item)


def test_hiding_a_section_changes_no_output(reference_2025, gateway, tmp_path):
    shown = _run(_request(reference_2025, english=False), tmp_path / "a")[0]
    hidden = _run(_request(reference_2025, english=False, sections={"statistics": {"show": False}}), tmp_path / "b")[0]
    assert {c.key for c in charts_of(hidden)} == {c.key for c in charts_of(shown)}
    assert hidden.outputs[OutputKey.CHANNEL_DONUT] == shown.outputs[OutputKey.CHANNEL_DONUT]
