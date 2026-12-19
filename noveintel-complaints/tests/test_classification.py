"""
Layer 2 — the classifier: the decision tree, routing, frozen labels, provenance, the
root-cause rules and umbrella discovery. Model calls go to the fake gateway.
"""
from __future__ import annotations

import pytest

from noveintel_complaints.models import ComplaintRecord, ComplaintTaxonomy, TenantSettings
from noveintel_complaints.classification.classify import classify_cases, group_umbrellas
from noveintel_complaints.classification.rootcause import check_root_cause
from noveintel_complaints.classification.rules import classify_by_rules
from noveintel_complaints.engine.compute import Umbrella
from noveintel_complaints.engine.parse import parse_records
from noveintel_complaints.engine.taxonomy import load_taxonomy

from .sample_lists import fujairah_categories

TAX = load_taxonomy(ComplaintTaxonomy.model_validate(fujairah_categories()))
SECURITY, TRAFFIC, JURISDICTION, CERTIFICATES, NO_SERVICE, DUPLICATE = TAX.names
TRAFFIC_TEXT = ("أعترض على مخالفة مرورية سُجّلت على مركبتي بالخطأ",
                "بعد التدقيق على المخالفات المرورية تبين أن المخالفة صحيحة على المركبة")


def _cases(rows, **settings):
    s = TenantSettings(**settings)
    return parse_records([ComplaintRecord.model_validate({"case_type": "شكاوى", **r}) for r in rows], s).cases, s


class TestRules:
    """The four-level decision tree (the contact type) and the category signals."""

    @pytest.mark.parametrize("description,expected", [
        ("أشتكي من تأخر الرد على بلاغي وعدم التواصل معي", "complaint"),
        ("أبلغ عن سرقة هاتفي", "complaint"),            # a formal report → complaint (test 1)
        ("التطبيق لا يعمل وتظهر رسالة خطأ", "incident"),
        ("شكراً لكم على سرعة الإنجاز وخدمة رائعة", "compliment"),
        ("أقترح إضافة خاصية تتبع الطلب", "suggestion"),
        ("كيف يمكنني الاستعلام عن المخالفات؟", "inquiry"),
        ("أرجو إصدار شهادة لمن يهمه الأمر", "service_request"),
    ])
    def test_the_decision_tree(self, description, expected):
        case = _cases([{"case_id": "1", "description": description, "resolution_text": "تم"}])[0][0]
        assert classify_by_rules(case, TAX).contact_type == expected

    def test_unreadable_text_stays_a_complaint_at_low_confidence(self):
        case = _cases([{"case_id": "1", "description": "مرحبا", "resolution_text": "تم"}])[0][0]
        result = classify_by_rules(case, TAX)
        assert result.contact_type == "complaint" and result.type_confidence < 0.75

    def test_signals_choose_the_category(self):
        case = _cases([{"case_id": "1", "description": TRAFFIC_TEXT[0], "resolution_text": TRAFFIC_TEXT[1]}])[0][0]
        result = classify_by_rules(case, TAX)
        assert result.category == TRAFFIC and result.confidence >= 0.75

    def test_no_signal_falls_to_the_catch_all_with_low_confidence(self):
        case = _cases([{"case_id": "1", "description": "مرحبا", "resolution_text": "تم"}])[0][0]
        result = classify_by_rules(case, TAX)
        assert result.category == NO_SERVICE and result.confidence < 0.5

    def test_a_hint_naming_a_category_settles_it(self):
        case = _cases([{"case_id": "1", "sub_classification_hint": "Certificates and permits complaints",
                        "description": "x", "resolution_text": "y"}])[0][0]
        assert classify_by_rules(case, TAX).category == CERTIFICATES


