"""
``options.sections``: what each section shows (CDA's ``SectionDisplay``), and the
bundle's ``sections`` (CDA's ``ReportSectionItems``).

Lena's ruling of 2026-12-18 supersedes the BO's mandatory core: any section may be hidden
but the cover and the methodology. The optional sections stay off unless an entry shows
them. Numbered sections keep the number they have in the full report; a section's
tables or charts can be turned off, and a sub-heading left with nothing under it goes.
"""
from __future__ import annotations

import re
import zipfile

import pytest
from pydantic import ValidationError

from noveintel_complaints import sections
from noveintel_complaints.models import OPTIONAL_SECTIONS, AnalysisOptions, Language, ReportSection, SectionDisplay
from noveintel_complaints.models.narratives import ComplaintsReportNarratives, SectionNarratives
from noveintel_complaints.report import assemble

from .test_pipeline import charts_of, _request, _run

BODY = [s.value for s in ReportSection if s is not ReportSection.COVER]
ROOT_CAUSES = {"category_focus", "root_causes"}


def _only(*keys):
    """``options.sections`` showing these sections and hiding every other."""
    return {key: {"show": key in keys} for key in BODY}


def _paragraphs(path) -> list[str]:
    with zipfile.ZipFile(path) as doc:
        xml = doc.read("word/document.xml").decode("utf-8")
    return ["".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p)) for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)]


def _charts(path) -> list[str]:
    with zipfile.ZipFile(path) as doc:
        return [n for n in doc.namelist() if re.fullmatch(r"word/charts/chart\d+\.xml", n)]


def _walk(node: dict):
    yield node
    for sub in node.get("subsections") or []:
        yield from _walk(sub)


def _section(bundle, key, lang=Language.AR) -> dict:
    return next(s for s in bundle.report[lang]["sections"] if s["key"] == key)


def _keys(bundle, lang=Language.AR) -> list[str]:
    return [s["key"] for s in bundle.report[lang]["sections"]]


class TestRequest:
    @pytest.mark.parametrize("key", BODY)
    def test_any_one_section_shown_is_enough(self, key):
        options = AnalysisOptions(sections=_only(key))
        assert [s.value for s in ReportSection if s is not ReportSection.COVER and options.section_display(s).show] == [key]

    def test_every_section_hidden_is_refused(self):
        with pytest.raises(ValidationError, match="At least one report section"):
            AnalysisOptions(sections=_only())
        # The optional sections are off when left out, so hiding the core is hiding everything.
        with pytest.raises(ValidationError, match="At least one report section"):
            AnalysisOptions(sections={k: {"show": False} for k in BODY if ReportSection(k) not in OPTIONAL_SECTIONS})

    @pytest.mark.parametrize("entry", [
        {"cover": {"show": False}}, {"cover": {"show_table": False}}, {"methodology": {"show": False}},
        {"Methodology and nature of sources": {"show_chart": False}}, {"منهجية التحليل وطبيعة المصادر": {"show": False}},
    ])
    def test_the_cover_and_the_methodology_cannot_be_hidden(self, entry):
        with pytest.raises(ValidationError, match="always print in full"):
            AnalysisOptions(sections=entry)

    def test_the_optional_sections_are_off_unless_an_entry_shows_them(self):
        options = AnalysisOptions(sections={"التحديات في رحلة المتعامل": {}, "digital_gaps": {"show": False},
                                            "AI-POWERED USE CASES": {"show_chart": False}})
        assert options.section_display(ReportSection.CUSTOMER_JOURNEY).show is True
        assert options.section_display(ReportSection.DIGITAL_GAPS).show is False
        assert options.section_display(ReportSection.AI_USE_CASES).show is True
        assert AnalysisOptions().section_display(ReportSection.CUSTOMER_JOURNEY).show is False
        assert AnalysisOptions().section_display(ReportSection.STATISTICS).show is True

    def test_a_list_is_refused(self):
        with pytest.raises(ValidationError, match="object keyed by section"):
            AnalysisOptions(sections=["customer_journey"])


