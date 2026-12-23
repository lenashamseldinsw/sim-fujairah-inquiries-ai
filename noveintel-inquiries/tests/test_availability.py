"""
Which inputs a run needs, and what the report does without an optional column — the
CDA domain's method: the key is the column, the value is the cell. A column no record
carries is *not supplied*; one sent blank on every record is *empty*. Either way the
table that stands on it prints a fixed note in its place, the paragraph that would
describe it is never asked for, and the output is absent with the reason.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import pytest

from noveintel_inquiries.engine import gaps
from noveintel_inquiries.engine.gaps import GapCode, structural_gaps
from noveintel_inquiries.exceptions import MissingInputs
from noveintel_inquiries.models import GenerateInquiriesReportRequest, Language
from noveintel_inquiries.models.columns import REQUIRED_COLUMNS
from noveintel_inquiries.pipeline import validate_records

from .fakes import FakeGateway, install
from .test_pipeline import _records, _request, _run

GAP_FIELDS = ("channel_narrative", "recorded_vs_true_narrative", "timeliness_narrative", "timeliness_by_bundle_narrative")


@dataclass
class Recording(FakeGateway):
    """The fake gateway, keeping each call's prompts and tool schema."""

    prompts: list[dict] = field(default_factory=list)

    def create(self, **kw):
        self.prompts.append({"tool": kw["tools"][0]["name"], "system": kw.get("system") or "",
                             "user": kw["messages"][-1]["content"], "fields": set(kw["tools"][0]["input_schema"]["properties"])})
        return super().create(**kw)


def _without(rows: list[dict], *absent: str, empty: tuple[str, ...] = ()) -> list[dict]:
    """The records with some columns left out of every record and some sent blank."""
    out = []
    for row in rows:
        row = {k: v for k, v in row.items() if k not in absent}
        row.update({c: None for c in empty})
        out.append(row)
    return out


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    """A full run, and one with the channel and the service tag not supplied and both SLA
    columns sent empty."""
    adpf = request.getfixturevalue("adpf_labelled")
    out = {}
    for name, records in (("full", None),
                          ("gaps", _without(_records(adpf), "channel", "crm_service", empty=("sla_status", "status")))):
        mp = pytest.MonkeyPatch()
        gateway = install(mp, Recording())
        try:
            req = _request(adpf, **({"records": records} if records else {}))
            bundle, store = _run(req, tmp_path_factory.mktemp(name))
        finally:
            mp.undo()
        out[name] = (bundle, gateway)
    return out


# ── The engine ─────────────────────────────────────────────────────────────────


class TestGaps:
    def test_a_table_has_a_gap_only_when_every_column_it_reads_is_missing(self):
        assert structural_gaps(set(), set()) == []
        assert [g.scope for g in structural_gaps({"sla_status"}, set())] == []   # the status still serves
        found = {g.scope: g.code for g in structural_gaps({"channel", "sla_status", "status"}, set())}
        assert found["channels"] is GapCode.TABLE_NOT_SUPPLIED and found["timeliness"] is GapCode.TABLE_NOT_SUPPLIED

    def test_not_supplied_only_when_every_column_is_absent_else_empty(self):
        found = {g.scope: g for g in structural_gaps({"sla_status"}, {"status", "channel"})}
        assert found["timeliness"].code is GapCode.TABLE_EMPTY
        assert found["timeliness"].columns == ("sla_status", "status")
        assert found["channels"].code is GapCode.TABLE_EMPTY

    def test_a_section_with_a_core_table_is_never_reported_empty(self):
        every = set(gaps.TABLE_DEPENDENCIES["channels"] + gaps.TABLE_DEPENDENCIES["timeliness"] + ("crm_service",))
        scopes = {g.scope for g in structural_gaps(every, set())}
        assert "statistics" not in scopes and {"channels", "timeliness", "recorded_vs_true"} <= scopes

    def test_a_section_all_of_whose_tables_have_one_kind_of_gap_is_reported_once(self, monkeypatch):
        monkeypatch.setattr(gaps, "SECTION_TABLES", {"statistics": ("channels", "recorded_vs_true")})
        found = structural_gaps({"channel", "crm_service"}, set())
        assert [(g.scope, g.code) for g in found] == [("statistics", GapCode.SECTION_NOT_SUPPLIED)]
        assert found[0].columns == ("channel", "crm_service")
        mixed = {g.scope: g.code for g in structural_gaps({"channel"}, {"crm_service"})}
        assert mixed == {"channels": GapCode.TABLE_NOT_SUPPLIED, "recorded_vs_true": GapCode.TABLE_EMPTY}


# ── What is required ───────────────────────────────────────────────────────────


