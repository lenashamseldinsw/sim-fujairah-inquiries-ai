"""
A whole run, end to end, with the fake gateway — and the Platformisation
Requirements' closing conditions checked on what it produced.
"""
from __future__ import annotations

import asyncio
import json
import zipfile
from pathlib import Path

import pytest

from noveintel_inquiries.models import GenerateInquiriesReportRequest, Language, Taxonomy
from noveintel_inquiries.exceptions import MissingInputs
from noveintel_inquiries.pipeline import generate_report, validate_records
from noveintel_inquiries.storage import LocalDirectoryStore

from .conftest import FIXTURES, SETTINGS, adpf_taxonomy

IDENTITY = ("Khalid Al Test", "784-1985-7654321-9", "0509876543", "secret.person@example.com")

_TEXTS = [
    ("كيف يمكنني ضم مدة خدمة سابقة", "من خلال هذه الخدمة يمكنكم تقديم طلب ضم مدة الخدمة السابقة عبر الرابط https://x"),
    ("متى موعد صرف المعاش التقاعدي", "نفيدكم بأن صرف المعاش التقاعدي يتم في الأسبوع الأخير من الشهر"),
    ("أرجو إصدار شهادة لمن يهمه الأمر", "تم إصدار الشهادة وإرسالها عبر لوحة المتعامل"),
    ("كيف أجدد الإقرار السنوي", "يرجى تجديد الإقرار السنوي من خلال الإقرار السنوي في المنصة"),
]


def _records(adpf_labelled, n=60, labels=False):
    rows = []
    for i, source in enumerate(adpf_labelled[:n]):
        desc, res = _TEXTS[i % len(_TEXTS)]
        row = {k: v for k, v in source.items() if labels or not k.startswith("label_")}
        row.update(description=desc, resolution_text=res)
        rows.append(row)
    rows[0]["Customer"] = IDENTITY[0]
    rows[0]["description"] = f"اسمي {IDENTITY[0]} هويتي {IDENTITY[1]} رقمي {IDENTITY[2]} بريدي {IDENTITY[3]} وأسأل عن ضم مدة خدمة سابقة"
    rows[1]["closed_datetime"] = "2026-06-30T10:00:00"
    return rows


def _request(adpf_labelled, **overrides):
    body = {
        "records": _records(adpf_labelled),
        "reference_lists": {
            **SETTINGS, "root_cause_extraction": True,
            "frameworks": [{"id": "entity_process_kpi"}, {"id": "tamm_contact_centre"}],
            "taxonomy": adpf_taxonomy(),
            "transactions": json.loads((FIXTURES / "adpf_q2_2026_transactions.json").read_text(encoding="utf-8")),
            "faq_catalogue": [{"question_ar": "كيف يمكنني ضم مدة خدمة سابقة", "main_service": "ضم الخدمة السابقة"}],
            "guidebook": {"title": "دليل الخدمات", "pages": 40, "year": "2026",
                          "entries": [{"title": "ضم مدة خدمة سابقة", "text": "يمكن تقديم طلب ضم مدة الخدمة السابقة"}]},
        },
        "comparison": {"label_ar": "الربع الأول 2026", "label_en": "Q1 2026", "total_cases": 50,
                       "within_deadline_pct": 98.8, "digital_share_pct": 16.3, "channel_pct": {"Phone": 83.7}},
        "entity": {"name_ar": "صندوق أبوظبي للتقاعد", "name_en": "Abu Dhabi Pension Fund", "closing_statement": "رؤية الصندوق"},
        "options": {"include_english": True, "comparison_basis": "previous_period"},
    }
    for key, value in overrides.items():
        body[key] = value
    if body.get("comparison"):   # the baseline needs its basis, whatever options a test sends
        body["options"] = {"comparison_basis": "previous_period", **(body.get("options") or {})}
    return GenerateInquiriesReportRequest.model_validate(body)