class TestReport:
    @pytest.mark.parametrize("key", BODY)
    def test_one_section_alone_prints_with_the_cover_and_the_methodology(self, reference_2025, gateway, tmp_path, key):
        bundle, _ = _run(_request(reference_2025, english=False, with_roots=key in ROOT_CAUSES, sections=_only(key)), tmp_path)
        assert _keys(bundle) == ([key] if key == "appendices" else [key, "methodology"])
        assert bundle.report[Language.AR]["cover"]["tiles"]

    def test_a_core_section_is_hidden_and_an_optional_one_switched_on(self, reference_2025, gateway, tmp_path):
        sections_ = {"customer_journey": {"show": True}, "statistics": {"show": False}, "conclusion": {"show": False}}
        bundle, files = _run(_request(reference_2025, sections=sections_), tmp_path)
        assert _keys(bundle) == ["executive_summary", "customer_journey", "digital_transformation",
                                 "improvement_roadmap", "appendices"]
        # The full report is the core with the journey switched on: 01 statistics, 02 the journey, …
        assert [s["id"] for s in bundle.report[Language.AR]["sections"] if s["id"].isdigit()] == ["02", "03", "04"]
        for name, word in (("report_ar.docx", "القسم"), ("report_en.docx", "Section")):
            numbers = sorted(set(re.findall(rf"{word} (\d\d) —", "\n".join(_paragraphs(files[name])))))
            assert numbers == ["02", "03", "04"], name
        assert bundle.sections[ReportSection.STATISTICS].absence_reason == "hidden"
        assert bundle.sections[ReportSection.DIGITAL_GAPS].absence_reason == "hidden"
        assert bundle.sections[ReportSection.DIGITAL_GAPS].display.show is False
        assert bundle.sections[ReportSection.CUSTOMER_JOURNEY].status == "available"
        # Section 01's figures are still computed: the summary and the plan draw on them.
        assert bundle.metrics["OUTCOME"] and bundle.narratives[Language.AR].report.statistics_intro == ""

    def test_show_table_false_leaves_out_the_tables_and_their_notes_not_the_paragraphs(self, reference_2025, gateway, tmp_path):
        bundle, _ = _run(_request(reference_2025, english=False), tmp_path)
        bundle2, _ = _run(_request(reference_2025, english=False, sections={"statistics": {"show_table": False}}), tmp_path / "b")
        full, stats = _section(bundle, "statistics"), _section(bundle2, "statistics")
        assert any(n.get("tables") for n in _walk(full)) and not any(n.get("tables") for n in _walk(stats))
        assert [n.get("content") for n in _walk(stats)] == [n.get("content") for n in _walk(full)]
        assert [n.get("notes") for n in _walk(stats)] == [n.get("notes") for n in _walk(full)]
        assert any(n.get("tables") for n in _walk(_section(bundle2, "digital_transformation")))
        items = bundle2.sections[ReportSection.STATISTICS]
        assert items.tables == [] and items.display.show_table is False and items.charts

    def test_show_chart_false_leaves_out_the_charts_in_the_data_and_word_not_the_outputs(self, reference_2025, gateway, tmp_path):
        bundle, files = _run(_request(reference_2025), tmp_path)
        bundle2, files2 = _run(_request(reference_2025, sections={"statistics": {"show_chart": False}}), tmp_path / "b")
        assert not any(n.get("charts") for n in _walk(_section(bundle2, "statistics")))
        drawn = set(bundle.sections[ReportSection.STATISTICS].charts)
        # Display only, as in CDA: the dashboard still gets every chart.
        assert drawn and drawn <= {c.key for c in charts_of(bundle2)}
        assert {c.key for c in charts_of(bundle2)} == {c.key for c in charts_of(bundle)}
        # The English report never drew the charts it withholds for want of English names.
        withheld_en = {c["key"] for n in _walk(_section(bundle, "statistics", Language.EN))
                       for c in n.get("charts") or [] if c.get("withheld")}
        for name, gone in (("report_ar.docx", drawn), ("report_en.docx", {k for k in drawn if k.value not in withheld_en})):
            assert len(_charts(files2[name])) == len(_charts(files[name])) - len(gone)
        assert bundle2.sections[ReportSection.STATISTICS].tables == bundle.sections[ReportSection.STATISTICS].tables

    def test_a_sub_heading_left_with_nothing_under_it_is_dropped(self):
        chart = {"key": "monthly_bar", "type": "bar"}
        node = {"title": "S", "subsections": [
            {"title": "chart only", "charts": [dict(chart)]},
            {"title": "chart and text", "content": "نص", "charts": [dict(chart)]},
            {"title": "already empty"},
        ]}
        assemble._apply_display(node, SectionDisplay(show_chart=False), set())
        assert [s["title"] for s in node["subsections"]] == ["chart and text", "already empty"]

    def test_the_methodology_prints_alone_with_the_appendices_hidden(self, reference_2025, gateway, tmp_path):
        bundle, _ = _run(_request(reference_2025, english=False, sections={"appendices": {"show": False}}), tmp_path)
        alone = bundle.report[Language.AR]["sections"][-1]
        assert alone["key"] == "methodology" and alone["title"] == "منهجية التحليل وطبيعة المصادر"
        assert alone["content"] and any(n.get("tables") for n in _walk(alone))
        assert alone["content"].splitlines()[-1].startswith("جودة التصنيف: ")
        report = bundle.narratives[Language.AR].report
        assert report.methodology_note and report.friction_points == [] and report.event_narratives == []
        items = bundle.sections[ReportSection.APPENDICES]
        assert items.status == "absent" and items.absence_reason == "hidden" and "sla_registry" in items.tables

    def test_a_chart_paragraph_goes_with_the_charts(self):
        """``Section.chart_text``: no field is tied to a chart today; the mechanism blanks one that is."""
        spec = sections.Section(key="statistics", title={}, narrative={"report": ("monthly_narrative",)},
                                chart_text={"monthly_narrative": "monthly_bar"})
        page = assemble._Page(b=None, m={}, n=ComplaintsReportNarratives.model_construct(monthly_narrative="الشهري", statistics_intro="مقدمة"),
                              s=SectionNarratives.model_construct(), lang="ar", en_loc=None, entity=None, period=None,
                              settings=None, method={}, sources_meta={}, initiative_sources=[], umbrella_meta=[],
                              primary="", secondary="")
        off = assemble._for_display(page, spec, SectionDisplay(show_chart=False))
        assert off.n.monthly_narrative == "" and off.n.statistics_intro == "مقدمة"


