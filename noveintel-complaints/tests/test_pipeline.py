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

from noveintel_complaints.exceptions import MissingInputs
from noveintel_complaints.models import GenerateComplaintsReportRequest, Language
from noveintel_complaints.pipeline import generate_report, validate_records
from noveintel_complaints.report.labels import T
from noveintel_complaints.storage import LocalDirectoryStore

from .sample_lists import fujairah_catalogue, fujairah_lists

IDENTITY = ("Khalid Al Test", "784-1985-7654321-9", "0509876543", "secret.person@example.com")

_TEXTS = [
    ("قدمت بلاغاً عن سرقة ولم يتم التواصل معي حتى الآن", "تم التواصل مع المتعامل وإفادته بإحالة البلاغ إلى النيابة"),
    ("شكوى بخصوص بلاغ سابق لم يتم الرد عليه", "الطلب مكرر وسبق تقديم الشكوى وجاري معالجتها"),
    ("اعتراض على مخالفة مرورية صدرت بالخطأ", "بعد التدقيق تبين صحة المخالفة وتم إبلاغ المتعامل"),
    ("تأخر إصدار شهادة حسن سيرة وسلوك", "تم إصدار الشهادة وإرسالها"),
    ("misrouted كيف أستعلم عن المخالفات", "يرجى الدخول على التطبيق الذكي"),
]


def _records(reference, n=60):
    rows = []
    for i, source in enumerate(reference[:n]):
        desc, res = _TEXTS[i % len(_TEXTS)]
        row = {k: v for k, v in source.items() if not k.startswith("label_")}
        row.update(description=f"{desc} {i}", resolution_text=f"{res} {i}")
        rows.append(row)
    rows[0]["Customer"] = IDENTITY[0]
    rows[0]["رقم الهوية"] = IDENTITY[1]
    rows[0]["description"] = f"اسمي {IDENTITY[0]} هويتي {IDENTITY[1]} رقمي {IDENTITY[2]} بريدي {IDENTITY[3]} وأشكو من تأخر الرد على بلاغي"
    rows[1]["تم الحل بواسطة"] = "Staff Member Name"
    return rows


def _on(*keys):
    """``options.sections`` showing these sections (an optional one is switched on)."""
    return {k: {"show": True} for k in keys}


def _request(reference, *, sections=None, catalogue=False, with_roots=False, english=True, **overrides):
    body = {
        "records": _records(reference),
        "reference_lists": {
            "root_cause_extraction": with_roots, "source_system": "CRM",
            **fujairah_lists(),
            "guidebook": {"title": "دليل الخدمات", "pages": 160, "year": "2025",
                          "entries": [{"title": "فتح البلاغات الجنائية", "text": "يمكن فتح البلاغ عبر التطبيق الذكي"}]},
            **({"faq_catalogue": [{"question_ar": "كيف أتابع بلاغاً قدمته سابقاً؟"}]} if catalogue else {}),
        },
        "comparison": {"label_ar": "عام 2024", "label_en": "FY 2024", "total_cases": 50,
                       "on_time_pct": 91.0, "digital_share_pct": 90.0, "formal_rejection_rate": 30.0,
                       "channel_pct": {"تطبيق الهاتف": 60.0}},
        "entity": {"name_ar": "الجهة المرجعية", "name_en": "Reference Entity", "closing_statement": "رؤية الجهة",
                   "catalogue": fujairah_catalogue()},
        "options": {"include_english": english, "comparison_basis": "previous_period",
                    **({"sections": sections} if sections is not None else {})},
    }
    body.update(overrides)
    if body.get("comparison"):   # the baseline needs its basis, whatever options a test sends
        body["options"] = {"comparison_basis": "previous_period", **(body.get("options") or {})}
    return GenerateComplaintsReportRequest.model_validate(body)


def charts_of(bundle):
    """The charts the bundle returns: ``outputs[key].chart`` of every output that has one."""
    return [o.chart for o in bundle.outputs.values() if o.chart is not None]


