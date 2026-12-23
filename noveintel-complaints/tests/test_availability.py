"""
Input availability, the CDA domain's method: four columns are required, every other one
optional. A column not supplied (its key in no record) or sent empty (blank on every
record) leaves the tables that stand on it with a gap: the report prints a fixed note in
their place, the narrative field that describes them is never asked for, and the
narrative is told what the report leaves out.
"""
from __future__ import annotations

import json

import pytest

from noveintel_complaints.engine.gaps import GapCode, structural_gaps
from noveintel_complaints.models import GenerateComplaintsReportRequest, Language
from noveintel_complaints.models.columns import REQUIRED_COLUMNS

from .test_pipeline import _request, _run, _section, _sub


# ── The engine ────────────────────────────────────────────────────────────────


def _gaps(absent=(), empty=(), **kwargs):
    return {g.scope: g for g in structural_gaps(set(absent), set(empty), **kwargs)}


def test_the_required_set_is_what_classification_needs():
    assert [c.name for c in REQUIRED_COLUMNS] == ["case_id", "description", "resolution_text", "opened_datetime"]


def test_not_supplied_and_empty_are_told_apart():
    gaps = _gaps(absent={"channel"}, empty={"department"})
    assert gaps["channels"].code is GapCode.TABLE_NOT_SUPPLIED and gaps["channels"].columns == ("channel",)
    assert gaps["departments"].code is GapCode.TABLE_EMPTY


def test_timeliness_needs_both_columns_and_names_the_missing_one():
    gaps = _gaps(absent={"closed_datetime"})
    assert gaps["sla_by_class"].columns == ("closed_datetime",) and gaps["late_by_bundle"].columns == ("closed_datetime",)
    mixed = _gaps(absent={"severity"}, empty={"closed_datetime"})["sla_by_class"]
    assert mixed.code is GapCode.TABLE_EMPTY and mixed.columns == ("severity", "closed_datetime")


def test_the_owners_table_counts_only_with_agent_level_reporting():
    assert "owners" not in _gaps(absent={"owner"})
    assert _gaps(absent={"owner"}, owners=True)["owners"].code is GapCode.TABLE_NOT_SUPPLIED


def test_a_section_holding_a_core_table_is_never_reported_empty():
    everything = {"channel", "status", "department", "owner", "severity", "closed_datetime"}
    gaps = _gaps(absent=everything, owners=True)
    assert "statistics" not in gaps   # the monthly distribution and the categories still print
    assert {"channels", "outcomes", "sla_by_class", "departments", "owners"} <= set(gaps)


def test_nothing_missing_means_no_gap():
    assert structural_gaps(set(), set()) == []


# ── A run ─────────────────────────────────────────────────────────────────────


@pytest.fixture
def gappy(reference_2025, gateway, tmp_path):
    """Channel and department left out of every record; status sent blank everywhere."""
    prompts: list[dict] = []
    create = gateway.create

    def recording(**kwargs):
        prompts.append({"tool": kwargs["tools"][0]["name"], "system": kwargs.get("system") or "",
                        "user": kwargs["messages"][-1]["content"],
                        "fields": set(kwargs["tools"][0]["input_schema"].get("properties", {}))})
        return create(**kwargs)

    gateway.create = recording
    body = _request(reference_2025).model_dump(mode="json", exclude_none=True)
    for record in body["records"]:
        record.pop("channel", None)
        record.pop("department", None)
        record["status"] = None
    bundle, _ = _run(GenerateComplaintsReportRequest.model_validate(body), tmp_path)
    return bundle, prompts


def test_the_gaps_are_in_metrics(gappy):
    bundle, _ = gappy
    gaps = {g["scope"]: g for g in bundle.metrics["DATA_GAPS"]}
    assert gaps["channels"]["code"] == "table_not_supplied"
    assert gaps["departments"]["code"] == "table_not_supplied"
    assert gaps["outcomes"] == {"code": "table_empty", "scope": "outcomes", "columns": ["status"]}


def test_a_note_replaces_each_table_in_both_languages(gappy):
    bundle, _ = gappy
    stats = _section(bundle, "statistics")
    assert _sub(stats, "تحليل قنوات التواصل")["notes"] == [
        "لم يُزوَّد حقل «قناة تقديم الخدمة»؛ وعليه لا يحتوي هذا الجدول على بيانات."]
    channels = _sub(stats, "تحليل قنوات التواصل")
    assert not channels.get("tables") and not channels.get("charts") and not channels.get("content")
    handling = _sub(stats, "تحليل معالجة الشكاوى")
    assert handling["notes"] == ["أُرسل حقل «الحالة» دون أي قيمة مسجّلة؛ وعليه لا يحتوي هذا الجدول على بيانات."]
    english = _sub(_section(bundle, "statistics", Language.EN), "Communication channel analysis")
    assert english["notes"] == ["The 'Channel' column was not supplied, so the table has no rows."]
    notes = bundle.sections["statistics"].data_notes[Language.AR]
    assert any("قناة تقديم الخدمة" in n for n in notes)


def test_the_fields_of_an_emptied_table_are_never_asked_for_and_come_back_empty(gappy):
    bundle, prompts = gappy
    asked = set().union(*(p["fields"] for p in prompts if p["tool"].startswith("write_")))
    for field in ("channel_narrative", "departments_narrative", "handling_outcome_narrative", "rejection_reasons_narrative"):
        assert field not in asked, field
        for lang in (Language.AR, Language.EN):
            assert getattr(bundle.narratives[lang].report, field) == ""


def test_the_narrative_is_told_what_the_report_leaves_out(gappy):
    _, prompts = gappy
    writing = [p for p in prompts if p["tool"] == "write_report_narratives" and '"arabic"' not in p["user"]]
    assert writing and all("OMITTED_TOPICS:" in p["system"] for p in writing)
    context = json.loads(writing[0]["user"][writing[0]["user"].index("{"):])
    topics = context["OMITTED_TOPICS"]["الإحصاءات العامة وخريطة تصنيف الشكاوى"]
    assert {"تحليل قنوات التواصل", "توزيع الشكاوى الواردة حسب الإدارات"} <= set(topics)


def test_a_full_export_has_no_gap_and_no_omitted_topics(reference_2025, gateway, tmp_path):
    prompts: list[str] = []
    create = gateway.create
    gateway.create = lambda **kw: prompts.append(kw.get("system") or "") or create(**kw)
    bundle, _ = _run(_request(reference_2025, english=False), tmp_path)
    assert bundle.metrics["DATA_GAPS"] == []
    assert not any("OMITTED_TOPICS" in p for p in prompts)