class TestRootCauseRules:
    def test_a_good_cause_passes(self):
        check = check_root_cause("تأخر الرد على بلاغ سابق دون إشعار المتعامل بحالته", category=SECURITY, tax=TAX)
        assert check.violation is None

    def test_case_specifics_are_struck_out(self):
        check = check_root_cause("متابعة شكوى سابقة بخصوص تأخر الرد على البلاغ 2025256919 المقدم سابقاً", category=SECURITY, tax=TAX)
        assert check.fixed and "2025256919" not in check.text

    @pytest.mark.parametrize("text,rule", [("متابعة", "Rule 1"), ("متابعة شكوى سابقة", "Rule 1"), ("التأخر " * 16, "Rule 1")])
    def test_breaches_are_named(self, text, rule):
        check = check_root_cause(text, category=SECURITY, tax=TAX)
        assert check.violation and check.violation.startswith(rule)

    def test_a_cause_naming_another_category_breaks_the_category_rule(self):
        check = check_root_cause("تأخر معالجة شكاوى شهادات وتصاريح المتعاملين دون توضيح", category=SECURITY, tax=TAX)
        assert check.violation and check.violation.startswith("Rule 3")


class TestRouting:
    def test_rules_below_the_model_threshold_go_to_the_model_and_provenance_is_set_by_the_pipeline(self, gateway):
        cases, s = _cases([
            {"case_id": "rule", "description": TRAFFIC_TEXT[0], "resolution_text": TRAFFIC_TEXT[1]},
            {"case_id": "model", "description": "مرحبا", "resolution_text": "تم"},
        ])
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        by_id = {c.case_id: c for c in cases}
        assert by_id["rule"].provenance == "auto"  # «آلي - موثوق»: settled by the keywords
        assert by_id["model"].provenance == "llm"
        # Both reach the model once: the settled one only for its subject, its labels fixed.
        assert result.routed_to_model == 2
        assert by_id["rule"].category == TRAFFIC and by_id["rule"].subject

    def test_below_the_review_threshold_goes_to_the_deep_review(self, gateway):
        cases, s = _cases([{"case_id": "1", "description": "review-me مرحبا", "resolution_text": "تم"}])
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        case = cases[0]
        assert case.deep_reviewed and case.provenance == "deep_review"
        assert case.confidence == 0.92 and not case.low_confidence
        assert result.deep_reviewed == 1 and result.low_confidence == 0
        assert gateway.calls == ["classify_cases", "classify_cases"]

    def test_the_deep_review_uses_the_reasoning_tier_and_its_own_stage(self, monkeypatch):
        from .fakes import FakeGateway, install

        seen = []

        class Watch(FakeGateway):
            def create(self, **kwargs):
                seen.append((kwargs.get("model"), kwargs.get("stage"), "Deep review" in (kwargs.get("system") or ""),
                             kwargs.get("reasoning_effort")))
                return super().create(**kwargs)

        install(monkeypatch, Watch())
        cases, s = _cases([{"case_id": "1", "description": "review-me مرحبا", "resolution_text": "تم"}])
        classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        from noveintel_complaints.core42 import DEEP_MODEL, FAST_MODEL

        assert seen[0] == (FAST_MODEL, "classification", False, None)  # the first pass does not reason
        assert seen[-1] == (DEEP_MODEL, "deep_review", True, "low")

    def test_still_low_after_the_deep_review_is_flagged_not_queued(self, gateway):
        cases, s = _cases([{"case_id": "1", "description": "still-low مرحبا", "resolution_text": "تم"}])
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert cases[0].deep_reviewed and cases[0].low_confidence
        assert cases[0].category  # counted with its best labels
        assert result.low_confidence == 1

    def test_raising_the_review_threshold_routes_more_to_the_deep_review_without_code(self, gateway):
        cases, s = _cases([{"case_id": "1", "description": "مرحبا", "resolution_text": "تم"}], llm_threshold=0.9, review_threshold=0.9)
        classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert cases[0].deep_reviewed  # first-pass confidence 0.88 < review threshold 0.9
        assert not cases[0].low_confidence  # the deep review answered 0.92

    def test_a_failed_model_keeps_rule_labels_and_flags_low_confidence(self, monkeypatch):
        from .fakes import FakeGateway, install

        install(monkeypatch, FakeGateway(fail_tools={"classify_cases"}))
        cases, s = _cases([{"case_id": "1", "description": "مرحبا", "resolution_text": "تم"}])
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert cases[0].low_confidence and cases[0].provenance == "auto" and cases[0].category
        assert not cases[0].deep_reviewed
        assert result.model_unavailable == 1

    def test_duplicates_are_classified_once_and_copied(self, gateway):
        text = "قدمت بلاغاً قبل شهر ولم يتم التواصل معي"
        cases, s = _cases([
            {"case_id": "a", "description": text, "resolution_text": "تم"},
            {"case_id": "b", "description": text, "resolution_text": "تم"},
            {"case_id": "c", "description": "  " + text + " ", "resolution_text": "تم"},
        ])
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        by_id = {c.case_id: c for c in cases}
        assert result.duplicates_reused == 2 and result.routed_to_model == 1
        for copy in ("b", "c"):
            assert by_id[copy].duplicate_of == "a" and by_id[copy].provenance == "auto"
            assert by_id[copy].category == by_id["a"].category
            assert by_id[copy].contact_type == by_id["a"].contact_type

    def test_short_descriptions_are_not_treated_as_duplicates(self, gateway):
        cases, s = _cases([{"case_id": str(i), "description": "مرحبا", "resolution_text": "تم"} for i in range(2)])
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert result.duplicates_reused == 0 and result.routed_to_model == 2

    def test_frozen_labels_are_never_overwritten(self, gateway):
        cases, s = _cases([{
            "case_id": "1", "description": "مرحبا", "resolution_text": "تم",
            "نوع الشكوى": "شكاوى مكررة (مرفوضة)", "label_contact_type": "بلاغ", "label_provenance": "يدوي - مُراجع",
        }])
        classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        case = cases[0]
        assert (case.category, case.contact_type, case.provenance) == (DUPLICATE, "incident", "deep_review")
        assert not case.low_confidence
        # Asked only for the subject the journey and FAQ grouping read; the labels stand.
        assert gateway.calls == ["classify_cases"] and case.subject

    def test_a_frozen_category_without_contact_type_only_fills_the_type(self, gateway):
        """The reference fixtures: the delivered workbook carries the category only."""
        cases, s = _cases([{"case_id": "1", "description": "misrouted سؤال عن المخالفات", "resolution_text": "تم",
                            "label_category": "شكاوى على الخدمات المرورية"}])
        classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert cases[0].category == TRAFFIC and cases[0].contact_type == "inquiry" and cases[0].misrouted

    def test_an_unknown_frozen_category_is_kept_and_counted(self, gateway):
        cases, s = _cases([{"case_id": "1", "description": "x", "resolution_text": "y", "label_category": "فئة قديمة",
                            "label_contact_type": "شكوى"}])
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert cases[0].category == "فئة قديمة" and result.frozen.unknown_category == 1