def _run(request, tmp_path):
    store = LocalDirectoryStore(tmp_path / "store")
    bundle = asyncio.run(generate_report(request, store=store))
    files = {p.name: p for p in (tmp_path / "store").rglob("*") if p.is_file()}
    return bundle, files


def _all_text(path: Path) -> str:
    if path.suffix in (".docx", ".xlsx"):
        with zipfile.ZipFile(path) as z:
            return "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
    return path.read_text(encoding="utf-8")


def _section(bundle, key, lang=Language.AR):
    return next(s for s in bundle.report[lang]["sections"] if s.get("key") == key)


def _sub(section, title):
    return next(x for x in section["subsections"] if title in x["title"])


@pytest.fixture
def run(reference_2025, gateway, tmp_path):
    bundle, files = _run(_request(reference_2025, sections=_on("customer_journey", "digital_gaps", "ai_use_cases")), tmp_path)
    return bundle, files, gateway


class TestRun:
    def test_every_artefact_in_both_languages(self, run):
        bundle, files, _ = run
        assert set(bundle.documents.report) == {Language.AR, Language.EN}
        assert bundle.documents.workbook and bundle.documents.labels
        assert {"report_ar.docx", "report_en.docx", "cases.xlsx", "labels.json",
                "report_ar_data.json", "report_en_data.json"} <= set(files)

    def test_the_reference_configuration_shows_the_optional_sections(self, run):
        bundle = run[0]
        keys = [s["key"] for s in bundle.report[Language.AR]["sections"]]
        assert keys == ["executive_summary", "statistics", "customer_journey", "digital_gaps", "digital_transformation",
                        "ai_use_cases", "improvement_roadmap", "conclusion", "appendices"]
        numbered = [s for s in bundle.report[Language.AR]["sections"] if s["id"].isdigit()]
        assert [s["id"] for s in numbered] == ["01", "02", "03", "04", "05", "06"]
        assert numbered[0]["title"] == "القسم 01 — الإحصاءات العامة وخريطة تصنيف الشكاوى"

    def test_section_01_carries_the_classification_map(self, run):
        statistics = _section(run[0], "statistics")
        titles = [x["title"] for x in statistics["subsections"]]
        assert titles == ["التوزيع الشهري للشكاوى", "التوزيع الفعلي للشكاوى", "تحليل قنوات التواصل",
                          "تحليل معالجة الشكاوى — الموافقة والرفض والإنجاز", "الالتزام بمستويات الخدمة حسب الفئة",
                          "توزيع الشكاوى الواردة حسب الإدارات", "التواصل الوارد في غير مساره"]

    def test_the_cover_is_the_reference_cover(self, run):
        bundle = run[0]
        tiles = bundle.report[Language.AR]["cover"]["tiles"]
        assert [t["label"] for t in tiles] == [T[k]["ar"] for k in ("kpi_total", "kpi_digital", "kpi_rejection", "kpi_on_time", "kpi_top")]
        assert all(set(t) == {"label", "value"} for t in tiles)
        kpi = bundle.metrics["KPI"]
        assert tiles[0]["value"] == "60" and tiles[2]["value"] == f"{kpi['formal_rejection_rate']}%"

    def test_charts_carry_their_kinds_and_locked_colours(self, run):
        charts = {c.key.value: c for c in charts_of(run[0])}
        assert charts["category_bar"].kind.value == "horizontal_bar"
        assert charts["outcome_donut"].kind.value == "pie"
        assert [s.colors for s in charts["sla_by_class_stacked"].series] == [["#2E8B6B"], ["#B5393F"], ["#C68A2E"]]

    def test_the_narrative_was_cleaned(self, run):
        n = run[0].narratives[Language.AR].report
        assert "هيمن" not in n.executive_summary
        assert n.key_findings == ["نتيجة أولى", "نتيجة ثانية"]
        assert all(i.addresses_cases != 999999 for i in n.initiatives)
        assert [a.axis.value for a in n.transformation_axes] == ["accuracy", "intelligence"]
        assert n.transformation_axes[0].items == ["تصحيح البيانات"]
        assert len(n.kpi_summary) == 3
        assert len(n.top_category_short) <= 14

    def test_no_client_is_named(self, run):
        """Tenant neutrality (BO v1.1 §0): only the request's data names anyone."""
        _, files, _ = run
        for name in ("report_ar.docx", "report_en.docx"):
            text = _all_text(files[name])
            for word in ("Fujairah", "الفجيرة", "ADPF", "Abu Dhabi Pension"):
                if word == "الفجيرة":
                    continue  # the reference fixture's own department values carry it
                assert word not in text

    def test_the_preventable_count_is_the_same_everywhere(self, run):
        """Checklist: the preventable count is equal in the cover, the 6.2 title and the conclusion."""
        bundle = run[0]
        prevented = bundle.metrics["PREVENTABLE"]
        assert prevented["count"] == sum(1 for c in json.loads(_all_text(run[1]["labels.json"]))["cases"] if c["notification_id"])
        cover = bundle.report[Language.AR]["cover"]["extra_tiles"]
        assert any(t["label"] == T["kpi_preventable"]["ar"] and t["value"].startswith(str(prevented["count"])) for t in cover)
        plan = _section(bundle, "digital_transformation")
        assert any(f"إلغاء {prevented['count']} حالة" in x["title"] for x in plan["subsections"])
        assert bundle.snapshot.preventable_cases == prevented["count"]