class TestRequired:
    def test_only_what_classification_cannot_run_without(self):
        assert {c.name for c in REQUIRED_COLUMNS} == {"case_id", "description", "resolution_text", "opened_datetime"}

    def test_a_run_without_the_recorded_type_is_accepted_with_every_case_in_scope(self, adpf_labelled):
        rows = _without(_records(adpf_labelled), "case_type")
        result = validate_records(_request(adpf_labelled, records=rows))
        assert result["total_cases"] == len(rows)

    @pytest.mark.parametrize("column", ["description", "opened_datetime"])
    def test_a_required_column_is_still_refused(self, adpf_labelled, column):
        with pytest.raises(MissingInputs) as refused:
            validate_records(_request(adpf_labelled, records=_without(_records(adpf_labelled), column)))
        assert column in str(refused.value)


# ── The report ─────────────────────────────────────────────────────────────────


def _notes(report: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}

    def walk(node):
        if node.get("notes"):
            out.setdefault(node.get("title", ""), []).extend(node["notes"])
        for sub in node.get("subsections") or []:
            walk(sub)

    for section in report["sections"]:
        walk(section)
    return out


class TestTheRun:
    def test_a_full_run_has_no_gap_and_no_omission_rule(self, runs):
        bundle, gateway = runs["full"]
        assert bundle.metrics["DATA_GAPS"] == []
        assert not any("OMITTED_TOPICS" in p["system"] or "OMITTED_TOPICS" in p["user"] for p in gateway.prompts)

    def test_each_gap_is_in_the_metrics(self, runs):
        found = {g["scope"]: g["code"] for g in runs["gaps"][0].metrics["DATA_GAPS"]}
        assert found == {"channels": "table_not_supplied", "recorded_vs_true": "table_not_supplied",
                         "timeliness": "table_empty", "near_over_by_service": "table_empty",
                         "near_over_by_bundle": "table_empty"}

    def test_the_note_replaces_the_table_in_both_languages(self, runs):
        bundle = runs["gaps"][0]
        ar, en = _notes(bundle.report[Language.AR]), _notes(bundle.report[Language.EN])
        assert ar["توزيع القنوات"] == ["لم يُزوَّد حقل «قناة تقديم الخدمة»؛ وعليه لا يحتوي هذا الجدول على بيانات."]
        assert any("was not supplied, so the table has no rows" in n for notes in en.values() for n in notes)
        assert any("supplied but hold no values" in n for notes in en.values() for n in notes)
        statistics = bundle.sections["statistics"]
        assert "channels" not in statistics.tables and "timeliness" not in statistics.tables
        assert any("قناة تقديم الخدمة" in n for n in statistics.data_notes[Language.AR])

    def test_the_paragraph_over_a_missing_table_is_never_asked_for_and_comes_back_empty(self, runs):
        bundle, gateway = runs["gaps"]
        asked = set().union(*(p["fields"] for p in gateway.prompts if p["tool"] == "write_report_narratives"))
        assert not asked & set(GAP_FIELDS)
        for lang in (Language.AR, Language.EN):
            assert all(getattr(bundle.narratives[lang].report, f) == "" for f in GAP_FIELDS)

    def test_the_writer_is_told_what_the_report_leaves_out(self, runs):
        gateway = runs["gaps"][1]
        writing = [p for p in gateway.prompts if p["tool"] == "write_report_narratives" and "OMITTED_TOPICS" in p["user"]]
        assert writing and all("OMITTED_TOPICS:" in p["system"] for p in writing)
        omitted = json.loads(writing[0]["user"][writing[0]["user"].index("{"):])["OMITTED_TOPICS"]
        assert omitted["الإحصاءات العامة ولوحة المؤشرات"] == ["توزيع القنوات", "التصنيف المسجل في النظام مقابل الموضوع الحقيقي",
                                                              "الالتزام بزمن الاستجابة"]

    def test_an_absent_column_and_an_empty_one_are_told_apart_in_outputs(self, runs):
        outputs = runs["gaps"][0].outputs
        assert (outputs["channel_donut"].absence_reason, outputs["channel_donut"].data_notes) == ("not_supplied", ["table_not_supplied"])
        assert (outputs["timeliness_donut"].absence_reason, outputs["timeliness_donut"].data_notes) == ("no_data", ["table_empty"])
        assert outputs["within_deadline_pct"].status == "absent"


def test_the_request_model_still_reads_a_record_without_optional_keys(record_dicts, entity):
    from .conftest import SETTINGS, adpf_taxonomy

    rows = [{k: r[k] for k in ("case_id", "description", "resolution_text", "opened_datetime")} for r in record_dicts]
    GenerateInquiriesReportRequest.model_validate({"records": rows, "settings": dict(SETTINGS),
                                                   "reference_lists": {"taxonomy": adpf_taxonomy()},
                                                   "entity": entity.model_dump(exclude_none=True)})
