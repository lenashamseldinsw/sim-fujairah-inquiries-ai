"""
Arabic names for values recorded in English — the value-names screen's other direction.

TAMM exports English channel values, so the Arabic report needs an Arabic name for each.
It comes from the tenant's catalogue (``{"ar": …}``), else the value's own Arabic half,
else the platform's name for a channel it recognises. A value with none withholds the
table (and chart) that prints it from the Arabic report, the narrative block that
describes it is not written, and the Arabic writer sees a stand-in for its type — never
the English. The English report and the dashboard's outputs are unaffected.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from noveintel_inquiries.engine.localize import Localizer
from noveintel_inquiries.engine.taxonomy import load_taxonomy
from noveintel_inquiries.models import Language, ReviseSectionRequest, Taxonomy, TenantCatalogue
from noveintel_inquiries.pipeline import revise_section
from noveintel_inquiries.storage import LocalDirectoryStore

from .conftest import adpf_taxonomy
from .fakes import FakeGateway, install
from .test_pipeline import charts_of, _request, _run

CHANNEL = "Council Line"          # recorded in English; the platform does not recognise it
NOTE_AR = "يظهر هذا الجدول في التقرير الإنجليزي فقط، لعدم توفر أسماء باللغة العربية لبنوده."


class Watch(FakeGateway):
    """Records what the Arabic narrative writer is shown."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.writer_saw: list[str] = []

    def _write_report_narratives(self, user, tool, system):
        if '"arabic"' not in user:
            self.writer_saw.append(user)
        return super()._write_report_narratives(user, tool, system)


def _with_channel(adpf_labelled, catalogue: dict | None = None):
    request = _request(adpf_labelled)
    for record in request.records[:5]:
        record.channel = CHANNEL
    if catalogue is not None:
        request.entity.catalogue = TenantCatalogue(**catalogue)
    return request