class TestOneDenominator:
    """One denominator: cover total = Σ category table + mis-routed = Σ the workbook's case sheets."""

    def test_one_denominator(self, run):
        bundle, files, _ = run
        m = bundle.metrics
        assert m["KPI"]["total_cases"] == sum(m["CATEGORY"]["values"]) + m["MISROUTED"]["count"]
        assert sum(m["OUTCOME"]["values"]) == m["KPI"]["total_cases"]
        from openpyxl import load_workbook

        wb = load_workbook(files["cases.xlsx"], read_only=True)
        assert wb.sheetnames[0] == "ملخص التصنيف" and wb.sheetnames[1] == "جميع الحالات"
        excluded = {"ملخص التصنيف", "جميع الحالات", "المراجعة المعمّقة"}
        total = sum(wb[name].max_row - 1 for name in wb.sheetnames if name not in excluded)
        assert total == m["KPI"]["total_cases"]

    def test_the_misrouted_contacts_are_listed_never_analysed(self, run):
        bundle = run[0]
        misrouted = set(bundle.metrics["MISROUTED"]["case_ids"])
        assert misrouted
        labels = {c["case_id"]: c for c in json.loads(_all_text(run[1]["labels.json"]))["cases"]}
        assert all(labels[cid]["misrouted"] and not labels[cid]["faq_id"] and not labels[cid]["friction_id"]
                   for cid in misrouted)


