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

from noveintel_complaints.models import AnalysisOptions, ChartKey, ChartKind, ChartSeries, ChartSpec, Language
from noveintel_complaints.models.charts import ALLOWED_KINDS, DEFAULT_KINDS

from .test_pipeline import charts_of, _request, _run

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

# Drawn as asked: a line, a donut, a stacked chart, a bar split drawn round, a round
# split drawn as bars. Refused: two ranked lists as round charts. Not drawn by this run
# (root causes are off), so not warned about although a split cannot be a line.
REQUESTED = {
    "monthly_bar": "line",
    "channel_donut": "donut",
    "sla_by_class_stacked": "stacked_bar",
    "category_bar": "pie",
    "outcome_donut": "horizontal_bar",
    "preventable_bar": "pie",
    "department_distribution": "donut",
    "bundle_bar": "line",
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
        fixture = request.getfixturevalue("reference_2025")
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
    assert DEFAULT_KINDS[ChartKey.CATEGORY_BAR] is ChartKind.HORIZONTAL_BAR
    assert DEFAULT_KINDS[ChartKey.CHANNEL_DONUT] is ChartKind.PIE
    assert DEFAULT_KINDS[ChartKey.SLA_BY_CLASS_STACKED] is ChartKind.BAR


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
    assert [s.colors for s in charts["sla_by_class_stacked"].series] == [["#2E8B6B"], ["#B5393F"], ["#C68A2E"]]
    outcome = charts["outcome_donut"].series[0]
    assert len(outcome.colors) == len(outcome.values)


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
        # ``outputs`` also carries the charts of sections the documents do not print (an
        # optional section left off): only the printed ones are compared.
        for spec in [c for c in charts_of(bundle) if c.key.value in kinds]:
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
    assert charts["sla_by_class_stacked"].kind is ChartKind.STACKED_BAR
    assert charts["category_bar"].kind is ChartKind.PIE
    assert charts["outcome_donut"].kind is ChartKind.HORIZONTAL_BAR
    # A bar split drawn round takes the categorical palette, one colour per slice.
    pie = charts["category_bar"].series[0]
    assert len(pie.colors) == len(pie.values) and len(set(pie.colors)) > 1
    # A round split drawn as bars keeps each outcome on its colour.
    default = {c.key.value: c for c in charts_of(runs[0])}
    assert charts["outcome_donut"].series[0].colors == default["outcome_donut"].series[0].colors
    for lang, document in _documents(runs[1]).items():
        drawn = _word_charts(document)
        assert drawn[charts["monthly_bar"].title(lang.value)] == ("lineChart", None, None)
        assert drawn[charts["channel_donut"].title(lang.value)] == ("doughnutChart", None, None)
        assert drawn[charts["sla_by_class_stacked"].title(lang.value)] == ("barChart", "col", "stacked")


def test_a_kind_the_chart_cannot_take_returns_the_default_with_a_warning(runs):
    charts = {c.key.value: c for c in charts_of(runs[1])}
    assert charts["preventable_bar"].kind is ChartKind.HORIZONTAL_BAR
    assert charts["department_distribution"].kind is ChartKind.HORIZONTAL_BAR
    refused = [w for w in runs[1].warnings if w.code == "chart_kind_not_supported"]
    # Once each, although both languages draw the chart; none for bundle_bar, which
    # this run does not draw.
    assert [w.detail for w in refused] == [
        {"output": "preventable_bar", "requested": "pie", "returned": "horizontal_bar",
         "allowed": ["bar", "horizontal_bar"]},
        {"output": "department_distribution", "requested": "donut", "returned": "horizontal_bar",
         "allowed": ["bar", "horizontal_bar"]},
    ]
    assert "bundle_bar" not in charts
