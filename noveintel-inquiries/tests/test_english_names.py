"""
English names per table — the platform's rule of 2026-11-24, adopted 2026-12-18 in place of
Domain 01's whole-report rule: the engine never translates or transliterates a tenant
name. A name with no English withholds only the table (and chart) that prints it, the
narrative block that describes it is not written in English, and inside free prose the
translator sees a stand-in for its type — never the Arabic. CDA's ``test_english_export``
ideas, on this service.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import pytest

from noveintel_inquiries.engine.localize import Localizer, MARK, unmark, unnamed_in
from noveintel_inquiries.engine.taxonomy import load_taxonomy
from noveintel_inquiries.models import Language, Taxonomy, TenantCatalogue
from noveintel_inquiries.narratives.writer import arabic_fields, with_stand_ins

from .conftest import adpf_taxonomy
from .fakes import FakeGateway, install
from .test_pipeline import charts_of, _request, _run

CHANNEL = "قناة المجلس الخاصة"          # a recorded channel the platform does not recognise
NOTE_EN = "This table appears in the Arabic report only, because English names have not been provided for its entries."
NOTE_AR = "يظهر هذا الجدول في التقرير الإنجليزي فقط"  # the Arabic report's own note: it withholds nothing here
_ARABIC = re.compile(r"[؀-ۿ]")


class Watch(FakeGateway):
    """Records what the translator is shown; the Arabic prose names the channel."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.translator_saw: list[str] = []

    def create(self, **kwargs):
        if kwargs.get("stage") == "translation":
            self.translator_saw.append(kwargs["messages"][-1]["content"])
        return super().create(**kwargs)

    def _write_report_narratives(self, user, tool, system):
        data = super()._write_report_narratives(user, tool, system)
        if '"arabic"' not in user:
            for name in ("executive_summary", "channel_narrative"):
                if isinstance(data.get(name), str):
                    data[name] += f" وتواصل بعضهم عبر {CHANNEL}."
        return data


def _with_channel(adpf_labelled, **overrides):
    request = _request(adpf_labelled, **overrides)
    for record in request.records[:5]:
        record.channel = CHANNEL
    return request


def _parts(path: Path) -> dict[str, str]:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml")}


def _doc(store, bundle, lang: Language) -> dict[str, str]:
    ref = bundle.documents.report[lang]
    return _parts(Path(store.root) / ref.container / ref.key)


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


@pytest.fixture
def run(adpf_labelled, monkeypatch, tmp_path):
    gateway = install(monkeypatch, Watch())
    bundle, store = _run(_with_channel(adpf_labelled), tmp_path)
    return bundle, store, gateway


class TestTheWarning:
    def test_detail_is_family_to_sorted_names(self, run):
        bundle = run[0]
        warning = next(w for w in bundle.warnings if w.code == "english_tables_withheld")
        assert all(isinstance(v, list) and v == sorted(v) for v in warning.detail.values())
        assert warning.detail["channels"] == [CHANNEL]
        assert "catalogue.channels" in warning.message

    def test_emitted_once_and_never_the_whole_report(self, run):
        bundle = run[0]
        assert [w.code for w in bundle.warnings].count("english_tables_withheld") == 1
        assert Language.EN in bundle.documents.report
        assert not any(w.code == "english_export_unavailable" for w in bundle.warnings)


class TestTheDocuments:
    def test_the_note_replaces_the_table_once_and_its_chart_is_not_drawn(self, run):
        bundle, store, _ = run
        en, ar = _doc(store, bundle, Language.EN), _doc(store, bundle, Language.AR)
        body = en["word/document.xml"]
        channels = next(n for n in _nodes(bundle.report[Language.EN]) if n.get("title") == "Channel distribution")
        assert channels["tables"] == [{"withheld": True, "note": NOTE_EN}]
        assert all(c.get("withheld") for c in channels["charts"])
        assert "Channel distribution" in body                       # the heading stays
        # The note once per withheld table; the channel table's header is gone.
        stubs = [t for n in _nodes(bundle.report[Language.EN]) for t in n.get("tables") or [] if t.get("withheld")]
        assert body.count(NOTE_EN) == len(stubs) and len(stubs) >= 1
        en_charts = " ".join(v for k, v in en.items() if k.startswith("word/charts/chart"))
        ar_charts = " ".join(v for k, v in ar.items() if k.startswith("word/charts/chart"))
        assert "Channel mix" not in en_charts and "توزيع القنوات" in ar_charts
        assert CHANNEL not in "".join(en.values())

    def test_the_arabic_is_untouched(self, run):
        bundle, store, _ = run
        ar = _doc(store, bundle, Language.AR)["word/document.xml"]
        assert NOTE_AR not in ar and CHANNEL in ar
        channels = next(n for n in _nodes(bundle.report[Language.AR]) if n.get("title") == "تحليل قنوات التواصل"
                        or (n.get("tables") and any("القناة" in t.get("columns", []) for t in n["tables"])))
        assert not any(t.get("withheld") for t in channels["tables"])

    def test_categories_en_is_null_for_an_unnamed_category(self, run):
        donut = next(c for c in charts_of(run[0]) if c.key.value == "channel_donut")
        named = dict(zip(donut.categories_ar, donut.categories_en))
        assert named[CHANNEL] is None and named["الهاتف"] == "Phone"

    def test_the_english_report_carries_no_arabic_name(self, run):
        text = json.dumps(run[0].report[Language.EN], ensure_ascii=False)
        assert CHANNEL not in text