def _nodes(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _nodes(value)
    elif isinstance(node, list):
        for item in node:
            yield from _nodes(item)


def _channels(report: dict) -> dict:
    return next(n for n in _nodes(report) if n.get("tables") and any(
        t.get("withheld") or any(c in ("القناة", "Channel") for c in t.get("columns", [])) for t in n["tables"]))


@pytest.fixture(scope="module")
def run(request, tmp_path_factory):
    adpf = request.getfixturevalue("adpf_labelled")
    mp = pytest.MonkeyPatch()
    gateway = install(mp, Watch())
    try:
        bundle, store = _run(_with_channel(adpf), tmp_path_factory.mktemp("ar_names"))
    finally:
        mp.undo()
    return bundle, gateway


class TestTheCatalogue:
    def test_a_string_is_the_english_name_and_an_object_carries_either(self):
        cat = TenantCatalogue(channels={"قناة خاصة": "Private line", "Mail": {"ar": "البريد الورقي"}},
                              departments={"إدارة": {"en": "Admin", "ar": "الإدارة العامة"}})
        assert cat.lookup() == {"قناة خاصة": "Private line", "إدارة": "Admin"}
        assert cat.lookup("ar") == {"mail": "البريد الورقي", "إدارة": "الإدارة العامة"}

    def test_an_unknown_key_in_an_entry_is_refused(self):
        with pytest.raises(ValueError):
            TenantCatalogue(channels={"Mail": {"arabic": "البريد"}})


class TestTheLocalizer:
    def _loc(self, **catalogue):
        tax = load_taxonomy(Taxonomy.model_validate(adpf_taxonomy()))
        return Localizer("ar", tax, [], {}, catalogue=TenantCatalogue(**catalogue) if catalogue else None)

    def test_the_tenants_name_comes_before_the_platforms(self):
        loc = self._loc(channels={" live chat ": {"ar": "الدردشة المباشرة"}})
        assert loc.name("Live Chat") == "الدردشة المباشرة"
        assert self._loc().name("Live Chat") == "الدردشة الحية"

    def test_a_value_in_english_with_no_arabic_name_is_unnamed(self):
        loc = self._loc()
        assert loc.unnamed(CHANNEL) and loc.name(CHANNEL) == CHANNEL   # printed elsewhere as before
        assert not loc.unnamed("Information - معلومات") and loc.name("Information - معلومات") == "معلومات"
        assert not loc.unnamed("Phone") and not loc.unnamed("قناة") and not loc.unnamed("2026-04")


class TestTheArabicReport:
    def test_the_note_replaces_the_table_and_its_charts(self, run):
        bundle, _ = run
        channels = _channels(bundle.report[Language.AR])
        assert channels["tables"] == [{"withheld": True, "note": NOTE_AR}]
        assert all(c.get("withheld") for c in channels["charts"])
        assert CHANNEL not in json.dumps(bundle.report[Language.AR], ensure_ascii=False)

    def test_one_warning_names_the_value(self, run):
        bundle, _ = run
        warnings = [w for w in bundle.warnings if w.code == "arabic_tables_withheld"]
        assert len(warnings) == 1 and warnings[0].detail == {"channels": [CHANNEL]}
        assert "catalogue.channels" in warnings[0].message

    def test_the_english_report_and_the_outputs_keep_it(self, run):
        bundle, _ = run
        channels = _channels(bundle.report[Language.EN])
        assert not any(t.get("withheld") for t in channels["tables"])
        donut = next(c for c in charts_of(bundle) if c.key.value == "channel_donut")
        assert CHANNEL in donut.categories_ar and CHANNEL in donut.categories_en


class TestTheArabicNarrative:
    def test_the_block_describing_it_is_not_written(self, run):
        bundle, _ = run
        assert bundle.narratives[Language.AR].report.channel_narrative == ""
        assert bundle.narratives[Language.EN].report.channel_narrative == ""
        assert bundle.narratives[Language.AR].report.executive_summary

    def test_the_writer_sees_a_stand_in_never_the_english(self, run):
        _, gateway = run
        assert gateway.writer_saw and all(CHANNEL not in seen for seen in gateway.writer_saw)
        assert any('"قناة"' in seen for seen in gateway.writer_saw)


def test_an_arabic_name_in_the_catalogue_restores_the_table(adpf_labelled, monkeypatch, tmp_path):
    gateway = install(monkeypatch, Watch())
    request = _with_channel(adpf_labelled, {"channels": {CHANNEL: {"ar": "خط المجلس"},
                                                         "Live Chat": {"ar": "الدردشة المباشرة"}}})
    bundle, _ = _run(request, tmp_path)
    assert not any(w.code == "arabic_tables_withheld" for w in bundle.warnings)
    channels = json.dumps(_channels(bundle.report[Language.AR]), ensure_ascii=False)
    assert "خط المجلس" in channels and "الدردشة المباشرة" in channels and "الدردشة الحية" not in channels
    assert bundle.narratives[Language.AR].report.channel_narrative
    assert any("خط المجلس" in seen for seen in gateway.writer_saw)
    donut = next(c for c in charts_of(bundle) if c.key.value == "channel_donut")
    assert "خط المجلس" in donut.categories_ar


def test_a_rebuild_withholds_the_same_and_reproduces_the_report(adpf_labelled, monkeypatch, tmp_path):
    install(monkeypatch, Watch())
    request = _with_channel(adpf_labelled)
    bundle, _ = _run(request, tmp_path / "run")
    wire = json.loads(bundle.model_dump_json())
    body = {k: wire[k] for k in ("period", "metrics", "narratives", "revision_basis")}
    body.update(json.loads(request.model_dump_json(include={"reference_lists", "options", "entity"})),
                section="statistics")
    store = LocalDirectoryStore(tmp_path / "rebuild")
    out = asyncio.run(revise_section(ReviseSectionRequest.model_validate(body), store=store))
    ref = out.documents.report_data[Language.AR]
    data = json.loads((tmp_path / "rebuild" / ref.container / ref.key).read_text(encoding="utf-8"))
    assert data == {k: v for k, v in wire["report"]["ar"].items() if k != "branding"}
    assert [w.detail for w in out.warnings if w.code == "arabic_tables_withheld"] == [{"channels": [CHANNEL]}]
