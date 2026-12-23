"""
``options.sections``: what each section shows (CDA's ``SectionDisplay``), and the
bundle's ``sections`` (CDA's ``ReportSectionItems``).

Any section may be hidden but the cover and the methodology; numbered sections keep the
number they have in the full report; a section's tables or charts can be turned off,
and a sub-heading left with nothing under it goes too.
"""
from __future__ import annotations

import re
import zipfile

import pytest
from pydantic import ValidationError

from noveintel_inquiries import sections
from noveintel_inquiries.models import AnalysisOptions, Language, ReportSection
from noveintel_inquiries.models.narratives import InquiriesReportNarratives, SectionNarratives
from noveintel_inquiries.report import assemble

from .test_pipeline import charts_of, _only, _request, _run

BODY = [s.value for s in ReportSection if s is not ReportSection.COVER]


def _docx(store, bundle, lang: Language) -> zipfile.ZipFile:
    ref = bundle.documents.report[lang]
    return zipfile.ZipFile(store.root / ref.container / ref.key)


def _paragraphs(doc: zipfile.ZipFile) -> list[str]:
    xml = doc.read("word/document.xml").decode("utf-8")
    return ["".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p)) for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)]


def _charts(doc: zipfile.ZipFile) -> list[str]:
    return [n for n in doc.namelist() if re.fullmatch(r"word/charts/chart\d+\.xml", n)]


def _walk(node: dict):
    yield node
    for sub in node.get("subsections") or []:
        yield from _walk(sub)


def _section(bundle, key, lang=Language.AR) -> dict:
    return next(s for s in bundle.report[lang]["sections"] if s["key"] == key)


class TestRequest:
    @pytest.mark.parametrize("key", BODY)
    def test_any_one_section_shown_is_enough(self, key):
        options = AnalysisOptions(sections=_only(key))
        assert [s.value for s in ReportSection if s is not ReportSection.COVER and options.section_display(s).show] == [key]

    def test_every_section_hidden_is_refused(self):
        with pytest.raises(ValidationError, match="At least one report section"):
            AnalysisOptions(sections=_only())

    @pytest.mark.parametrize("entry", [
        {"cover": {"show": False}}, {"cover": {"show_table": False}}, {"methodology": {"show": False}},
        {"Analysis methodology": {"show_chart": False}}, {"منهجية التحليل": {"show": False}},
    ])
    def test_the_cover_and_the_methodology_cannot_be_hidden(self, entry):
        with pytest.raises(ValidationError, match="always print in full"):
            AnalysisOptions(sections=entry)

    def test_naming_the_cover_or_the_methodology_shown_is_accepted(self):
        options = AnalysisOptions(sections={"cover": {"show": True}, "methodology": {}, "statistics": {"show": False}})
        assert set(options.sections) == {ReportSection.COVER, ReportSection.STATISTICS}

    def test_titles_name_a_section_in_either_language(self):
        options = AnalysisOptions(sections={"الملاحق": {"show": False}, "PRIORITY SERVICE FOCUS": {"show_chart": "false"}})
        assert options.section_display(ReportSection.APPENDICES).show is False
        assert options.section_display(ReportSection.SERVICE_FOCUS).show_chart is False

    def test_a_section_named_twice_is_refused(self):
        with pytest.raises(ValidationError, match="twice"):
            AnalysisOptions(sections={"conclusion": {}, "Conclusion and recommendations": {"show": False}})

    def test_a_list_is_refused(self):
        with pytest.raises(ValidationError, match="object keyed by section"):
            AnalysisOptions(sections=["statistics"])