class TestRootCausesAndUmbrellas:
    def test_root_cause_extraction_writes_a_cause_per_case_and_discovers_an_umbrella(self, gateway):
        cases, s = _cases([{"case_id": str(i), "description": "مرحبا", "resolution_text": "تم"} for i in range(3)],
                          root_cause_extraction=True)
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert all(c.root_cause for c in cases)
        assert result.umbrellas == []  # discovery is its own step, run beside the analysis
        group_umbrellas(cases, result, TAX, s)
        assert len(result.umbrellas) == 1 and result.umbrellas[0].new
        assert {c.bundle for c in cases} == {result.umbrellas[0].id}

    def test_carried_umbrellas_are_reused_and_kept_at_zero(self, gateway):
        carried = [Umbrella(id="u5", name_ar="مواعيد الصرف", name_en="Payment dates", carried=True),
                   Umbrella(id="u9", name_ar="حزمة بلا حالات", name_en="Empty", carried=True)]
        cases, s = _cases([{"case_id": "1", "description": "مرحبا", "resolution_text": "تم"}], root_cause_extraction=True)
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=carried)
        group_umbrellas(cases, result, TAX, s)
        assert [u.id for u in result.umbrellas] == ["u5", "u9"]
        assert not any(u.new for u in result.umbrellas)
        assert cases[0].bundle == "u5"

    def test_umbrella_chunks_go_one_at_a_time_after_the_defining_one(self, monkeypatch):
        import threading
        import time
        from types import SimpleNamespace

        from noveintel_complaints.classification import umbrellas
        from noveintel_complaints.classification.labels import UmbrellaRegistry
        from noveintel_complaints.core42 import CHAT_MODEL, LIGHT_MODEL

        from .fakes import FakeGateway, install

        class Tiers(FakeGateway):
            models: list = []
            in_flight = peak = 0
            lock = threading.Lock()

            def create(self, *, model=None, **kwargs):
                with self.lock:
                    self.models.append(model)
                    Tiers.in_flight += 1
                    Tiers.peak = max(Tiers.peak, Tiers.in_flight)
                time.sleep(0.05)
                try:
                    return super().create(model=model, **kwargs)
                finally:
                    with self.lock:
                        Tiers.in_flight -= 1

        install(monkeypatch, Tiers())
        monkeypatch.setattr(umbrellas, "CHUNK", 2)
        cases = [SimpleNamespace(case_id=str(i), root_cause=f"سبب رقم {i}", bundle=None) for i in range(7)]
        registry = UmbrellaRegistry([])
        assert umbrellas.discover_umbrellas(cases, registry, (1, 10)) == []
        assert Tiers.models == [CHAT_MODEL] + [LIGHT_MODEL] * 3  # the defining chunk first
        assert Tiers.peak == 1  # side by side they cannot see each other's new umbrellas (measured)
        assert {c.bundle for c in cases} == {u.id for u in registry.umbrellas} and len(registry.umbrellas) == 1

    def test_root_causes_rewritten_after_early_filing_are_filed_when_discovery_finishes(self, gateway):
        from collections import Counter
        from types import SimpleNamespace

        from noveintel_complaints.classification.labels import UmbrellaRegistry
        from noveintel_complaints.classification.umbrellas import UmbrellaDiscovery

        registry = UmbrellaRegistry([])
        discovery = UmbrellaDiscovery(registry, (1, 10))
        discovery.file(Counter({"سبب أول": 2, "سبب قديم": 1}))
        cases = [SimpleNamespace(case_id="1", root_cause="سبب أول", bundle=None),
                 SimpleNamespace(case_id="2", root_cause="سبب أول", bundle=None),
                 SimpleNamespace(case_id="3", root_cause="سبب بعد المراجعة", bundle=None)]
        assert discovery.finish(cases) == []
        assert gateway.calls.count("cluster_root_causes") == 2  # the top-up sends only the new cause
        assert {c.bundle for c in cases} == {u.id for u in registry.umbrellas} and len(registry.umbrellas) == 1

    def test_the_first_pass_root_causes_are_handed_over_before_the_deep_review(self, gateway):
        rows = [{"case_id": "1", "description": "مرحبا سؤال", "resolution_text": "تم"},
                {"case_id": "2", "description": "مرحبا سؤال", "resolution_text": "تم"},
                {"case_id": "3", "description": "review-me مرحبا", "resolution_text": "تم"}]
        cases, s = _cases(rows, root_cause_extraction=True)
        seen = []
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[],
                                before_review=lambda registry, counts: seen.append((registry, dict(counts), len(gateway.calls))))
        [(registry, counts, calls_by_then)] = seen
        assert registry is result.registry
        assert sum(counts.values()) == 3  # the exact duplicate counts though it has no cause yet
        assert result.deep_reviewed == 1 and len(gateway.calls) > calls_by_then

    def test_a_cause_breaking_the_codebook_is_rewritten_and_marked_corrected(self, gateway):
        cases, s = _cases([{"case_id": "1", "description": "short-cause مرحبا", "resolution_text": "تم"}], root_cause_extraction=True)
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert result.root_cause_fixes == 1
        assert cases[0].provenance == "auto_corrected"
        assert gateway.calls.count("classify_cases") == 2

    def test_a_cause_still_breaking_after_the_rewrite_goes_to_the_deep_review(self, monkeypatch):
        from .fakes import FakeGateway, install

        class Stubborn(FakeGateway):
            def _classify_cases(self, user, tool, system):
                answer = super()._classify_cases(user, tool, system)
                for item in answer["cases"]:
                    item["cause"] = "متابعة"
                return answer

        install(monkeypatch, Stubborn())
        cases, s = _cases([{"case_id": "1", "description": "مرحبا", "resolution_text": "تم"}], root_cause_extraction=True)
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert result.root_cause_fixes == 0
        assert cases[0].deep_reviewed and cases[0].provenance == "deep_review"


