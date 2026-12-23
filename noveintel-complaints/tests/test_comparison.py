"""
The comparison, the CDA domain's shape: a pre-aggregated ``comparison`` baseline (a
previous run's ``snapshot``) with ``options.comparison_basis`` saying what it is. The
engine works out every change; the executive summary's section item returns them; a
basis asked for with no baseline prints a note and warns.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from noveintel_complaints.engine.compute import comparison_changes
from noveintel_complaints.models import ComparisonBaseline, GenerateComplaintsReportRequest, PeriodSnapshot, ReportSection
from noveintel_complaints.models.settings import TenantSettings

from .test_api import client  # noqa: F401 — the API test's fixture
from .test_pipeline import _request, _run, _section, _sub

BASELINE = {"label_ar": "عام 2024", "label_en": "FY 2024", "total_cases": 50, "on_time_pct": 91.0,
            "digital_share_pct": 90.0, "formal_rejection_rate": 30.0, "channel_pct": {"تطبيق الهاتف": 60.0}}


# ── The contract ──────────────────────────────────────────────────────────────


def test_history_is_refused_with_where_it_went(request_body):
    with pytest.raises(ValidationError, match="history was replaced by comparison"):
        GenerateComplaintsReportRequest.model_validate({**request_body, "history": {"previous_period": BASELINE}})


def test_the_basis_left_the_settings():
    with pytest.raises(ValidationError, match="moved to options.comparison_basis"):
        TenantSettings.model_validate({"comparison_basis": "previous_period"})


def test_a_baseline_needs_its_basis(request_body):
    with pytest.raises(ValidationError, match="needs options.comparison_basis"):
        GenerateComplaintsReportRequest.model_validate({**request_body, "comparison": BASELINE})
    ok = GenerateComplaintsReportRequest.model_validate(
        {**request_body, "comparison": BASELINE, "options": {"comparison_basis": "same_period_last_year"}})
    assert ok.comparison.total_cases == 50 and not ok.comparison_unavailable


def test_a_stored_snapshot_is_accepted_whole(request_body):
    snapshot = {**BASELINE, "closed_cases": 40, "outcome_counts": {"approved": 3}, "anything_else": 1}
    request = GenerateComplaintsReportRequest.model_validate(
        {**request_body, "comparison": snapshot, "options": {"comparison_basis": "previous_period"}})
    assert isinstance(request.comparison, ComparisonBaseline)


def test_the_api_answers_422_for_history_without_echoing_it(client, request_body):  # noqa: F811
    response = client.post("/v1/complaints", json={**request_body, "history": {"previous_period": BASELINE}})
    assert response.status_code == 422
    assert "عام 2024" not in response.text
    assert client.runner.submitted == []


# ── The arithmetic ────────────────────────────────────────────────────────────


def _snap(**figures):
    return PeriodSnapshot(label_ar="x", **{"total_cases": 0, **figures})


def test_changes_are_the_engines():
    changes = comparison_changes(_snap(total_cases=60, on_time_pct=83.9, formal_rejection_rate=None, misrouted_rate=5.0),
                                 _snap(total_cases=50, on_time_pct=91.0, formal_rejection_rate=30.0, misrouted_rate=0.0))
    assert changes["total_cases"] == {"current": 60, "baseline": 50, "change": 10, "change_pct": 20.0}
    # Percentage points, rounded half-up; the relative change beside it.
    assert changes["on_time_pct"] == {"current": 83.9, "baseline": 91.0, "change": -7.1, "change_pct": -7.8}
    # Not measured in one period: not compared. A zero baseline: no relative change.
    assert "formal_rejection_rate" not in changes and "digital_share_pct" not in changes
    assert changes["misrouted_rate"]["change"] == 5.0 and changes["misrouted_rate"]["change_pct"] is None


# ── A run ─────────────────────────────────────────────────────────────────────


def test_with_a_baseline_the_section_returns_the_changes(reference_2025, gateway, tmp_path):
    bundle, _ = _run(_request(reference_2025, english=False), tmp_path)
    changes = bundle.metrics["COMPARISON"]["changes"]
    assert bundle.sections[ReportSection.EXECUTIVE_SUMMARY].changes == changes
    assert all(item.changes is None for key, item in bundle.sections.items() if key is not ReportSection.EXECUTIVE_SUMMARY)
    assert changes["total_cases"]["baseline"] == 50 and changes["total_cases"]["current"] == bundle.total_cases
    summary = _sub(_section(bundle, "executive_summary"), "المقارنة مع عام 2024")
    assert summary["content"] and summary["tables"][0]["rows"][0]
    assert not [w for w in bundle.warnings if w.code == "comparison_baseline_missing"]
    assert bundle.snapshot.total_cases == bundle.total_cases


def test_a_basis_without_a_baseline_prints_a_note_and_warns(reference_2025, gateway, tmp_path):
    body = _request(reference_2025, english=False).model_dump(mode="json", exclude_none=True)
    body.pop("comparison")
    bundle, _ = _run(GenerateComplaintsReportRequest.model_validate(body), tmp_path)
    warning = next(w for w in bundle.warnings if w.code == "comparison_baseline_missing")
    assert warning.detail == {"comparison_basis": "previous_period"}
    assert "COMPARISON" not in bundle.metrics and bundle.sections[ReportSection.EXECUTIVE_SUMMARY].changes is None
    note = next(s for s in _section(bundle, "executive_summary")["subsections"] if s.get("notes"))
    assert note["notes"] == ["لا تتوفر بيانات الفترة السابقة للمقارنة."]
    assert bundle.narratives["ar"].report.comparative_analysis == ""
    assert bundle.outputs["channel_comparison_bar"].absence_reason == "no_baseline"


def test_neither_leaves_the_comparison_out_silently(reference_2025, gateway, tmp_path):
    body = _request(reference_2025, english=False).model_dump(mode="json", exclude_none=True)
    body.pop("comparison")
    body["options"].pop("comparison_basis")
    bundle, _ = _run(GenerateComplaintsReportRequest.model_validate(body), tmp_path)
    assert not [w for w in bundle.warnings if w.code == "comparison_baseline_missing"]
    assert not _section(bundle, "executive_summary").get("subsections")