def charts_of(bundle):
    """The charts the bundle returns: ``outputs[key].chart`` of every output that has one."""
    return [o.chart for o in bundle.outputs.values() if o.chart is not None]


def _run(request, tmp_path):
    store = LocalDirectoryStore(tmp_path / "store")
    bundle = asyncio.run(generate_report(request, store=store))
    return bundle, store


def _file(store, ref) -> Path:
    return Path(store.root) / ref.container / ref.key if hasattr(store, "root") else None


def _all_text(path: Path) -> str:
    if path.suffix in (".docx", ".xlsx"):
        with zipfile.ZipFile(path) as z:
            return "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
    return path.read_text(encoding="utf-8")


@pytest.fixture
def run(adpf_labelled, gateway, tmp_path):
    bundle, store = _run(_request(adpf_labelled), tmp_path)
    files = {p.name: p for p in (tmp_path / "store").rglob("*") if p.is_file()}
    return bundle, files, gateway


class TestRun:
    def test_every_artefact_in_both_languages(self, run):
        bundle, files, _ = run
        assert set(bundle.documents.report) == {Language.AR, Language.EN}
        assert bundle.documents.workbook and bundle.documents.labels
        assert {"report_ar.docx", "report_en.docx", "cases.xlsx", "labels.json", "report_ar_data.json", "report_en_data.json"} <= set(files)

    def test_all_sections_with_root_cause_extraction(self, run):
        bundle = run[0]
        keys = [s["key"] for s in bundle.report[Language.AR]["sections"]]
        # The sample output's structure, in its order (BO, 2026-10-14).
        assert keys == ["executive_summary", "statistics", "service_focus", "root_causes", "digital_content_opportunities", "improvement_roadmap", "conclusion", "appendices"]
        report = bundle.report[Language.AR]
        assert report["cover"]["id"] == "cover"
        numbered = [s for s in report["sections"] if s["id"].isdigit()]
        assert [s["id"] for s in numbered] == ["01", "02", "03", "04", "05"]
        assert numbered[0]["title"] == "القسم 01 — الإحصاءات العامة ولوحة المؤشرات"
        en = [s["title"] for s in bundle.report[Language.EN]["sections"] if s["id"].isdigit()]
        assert en[4] == "Section 05 — Proposed improvement roadmap"
        appendices = report["sections"][-1]
        assert [x["title"] for x in appendices["subsections"]][0] == "منهجية التحليل"
        assert appendices["subsections"][-1]["title"] == "نقاط الاحتكاك في رحلة المتعامل"

    def test_charts_carry_their_kinds_and_locked_colours(self, run):
        charts = {c.key.value: c for c in charts_of(run[0])}
        assert charts["recorded_vs_true_stacked"].kind.value == "bar"
        assert charts["timeliness_donut"].kind.value == "pie"
        assert charts["bundle_bar"].kind.value == "horizontal_bar"
        assert charts["timeliness_donut"].series[0].colors == ["#2E8B6B", "#C68A2E", "#B5393F"]

    def test_the_narrative_was_cleaned(self, run):
        n = run[0].narratives[Language.AR].report
        assert "هيمن" not in n.executive_summary
        assert n.key_findings == ["نتيجة أولى", "نتيجة ثانية"]
        assert all(i.addresses_cases != 999999 for i in n.initiatives)

    def test_no_entity_was_hard_coded(self, run):
        _, files, _ = run
        for name in ("report_ar.docx", "report_en.docx"):
            text = _all_text(files[name])
            assert "الفجيرة" not in text and "Fujairah" not in text