class TestFanOut:
    def test_batches_go_side_by_side_up_to_the_in_flight_cap(self, monkeypatch):
        from noveintel_complaints.classification import model
        from noveintel_complaints.core42.settings import reload_settings

        monkeypatch.setenv("LLM_MAX_CONCURRENCY", "12")
        reload_settings()
        try:
            assert model._workers() == 12
        finally:
            monkeypatch.delenv("LLM_MAX_CONCURRENCY")
            reload_settings()


class TestShortOutput:
    """The model answers in a short schema; the classifier reads full labels (cost, measured)."""

    def test_codes_follow_the_category_list(self):
        assert TAX.codes() == {f"C{i}": name for i, name in enumerate(TAX.names, 1)}

    def test_the_tool_asks_for_no_evidence_and_short_keys(self):
        from noveintel_complaints.classification.prompts import classifier_tool

        item = classifier_tool(TAX, root_causes=True)["input_schema"]["properties"]["cases"]["items"]
        assert set(item["required"]) == {"id", "type", "cat", "reason", "conf", "cause"}
        assert item["properties"]["type"]["enum"] == [
            "complaint", "incident", "service_request", "suggestion", "compliment", "inquiry"]
        assert "evidence" not in str(item)

    def test_no_client_is_named_in_the_prompt(self):
        from noveintel_complaints.classification.prompts import classifier_system_prompt

        prompt = classifier_system_prompt(TAX, root_causes=True, entity="")
        for word in ("ADPF", "Fujairah", "الفجيرة", "TAMM", "تم»", "الصندوق", "Pension"):
            assert word not in prompt

    def test_answers_come_back_under_the_case_id_with_full_names(self, monkeypatch):
        from noveintel_complaints.classification.model import BATCH_SIZE, DEEP_BATCH_SIZE, ModelClassifier

        from .fakes import install

        install(monkeypatch)
        clf = ModelClassifier(TAX, root_causes=True, entity="E")
        assert (BATCH_SIZE, DEEP_BATCH_SIZE) == (40, 10)
        assert clf._short({"category": TRAFFIC, "contact_type": "complaint", "root_cause": "x"}) == {
            "cat": "C2", "type": "complaint", "cause": "x"}
        back = clf._long({"id": "c1", "type": "inquiry", "cat": "C2", "reason": "r", "conf": 0.9, "cause": "x"}, "1")
        assert back == {"case_id": "1", "category": TRAFFIC, "contact_type": "inquiry",
                        "classification_reason": "r", "confidence": 0.9, "root_cause": "x"}
        assert "category" not in clf._long({"id": "c1", "cat": "C99", "type": "bogus"}, "x")