class TestReport:
    @pytest.mark.parametrize("key", BODY)
    def test_one_section_alone_prints_with_the_cover_and_the_methodology(self, adpf_labelled, gateway, tmp_path, key):
        bundle, _ = _run(_request(adpf_labelled, options={"include_english": False, "sections": _only(key)}), tmp_path)
        expected = [key] if key == "appendices" else [key, "methodology"]
        assert [s["key"] for s in bundle.report[Language.AR]["sections"]] == expected
        assert bundle.report[Language.AR]["cover"]["tiles"]

    def test_a_hidden_section_leaves_its_number_unused_in_the_word_documents(self, adpf_labelled, gateway, tmp_path):
        request = _request(adpf_labelled, options={"sections": {"service_focus": {"show": False}}})
        bundle, store = _run(request, tmp_path)
        for lang, word in ((Language.AR, "القسم"), (Language.EN, "Section")):
            text = "\n".join(_paragraphs(_docx(store, bundle, lang)))
            numbers = sorted(set(re.findall(rf"{word} (\d\d) —", text)))
            assert numbers == ["01", "03", "04", "05"], lang

    def test_show_table_false_leaves_out_the_tables_and_their_notes_not_the_paragraphs(self, adpf_labelled, gateway, tmp_path):
        bundle, store = _run(_request(adpf_labelled), tmp_path)
        full = _section(bundle, "statistics")
        assert any(n.get("tables") for n in _walk(full))
        bundle2, store2 = _run(_request(adpf_labelled, options={"sections": {"statistics": {"show_table": False}}}), tmp_path / "b")
        stats = _section(bundle2, "statistics")
        assert not any(n.get("tables") for n in _walk(stats))
        assert [n.get("content") for n in _walk(stats)] == [n.get("content") for n in _walk(full)]
        assert [n.get("charts") for n in _walk(stats)] == [n.get("charts") for n in _walk(full)]
        # The rest of the report keeps its tables.
        assert any(n.get("tables") for n in _walk(_section(bundle2, "root_causes")))
        items = bundle2.sections[ReportSection.STATISTICS]
        assert items.tables == [] and items.display.show_table is False and items.charts

    def test_a_table_note_goes_with_its_table(self):
        table = {"columns": ["count"], "rows": [{"count": "1"}], "note": "ملاحظة الجدول"}
        names = {id(table): "t"}
        node = {"title": "S", "content": "نص", "tables": [table], "notes": ["ملاحظة القسم"]}
        assert assemble._contents(node, names) == {"tables": ["t"], "charts": [], "notes": ["ملاحظة الجدول", "ملاحظة القسم"]}
        assemble._apply_display(node, sections_display(show_table=False), set())
        assert assemble._contents(node, names) == {"tables": [], "charts": [], "notes": ["ملاحظة القسم"]}
        assert node["content"] == "نص"

    def test_show_chart_false_leaves_out_the_charts_in_the_data_and_word_not_the_outputs(self, adpf_labelled, gateway, tmp_path):
        bundle, store = _run(_request(adpf_labelled), tmp_path)
        bundle2, store2 = _run(_request(adpf_labelled, options={"sections": {"statistics": {"show_chart": False}}}),
                               tmp_path / "b")
        stats = _section(bundle2, "statistics")
        assert not any(n.get("charts") for n in _walk(stats))
        drawn = set(bundle.sections[ReportSection.STATISTICS].charts)
        # Display only, as in CDA: the dashboard still gets every chart.
        assert drawn and drawn <= {c.key for c in charts_of(bundle2)}
        assert {c.key for c in charts_of(bundle2)} == {c.key for c in charts_of(bundle)}
        for lang in (Language.AR, Language.EN):
            assert len(_charts(_docx(store2, bundle2, lang))) == len(_charts(_docx(store, bundle, lang))) - len(drawn)
        assert bundle2.sections[ReportSection.STATISTICS].tables == bundle.sections[ReportSection.STATISTICS].tables

    def test_a_sub_heading_left_with_nothing_under_it_is_dropped(self):
        chart = {"key": "monthly_bar", "type": "bar"}
        node = {"title": "S", "subsections": [
            {"title": "chart only", "charts": [dict(chart)]},
            {"title": "chart and text", "content": "نص", "charts": [dict(chart)]},
            {"title": "already empty"},   # nothing was cut: left as the data had it
        ]}
        assemble._apply_display(node, sections_display(show_chart=False), set())
        assert [s["title"] for s in node["subsections"]] == ["chart and text", "already empty"]
        assert "charts" not in node["subsections"][0]

    def test_the_methodology_prints_in_full_whatever_the_appendices_show(self, adpf_labelled, gateway, tmp_path):
        options = {"include_english": False, "sections": {"appendices": {"show_table": False, "show_chart": False}}}
        bundle, _ = _run(_request(adpf_labelled, options=options), tmp_path)
        methodology, *rest = _section(bundle, "appendices")["subsections"]
        assert any(n.get("tables") for n in _walk(methodology))
        assert methodology["content"].splitlines()[-1].startswith("جودة التصنيف: ")
        assert not any(n.get("tables") for r in rest for n in _walk(r))
        bundle2, _ = _run(_request(adpf_labelled, options={"include_english": False,
                                                           "sections": {"appendices": {"show": False}}}), tmp_path / "b")
        alone = bundle2.report[Language.AR]["sections"][-1]
        assert alone["key"] == "methodology" and alone["title"] == "منهجية التحليل"
        assert [s["title"] for s in alone["subsections"]] == [s["title"] for s in methodology["subsections"]]
        items = bundle2.sections[ReportSection.APPENDICES]
        assert items.status == "absent" and items.absence_reason == "hidden" and "sources" in items.tables

    def test_a_chart_paragraph_goes_with_the_charts(self, monkeypatch):
        """``Section.chart_text``: no field is tied to a chart today; the mechanism blanks one that is."""
        spec = sections.Section(key="statistics", title={}, narrative={"report": ("monthly_narrative",)},
                                chart_text={"monthly_narrative": "monthly_bar"})
        page = assemble._Page(b=None, m={}, n=InquiriesReportNarratives.model_construct(monthly_narrative="الشهري", statistics_intro="مقدمة"),
                              s=SectionNarratives.model_construct(), lang="ar", en_loc=None, entity=None, period=None, settings=None,
                              method={}, sources_meta={}, initiative_sources=[], umbrella_meta=[], primary="", secondary="")
        off = assemble._for_display(page, spec, sections_display(show_chart=False))
        assert off.n.monthly_narrative == "" and off.n.statistics_intro == "مقدمة"
        assert assemble._for_display(page, spec, sections_display(show_table=False)) is page