class TestNarrative:
    def test_a_hidden_section_s_fields_are_never_asked_for_and_come_back_empty(self, reference_2025, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        asked: set[str] = set()

        class Watch(FakeGateway):
            def create(self, **kwargs):
                if kwargs["tools"][0]["name"].startswith("write_"):
                    asked.update(kwargs["tools"][0]["input_schema"].get("properties", {}))
                return super().create(**kwargs)

        install(monkeypatch, Watch())
        bundle, _ = _run(_request(reference_2025, sections={"statistics": {"show": False}, "appendices": {"show": False}}),
                         tmp_path)
        statistics = set(sections.section("statistics").fields("report"))
        assert asked and not statistics & asked and not {"event_narratives", "friction_points"} & asked
        assert {"methodology_note", "executive_summary"} <= asked
        for lang in (Language.AR, Language.EN):
            report = bundle.narratives[lang].report
            assert all(not getattr(report, f) for f in statistics) and report.methodology_note


class TestBundleSections:
    def test_every_section_with_its_status_reason_and_display(self, reference_2025, gateway, tmp_path):
        options = {"digital_gaps": {"show": True, "show_table": False}, "statistics": {"show_chart": False}}
        bundle, _ = _run(_request(reference_2025, sections=options), tmp_path)
        assert list(bundle.sections) == list(ReportSection)
        off = bundle.sections[ReportSection.AI_USE_CASES]
        assert (off.status, off.absence_reason, off.display.show) == ("absent", "hidden", False)
        root_causes = bundle.sections[ReportSection.ROOT_CAUSES]
        assert (root_causes.status, root_causes.absence_reason, root_causes.display.show) == ("absent", "root_cause_extraction_off", True)
        gaps = bundle.sections[ReportSection.DIGITAL_GAPS]
        assert gaps.status == "available" and gaps.tables == []
        assert gaps.display.model_dump() == {"show": True, "show_table": False, "show_chart": True}
        assert gaps.narrative_fields == ["digital_gaps_narrative", "gap_root_causes_narrative"]
        stats = bundle.sections[ReportSection.STATISTICS]
        assert stats.charts == [] and stats.tables[:3] == ["monthly", "categories", "channels"]
        assert stats.title_en == "General statistics and complaint classification map"
        assert stats.outputs[:2] == ["monthly_bar", "category_bar"]
        assert set(stats.outputs) <= {k.value for k in bundle.outputs}
        assert set(stats.data_notes) == {Language.AR, Language.EN}
        conclusion = bundle.sections[ReportSection.CONCLUSION]
        assert "" not in conclusion.tables