class TestNearDuplicates:
    """Near-identical cases copy the labels of the earlier one (measured: reviewers agreed 95%)."""

    TEXT = "قدمت بلاغاً عن سرقة في المنطقة الصناعية ولم يتم التواصل معي حتى الآن رغم مرور أسبوعين"
    RES = "تم التواصل مع المتعامل وإفادته بأن البلاغ قيد التحقيق وتمت إحالته إلى الجهة المختصة"

    def _rows(self):
        return [
            {"case_id": "a", "description": self.TEXT, "resolution_text": self.RES},
            {"case_id": "b", "description": self.TEXT + " لو سمحت", "resolution_text": self.RES},
            {"case_id": "c", "description": self.TEXT + " لو سمحت", "resolution_text": self.RES},  # exact copy of b
            {"case_id": "d", "description": "أعترض على مخالفة مرورية صدرت بالخطأ", "resolution_text": "تم إلغاء المخالفة"},
        ]

    def test_a_near_identical_case_copies_the_earlier_one(self, monkeypatch):
        from .fakes import install

        install(monkeypatch)
        cases, s = _cases(self._rows(), root_cause_extraction=True)
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        by_id = {c.case_id: c for c in cases}
        assert result.near_duplicates_reused == 1
        assert by_id["b"].duplicate_of == "a" and by_id["c"].duplicate_of == "a"  # the exact copy follows through
        assert by_id["d"].duplicate_of is None
        assert by_id["b"].category == by_id["a"].category and by_id["b"].provenance == "auto"
        assert "near-identical case a" in by_id["b"].corrections[-1]
        assert result.duplicates_reused == 2

    def test_one_turns_it_off(self, monkeypatch):
        from .fakes import install

        install(monkeypatch)
        cases, s = _cases(self._rows(), near_duplicate_similarity=1.0)
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert result.near_duplicates_reused == 0 and {c.case_id for c in cases if c.duplicate_of} == {"c"}

    def test_an_embedding_failure_classifies_everything(self, monkeypatch):
        from noveintel_complaints.core42 import embeddings

        from .fakes import install

        install(monkeypatch)

        def down(*args, **kwargs):
            raise RuntimeError("gateway down")

        monkeypatch.setattr(embeddings, "embed_texts", down)
        cases, s = _cases(self._rows())
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert result.near_duplicates_reused == 0 and all(c.category for c in cases)


