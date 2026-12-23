"""
Arabic names for values recorded in English — the value-names screen's other direction.

The reference tenant records one channel by the system's English acronym, «NCRM». The
Arabic report names a recorded value from the tenant's catalogue (``{"ar": …}``), else
the value's own Arabic half, else the platform's name for a channel it recognises. A
value with none withholds the table (and chart) that prints it from the Arabic report,
the narrative block that describes it is not written, and the Arabic writer sees a
stand-in for its type — never the English. The English report and the dashboard's
outputs are unaffected.
"""
from __future__ import annotations

import json

import pytest

from noveintel_complaints.models import Language, TenantCatalogue

from .fakes import FakeGateway, install
from .test_pipeline import charts_of, _request, _run

CHANNEL = "NCRM"
NOTE_AR = "يظهر هذا الجدول في التقرير الإنجليزي فقط، لعدم توفر أسماء باللغة العربية لبنوده."
ENTITY = {"name_ar": "الجهة المرجعية", "name_en": "Reference Entity", "closing_statement": "رؤية الجهة"}


class Watch(FakeGateway):
    """Records what the Arabic narrative writer is shown."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.writer_saw: list[str] = []

    def _write_report_narratives(self, user, tool, system):
        if '"arabic"' not in user:
            self.writer_saw.append(user)
        return super()._write_report_narratives(user, tool, system)


def _channels(bundle, lang):
    statistics = next(s for s in bundle.report[lang]["sections"] if s.get("key") == "statistics")
    return next(s for s in statistics["subsections"] if s.get("charts") and any(
        c.get("key") == "channel_donut" for c in s["charts"]))


@pytest.fixture(scope="module")
def run(request, tmp_path_factory):
    reference = request.getfixturevalue("reference_2025")
    mp = pytest.MonkeyPatch()
    gateway = install(mp, Watch())
    try:   # the tenant's entity without its value names
        bundle, _ = _run(_request(reference, entity=ENTITY), tmp_path_factory.mktemp("ar_names"))
    finally:
        mp.undo()
    return bundle, gateway


class TestUnnamed:
    def test_the_arabic_report_withholds_the_table_and_its_chart(self, run):
        bundle, _ = run
        channels = _channels(bundle, Language.AR)
        assert channels["tables"] == [{"withheld": True, "note": NOTE_AR}]
        assert all(c.get("withheld") for c in channels["charts"])
        assert CHANNEL not in json.dumps(bundle.report[Language.AR], ensure_ascii=False)

    def test_one_warning_names_the_value(self, run):
        warnings = [w for w in run[0].warnings if w.code == "arabic_tables_withheld"]
        assert len(warnings) == 1 and warnings[0].detail == {"channels": [CHANNEL]}

    def test_the_english_report_and_the_outputs_keep_it(self, run):
        bundle, _ = run
        assert not any(t.get("withheld") for t in _channels(bundle, Language.EN)["tables"])
        donut = next(c for c in charts_of(bundle) if c.key.value == "channel_donut")
        assert CHANNEL in donut.categories_ar

    def test_the_narrative_leaves_the_block_out_and_never_sees_the_english(self, run):
        bundle, gateway = run
        assert bundle.narratives[Language.AR].report.channel_narrative == ""
        assert gateway.writer_saw and all(CHANNEL not in seen for seen in gateway.writer_saw)
        assert any('"قناة"' in seen for seen in gateway.writer_saw)


def test_an_arabic_name_in_the_catalogue_prints(reference_2025, monkeypatch, tmp_path):
    gateway = install(monkeypatch, Watch())
    entity = {**ENTITY, "catalogue": {"channels": {CHANNEL: {"ar": "النظام الوطني لإدارة علاقات المتعاملين"}}}}
    bundle, _ = _run(_request(reference_2025, entity=entity), tmp_path)
    assert not any(w.code == "arabic_tables_withheld" for w in bundle.warnings)
    channels = _channels(bundle, Language.AR)
    rows = json.dumps(channels["tables"], ensure_ascii=False)
    assert "النظام الوطني لإدارة علاقات المتعاملين" in rows and CHANNEL not in rows
    donut = next(c for c in channels["charts"] if c["key"] == "channel_donut")
    assert "النظام الوطني لإدارة علاقات المتعاملين" in donut["categories_ar"] and CHANNEL in donut["categories_en"]
    assert bundle.narratives[Language.AR].report.channel_narrative
    assert TenantCatalogue.model_validate(entity["catalogue"]).lookup() == {}   # no English given