class TestTheNarrative:
    def test_a_block_describing_the_name_is_not_written_in_english(self, run):
        bundle, _, gateway = run
        assert CHANNEL in bundle.narratives[Language.AR].report.channel_narrative
        assert bundle.narratives[Language.EN].report.channel_narrative == ""
        assert not any("channel_narrative" in json.loads(s.rsplit("\n\n", 1)[-1])["arabic"] for s in gateway.translator_saw)

    def test_free_prose_reaches_the_translator_with_a_stand_in(self, run):
        bundle, _, gateway = run
        assert all(CHANNEL not in seen for seen in gateway.translator_saw)
        summary = [s for s in gateway.translator_saw if '"executive_summary"' in s]
        assert summary and "a channel" in summary[0]
        assert CHANNEL in bundle.narratives[Language.AR].report.executive_summary   # the printed Arabic keeps it
        assert not _ARABIC.search(bundle.narratives[Language.EN].report.executive_summary)


def test_a_catalogue_entry_restores_the_table(adpf_labelled, monkeypatch, tmp_path):
    install(monkeypatch, Watch())
    request = _with_channel(adpf_labelled)
    request.entity.catalogue = TenantCatalogue(channels={f"  {CHANNEL} ": "Council channel"})   # folded match
    bundle, _ = _run(request, tmp_path)
    warning = next((w for w in bundle.warnings if w.code == "english_tables_withheld"), None)
    assert warning is None or "channels" not in warning.detail
    donut = next(c for c in charts_of(bundle) if c.key.value == "channel_donut")
    assert "Council channel" in donut.categories_en
    channels = next(n for n in _nodes(bundle.report[Language.EN]) if n.get("title") == "Channel distribution")
    assert not any(t.get("withheld") for t in channels["tables"])
    assert bundle.narratives[Language.EN].report.channel_narrative


def test_hiding_the_section_does_not_make_the_name_safe_elsewhere(adpf_labelled, monkeypatch, tmp_path):
    """The executive summary names the channel: still a stand-in when Section 01 is hidden."""
    gateway = install(monkeypatch, Watch())
    request = _with_channel(adpf_labelled, options={"include_english": True, "sections": {"statistics": {"show": False}}})
    _run(request, tmp_path)
    assert gateway.translator_saw and all(CHANNEL not in seen for seen in gateway.translator_saw)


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

    def test_arabic_left_is_retried(self, adpf_labelled, monkeypatch, tmp_path):
        gateway = install(monkeypatch, self.Stubborn(fixed_by_retry=True))
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        assert any("executive_summary" in n for n in gateway.notes)
        assert bundle.narratives[Language.EN].report.executive_summary
        assert not _ARABIC.search(bundle.narratives[Language.EN].report.executive_summary)

    def test_a_survivor_is_emptied_and_reported(self, adpf_labelled, monkeypatch, tmp_path):
        install(monkeypatch, self.Stubborn(fixed_by_retry=False))
        bundle, _ = _run(_request(adpf_labelled), tmp_path)
        assert bundle.narratives[Language.EN].report.executive_summary == ""
        warning = next(w for w in bundle.warnings if w.code == "narrative_incomplete" and w.detail["language"] == "en")
        assert warning.detail["language_check"] == ["executive_summary"]
        assert "executive_summary" in warning.detail["fields"]


class TestTheLocalizer:
    @pytest.fixture
    def tax(self):
        return load_taxonomy(Taxonomy.model_validate(adpf_taxonomy()))

    def test_english_comes_only_from_a_source_never_the_arabic(self, tax):
        loc = Localizer("en", tax, [], {}, catalogue=TenantCatalogue(departments={"إدارة  المالية": "Finance"}),
                        recorded={"خدمة": "Service"})
        assert loc.name("إدارة المالية") == "Finance"                  # folded catalogue match
        assert loc.name("Information - معلومات") == "Information"     # bilingual: its own English
        assert loc.name("خدمة") == "Service"                           # the English half recorded beside it
        assert loc.name("Annual Gala") == "Annual Gala"                # no Arabic letter: itself
        assert loc.name("الهاتف") == "Phone"                           # platform vocabulary
        assert loc.name("قسم غير معروف") is None
        assert loc.name(tax.main_names[0]) == tax.en(tax.main_names[0])
        assert Localizer("ar", tax, []).name("قسم غير معروف") == "قسم غير معروف"

    def test_a_blank_catalogue_english_is_ignored(self, tax):
        loc = Localizer("en", tax, [], catalogue=TenantCatalogue(departments={"قسم": "  "}))
        assert loc.name("قسم") is None

    def test_marking_finds_and_restores(self, tax):
        loc = Localizer("en", tax, []).marked()
        context = {"DEPARTMENT": {"labels": [loc.name("قسم"), loc.name("Phone")]}, "X": {loc.name("قسم ب"): 1}}
        assert unnamed_in(context["DEPARTMENT"]) == {"قسم"} and unnamed_in(context["X"]) == {"قسم ب"}
        assert unmark(context) == {"DEPARTMENT": {"labels": ["قسم", "Phone"]}, "X": {"قسم ب": 1}}
        assert MARK not in json.dumps(unmark(context), ensure_ascii=False)

    def test_stand_ins_replace_whole_names_only(self):
        text = {"a": "زاد عدد حالات قسم المالية، ولقسم المالية النصيب الأكبر؛ قسم الماليةالجديد", "bundle_ref": "قسم المالية"}
        out = with_stand_ins(text, {"قسم المالية": "a department"})
        assert out["a"].count("a department") == 2 and "الماليةالجديد" in out["a"]
        assert out["bundle_ref"] == "قسم المالية"

    def test_arabic_fields_skip_lookup_keys(self):
        data = {"x": "fine", "y": ["ok", "نص"], "z": [{"bundle": "حزمة", "narrative": "fine"}]}
        assert arabic_fields(data, ["x", "y", "z"]) == ["y"]