def sections_display(**flags):
    from noveintel_inquiries.models import SectionDisplay

    return SectionDisplay(**flags)


class TestNarrative:
    def test_a_hidden_section_s_fields_are_never_asked_for_and_come_back_empty(self, adpf_labelled, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        asked: set[str] = set()

        class Watch(FakeGateway):
            def create(self, **kwargs):
                if kwargs["tools"][0]["name"].startswith("write_"):
                    asked.update(kwargs["tools"][0]["input_schema"].get("properties", {}))
                return super().create(**kwargs)

        install(monkeypatch, Watch())
        request = _request(adpf_labelled, options={"sections": {"statistics": {"show": False}, "appendices": {"show": False}}})
        bundle, _ = _run(request, tmp_path)
        statistics = set(sections.section("statistics").fields("report"))
        assert asked and not statistics & asked and not {"event_narratives", "friction_points"} & asked
        assert "methodology_note" in asked and "executive_summary" in asked
        for lang in (Language.AR, Language.EN):
            report = bundle.narratives[lang].report
            assert all(not getattr(report, f) for f in statistics)
            assert report.methodology_note


class TestBundleSections:
    def test_every_section_with_its_status_reason_and_display(self, adpf_labelled, gateway, tmp_path):
        options = {"include_english": True, "sections": {
            "service_focus": {"show": False}, "statistics": {"show_chart": False}, "conclusion": {"show_table": False}}}
        bundle, _ = _run(_request(adpf_labelled, options=options), tmp_path)
        assert list(bundle.sections) == list(ReportSection)
        hidden = bundle.sections[ReportSection.SERVICE_FOCUS]
        assert (hidden.status, hidden.absence_reason, hidden.tables, hidden.charts) == ("absent", "hidden", [], [])
        assert hidden.narrative_fields == ["service_focus_narratives"] and hidden.display.show is False
        stats = bundle.sections[ReportSection.STATISTICS]
        assert stats.status == "available" and stats.absence_reason is None
        assert stats.display.model_dump() == {"show": True, "show_table": True, "show_chart": False}
        assert stats.tables[:3] == ["monthly", "main_services", "sub_classifications"] and stats.charts == []
        assert stats.title_ar == "الإحصاءات العامة ولوحة المؤشرات"
        assert stats.outputs[:3] == ["monthly_bar", "main_service_bar", "sub_service_bar"]
        assert set(stats.outputs) <= {k.value for k in bundle.outputs}
        assert bundle.sections[ReportSection.CONCLUSION].display.show_table is False
        cover = bundle.sections[ReportSection.COVER]
        assert cover.status == "available" and cover.tables == ["cover_indicators"]
        roots = bundle.sections[ReportSection.ROOT_CAUSES]
        assert [c.value for c in roots.charts] == [c["key"] for n in _walk(_section(bundle, "root_causes")) for c in n.get("charts") or []]
        assert set(roots.data_notes) == {Language.AR, Language.EN}

    def test_a_section_the_data_cannot_fill_is_absent_for_no_data(self, adpf_labelled, gateway, monkeypatch, tmp_path):
        monkeypatch.setitem(assemble.BUILDERS, "service_focus", lambda p: None)
        bundle, _ = _run(_request(adpf_labelled, options={"include_english": False}), tmp_path)
        assert bundle.sections[ReportSection.SERVICE_FOCUS].absence_reason == "no_data"
        assert [s["id"] for s in bundle.report[Language.AR]["sections"] if s["id"].isdigit()] == ["01", "03", "04", "05"]
