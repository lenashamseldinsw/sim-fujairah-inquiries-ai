"""
FAQ detection (O17, the transformation plan's 6.1): grouping, phrasing, the optional
published marking, and the labels the counts are read from.

The BO ruling (C-18): six FAQs ranked by volume, questions only; a tenant catalogue
marks each published / not published, and without one that column is omitted. The
model only labels — a verdict per question group, a question for the largest — and a
FAQ's frequency is the number of cases carrying its id. No test needs the network:
``fakes.fake_embed`` hashes character trigrams.
"""
from __future__ import annotations

import numpy as np

from noveintel_complaints.analysis.faqs import detect_faqs, faq_entries, group_units
from noveintel_complaints.analysis.prompts import FAQ_JUDGE_TOOL, FAQ_MERGE_TOOL
from noveintel_complaints.engine.parse import Case
from noveintel_complaints.models import TenantSettings
from noveintel_complaints.models.reference import FaqEntry

from .fakes import FakeGateway, install

FOLLOW = "قدمت بلاغاً قبل أسبوعين ولم يتم التواصل معي بخصوصه"
FOLLOW_2 = "قدمت بلاغاً قبل أسبوعين ولم يتم التواصل معي بخصوصه حتى الآن"
VISIT = "طلب زيارة نزيل في المنشأة يظهر خطأ في التطبيق"
FINE = "مخالفة مرورية سجلت على مركبتي بالخطأ"
TRANSFER = "تحويل مبلغ للنزيل معلق في التطبيق"
CATALOGUE = [FaqEntry(question_ar="كيف أتابع بلاغاً قدمته سابقاً؟", answer_ar="عبر التطبيق الذكي برقم البلاغ.")]


def _case(n: int, text: str, category: str = "شكاوى أمنية وجنائية", kind: str = "complaint") -> Case:
    return Case(case_id=f"c{n:03d}", description=text, contact_type=kind, category=category)


def _cases() -> list[Case]:
    rows = [FOLLOW] * 6 + [FOLLOW_2] * 3 + [VISIT] * 5 + [FINE] * 4 + ["سؤال نادر جداً لا يشبه غيره"] + [TRANSFER] * 7
    cases = [_case(i, text) for i, text in enumerate(rows)]
    cases += [_case(100 + i, "كيف أستعلم عن المخالفات؟", kind="inquiry") for i in range(8)]  # mis-routed
    return cases


def _run(cases, *, gateway: FakeGateway, catalogue=None, **settings):
    return detect_faqs(cases, settings=TenantSettings(**settings), catalogue=catalogue, entity="Reference Entity",
                       vocabulary={"ar": {}, "en": {}})


class TestQuestionsOnly:
    def test_no_tool_asks_for_an_answer(self):
        def keys(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    yield k
                    yield from keys(v)
            elif isinstance(node, list):
                for v in node:
                    yield from keys(v)

        for tool in (FAQ_JUDGE_TOOL, FAQ_MERGE_TOOL):
            assert not any("answer" in k for k in keys(tool["input_schema"]))

    def test_the_judge_has_two_verdicts(self):
        statuses = FAQ_JUDGE_TOOL["input_schema"]["properties"]["groups"]["items"]["properties"]["status"]["enum"]
        assert statuses == ["published", "not_published"]


class TestDetection:
    def test_frequency_is_the_count_of_cases_carrying_the_id(self, monkeypatch):
        gateway = install(monkeypatch)
        cases = _cases()
        result = _run(cases, gateway=gateway)
        assert result.priority
        for faq in result.priority:
            assert faq["frequency"] == sum(1 for c in cases if c.faq_id == faq["id"])
        frequencies = [q["frequency"] for q in result.priority]
        assert frequencies == sorted(frequencies, reverse=True)

    def test_mis_routed_contacts_are_never_a_faq(self, monkeypatch):
        gateway = install(monkeypatch)
        cases = _cases()
        _run(cases, gateway=gateway)
        assert not any(c.faq_id for c in cases if c.contact_type == "inquiry")

    def test_six_by_design(self, monkeypatch):
        gateway = install(monkeypatch)
        rows = ["تأخر إصدار شهادة حسن السيرة والسلوك", "خطأ في منصة حجز الزيارات", "مخالفة رادار على لوحة غير صحيحة",
                "إغلاق البلاغ دون إبلاغي بالنتيجة", "رفض التصريح دون توضيح السبب", "عدم وصول رخصة القيادة بالبريد",
                "سوء تعامل في مركز الشرطة", "حجز المركبة دون مخالفة واضحة", "تأخر الرد على الاتصال الهاتفي",
                "تكرار الرسائل النصية الخاطئة"]
        cases = [_case(i * 10 + k, rows[i]) for i in range(10) for k in range(4)]
        result = _run(cases, gateway=gateway)
        assert len(result.priority) == 6

    def test_without_a_catalogue_nothing_is_marked(self, monkeypatch):
        gateway = install(monkeypatch)
        cases = _cases()
        result = _run(cases, gateway=gateway)
        assert all(q["published"] is None for q in result.priority)
        assert all(c.faq_status is None for c in cases)
        assert all(not g["candidates"] for p in gateway.faq_payloads for g in p["groups"])

    def test_with_a_catalogue_each_faq_is_marked(self, monkeypatch):
        gateway = install(monkeypatch)
        cases = _cases()
        result = _run(cases, gateway=gateway, catalogue=CATALOGUE)
        assert {q["published"] for q in result.priority} <= {"published", "not_published"}
        follow = next(q for q in result.priority if q["question_ar"])
        assert all(c.faq_status == follow["published"] for c in cases if c.faq_id == follow["id"])

    def test_the_smallest_groups_are_not_faqs(self, monkeypatch):
        gateway = install(monkeypatch)
        cases = _cases()
        _run(cases, gateway=gateway, faq_min_cases=4)
        lonely = next(c for c in cases if "نادر" in c.description)
        assert lonely.faq_id is None


class TestEntries:
    def test_only_the_catalogue_counts_as_published(self):
        entries = faq_entries([FaqEntry(question_ar="س؟", answer_ar="ج", category="فئة")])
        assert entries == [{"question_ar": "س؟", "question_en": "", "answer": "ج", "category": "فئة", "source": "catalogue"}]
        assert faq_entries(None) == []


class TestGrouping:
    def test_leader_grouping(self):
        vectors = np.array([[1.0, 0.0], [0.99, 0.141], [0.0, 1.0]], dtype=np.float32)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        assert group_units(vectors, 0.9) == [[0, 1], [2]]