class TestPlatformisation:
    def test_methodology_describes_this_run(self, adpf_labelled, gateway, tmp_path):
        """The methodology differs between two uploads with different column sets."""
        def fields(bundle):
            appendices = next(s for s in bundle.report[Language.AR]["sections"] if s["key"] == "appendices")
            methodology = appendices["subsections"][0]
            fields_section = next(x for x in methodology["subsections"] if x["title"] == "الحقول المُحلَّلة")
            return [r[next(iter(r))] for r in fields_section["tables"][0]["rows"]]

        with_channel, _ = _run(_request(adpf_labelled), tmp_path / "a")
        rows = _records(adpf_labelled)
        for r in rows:
            r.pop("channel")
        without, _ = _run(_request(adpf_labelled, records=rows), tmp_path / "b")
        assert fields(with_channel) != fields(without)
        assert "قناة تقديم الخدمة" in fields(with_channel) and "قناة تقديم الخدمة" not in fields(without)

    def test_one_denominator(self, run):
        bundle, files, _ = run
        import openpyxl

        total = bundle.total_cases
        stats = next(s for s in bundle.report[Language.AR]["sections"] if s["key"] == "statistics")
        monthly = stats["subsections"][0]["tables"][0]
        assert sum(int(r[list(r)[1]].replace(",", "")) for r in monthly["rows"]) == total
        wb = openpyxl.load_workbook(files["cases.xlsx"])
        per_type = sum(wb[name].max_row - 1 for name in ("استفسارات", "طلبات خدمة", "شكاوى", "شكر وثناء") if name in wb.sheetnames)
        assert per_type == total == wb["كل الحالات"].max_row - 1
        assert bundle.report[Language.AR]["cover"]["tiles"][0]["value"] == f"{total:,}"

    def test_no_identity_in_any_artefact(self, run):
        bundle, files, _ = run
        texts = [_all_text(p) for p in files.values()] + [bundle.model_dump_json()]
        for value in IDENTITY:
            assert not any(value in t for t in texts), value

    def test_faq_frequency_is_its_evidence(self, run):
        bundle, files, _ = run
        labels = json.loads(files["labels.json"].read_text(encoding="utf-8"))["cases"]
        for faq in bundle.metrics["VALIDATED_FAQS"]:
            assert faq["frequency"] == sum(1 for c in labels if c["faq_id"] == faq["id"])

    def test_faq_coverage_is_the_sum_of_the_case_labels(self, run):
        bundle, files, _ = run
        document = json.loads(files["labels.json"].read_text(encoding="utf-8"))
        labels = document["cases"]
        howto = next(u["id"] for u in document["umbrellas"] if "إجراءات" in u["name_ar"])
        fc = bundle.metrics["FAQ_COVERAGE"]
        in_howto = [c for c in labels if c["bundle_id"] == howto and c["label_true_type"] in ("inquiry", "service_request")]
        assert sum(fc["howto_cases"]) == len(in_howto) > 0
        assert sum(fc["covered_cases"]) == sum(1 for c in in_howto if c["faq_status"] == "covered") > 0
        volume = bundle.metrics["FAQ_CATALOGUE_VOLUME"]
        assert sum(r["cases"] for r in volume) == sum(1 for c in labels if c["faq_catalogue_question"] and c["faq_status"] == "covered")
        assert sum(r["partial_cases"] for r in volume) == sum(1 for c in labels if c["faq_status"] == "partial")

    def test_no_faq_answer_is_written_anywhere(self, run):
        bundle, files, gateway = run
        assert bundle.metrics["VALIDATED_FAQS"]
        assert not any(k.startswith("answer") for q in bundle.metrics["VALIDATED_FAQS"] for k in q)
        assert not any(k.startswith("answer") for r in bundle.metrics["FAQ_CATALOGUE_VOLUME"] for k in r)
        assert "propose_faqs" not in gateway.calls

    def test_the_workbook_tags_each_catalogue_question_with_its_volume(self, run):
        from openpyxl import load_workbook

        _, files, _ = run
        wb = load_workbook(files["cases.xlsx"], read_only=True)
        assert "حجم الأسئلة المعتمدة" in wb.sheetnames
        rows = list(wb["حجم الأسئلة المعتمدة"].iter_rows(values_only=True))
        assert rows[0][:3] == ("السؤال المعتمد", "المصدر", "الحالات التي يجيب عنها")
        assert rows[1][0] == "كيف يمكنني ضم مدة خدمة سابقة"

    def test_roadmap_counts_come_from_their_source(self, run):
        bundle = run[0]
        roadmap = next(s for s in bundle.report[Language.AR]["sections"] if s["key"] == "improvement_roadmap")
        rows = [r for sub in roadmap["subsections"] for r in sub["tables"][0]["rows"]]
        assert rows and all(int(r[list(r)[2]].replace(",", "")) != 999999 for r in rows)

    def test_both_totals_labelled(self, run):
        tiles = run[0].report[Language.AR]["cover"]["tiles"]
        assert [t["label"] for t in tiles][:2] == ["إجمالي الحالات", "الحالات المغلقة"]
        assert all(set(t) == {"label", "value"} for t in tiles)

    def test_comparison_from_history(self, run):
        bundle = run[0]
        assert bundle.metrics["COMPARISON"]["changes"]["total_cases"]["baseline"] == 50
        assert bundle.snapshot.total_cases == bundle.total_cases

    def test_thresholds_and_provenance(self, run):
        bundle, files, _ = run
        assert (bundle.classification.llm_threshold, bundle.classification.review_threshold) == (0.75, 0.65)
        labels = json.loads(files["labels.json"].read_text(encoding="utf-8"))["cases"]
        assert all(c["label_provenance"] for c in labels)

    def test_recorded_vs_true(self, run):
        assert any(c.key.value == "recorded_vs_true_stacked" for c in charts_of(run[0]))
        # The Fujairah contact-type chart went with the retired subsection.
        assert not any(c.key.value == "classification_mix" for c in charts_of(run[0]))


