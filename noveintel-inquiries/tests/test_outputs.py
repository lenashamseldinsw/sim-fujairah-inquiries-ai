"""
The bundle's ``outputs`` — the CDA domain's outputs layer, in place of a chart list.

Every key is always present; one the data cannot support is absent with a reason, never
missing. A chart is ``outputs[key].chart``, keyed as the chart, and drawn as the
documents draw it — but a missing value stays null, and ``options.sections`` changes
what the documents print, not what the dashboard is given.
"""
from __future__ import annotations

import pytest

from noveintel_inquiries.models import InquiriesBundle, OutputKey, ReportSection
from noveintel_inquiries.models.outputs import FIGURE_OUTPUTS, SECTION_OUTPUTS

from .fakes import install
from .test_pipeline import _only, _request, _run


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    adpf = request.getfixturevalue("adpf_labelled")
    cases = {
        "full": {},
        "hidden": {"options": {"include_english": False, "sections": {
            **_only("statistics", "conclusion"), "statistics": {"show_chart": False}}}},
        "no_roots": {"reference_lists": {**_request(adpf).reference_lists.model_dump(mode="json", exclude_unset=True),
                                         "root_cause_extraction": False},
                     "options": {"include_english": False}},
    }
    out = {}
    for name, overrides in cases.items():
        mp = pytest.MonkeyPatch()
        install(mp)
        try:
            out[name] = _run(_request(adpf, **overrides), tmp_path_factory.mktemp(name))[0]
        finally:
            mp.undo()
    return out


def test_there_is_no_chart_list_any_more():
    assert "charts" not in InquiriesBundle.model_fields and "outputs" in InquiriesBundle.model_fields


def test_every_key_is_always_there_in_key_order(runs):
    for bundle in runs.values():
        assert list(bundle.outputs) == list(OutputKey)
        for key, output in bundle.outputs.items():
            assert output.key is key
            assert (output.absence_reason is None) == (output.status == "available")
            if output.status == "absent":
                assert output.chart is None and output.value is None and output.breakdown is None


def test_a_figure_carries_its_value_and_a_chart_output_its_chart(runs):
    bundle = runs["full"]
    total = bundle.outputs[OutputKey.TOTAL_CASES]
    assert (total.value.value, total.value.unit, total.source) == (bundle.total_cases, "count", "KPI.total_cases")
    within = bundle.outputs[OutputKey.WITHIN_DEADLINE_PCT].value
    assert within.unit == "pct" and within.denominator.value == bundle.total_cases
    for key, output in bundle.outputs.items():
        if key in FIGURE_OUTPUTS:
            assert output.chart is None
        elif output.status == "available":
            assert output.chart is not None and output.chart.key.value == key.value


def test_a_split_comes_whole_with_its_denominator(runs):
    bundle = runs["full"]
    months = bundle.outputs[OutputKey.MONTHLY_BAR].breakdown
    assert sum(i.value for i in months.items) == bundle.total_cases - bundle.metrics["MONTHLY"]["undated"]
    assert months.denominator.basis == "cases"
    timeliness = bundle.outputs[OutputKey.TIMELINESS_DONUT].breakdown
    assert [i.label_en for i in timeliness.items][:3] == ["Within deadline", "Near deadline", "Over deadline"]


def test_each_section_names_its_outputs_and_each_drawn_chart_is_one(runs):
    bundle = runs["full"]
    for key, items in bundle.sections.items():
        assert items.outputs == [k.value for k in SECTION_OUTPUTS[key]]
        for chart in items.charts:
            assert bundle.outputs[OutputKey(chart.value)].chart is not None


def test_a_missing_value_stays_null_in_the_chart(runs):
    # The baseline recorded the phone channel only: the other channels have no previous share.
    chart = runs["full"].outputs[OutputKey.CHANNEL_COMPARISON_BAR].chart
    previous = chart.series[0].values
    assert None in previous and all(v is None or v >= 0 for v in previous)


def test_display_changes_the_documents_not_the_outputs(runs):
    full, hidden = runs["full"], runs["hidden"]
    assert hidden.sections[ReportSection.STATISTICS].charts == []
    for key in SECTION_OUTPUTS[ReportSection.STATISTICS]:
        assert (hidden.outputs[key].status, bool(hidden.outputs[key].chart)) == (full.outputs[key].status, bool(full.outputs[key].chart))
    # A hidden section's charts are still drawn for the dashboard…
    assert hidden.outputs[OutputKey.BUNDLE_BAR].chart is not None
    # …but FAQ detection does not run for a hidden Section 04, so its outputs were never computed.
    assert hidden.outputs[OutputKey.FAQ_COVERAGE_BAR].absence_reason == "not_computed"


def test_root_cause_outputs_without_root_cause_extraction(runs):
    outputs = runs["no_roots"].outputs
    for key in (*SECTION_OUTPUTS[ReportSection.ROOT_CAUSES], *SECTION_OUTPUTS[ReportSection.SERVICE_FOCUS], OutputKey.BUNDLES):
        assert outputs[key].absence_reason == "not_configured", key


def test_a_kind_asked_for_a_chart_this_run_does_not_draw_is_not_warned_about(adpf_labelled, gateway, tmp_path):
    options = {"include_english": False, "chart_kinds": {"severity_mix": "line", "monthly_bar": "pie"}}
    bundle, _ = _run(_request(adpf_labelled, options=options), tmp_path)
    warned = [w.detail["output"] for w in bundle.warnings if w.code == "chart_kind_not_supported"]
    assert warned == ["monthly_bar"]
