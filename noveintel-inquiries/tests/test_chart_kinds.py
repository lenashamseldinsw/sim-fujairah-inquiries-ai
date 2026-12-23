"""
``ChartSpec`` is CDA's shape, and ``options.chart_kinds`` picks the kind each chart is
drawn as — in ``charts`` and in both Word documents alike. A kind the chart's data
cannot take returns the default with CDA's ``chart_kind_not_supported`` warning; a
chart the run does not draw is not warned about.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pytest
from lxml import etree
from pydantic import ValidationError

from noveintel_inquiries.models import AnalysisOptions, ChartKey, ChartKind, ChartSeries, ChartSpec, Language
from noveintel_inquiries.models.charts import ALLOWED_KINDS, DEFAULT_KINDS

from .test_pipeline import charts_of, _request, _run

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

# Drawn as asked: a line, a donut, a stacked chart, a bar split drawn round, a round
# split drawn as bars. Refused: a rate as a pie, a matrix as bars. Not drawn by this run
# (its section is retired), so not warned about although a split cannot be a line.
REQUESTED = {
    "monthly_bar": "line",
    "channel_donut": "donut",
    "recorded_vs_true_stacked": "stacked_bar",
    "main_service_bar": "pie",
    "timeliness_donut": "horizontal_bar",
    "near_over_by_bundle_bar": "pie",
    "bundle_service_heatmap": "bar",
    "severity_mix": "line",
}

# ``ChartKind`` → what Word draws: the plot element, and a bar's direction and grouping.
WORD = {
    "bar": ("barChart", "col", "clustered"),
    "horizontal_bar": ("barChart", "bar", "clustered"),
    "stacked_bar": ("barChart", "col", "stacked"),
    "line": ("lineChart", None, None),
    "pie": ("pieChart", None, None),
    "donut": ("doughnutChart", None, None),
}


def _word_charts(document: bytes) -> dict[str, tuple]:
    """Each Word chart by its title: the plot element, bar direction and grouping."""
    out = {}
    with zipfile.ZipFile(io.BytesIO(document)) as z:
        for name in z.namelist():
            if not re.fullmatch(r"word/charts/chart\d+\.xml", name):
                continue
            root = etree.fromstring(z.read(name))
            title = "".join(t.text or "" for t in root.iter(f"{A}t") if any(p.tag == f"{C}title" for p in t.iterancestors()))
            plot = next(el for el in root.find(f".//{C}plotArea") if el.tag.endswith("Chart"))
            bar_dir, grouping = plot.find(f"{C}barDir"), plot.find(f"{C}grouping")
            out[title.strip()] = (plot.tag.removeprefix(C),
                                  bar_dir.get("val") if bar_dir is not None else None,
                                  grouping.get("val") if grouping is not None and plot.tag == f"{C}barChart" else None)
    return out


def _documents(bundle) -> dict[Language, bytes]:
    return {lang: Path(ref.url.removeprefix("file://")).read_bytes() for lang, ref in bundle.documents.report.items()}


def _run_with(fixture, tmp_path, chart_kinds=None):
    options = {"include_english": True, **({"chart_kinds": chart_kinds} if chart_kinds else {})}
    bundle, _ = _run(_request(fixture, options=options), tmp_path)
    return bundle


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    from .fakes import FakeGateway, install

    mp = pytest.MonkeyPatch()
    install(mp, FakeGateway())
    try:
        fixture = request.getfixturevalue("adpf_labelled")
        default = _run_with(fixture, tmp_path_factory.mktemp("default"))
        asked = _run_with(fixture, tmp_path_factory.mktemp("asked"), REQUESTED)
    finally:
        mp.undo()
    return default, asked


# ── The shape ──────────────────────────────────────────────────────────────────


def test_chart_spec_is_cdas_shape():
    assert list(ChartSpec.model_fields) == [
        "key", "kind", "title_ar", "title_en", "categories_ar", "categories_en", "series",
        "value_suffix", "highlight_index", "center_value",
    ]
    assert list(ChartSeries.model_fields) == ["name_ar", "name_en", "values", "colors"]
    assert {k.value for k in ChartKind} == {
        "bar", "horizontal_bar", "donut", "gauge", "line", "pie", "stacked_bar", "heatmap"}
    with pytest.raises(ValidationError):
        ChartSeries(name_ar="", name_en="", values=[1.0], colors=["blue"])
    assert ChartSeries(name_ar="", name_en="", values=[None, 1.0], colors=["#abc"]).values == [None, 1.0]


def test_every_chart_has_a_default_among_its_allowed_kinds():
    assert set(DEFAULT_KINDS) == set(ALLOWED_KINDS) == set(ChartKey)
    for key, kind in DEFAULT_KINDS.items():
        assert kind in ALLOWED_KINDS[key], key
    # Today's drawing: columns, Word's horizontal bars, pies (the doughnuts were drawn as
    # pies), and the stacked charts as clustered columns.
    assert DEFAULT_KINDS[ChartKey.MONTHLY_BAR] is ChartKind.BAR
    assert DEFAULT_KINDS[ChartKey.MAIN_SERVICE_BAR] is ChartKind.HORIZONTAL_BAR
    assert DEFAULT_KINDS[ChartKey.CHANNEL_DONUT] is ChartKind.PIE
    assert DEFAULT_KINDS[ChartKey.RECORDED_VS_TRUE_STACKED] is ChartKind.BAR


def test_chart_kinds_refuses_an_unknown_key_or_kind():
    assert AnalysisOptions(chart_kinds={"monthly_bar": "line"}).chart_kinds == {ChartKey.MONTHLY_BAR: ChartKind.LINE}
    # A known kind the chart cannot take is not refused: the run warns and draws the default.
    assert AnalysisOptions(chart_kinds={"monthly_bar": "gauge"}).chart_kinds[ChartKey.MONTHLY_BAR] is ChartKind.GAUGE
    for bad in ({"not_a_chart": "bar"}, {"monthly_bar": "column"}, {"monthly_bar": "doughnut"}, {"monthly_bar": 3}):
        with pytest.raises(ValidationError):
            AnalysisOptions(chart_kinds=bad)


# ── A run ──────────────────────────────────────────────────────────────────────


def test_default_kinds_are_drawn_and_echoed(runs):
    default = runs[0]
    assert not [w for w in default.warnings if w.code == "chart_kind_not_supported"]
    assert charts_of(default)
    for spec in charts_of(default):
        assert spec.kind is DEFAULT_KINDS[spec.key], spec.key
    charts = {c.key.value: c for c in charts_of(default)}
    assert charts["timeliness_donut"].series[0].colors == ["#2E8B6B", "#C68A2E", "#B5393F"]
    assert charts["recorded_vs_true_stacked"].series[0].colors == [charts["monthly_bar"].series[0].colors[0]]


def test_no_requirement_code_reaches_a_chart(runs):
    for bundle in runs:
        assert all("output_id" not in spec.model_dump() for spec in charts_of(bundle))
        for lang in (Language.AR, Language.EN):
            charts = list(_chart_dicts(bundle.report[lang]))
            assert charts and all("output_id" not in c and "colors" not in c for c in charts)


def _chart_dicts(node):
    if isinstance(node, dict):
        yield from node.get("charts") or []
        for value in node.values():
            yield from _chart_dicts(value)
    elif isinstance(node, list):
        for item in node:
            yield from _chart_dicts(item)


@pytest.mark.parametrize("which", [0, 1], ids=["default", "asked"])
def test_charts_and_both_word_documents_agree(runs, which):
    bundle = runs[which]
    documents = _documents(bundle)
    assert set(documents) == {Language.AR, Language.EN}
    for lang, document in documents.items():
        drawn = _word_charts(document)
        charts = list(_chart_dicts(bundle.report[lang]))
        kinds = {c["key"]: c.get("type") for c in charts}
        # A chart plotting a name with no English is withheld from the English report.
        withheld = {c["key"] for c in charts if c.get("withheld")}
        for spec in charts_of(bundle):
            if spec.key.value in withheld:
                assert lang is Language.EN and spec.title(lang.value) not in drawn
                continue
            assert kinds[spec.key.value] == spec.kind.value
            if spec.kind is ChartKind.HEATMAP:
                assert spec.title(lang.value) not in drawn
                continue
            assert drawn[spec.title(lang.value)] == WORD[spec.kind.value], (lang, spec.key)


def test_a_requested_kind_is_drawn_and_echoed(runs):
    charts = {c.key.value: c for c in charts_of(runs[1])}
    assert charts["monthly_bar"].kind is ChartKind.LINE
    assert charts["channel_donut"].kind is ChartKind.DONUT
    assert charts["recorded_vs_true_stacked"].kind is ChartKind.STACKED_BAR
    assert charts["main_service_bar"].kind is ChartKind.PIE
    assert charts["timeliness_donut"].kind is ChartKind.HORIZONTAL_BAR
    # A bar split drawn round takes the categorical palette, one colour per slice.
    pie = charts["main_service_bar"].series[0]
    assert len(pie.colors) == len(pie.values) and len(set(pie.colors)) > 1
    # A round split drawn as bars keeps each status on its locked colour.
    assert charts["timeliness_donut"].series[0].colors == ["#2E8B6B", "#C68A2E", "#B5393F"]
    for lang, document in _documents(runs[1]).items():
        drawn = _word_charts(document)
        assert drawn[charts["monthly_bar"].title(lang.value)] == ("lineChart", None, None)
        assert drawn[charts["channel_donut"].title(lang.value)] == ("doughnutChart", None, None)
        assert drawn[charts["recorded_vs_true_stacked"].title(lang.value)] == ("barChart", "col", "stacked")


def test_a_kind_the_chart_cannot_take_returns_the_default_with_a_warning(runs):
    charts = {c.key.value: c for c in charts_of(runs[1])}
    assert charts["near_over_by_bundle_bar"].kind is ChartKind.HORIZONTAL_BAR
    assert charts["bundle_service_heatmap"].kind is ChartKind.HEATMAP
    refused = [w for w in runs[1].warnings if w.code == "chart_kind_not_supported"]
    # Once each, although both languages draw the chart; none for severity_mix, which
    # this run does not draw.
    assert [w.detail for w in refused] == [
        {"output": "near_over_by_bundle_bar", "requested": "pie", "returned": "horizontal_bar",
         "allowed": ["bar", "horizontal_bar"]},
        {"output": "bundle_service_heatmap", "requested": "bar", "returned": "heatmap", "allowed": ["heatmap"]},
    ]
    assert "severity_mix" not in charts