class TestSplitAndMissingAnswers:
    """The deep review once returned 1 answer for 7 cases: the model had split its answer
    across several tool calls and only the first was read."""

    def test_tool_input_merges_every_block(self):
        from types import SimpleNamespace

        from noveintel_complaints.core42 import tool_input

        block = lambda data: SimpleNamespace(type="tool_use", input=data)  # noqa: E731
        message = SimpleNamespace(content=[block({"cases": [1], "note": ""}), SimpleNamespace(type="text"),
                                           block({"cases": [2, 3], "note": "n", "extra": "x"})])
        assert tool_input(message) == {"cases": [1, 2, 3], "note": "n", "extra": "x"}
        assert tool_input(SimpleNamespace(content=[SimpleNamespace(type="text")])) is None

    def test_an_answer_split_across_tool_calls_labels_every_case(self, monkeypatch):
        from .fakes import FakeGateway, _Block, _Message, install

        class OneCallPerCase(FakeGateway):
            def create(self, **kwargs):
                message = super().create(**kwargs)
                data = message.content[0].input
                if "cases" not in data:
                    return message
                return _Message(content=[_Block(input={"cases": [c]}, name=message.content[0].name) for c in data["cases"]])

        install(monkeypatch, OneCallPerCase())
        topics = ["الموعد", "الرسوم", "الملف", "العنوان", "الرقم", "الاسم", "اللغة"]
        rows = [{"case_id": str(i), "description": f"مرحبا review-me سؤال عن {t}", "resolution_text": f"رد عن {t}"} for i, t in enumerate(topics)]
        cases, s = _cases(rows, near_duplicate_similarity=1.0)
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert result.model_unavailable == 0
        assert result.deep_reviewed == 7 and all(c.provenance == "deep_review" for c in cases)

    def test_a_case_left_out_is_asked_for_once_more(self, monkeypatch):
        from .fakes import FakeGateway, install

        class Forgetful(FakeGateway):
            def _classify_cases(self, user, tool, system):
                answer = super()._classify_cases(user, tool, system)
                if len(answer["cases"]) > 1:
                    answer["cases"] = answer["cases"][:-1]  # drop the last case of every multi-case batch
                return answer

        gateway = install(monkeypatch, Forgetful())
        topics = ["البلاغ", "المخالفة", "الشهادة"]
        rows = [{"case_id": str(i), "description": f"سؤال مختلف عن {t} في الخدمة", "resolution_text": f"رد عن {t}"} for i, t in enumerate(topics)]
        cases, s = _cases(rows, near_duplicate_similarity=1.0)
        result = classify_cases(cases, TAX, s, entity_name="E", carried_umbrellas=[])
        assert result.model_unavailable == 0 and gateway.calls.count("classify_cases") == 2
