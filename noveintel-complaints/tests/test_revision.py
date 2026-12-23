"""
Revising one section of a finished report: the two calls (propose, then rebuild), the
bounds a revision is held to, and the route.

A stub run happens once per module (the reference tenant's 2025 export, root-cause
extraction and the optional sections on); each test sends its bundle back the way a
caller would — through JSON — and drives the revision with the fake gateway's revision
tool.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from noveintel_complaints import sections
from noveintel_complaints.api.app import create_app
from noveintel_complaints.api.deps import get_document_store
from noveintel_complaints.models import Language, ReviseSectionRequest
from noveintel_complaints.narratives.edit_prompts import EDIT_NOTES_HEAD, build_edit_system_prompt
from noveintel_complaints.narratives.prompts import KPI_RULE_AR, field_notes, narrative_system_prompt
from noveintel_complaints.narratives.revision import REVISE_TOOL
from noveintel_complaints.pipeline import SectionNotRevisable, generate_report, revise_section
from noveintel_complaints.storage import LocalDirectoryStore

from . import fakes
from .conftest import FIXTURES
from .test_pipeline import _records, _request

_BUNDLE_PARTS = ("period", "metrics", "narratives", "revision_basis")
_RUN_INPUTS = {"settings", "reference_lists", "options", "entity"}


def _labelled():
    path = FIXTURES / "reference_2025_labels.json.gz"
    if not path.is_file():
        pytest.skip("The reference-period fixtures are not in this checkout (scripts/make_reference_fixtures.py).")
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


_OPTIONAL_ON = {k: {"show": True} for k in ("customer_journey", "digital_gaps", "ai_use_cases")}


def _stub_run(tmp: Path, **overrides):
    with pytest.MonkeyPatch.context() as mp:
        fakes.install(mp)
        request = _request(_labelled(), sections=_OPTIONAL_ON, with_roots=True, catalogue=True, **overrides)
        store = LocalDirectoryStore(tmp)
        bundle = asyncio.run(generate_report(request, store=store))
    wire = json.loads(bundle.model_dump_json())
    inputs = json.loads(request.model_dump_json(include=_RUN_INPUTS))
    return wire, inputs, store


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    """A bilingual run with root-cause extraction, the optional sections on, a previous
    period and every reference list."""
    return _stub_run(tmp_path_factory.mktemp("full"))


@pytest.fixture(scope="module")
def no_departments(tmp_path_factory):
    """The same run without the department column: the departments paragraph has no data."""
    records = [{k: v for k, v in r.items() if k != "department"} for r in _records(_labelled())]
    return _stub_run(tmp_path_factory.mktemp("no_dept"), records=records)


def _body(run, section: str, instruction: str | None = None, **changes) -> dict:
    wire, inputs, _ = run
    body = {k: json.loads(json.dumps(wire[k])) for k in _BUNDLE_PARTS}
    body.update(json.loads(json.dumps(inputs)), section=section)
    if instruction is not None:
        body["instruction"] = instruction
    body.update(changes)
    return body


def _revise(body: dict, gateway=None, store=None):
    request = ReviseSectionRequest.model_validate(body)
    return asyncio.run(revise_section(request, store=store))


@pytest.fixture
def gw(monkeypatch):
    return fakes.install(monkeypatch)


def _answer(**fields):
    """A revision tool answer: these fields changed and named, everything else null."""
    def answer(names, data, system, user):
        return {**fields, "changed_fields": list(fields), "change_rationale": "سبب", "change_rationale_en": "why"}
    return answer


# ── Rebuild ──────────────────────────────────────────────────────────────────


class TestRebuild:
    def test_an_unchanged_report_rebuilds_exactly(self, full, gw, tmp_path):
        wire = full[0]
        out = _revise(_body(full, "statistics"), store=LocalDirectoryStore(tmp_path))
        assert gw.calls == []
        assert out.usage.calls == 0 and out.usage.cost == 0.0
        assert out.proposal == {}
        for lang in ("ar", "en"):
            ref = out.documents.report_data[Language(lang)]
            data = json.loads((tmp_path / ref.container / ref.key).read_text(encoding="utf-8"))
            assert data == {k: v for k, v in wire["report"][lang].items() if k != "branding"}

    def test_a_rebuild_files_under_its_own_run_id(self, full, gw, tmp_path):
        out = _revise(_body(full, "statistics"), store=LocalDirectoryStore(tmp_path))
        assert out.run_id != full[0]["run_id"]
        assert all(out.run_id in ref.key for ref in out.documents.report.values())
        assert out.documents.workbook is None and out.documents.labels is None

    def test_an_accepted_change_reaches_the_document(self, full, gw, tmp_path):
        body = _body(full, "statistics")
        body["narratives"]["ar"]["report"]["statistics_intro"] = "فقرة قبلها المراجع."
        out = _revise(body, store=LocalDirectoryStore(tmp_path))
        ref = out.documents.report[Language.AR]
        with zipfile.ZipFile(tmp_path / ref.container / ref.key) as z:
            assert "فقرة قبلها المراجع" in z.read("word/document.xml").decode("utf-8")
        assert not [w for w in out.warnings if w.code.startswith("narrative_")]

    def test_prose_sent_for_a_rebuild_is_checked_never_changed(self, full, gw, tmp_path):
        body = _body(full, "statistics")
        body["narratives"]["ar"]["report"]["statistics_intro"] = "هيمنت القنوات الهاتفية على 98765 شكوى."
        out = _revise(body, store=LocalDirectoryStore(tmp_path))
        codes = {w.code: w.detail for w in out.warnings}
        assert "98765" in codes["narrative_unverified_figures"]["figures"]
        assert "statistics_intro" in codes["narrative_banned_term"]["fields"]
        ref = out.documents.report[Language.AR]
        with zipfile.ZipFile(tmp_path / ref.container / ref.key) as z:
            assert "هيمنت" in z.read("word/document.xml").decode("utf-8")

    def test_only_the_languages_sent_are_drawn(self, full, gw, tmp_path):
        body = _body(full, "statistics")
        del body["narratives"]["en"]
        out = _revise(body, store=LocalDirectoryStore(tmp_path))
        assert set(out.documents.report) == {Language.AR}


# ── Propose ──────────────────────────────────────────────────────────────────


class TestPropose:
    def test_a_proposal_is_a_patch_in_both_languages(self, full, gw):
        before_en = full[0]["narratives"]["en"]["report"]["statistics_intro"]
        services = next(v for v in full[0]["metrics"]["KPI"].values()
                        if isinstance(v, int) and not isinstance(v, bool) and v > 12 and str(v) not in before_en)
        gw.revision_answer = _answer(statistics_intro=f"فقرة معدَّلة تذكر {services} شكوى.")
        out = _revise(_body(full, "statistics", "ابدأ بعدد الشكاوى المغلقة"))
        assert gw.calls == [REVISE_TOOL, "write_report_narratives"]
        ar, en = out.proposal[Language.AR], out.proposal[Language.EN]
        assert ar.changed_fields == ["statistics_intro"] == en.changed_fields
        assert ar.changes["statistics_intro"].after.startswith("فقرة معدَّلة")
        assert ar.changes["statistics_intro"].before == full[0]["narratives"]["ar"]["report"]["statistics_intro"]
        assert str(services) in en.changes["statistics_intro"].after
        assert ar.changes["statistics_intro"].kind == "direct"
        assert (ar.change_rationale, en.change_rationale) == ("سبب", "why")
        assert out.documents.report == {} and set(out.usage.by_stage) == {"revision", "translation"}

    def test_a_summary_field_is_a_coherence_change(self, full, gw):
        gw.revision_answer = _answer(statistics_intro="فقرة جديدة.", executive_summary="ملخص متسق.")
        out = _revise(_body(full, "statistics", "غيّر الافتتاحية"))
        kinds = {f: d.kind for f, d in out.proposal[Language.AR].changes.items()}
        assert kinds == {"statistics_intro": "direct", "executive_summary": "coherence"}

    def test_the_tool_carries_the_section_and_the_summary_fields_only(self, full, gw):
        seen = {}

        def answer(names, data, system, user):
            seen["fields"] = names
            # Another section's field, and a field of this one not named: neither applies.
            return {"root_causes_intro": "نص", "monthly_narrative": "نص جديد.", "changed_fields": ["root_causes_intro"],
                    "change_rationale": ""}
        gw.revision_answer = answer
        out = _revise(_body(full, "statistics", "وسّع القسم"))
        direct, pool = sections.revision_scope("statistics", [s for s in full[0]["revision_basis"]["sections"]])
        assert seen["fields"] == direct + pool
        assert "root_causes_intro" not in seen["fields"]
        assert out.proposal[Language.AR].changes == {}
        assert "no_changes_proposed" in {w.code for w in out.warnings}

    def test_a_field_named_but_returned_null_or_unchanged_is_dropped(self, full, gw):
        same = full[0]["narratives"]["ar"]["report"]["category_narrative"]

        def answer(names, data, system, user):
            return {"statistics_intro": None, "category_narrative": same,
                    "changed_fields": ["statistics_intro", "category_narrative"], "change_rationale": ""}
        gw.revision_answer = answer
        out = _revise(_body(full, "statistics", "وسّع القسم"))
        assert out.proposal[Language.AR].changed_fields == []

    def test_no_change_is_a_warning_with_the_reason(self, full, gw):
        gw.revision_answer = lambda names, data, system, user: {
            "changed_fields": [], "change_rationale": "الفترة تقع في الربع الثاني ولا يمكن تسميتها الربع الثالث."}
        out = _revise(_body(full, "executive_summary", "سمِّ الفترة الربع الثالث"))
        warning = next(w for w in out.warnings if w.code == "no_changes_proposed")
        assert "الربع الثاني" in warning.detail["ar"]
        assert out.proposal[Language.AR].changes == {} and Language.EN in out.proposal

    def test_an_ungrounded_figure_is_sent_back_once(self, full, gw):
        attempts = []

        def answer(names, data, system, user):
            attempts.append(user)
            figure = "98765" if len(attempts) == 1 else str(data["KPI"]["total_cases"])
            return {"statistics_intro": f"جرى تحليل {figure} شكوى.", "changed_fields": ["statistics_intro"],
                    "change_rationale": ""}
        gw.revision_answer = answer
        out = _revise(_body(full, "statistics", "اذكر العدد"))
        assert len(attempts) == 2 and "98765" in attempts[1].split("# البيانات الإحصائية")[0]
        assert "98765" not in out.proposal[Language.AR].changes["statistics_intro"].after
        assert "narrative_unverified_figures" not in {w.code for w in out.warnings}

    def test_a_figure_that_survives_the_retry_is_a_warning(self, full, gw):
        gw.revision_answer = _answer(statistics_intro="جرى تحليل 98765 شكوى.")
        out = _revise(_body(full, "statistics", "اذكر العدد"))
        warning = next(w for w in out.warnings if w.code == "narrative_unverified_figures")
        assert warning.detail["language"] == "ar" and "98765" in warning.detail["figures"]
        assert gw.calls.count(REVISE_TOOL) == 2

    def test_a_banned_word_is_flagged_never_replaced(self, full, gw):
        gw.revision_answer = _answer(statistics_intro="هيمنت القنوات الهاتفية على الشكاوى.")
        out = _revise(_body(full, "statistics", "اجعلها أقوى"))
        assert "هيمنت" in out.proposal[Language.AR].changes["statistics_intro"].after
        assert "narrative_banned_term" in {w.code for w in out.warnings}

    def test_a_revision_is_held_to_the_first_pass_checklist(self, full, gw):
        sources = full[0]["revision_basis"]["initiative_sources"]
        gw.revision_answer = _answer(
            initiatives=[{"title": "1. مبادرة معدلة", "horizon": "short", "bundle_ref": sources[0]["id"],
                          "addresses_cases": 999999, "description": "وصف", "expected_impact": "أثر", "effort": "low"},
                         {"title": "بلا مرجع", "horizon": "short", "bundle_ref": "nope", "addresses_cases": 1,
                          "description": "وصف", "expected_impact": "أثر", "effort": "low"}],
            roadmap_intro="مقدمة الخارطة",
        )
        out = _revise(_body(full, "improvement_roadmap", "أعد صياغة المبادرات"))
        initiatives = out.proposal[Language.AR].changes["initiatives"].after
        assert [i["bundle_ref"] for i in initiatives] == [sources[0]["id"]]       # an unknown reference is dropped
        assert initiatives[0]["addresses_cases"] == sources[0]["cases"]          # the count is the reference's
        assert initiatives[0]["title"] == "مبادرة معدلة"                          # the list marker is cleaned

    def test_a_value_of_the_wrong_shape_is_left_out(self, full, gw):
        gw.revision_answer = _answer(initiatives="ليست قائمة", roadmap_intro="مقدمة جديدة")
        out = _revise(_body(full, "improvement_roadmap", "غيّر"))
        assert out.proposal[Language.AR].changed_fields == ["roadmap_intro"]
        warning = next(w for w in out.warnings if w.code == "revision_field_unusable")
        assert warning.detail == {"fields": ["initiatives"]}

    def test_an_arabic_only_report_costs_one_call(self, full, gw):
        body = _body(full, "statistics", "وسّع")
        del body["narratives"]["en"]
        out = _revise(body)
        assert gw.calls == [REVISE_TOOL] and set(out.proposal) == {Language.AR}


class TestAbsentData:
    """An instruction to expand a section never fills a paragraph whose data is absent."""

    def test_a_field_without_data_is_not_in_the_tool_and_is_named_in_the_prompt(self, no_departments, gw):
        seen = {}

        def answer(names, data, system, user):
            seen.update(names=names, system=system, data=data)
            return {"departments_narrative": "توزعت الشكاوى على ثلاث إدارات.", "changed_fields":
                    ["departments_narrative"], "change_rationale": ""}
        gw.revision_answer = answer
        out = _revise(_body(no_departments, "statistics", "وسّع القسم وأضف المزيد من التحليل"))
        assert "DEPARTMENT" not in seen["data"]
        assert "departments_narrative" not in seen["names"]
        absent = seen["system"].split("الحقول التالية فارغة في هذا التقرير")[1].split("\n")[0]
        assert "departments_narrative" in absent
        assert out.proposal[Language.AR].changes == {}

    def test_with_the_data_present_the_field_is_in_scope(self, full, gw):
        seen = {}
        gw.revision_answer = lambda names, data, system, user: seen.setdefault("names", names) and {}
        _revise(_body(full, "statistics", "وسّع"))
        assert "departments_narrative" in seen["names"]


class TestOptionalSections:
    def test_an_optional_section_is_revised_and_translated(self, full, gw):
        gw.revision_answer = lambda names, data, system, user: {
            "journey_narrative": f"رُصدت تحديات الرحلة في {data['KPI']['total_cases']} شكوى.",
            "changed_fields": ["journey_narrative"], "change_rationale": ""}
        out = _revise(_body(full, "customer_journey", "وسّع"))
        assert gw.calls == [REVISE_TOOL, "write_section_narratives"]
        assert out.proposal[Language.AR].changes["journey_narrative"].kind == "direct"
        assert "journey_narrative" in out.proposal[Language.EN].changes

    def test_an_optional_section_left_off_is_not_revisable(self, full):
        body = _body(full, "ai_use_cases", "غيّر")
        body["options"] = {**body["options"], "sections": {}}
        with pytest.raises(Exception, match="section_not_revisable"):
            ReviseSectionRequest.model_validate(body)


class TestRefusals:
    @pytest.mark.parametrize("section, options", [
        ("cover", {}),
        ("statistics", {"sections": {"statistics": {"show": False}}}),
    ])
    def test_a_section_with_no_prose_to_revise_is_refused(self, full, section, options):
        body = _body(full, section, "غيّر")
        body["options"] = {**body["options"], **options}
        with pytest.raises(Exception) as info:
            ReviseSectionRequest.model_validate(body)
        assert "section_not_revisable" in str(info.value)

    def test_a_section_the_run_did_not_print_is_refused(self, full):
        body = _body(full, "root_causes", "غيّر")
        body["revision_basis"]["sections"] = [s for s in body["revision_basis"]["sections"] if s != "root_causes"]
        with pytest.raises(Exception, match="section_not_revisable"):
            ReviseSectionRequest.model_validate(body)

    def test_a_proposal_needs_the_arabic(self, full):
        body = _body(full, "statistics", "غيّر")
        del body["narratives"]["ar"]
        with pytest.raises(Exception, match="must include 'ar'"):
            ReviseSectionRequest.model_validate(body)

    def test_a_blank_instruction_is_a_rebuild(self, full):
        assert ReviseSectionRequest.model_validate(_body(full, "statistics", "   ")).instruction is None

    def test_nothing_writable_is_refused_before_the_model(self, full, gw, monkeypatch):
        monkeypatch.setattr(sections, "revision_scope", lambda key, shown: ([], []))
        with pytest.raises(SectionNotRevisable):
            _revise(_body(full, "statistics", "غيّر"))
        assert gw.calls == []


# ── The prompt ───────────────────────────────────────────────────────────────


class TestPrompt:
    def test_the_first_pass_is_made_of_the_shared_blocks(self):
        for root_causes in (True, False):
            prompt = narrative_system_prompt("ar", root_causes=root_causes)
            assert KPI_RULE_AR in prompt
            assert all(line in prompt for _, line in field_notes(root_causes))

    def test_a_revision_reads_the_data_by_the_first_pass_rules(self):
        direct, pool = sections.revision_scope("statistics", list(sections.SECTIONS))
        system = build_edit_system_prompt("statistics", direct=direct, pool=pool, absent=[], root_causes=True)
        assert KPI_RULE_AR.rstrip("\n") in system
        notes = system.split(EDIT_NOTES_HEAD)[1].split("\n\n")[0]
        expected = [line for fields, line in field_notes(True) if fields & set(direct + pool)]
        assert notes.strip().split("\n") == expected
        # Only the fields in scope: no note about the roadmap's initiatives or the methodology.
        assert "- initiatives:" not in system and "- methodology_note:" not in system

    def test_the_notes_are_filled_as_the_run_filled_them(self):
        system = build_edit_system_prompt("improvement_roadmap", direct=["roadmap_intro", "initiatives"], pool=[],
                                          absent=[], root_causes=False, initiatives_count=4)
        assert "- initiatives: 4 مبادرات بالضبط" in system

    def test_a_revision_through_the_pipeline_fills_the_notes_as_the_run_did(self, full, gw):
        # The run's initiative count and its published FAQs reach the revise prompt. The
        # pipeline once passed neither: the fix had landed in a dead duplicate of the code.
        gw.revision_answer = lambda names, data, system, user: {}
        count = full[1]["settings"].get("initiatives_count", 6)
        _revise(_body(full, "improvement_roadmap", "اختصر"))
        assert f"- initiatives: {count} مبادرات بالضبط" in gw.revision_prompts[-1][0]
        assert any("published" in q for q in full[0]["metrics"]["VALIDATED_FAQS"])
        _revise(_body(full, "digital_transformation", "اختصر"))
        assert "وما نُشر منها في قائمة الأسئلة المعتمدة" in gw.revision_prompts[-1][0]

    def test_the_report_rules_are_the_shared_ones(self):
        from noveintel_complaints.narratives.rules import HARD_RULES, STYLE_RULES

        system = build_edit_system_prompt("conclusion", direct=["key_findings"], pool=[], absent=[], root_causes=False)
        assert STYLE_RULES["ar"] in system and HARD_RULES["ar"] in system

    def test_the_whole_printed_report_and_the_instruction_reach_the_model(self, full, gw):
        gw.revision_answer = lambda names, data, system, user: {}
        _revise(_body(full, "conclusion", "اختصر الخلاصة"))
        system, user = gw.revision_prompts[-1]
        assert "# التعديل الذي طلبه المستخدم\nاختصر الخلاصة" in user
        report = json.loads(user.split("# نص التقرير الحالي")[1].split("\n", 2)[1])
        assert report["statistics_intro"] and report["journey_narrative"]   # both parts, as printed


# ── The bundle and the route ─────────────────────────────────────────────────


def test_the_basis_names_the_printed_sections(full):
    assert full[0]["revision_basis"]["sections"][0] == "cover"
    printed = {s["key"] for s in full[0]["report"]["ar"]["sections"]}
    assert set(full[0]["revision_basis"]["sections"]) - {"cover"} == printed


class TestRoute:
    @pytest.fixture
    def client(self, tmp_path, monkeypatch):
        monkeypatch.setenv("CORE42_API_KEY", "test-key")
        app = create_app()
        store = LocalDirectoryStore(tmp_path / "storage")
        app.dependency_overrides[get_document_store] = lambda: store
        with TestClient(app) as test_client:
            yield test_client

    def test_propose_then_rebuild(self, client, full, gw):
        gw.revision_answer = _answer(closing_statement="خاتمة معدَّلة.")
        proposal = client.post("/v1/complaints/sections/revise", json=_body(full, "conclusion", "اختصر الخاتمة"))
        assert proposal.status_code == 200, proposal.text
        change = proposal.json()["proposal"]["ar"]["changes"]["closing_statement"]
        body = _body(full, "conclusion")
        body["narratives"]["ar"]["report"]["closing_statement"] = change["after"]
        rebuilt = client.post("/v1/complaints/sections/revise", json=body)
        assert rebuilt.status_code == 200 and set(rebuilt.json()["documents"]["report"]) == {"ar", "en"}

    def test_a_section_that_cannot_be_revised_has_its_own_code(self, client, full):
        answer = client.post("/v1/complaints/sections/revise", json=_body(full, "cover", "غيّر"))
        assert answer.status_code == 422
        assert answer.json()["error"]["code"] == "section_not_revisable"
        assert answer.json()["error"]["detail"] == {"section": "cover"}

    def test_bundle_parts_that_do_not_fit_are_the_callers(self, client, full, gw):
        body = _body(full, "statistics")
        body["metrics"] = {"KPI": {}}
        answer = client.post("/v1/complaints/sections/revise", json=body)
        assert answer.status_code == 422 and answer.json()["error"]["code"] == "revision_basis_unusable"

    def test_a_model_that_gives_no_revision_is_upstream(self, client, full, gw):
        gw.fail_tools.add(REVISE_TOOL)
        answer = client.post("/v1/complaints/sections/revise", json=_body(full, "statistics", "غيّر"))
        assert answer.status_code == 502 and answer.json()["error"]["code"] == "upstream_error"