class TestIdentity:
    """Identity never leaves ingest — planted identity found in no artefact."""

    def test_identity_in_no_artefact(self, run):
        bundle, files, _ = run
        for path in files.values():
            text = _all_text(path)
            for value in IDENTITY + ("Staff Member Name",):
                assert value not in text, (path.name, value)
        assert IDENTITY[0] not in bundle.model_dump_json()

    def test_identity_never_reaches_a_model(self, reference_2025, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        seen: list[str] = []

        class Spy(FakeGateway):
            def create(self, **kwargs):
                seen.append(json.dumps(kwargs.get("messages"), ensure_ascii=False))
                return super().create(**kwargs)

        install(monkeypatch, Spy())
        _run(_request(reference_2025, english=False), tmp_path)
        assert seen and not any(v in text for text in seen for v in IDENTITY)


class TestSections:
    def test_the_core_alone_by_default(self, reference_2025, gateway, tmp_path):
        bundle, _ = _run(_request(reference_2025, english=False), tmp_path)
        keys = [s["key"] for s in bundle.report[Language.AR]["sections"]]
        assert keys == ["executive_summary", "statistics", "digital_transformation", "improvement_roadmap",
                        "conclusion", "appendices"]
        # The journey analysis still runs: the plan and the roadmap need it.
        assert bundle.metrics["JOURNEY_MAP"] and bundle.metrics["NOTIFICATION_OPPORTUNITIES"]

    def test_root_cause_sections_with_root_cause_extraction(self, reference_2025, gateway, tmp_path):
        bundle, _ = _run(_request(reference_2025, english=False, with_roots=True), tmp_path)
        keys = [s["key"] for s in bundle.report[Language.AR]["sections"]]
        assert keys[:4] == ["executive_summary", "statistics", "category_focus", "root_causes"]
        assert bundle.classification.umbrellas

    def test_root_cause_sections_asked_for_without_root_cause_extraction(self, reference_2025, gateway, tmp_path):
        bundle, _ = _run(_request(reference_2025, english=False, sections=_on("root_causes")), tmp_path)
        assert "root_causes" not in [s["key"] for s in bundle.report[Language.AR]["sections"]]
        assert any(w.code == "section_omitted" for w in bundle.warnings)


class TestFaqs:
    def test_without_a_catalogue_the_published_column_is_omitted(self, run):
        plan = _section(run[0], "digital_transformation")
        table = plan["subsections"][0]["tables"][0]
        assert table["columns"] == ["البند", "السؤال", "التكرار"]
        assert all(not q["published"] for q in run[0].metrics["VALIDATED_FAQS"])

    def test_with_a_catalogue_each_faq_is_marked(self, reference_2025, gateway, tmp_path):
        bundle, _ = _run(_request(reference_2025, english=False, catalogue=True), tmp_path)
        faqs = bundle.metrics["VALIDATED_FAQS"]
        assert faqs and {q["published"] for q in faqs} <= {"published", "not_published"}
        table = _section(bundle, "digital_transformation")["subsections"][0]["tables"][0]
        assert table["columns"][-1] == "منشور في الأسئلة المعتمدة"

    def test_six_at_most(self, run):
        assert len(run[0].metrics["VALIDATED_FAQS"]) <= 6


class TestNotAvailable:
    def test_without_severity_and_status_the_run_goes_on(self, reference_2025, gateway, tmp_path):
        request = _request(reference_2025, english=False)
        for record in request.records:
            record.severity = None
            record.status = None
        body = request.model_dump(mode="json", exclude_none=True)
        for record in body["records"]:
            record.pop("severity", None)
            record.pop("status", None)
        bundle, _ = _run(GenerateComplaintsReportRequest.model_validate(body), tmp_path)
        assert not bundle.metrics["TIMELINESS"]["available"] and not bundle.metrics["OUTCOME"]["available"]
        # Columns not supplied: a gap note each, and no warning — the warning is for a reference list.
        assert not [w for w in bundle.warnings if w.code == "section_not_available"]
        gaps = {g["scope"]: g for g in bundle.metrics["DATA_GAPS"]}
        assert gaps["outcomes"] == {"code": "table_not_supplied", "scope": "outcomes", "columns": ["status"]}
        assert gaps["sla_by_class"] == {"code": "table_not_supplied", "scope": "sla_by_class", "columns": ["severity"]}
        handling = _sub(_section(bundle, "statistics"), "تحليل معالجة الشكاوى")
        assert handling["notes"] == ["لم يُزوَّد حقل «الحالة»؛ وعليه لا يحتوي هذا الجدول على بيانات."]
        timeliness = _sub(_section(bundle, "statistics"), "الالتزام بمستويات الخدمة حسب الفئة")
        assert timeliness["notes"] == ["لم يُزوَّد حقل «شدة الطلب»؛ وعليه لا يحتوي هذا الجدول على بيانات."]
        assert bundle.outputs["outcome_donut"].absence_reason == "not_supplied"
        assert bundle.outputs["on_time_pct"].data_notes == ["table_not_supplied"]

    def test_without_the_deadline_registry_the_warning_names_it(self, reference_2025, gateway, tmp_path):
        body = _request(reference_2025, english=False).model_dump(mode="json", exclude_none=True)
        body["reference_lists"].pop("deadline_registry")
        bundle, _ = _run(GenerateComplaintsReportRequest.model_validate(body), tmp_path)
        warning = next(w for w in bundle.warnings if w.code == "section_not_available")
        assert warning.detail["inputs"] == ["reference_lists.deadline_registry"]
        timeliness = _sub(_section(bundle, "statistics"), "الالتزام بمستويات الخدمة حسب الفئة")
        assert timeliness["notes"] == ["غير متاح: لم يُزوَّد سجل مهل المعالجة، فلا تُحتسب فئة مستوى الخدمة ولا الالتزام بالمهلة."]
        assert bundle.outputs["sla_by_class_stacked"].absence_reason == "not_supplied"
        assert not bundle.outputs["sla_by_class_stacked"].data_notes


class TestValidation:
    def test_validate_records_parses_only(self, reference_2025):
        result = validate_records(_request(reference_2025))
        assert result["total_cases"] == 60 and result["taxonomy"] == "complaint_categories"

    def test_a_missing_required_column_is_refused(self, reference_2025, gateway, tmp_path):
        request = _request(reference_2025)
        body = request.model_dump(mode="json", exclude_none=True)
        for record in body["records"]:
            record.pop("case_id", None)
        with pytest.raises(MissingInputs) as exc:
            asyncio.run(generate_report(GenerateComplaintsReportRequest.model_validate(body)))
        assert "case_id (رقم الطلب / Case ID)" in str(exc.value)

    def test_without_the_recorded_service_the_run_goes_on(self, reference_2025, gateway, tmp_path):
        body = _request(reference_2025, english=False).model_dump(mode="json", exclude_none=True)
        for record in body["records"]:
            record.pop("crm_service", None)
        bundle, _ = _run(GenerateComplaintsReportRequest.model_validate(body), tmp_path)
        assert bundle.total_cases == 60 and "SERVICE" not in bundle.metrics
        assert bundle.outputs["service_distribution"].absence_reason == "not_supplied"
        assert bundle.outputs["category_bar"].status == "available"


class TestGuidebookDocument:
    """BO (2026-12-18): the guidebook is an uploaded document — type, edition, date, language."""

    def test_its_details_are_listed_and_a_textless_one_omits_the_gap_table(self, reference_2025, gateway, tmp_path):
        from .sample_lists import bo_sample

        doc = bo_sample()["guidebook"]
        request = _request(reference_2025, sections=_on("digital_gaps"),
                           reference_lists={**fujairah_lists(), "guidebook": doc})
        bundle, _ = _run(request, tmp_path)
        omitted = [w for w in bundle.warnings if w.code == "section_omitted"]
        assert omitted and "without its text" in omitted[0].message
        method = json.dumps(bundle.report[Language.AR], ensure_ascii=False)
        assert "الإصدار 14" in method and "2025-10" in method
        gaps = _section(bundle, "digital_gaps")
        assert "دون نصه" in gaps["notes"][0]


class TestBannedWords:
    """The ruling of 24 Nov 2026: a banned word goes to the retry; one that survives blocks publication."""

    def test_reworded_by_the_retry(self, reference_2025, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        install(monkeypatch, FakeGateway(banned_word="هيمنت"))
        bundle, _ = _run(_request(reference_2025), tmp_path)
        assert "هيمنت" not in bundle.narratives[Language.AR].report.executive_summary
        assert not any(w.code == "narrative_banned_term" for w in bundle.warnings)

    def test_reported_as_written_when_it_survives(self, reference_2025, monkeypatch, tmp_path):
        from .fakes import FakeGateway, install

        install(monkeypatch, FakeGateway(banned_word="هيمنت", banned_stays=True))
        bundle, _ = _run(_request(reference_2025), tmp_path)
        warning = next(w for w in bundle.warnings if w.code == "narrative_banned_term")
        assert warning.detail["fields"]["executive_summary"] == ["وهيمنت"]
