"""
The comparison — the CDA domain's request shape. ``comparison`` is the baseline (a
previous run's ``snapshot``, sent back as it came) and ``options.comparison_basis`` says
what it is; the engine works out every change, so the writer only quotes them.

    baseline + basis      → the comparison, its changes on the executive summary's section
    baseline, no basis    → 422
    basis, no baseline    → a note in its place and a 'comparison_baseline_missing' warning
    neither               → nothing, silently
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from noveintel_inquiries.engine.compute import comparison_changes
from noveintel_inquiries.models import GenerateInquiriesReportRequest, Language, PeriodSnapshot, ReportSection

from .test_availability import Recording
from .fakes import install
from .test_pipeline import _request, _run

BASELINE = {"label_ar": "الربع الأول 2026", "label_en": "Q1 2026", "total_cases": 50, "within_deadline_pct": 98.8,
            "digital_share_pct": 16.3, "channel_pct": {"Phone": 83.7}}


def _body(adpf_labelled, **changes):
    request = _request(adpf_labelled)
    body = request.model_dump(mode="json", exclude_unset=True)
    body.update(changes)
    return body


class TestTheRequest:
    def test_a_baseline_without_its_basis_is_refused(self, adpf_labelled):
        body = _body(adpf_labelled, comparison=BASELINE, options={"include_english": False})
        with pytest.raises(ValidationError, match="needs options.comparison_basis"):
            GenerateInquiriesReportRequest.model_validate(body)

    def test_history_is_refused_with_where_it_went(self, adpf_labelled):
        body = _body(adpf_labelled, history={"previous_period": BASELINE})
        with pytest.raises(ValidationError, match="history was replaced by comparison"):
            GenerateInquiriesReportRequest.model_validate(body)

    def test_the_basis_left_the_reference_lists(self, adpf_labelled):
        body = _body(adpf_labelled)
        body["reference_lists"]["comparison_basis"] = "previous_period"
        with pytest.raises(ValidationError, match="moved to options.comparison_basis"):
            GenerateInquiriesReportRequest.model_validate(body)

    def test_a_stored_snapshot_is_a_baseline_as_it_came(self, adpf_labelled):
        snapshot = {**BASELINE, "classified": 48, "contact_type_counts": {"استفسار": 50}, "anything_else": 1}
        request = GenerateInquiriesReportRequest.model_validate(
            _body(adpf_labelled, comparison=snapshot, options={"comparison_basis": "same_period_last_year"}))
        assert request.comparison.total_cases == 50 and request.options.comparison_basis == "same_period_last_year"


class TestTheChanges:
    def test_each_figure_with_its_change_worked_out(self):
        now = PeriodSnapshot(label_ar="", total_cases=60, within_deadline_pct=96.7, digital_share_pct=21.7)
        before = PeriodSnapshot(label_ar="", total_cases=50, within_deadline_pct=98.8, digital_share_pct=16.3)
        assert comparison_changes(now, before) == {
            "total_cases": {"current": 60, "baseline": 50, "change": 10, "change_pct": 20.0},
            "within_deadline_pct": {"current": 96.7, "baseline": 98.8, "change": -2.1, "change_pct": -2.1},
            "digital_share_pct": {"current": 21.7, "baseline": 16.3, "change": 5.4, "change_pct": 33.1},
        }

    def test_a_figure_either_period_did_not_measure_is_not_compared(self):
        now = PeriodSnapshot(label_ar="", total_cases=10, reclassification_rate=4.0)
        before = PeriodSnapshot(label_ar="", total_cases=0, within_deadline_pct=90.0)
        changes = comparison_changes(now, before)
        assert set(changes) == {"total_cases"}
        assert changes["total_cases"]["change_pct"] is None   # a zero baseline has no relative change


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    adpf = request.getfixturevalue("adpf_labelled")
    cases = {
        "baseline": {"comparison": BASELINE, "options": {"include_english": True, "comparison_basis": "previous_period"}},
        "basis_only": {"comparison": None, "options": {"include_english": True, "comparison_basis": "same_period_last_year"}},
        "neither": {"comparison": None, "options": {"include_english": True}},
    }
    out = {}
    for name, overrides in cases.items():
        mp = pytest.MonkeyPatch()
        gateway = install(mp, Recording())
        try:
            bundle, _ = _run(_request(adpf, **overrides), tmp_path_factory.mktemp(name))
        finally:
            mp.undo()
        out[name] = (bundle, gateway)
    return out


def _summary(bundle, lang):
    return next(s for s in bundle.report[lang]["sections"] if s["key"] == "executive_summary")


class TestTheRun:
    def test_with_a_baseline_the_changes_are_on_the_executive_summary(self, runs):
        bundle = runs["baseline"][0]
        changes = bundle.sections[ReportSection.EXECUTIVE_SUMMARY].changes
        assert changes == bundle.metrics["COMPARISON"]["changes"]
        assert changes["total_cases"] == {"current": bundle.total_cases, "baseline": 50,
                                          "change": bundle.total_cases - 50, "change_pct": changes["total_cases"]["change_pct"]}
        assert all(s.changes is None for k, s in bundle.sections.items() if k is not ReportSection.EXECUTIVE_SUMMARY)
        sub = _summary(bundle, Language.AR)["subsections"][0]
        assert sub["title"] == "المقارنة مع الربع الأول 2026" and sub["tables"]
        assert not [w for w in bundle.warnings if w.code == "comparison_baseline_missing"]

    def test_the_writer_gets_the_engine_s_changes_and_the_rules_to_quote_them(self, runs):
        gateway = runs["baseline"][1]
        writing = [p for p in gateway.prompts if p["tool"] == "write_report_narratives" and '"previous_period"' in p["user"]]
        assert writing
        assert '"changes": {"total_cases"' in writing[0]["user"] and '"basis": "previous_period"' in writing[0]["user"]
        assert "previous_period.changes" in writing[0]["system"]

    def test_a_basis_without_a_baseline_prints_a_note_and_warns(self, runs):
        bundle = runs["basis_only"][0]
        warning = next(w for w in bundle.warnings if w.code == "comparison_baseline_missing")
        assert warning.detail == {"comparison_basis": "same_period_last_year"}
        for lang, note in ((Language.AR, "لا تتوفر بيانات الفترة السابقة للمقارنة."),
                           (Language.EN, "No prior-period data was available for comparison.")):
            sub = _summary(bundle, lang)["subsections"][0]
            assert sub["notes"] == [note] and not sub.get("tables")
            assert bundle.narratives[lang].report.comparative_analysis == ""
        assert bundle.sections[ReportSection.EXECUTIVE_SUMMARY].changes is None
        assert "COMPARISON" not in bundle.metrics

    def test_without_either_there_is_nothing(self, runs):
        bundle, gateway = runs["neither"]
        assert not _summary(bundle, Language.AR).get("subsections")
        assert not [w for w in bundle.warnings if w.code == "comparison_baseline_missing"]
        assert not any("previous_period.changes" in p["system"] for p in gateway.prompts)

    def test_the_snapshot_goes_back_as_the_next_baseline(self, runs):
        bundle = runs["neither"][0]
        body = _body_for_next(bundle)
        assert body["comparison"]["total_cases"] == bundle.total_cases


def _body_for_next(bundle) -> dict:
    return {"comparison": bundle.snapshot.model_dump(mode="json"), "options": {"comparison_basis": "previous_period"}}