class TestWarningsAndRules:
    def test_umbrellas_await_confirmation(self, run):
        codes = {w.code for w in run[0].warnings}
        assert "umbrellas_pending_confirmation" in codes and "metric_gap" in codes

    def test_english_is_produced_without_catalogue_english(self, adpf_labelled, gateway, tmp_path):
        """No whole-report gate any more: the tables printing the unnamed services are withheld."""
        tax = adpf_taxonomy()
        for main in tax["main_services"]:
            main.pop("name_en")
            for sub in main["sub_classifications"]:
                sub.pop("name_en")
        request = _request(adpf_labelled)
        request.reference_lists.taxonomy = type(request.reference_lists).model_validate({"taxonomy": tax}).taxonomy
        bundle, _ = _run(request, tmp_path)
        assert Language.EN in bundle.documents.report
        assert not any(w.code == "english_export_unavailable" for w in bundle.warnings)
        warning = next(w for w in bundle.warnings if w.code == "english_tables_withheld")
        assert set(bundle.metrics["MAIN_SERVICE"]["labels"]) - {"غير مصنَّف"} <= set(warning.detail["main_services"])

    def test_an_unverifiable_figure_is_reported(self, adpf_labelled, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        install(monkeypatch, FakeGateway(narrative_figure="98765"))
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        warning = next(w for w in bundle.warnings if w.code == "narrative_unverified_figures")
        assert "98765" in warning.detail["figures"]

    def test_a_banned_word_is_reworded_by_the_retry(self, adpf_labelled, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        gateway = install(monkeypatch, FakeGateway(banned_word="هيمنت"))
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        assert "هيمنت" not in bundle.narratives[Language.AR].report.executive_summary
        assert not any(w.code == "narrative_banned_term" for w in bundle.warnings)
        assert gateway.calls.count("write_report_narratives") > 3   # the groups, then their retries

    def test_a_banned_word_that_survives_blocks_publication(self, adpf_labelled, monkeypatch, tmp_path):
        """Reported as written, never replaced; the platform treats the warning as blocking."""
        from .fakes import FakeGateway, install

        install(monkeypatch, FakeGateway(banned_word="هيمنت", banned_stays=True))
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        assert "وهيمنت" in bundle.narratives[Language.AR].report.executive_summary
        warning = next(w for w in bundle.warnings if w.code == "narrative_banned_term")
        assert warning.detail["language"] == "ar" and warning.detail["fields"]["executive_summary"] == ["وهيمنت"]

    def test_the_guidebook_gap_analysis_is_retired(self, adpf_labelled, gateway, tmp_path):
        bundle, _ = _run(_request(adpf_labelled), tmp_path)  # a guidebook is sent
        assert "assess_guidebook" not in gateway.calls and bundle.metrics["GAP_TABLE"] == []
        assert not any(w.code == "section_omitted" for w in bundle.warnings)

    def test_root_cause_extraction_off_has_no_root_cause_sections(self, adpf_labelled, gateway, tmp_path):
        request = _request(adpf_labelled)
        request.reference_lists.root_cause_extraction = False
        bundle, _ = _run(request, tmp_path)
        keys = [s["key"] for s in bundle.report[Language.AR]["sections"]]
        assert "root_causes" not in keys and "BUNDLE" not in bundle.metrics
        assert bundle.narratives[Language.AR].report.bundle_narratives == []

    def test_frozen_labels_need_no_classification_call(self, adpf_labelled, gateway, tmp_path):
        request = _request(adpf_labelled, records=_records(adpf_labelled, labels=True))
        for record in request.records:
            record.label_contact_type = "استفسار"
        _run(request, tmp_path)
        assert "classify_cases" not in gateway.calls or gateway.calls.count("classify_cases") <= 1

    def test_missing_inputs_are_refused(self, adpf_labelled):
        request = _request(adpf_labelled)
        request.reference_lists.taxonomy = None
        with pytest.raises(MissingInputs) as err:
            asyncio.run(generate_report(request))
        assert "reference_lists.taxonomy" in str(err.value)

    def test_validate_reports_the_parse_log(self, adpf_labelled):
        result = validate_records(_request(adpf_labelled))
        assert result["total_cases"] == 60 and result["parse_log"]["sensitive_columns_excluded"] == ["customer_name"]


class TestBranding:
    def _theme_colour(self, files) -> str:
        with zipfile.ZipFile(files["report_ar.docx"]) as z:
            return z.read("word/document.xml").decode("utf-8")

    def test_the_documented_default_palette(self, run):
        assert "201853" in self._theme_colour(run[1])

    def test_a_tenant_brand_wins(self, adpf_labelled, gateway, tmp_path):
        request = _request(adpf_labelled)
        request.entity.brand.primary = "#0A7A3D"
        _, store = _run(request, tmp_path)
        files = {p.name: p for p in (tmp_path / "store").rglob("*") if p.is_file()}
        xml = self._theme_colour(files)
        assert "0A7A3D" in xml and "201853" not in xml


class TestEnglishByTranslation:
    def test_the_english_report_is_a_translation_of_the_arabic(self, adpf_labelled, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        stages = []

        class Watch(FakeGateway):
            def create(self, **kwargs):
                stages.append((kwargs["tools"][0]["name"], kwargs.get("stage"), "arabic" in kwargs["messages"][-1]["content"],
                               frozenset(kwargs["tools"][0]["input_schema"]["properties"])))
                return super().create(**kwargs)

        install(monkeypatch, Watch())
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        writes = [s for s in stages if s[0].startswith("write_")]
        arabic = [s[3] for s in writes if s[1] == "narratives"]
        english = [s[3] for s in writes if s[1] == "translation"]
        # Three Arabic groups, each translated on its own — no English writing prompt, and
        # the retired sections' part is neither written nor translated.
        assert len(arabic) == 3 and all(s[0] == "write_report_narratives" for s in writes)
        assert not any(s[2] for s in writes if s[1] == "narratives") and all(s[2] for s in writes if s[1] == "translation")
        # The groups split the fields: no field written twice, none lost.
        assert sum(len(f) for f in arabic) == len(set().union(*arabic))
        # Each translated as written: every name the report prints has English here.
        assert sorted(map(sorted, english)) == sorted(map(sorted, arabic))
        assert not any(w.code == "english_tables_withheld" for w in bundle.warnings)
        assert Language.EN in bundle.documents.report
        assert bundle.narratives[Language.EN].report.executive_summary.startswith("English text")

    def test_a_failed_translation_keeps_the_arabic_report(self, adpf_labelled, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        class NoTranslation(FakeGateway):
            def create(self, **kwargs):
                if kwargs.get("stage") == "translation":
                    raise RuntimeError("fake translation failure")
                return super().create(**kwargs)

        install(monkeypatch, NoTranslation())
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        assert Language.AR in bundle.documents.report and Language.EN not in bundle.documents.report
        assert any(w.code == "english_export_unavailable" for w in bundle.warnings)

    def test_the_glossary_carries_the_names_the_report_prints(self):
        from noveintel_inquiries.models import EntityInfo, Period
        from noveintel_inquiries.engine.compute import Umbrella
        from noveintel_inquiries.engine.localize import Localizer
        from noveintel_inquiries.engine.taxonomy import load_taxonomy
        from noveintel_inquiries.pipeline import _glossary

        tax = load_taxonomy(Taxonomy.model_validate(adpf_taxonomy()))
        umbrellas = [Umbrella(id="u1", name_ar="مواعيد الصرف", name_en="Payment dates")]
        period = Period(granularity="quarterly", index=2, year=2026, start="2026-04-01", end="2026-06-30", label_ar="الربع الثاني 2026", label_en="Q2 2026")
        entity = EntityInfo(name_ar="جهة", name_en="Entity")
        metrics = {"JOURNEY_MAP": [{"name_ar": "غموض", "name_en": "Ambiguity"}]}
        g = _glossary(metrics, tax, umbrellas, {"سبب": "Cause"}, entity, period,
                      Localizer("ar", tax, umbrellas, {}), Localizer("en", tax, umbrellas, {}))
        assert g["الإقرار السنوي"] == tax.en("الإقرار السنوي")
        assert g["مواعيد الصرف"] == "Payment dates" and g["غموض"] == "Ambiguity" and g["سبب"] == "Cause"
        assert g["الربع الثاني 2026"] == "Q2 2026" and g["جهة"] == "Entity"
        assert g["آلي - موثوق"] == "Auto — keywords or duplicate" and g["ضمن المهلة"] == "Within deadline"


def _only(*keys):
    """``options.sections`` showing these sections and hiding every other."""
    from noveintel_inquiries.models import ReportSection

    return {s.value: {"show": s.value in keys} for s in ReportSection if s is not ReportSection.COVER}


class TestSectionSelection:
    def _keys(self, bundle, lang=Language.AR):
        return [s["key"] for s in bundle.report[lang]["sections"]]

    def test_every_sample_section_by_default_and_no_retired_one(self, adpf_labelled, gateway, tmp_path):
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        assert self._keys(bundle) == ["executive_summary", "statistics", "service_focus", "root_causes", "digital_content_opportunities", "improvement_roadmap", "conclusion", "appendices"]
        assert "write_section_narratives" not in gateway.calls  # the retired sections' prose is not written

    def test_sections_are_named_by_key_or_title_in_either_language(self):
        from noveintel_inquiries.models.requests import AnalysisOptions

        options = AnalysisOptions(sections={"Executive summary": {}, "الخلاصة والتوصيات": {"show": False},
                                            "root_causes": {"show_chart": False}, "فرص المحتوى الرقمي الموجه": {},
                                            "improvement roadmap": {"show_table": False}})
        assert [x.value for x in options.sections] == [
            "executive_summary", "conclusion", "root_causes", "digital_content_opportunities", "improvement_roadmap"]
        assert options.section_display("conclusion").show is False
        assert options.section_display("root_causes").show_chart is False
        assert options.section_display("statistics").show is True   # left out: shown in full

    @pytest.mark.parametrize("name", ["01", "12", "customer_journey", "ai_use_cases", "digital_gaps"])
    def test_ids_and_retired_sections_are_refused(self, name):
        from pydantic import ValidationError

        from noveintel_inquiries.models.requests import AnalysisOptions

        with pytest.raises(ValidationError, match="names a section this service does not produce") as caught:
            AnalysisOptions(sections={name: {"show": False}})
        assert name not in str(caught.value).split("Known sections:")[0]

    def test_hidden_sections_keep_the_numbers_of_the_full_report_in_both_languages(self, adpf_labelled, gateway, tmp_path):
        request = _request(adpf_labelled, options={"include_english": True, "sections": {
            "service_focus": {"show": False}, "digital_content_opportunities": {"show": False}, "appendices": {"show": False}}})
        bundle, _ = _run(request, tmp_path)
        expected = ["executive_summary", "statistics", "root_causes", "improvement_roadmap", "conclusion", "methodology"]
        assert self._keys(bundle) == expected and self._keys(bundle, Language.EN) == expected
        ids = [s["id"] for s in bundle.report[Language.AR]["sections"]]
        assert ids == ["executive_summary", "01", "03", "05", "conclusion", "methodology"]
        titles = [s["title"] for s in bundle.report[Language.EN]["sections"]]
        assert titles[1:4] == ["Section 01 — General statistics and indicator dashboard",
                               "Section 03 — Root causes and their link to services", "Section 05 — Proposed improvement roadmap"]
        report = bundle.narratives[Language.AR].report
        assert report.friction_points == [] and report.service_focus_narratives == [] and report.priority_faqs == []
        assert report.event_narratives == [] and report.methodology_note   # the methodology always prints
        # The roadmap draws on the journey and the FAQs, so they ran.
        assert bundle.metrics["JOURNEY_MAP"] and {"map_journey", "judge_faq_groups"} <= set(gateway.calls)

    def test_sections_without_analysis_make_no_analysis_call(self, adpf_labelled, gateway, tmp_path):
        request = _request(adpf_labelled, options={"sections": _only("executive_summary", "statistics", "conclusion")})
        bundle, _ = _run(request, tmp_path)
        assert not {"map_journey", "judge_faq_groups", "assess_guidebook"} & set(gateway.calls)
        assert bundle.metrics["JOURNEY_MAP"] == [] and bundle.metrics["VALIDATED_FAQS"] == []

    @pytest.mark.parametrize("section,calls", [
        ("appendices", {"map_journey"}),
        ("digital_content_opportunities", {"judge_faq_groups"}),
    ])
    def test_each_dependency_runs_only_its_own_analysis(self, adpf_labelled, gateway, tmp_path, section, calls):
        request = _request(adpf_labelled, options={"sections": _only("statistics", section)})
        _run(request, tmp_path)
        assert {"map_journey", "judge_faq_groups", "assess_guidebook"} & set(gateway.calls) == calls

    def test_root_cause_sections_without_root_cause_extraction_are_omitted_with_a_warning(self, adpf_labelled, gateway, tmp_path):
        request = _request(adpf_labelled, options={"sections": _only("executive_summary", "root_causes", "service_focus")})
        request.reference_lists.root_cause_extraction = False
        bundle, _ = _run(request, tmp_path)
        assert self._keys(bundle) == ["executive_summary", "methodology"]
        warning = next(w for w in bundle.warnings if w.code == "section_omitted" and "sections" in (w.detail or {}))
        assert warning.detail["sections"] == ["service_focus", "root_causes"]
        assert bundle.sections["root_causes"].absence_reason == "root_cause_extraction_off"

    def test_without_root_cause_extraction_the_numbers_close_up(self, adpf_labelled, gateway, tmp_path):
        """Root-cause extraction off is the report's configuration, not a hidden section: no gap for 02–03."""
        request = _request(adpf_labelled, options={"include_english": False})
        request.reference_lists.root_cause_extraction = False
        bundle, _ = _run(request, tmp_path)
        assert [s["id"] for s in bundle.report[Language.AR]["sections"] if s["id"].isdigit()] == ["01", "02", "03"]

    def test_hidden_root_cause_sections_cost_no_root_cause_tokens(self, adpf_labelled, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        sent = []

        class Watch(FakeGateway):
            def create(self, **kwargs):
                sent.append((kwargs["tools"][0]["name"], kwargs.get("system") or "", kwargs["messages"][-1]["content"]))
                return super().create(**kwargs)

        install(monkeypatch, Watch())
        request = _request(adpf_labelled, options={"include_english": True, "sections": _only(
            "executive_summary", "statistics", "improvement_roadmap", "conclusion")})
        bundle, _ = _run(request, tmp_path)
        writes = [x for x in sent if x[0] == "write_report_narratives" and '"arabic"' not in x[2]]
        assert writes and all("ROOT_CAUSE_TOP" not in content and "SERVICE_FOCUS" not in content for _, _, content in writes)
        assert all("ROOT_CAUSE_TOP" not in system for _, system, _ in writes)
        translated = [x for x in sent if x[0] == "translate_labels"]
        root_causes = set(bundle.metrics["ROOT_CAUSE_TOP"]["labels"])
        assert all(not any(rc in content for rc in root_causes) for _, _, content in translated)
        assert bundle.metrics["JOURNEY_MAP"] and "map_journey" in {x[0] for x in sent}

    def test_statistics_only_makes_one_writing_call(self, adpf_labelled, gateway, tmp_path):
        request = _request(adpf_labelled, options={"include_english": False, "sections": _only("statistics")})
        _run(request, tmp_path)
        assert not {"map_journey", "judge_faq_groups", "assess_guidebook", "translate_labels"} & set(gateway.calls)
        assert gateway.calls.count("write_report_narratives") == 1
        assert gateway.calls.count("write_section_narratives") == 0


class TestNarrativeOverlap:
    def test_the_groups_that_need_no_analysis_start_before_it_finishes(self, adpf_labelled, monkeypatch, tmp_path):
        import threading

        from .fakes import FakeGateway, install

        summary_started = threading.Event()

        class Slow(FakeGateway):
            def create(self, **kwargs):
                props = kwargs["tools"][0]["input_schema"].get("properties", {})
                if kwargs.get("stage") == "narratives" and "executive_summary" in props:
                    summary_started.set()
                return super().create(**kwargs)

            def _map_journey(self, user, tool, system):
                # The journey analysis finishes only after the executive summary was asked
                # for: if the early groups waited for the analysis, this would time out.
                assert summary_started.wait(10), "the early narrative waited for the analysis"
                return super()._map_journey(user, tool, system)

        install(monkeypatch, Slow())
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        assert bundle.narratives[Language.AR].report.executive_summary
        assert bundle.narratives[Language.AR].report.initiatives  # group C, after the analysis

    def test_group_c_reads_the_analysis(self, adpf_labelled, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        contexts = {}

        class Watch(FakeGateway):
            def create(self, **kwargs):
                props = kwargs["tools"][0]["input_schema"].get("properties", {})
                if kwargs.get("stage") == "narratives":
                    contexts["initiatives" in props] = kwargs["messages"][-1]["content"]
                return super().create(**kwargs)

        install(monkeypatch, Watch())
        _run(_request(adpf_labelled), tmp_path)
        assert "JOURNEY_MAP" in contexts[True] and "INITIATIVE_SOURCES" in contexts[True]
        assert "INITIATIVE_SOURCES" not in contexts[False]
