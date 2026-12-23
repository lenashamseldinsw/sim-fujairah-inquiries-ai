"""
English names per table — the platform's rule of 2026-11-24, adopted 2026-12-18 in place of
Domain 01's whole-report rule: the engine never translates or transliterates a tenant
name. A name with no English withholds only the table (and chart) that prints it, the
narrative block that describes it is not written in English, and inside free prose the
translator sees a stand-in for its type — never the Arabic. CDA's ``test_english_export``
ideas, on this service: the reference tenant records its departments, services and
severities in Arabic only.
"""
from __future__ import annotations

import json
import re
import zipfile

import pytest

from noveintel_complaints.engine.localize import Localizer, unmark, unnamed_in
from noveintel_complaints.models import Language, TenantCatalogue
from noveintel_complaints.narratives.writer import with_stand_ins

from .fakes import FakeGateway, install
from .sample_lists import fujairah_lists
from .test_pipeline import charts_of, _request, _run, _sub

DEPARTMENT = "الإدارة العامة لعمليات الشرطية"
NOTE_EN = "This table appears in the Arabic report only, because English names have not been provided for its entries."
NOTE_AR = "يظهر هذا الجدول في التقرير العربي فقط"
_ARABIC = re.compile(r"[؀-ۿ]")


class Watch(FakeGateway):
    """Records what the translator and the label translation are shown; the Arabic prose
    names a department."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.translator_saw: list[str] = []
        self.labels_sent: list[str] = []

    def create(self, **kwargs):
        content = kwargs["messages"][-1]["content"]
        if kwargs.get("stage") == "translation":
            self.translator_saw.append(content)
        if kwargs.get("tools") and kwargs["tools"][0]["name"] == "translate_labels":
            self.labels_sent += [x["ar"] for x in json.loads(content)]
        return super().create(**kwargs)

    def _write_report_narratives(self, user, tool, system):
        data = super()._write_report_narratives(user, tool, system)
        if '"arabic"' not in user:
            for name in ("executive_summary", "departments_narrative"):
                if isinstance(data.get(name), str):
                    data[name] += f" وتلقت {DEPARTMENT} معظمها."
        return data


def _xml(path) -> dict[str, str]:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml")}


def _nodes(report: dict):
    def walk(node):
        if isinstance(node, dict):
            yield node
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for item in node:
                yield from walk(item)
    yield from walk(report)


def _departments(bundle, lang):
    statistics = next(s for s in bundle.report[lang]["sections"] if s.get("key") == "statistics")
    return _sub(statistics, "Distribution of complaints by department" if lang is Language.EN else "الإدارات")


@pytest.fixture
def run(reference_2025, monkeypatch, tmp_path):
    gateway = install(monkeypatch, Watch())
    bundle, files = _run(_request(reference_2025), tmp_path)
    return bundle, files, gateway


class TestTheWarning:
    def test_detail_is_family_to_sorted_names(self, run):
        bundle = run[0]
        warning = next(w for w in bundle.warnings if w.code == "english_tables_withheld")
        assert all(isinstance(v, list) and v == sorted(v) for v in warning.detail.values())
        assert warning.detail["departments"] == sorted(bundle.metrics["DEPARTMENT"]["labels"])
        assert {"services", "severities"} <= set(warning.detail)
        assert "catalogue.departments" in warning.message

    def test_emitted_once_and_never_the_whole_report(self, run):
        bundle = run[0]
        assert [w.code for w in bundle.warnings].count("english_tables_withheld") == 1
        assert Language.EN in bundle.documents.report
        assert not any(w.code == "english_export_unavailable" for w in bundle.warnings)


class TestTheDocuments:
    def test_the_note_replaces_the_table_once_and_its_chart_is_not_drawn(self, run):
        bundle, files, _ = run
        en, ar = _xml(files["report_en.docx"]), _xml(files["report_ar.docx"])
        departments = _departments(bundle, Language.EN)
        assert departments["tables"] == [{"withheld": True, "note": NOTE_EN}]
        assert all(c.get("withheld") for c in departments["charts"])
        stubs = [t for n in _nodes(bundle.report[Language.EN]) for t in n.get("tables") or [] if t.get("withheld")]
        assert en["word/document.xml"].count(NOTE_EN) == len(stubs)
        en_charts = " ".join(v for k, v in en.items() if k.startswith("word/charts/chart"))
        ar_charts = " ".join(v for k, v in ar.items() if k.startswith("word/charts/chart"))
        assert "Distribution by department" not in en_charts and "التوزيع حسب الإدارات" in ar_charts
        assert DEPARTMENT not in "".join(en.values())

    def test_the_arabic_is_untouched(self, run):
        bundle, files, _ = run
        ar = _xml(files["report_ar.docx"])["word/document.xml"]
        assert NOTE_AR not in ar and DEPARTMENT in ar
        assert not any(t.get("withheld") for n in _nodes(bundle.report[Language.AR]) for t in n.get("tables") or [])

    def test_categories_en_is_null_for_an_unnamed_category(self, run):
        chart = next(c for c in charts_of(run[0]) if c.key.value == "department_distribution")
        assert chart.categories_en and all(c is None for c in chart.categories_en)
        service = next(c for c in charts_of(run[0]) if c.key.value == "service_distribution")
        assert None in service.categories_en

    def test_template_text_names_entries_by_type(self, run):
        text = json.dumps(run[0].report[Language.EN], ensure_ascii=False)
        assert "The duplicate keyword in the resolution" in text and "Service guide" in text
        assert "دليل الخدمات" not in text


class TestTheNarrative:
    def test_a_block_describing_the_name_is_not_written_in_english(self, run):
        bundle, _, gateway = run
        assert DEPARTMENT in bundle.narratives[Language.AR].report.departments_narrative
        assert bundle.narratives[Language.EN].report.departments_narrative == ""
        assert not any("departments_narrative" in json.loads(s.rsplit("\n\n", 1)[-1])["arabic"]
                       for s in gateway.translator_saw)

    def test_free_prose_reaches_the_translator_with_a_stand_in(self, run):
        bundle, _, gateway = run
        assert all(DEPARTMENT not in seen for seen in gateway.translator_saw)
        summary = [s for s in gateway.translator_saw if '"executive_summary"' in s]
        assert summary and "a department" in summary[0]
        assert DEPARTMENT in bundle.narratives[Language.AR].report.executive_summary

    def test_recorded_values_are_never_machine_translated(self, reference_2025, monkeypatch, tmp_path):
        gateway = install(monkeypatch, Watch())
        bundle, _ = _run(_request(reference_2025, with_roots=True), tmp_path)
        recorded = {x for key in ("SERVICE", "CRM_MAIN_SERVICE", "DEPARTMENT", "SEVERITY")
                    for x in (bundle.metrics.get(key) or {}).get("labels", [])}
        assert recorded and gateway.labels_sent        # root causes and umbrellas still are
        assert not recorded & set(gateway.labels_sent)


def test_a_catalogue_entry_restores_the_table(reference_2025, monkeypatch, tmp_path):
    install(monkeypatch, Watch())
    request = _request(reference_2025)
    names = {d: f"Department {i}" for i, d in enumerate(["الإدارة العامة لعمليات الشرطية", "إدارة المرور وترخيص الاليات",
                                                          "المنشآت العقابية و الإصلاحية"])}
    request.entity.catalogue = TenantCatalogue(departments=names)
    bundle, _ = _run(request, tmp_path)
    warning = next(w for w in bundle.warnings if w.code == "english_tables_withheld")
    assert "departments" not in warning.detail
    departments = _departments(bundle, Language.EN)
    assert not any(t.get("withheld") for t in departments["tables"])
    assert "Department 0" in json.dumps(departments["tables"])
    assert bundle.narratives[Language.EN].report.departments_narrative


def test_english_is_produced_when_a_category_lacks_english(reference_2025, gateway, tmp_path):
    lists = fujairah_lists()
    for category in lists["taxonomy"]["categories"]:
        category.pop("name_en", None)
    bundle, _ = _run(_request(reference_2025, reference_lists={**lists}), tmp_path)
    assert Language.EN in bundle.documents.report
    warning = next(w for w in bundle.warnings if w.code == "english_tables_withheld")
    assert set(bundle.metrics["CATEGORY"]["labels"]) & set(warning.detail["categories"])
    assert not any(w.code == "english_export_unavailable" for w in bundle.warnings)


class TestTheLanguageCheck:
    class Stubborn(FakeGateway):
        def __init__(self, fixed_by_retry: bool):
            super().__init__()
            self.fixed_by_retry = fixed_by_retry
            self.notes: list[str] = []

        def create(self, **kwargs):
            message = super().create(**kwargs)
            content = kwargs["messages"][-1]["content"]
            if kwargs.get("stage") == "translation" and '"executive_summary"' in content:
                retry = "still carry Arabic text" in content
                self.notes.append(content if retry else "")
                if not (retry and self.fixed_by_retry):
                    for block in message.content:
                        if getattr(block, "type", "") == "tool_use":
                            block.input["executive_summary"] = "The summary — ملخص"
            return message

    def test_arabic_left_is_retried(self, reference_2025, monkeypatch, tmp_path):
        gateway = install(monkeypatch, self.Stubborn(fixed_by_retry=True))
        bundle, _ = _run(_request(reference_2025), tmp_path)
        assert any("executive_summary" in n for n in gateway.notes)
        assert bundle.narratives[Language.EN].report.executive_summary
        assert not _ARABIC.search(bundle.narratives[Language.EN].report.executive_summary)

    def test_a_survivor_is_emptied_and_reported(self, reference_2025, monkeypatch, tmp_path):
        install(monkeypatch, self.Stubborn(fixed_by_retry=False))
        bundle, _ = _run(_request(reference_2025), tmp_path)
        assert bundle.narratives[Language.EN].report.executive_summary == ""
        warning = next(w for w in bundle.warnings if w.code == "narrative_incomplete" and w.detail["language"] == "en")
        assert warning.detail["language_check"] == ["executive_summary"]


class TestTheLocalizer:
    def test_english_comes_only_from_a_source_never_the_arabic(self):
        from noveintel_complaints.engine.taxonomy import load_taxonomy as load_categories
        from noveintel_complaints.models import ComplaintTaxonomy, SlaClass

        tax = load_categories(ComplaintTaxonomy.model_validate(fujairah_lists()["taxonomy"]))
        sla = [SlaClass(key="urgent", name_ar="عاجلة", name_en="Urgent", severity_values=["عاجل"], target=24, unit="calendar_hours"),
               SlaClass(key="normal", name_ar="عادية", severity_values=["عادي"], target=5, unit="working_days")]
        loc = Localizer("en", tax, [], {}, sla, catalogue=TenantCatalogue(severities={"عاجل": "Urgent"}))
        assert loc.name("عاجلة") == "Urgent" and loc.name("عادية") == "normal"   # a class without name_en: its key
        assert loc.name("عاجل") == "Urgent" and loc.name("عادي") is None
        assert loc.name(tax.names[0]) == tax.en(tax.names[0])
        assert loc.family(tax.names[0]) == "categories"

    def test_marking_and_stand_ins(self):
        from noveintel_complaints.engine.taxonomy import load_taxonomy as load_categories
        from noveintel_complaints.models import ComplaintTaxonomy

        tax = load_categories(ComplaintTaxonomy.model_validate(fujairah_lists()["taxonomy"]))
        loc = Localizer("en", tax, []).marked()
        block = {"labels": [loc.name(DEPARTMENT)]}
        assert unnamed_in(block) == {DEPARTMENT} and unmark(block) == {"labels": [DEPARTMENT]}
        assert with_stand_ins(f"أحيلت إلى {DEPARTMENT}.", {DEPARTMENT: "a department"}) == "أحيلت إلى a department."
