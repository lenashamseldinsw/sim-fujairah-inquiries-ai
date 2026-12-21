"""
The narrative guardrails the platform publishes on: the banned words (ruling of 24 Nov
2026), matched by stem, sent to the corrective retry, reported when they survive, and
named in exactly one line of every prompt.
"""
from __future__ import annotations

import pytest

from noveintel_complaints.analysis.prompts import analysis_system_prompt
from noveintel_complaints.models.narratives import ComplaintsReportNarratives, SectionNarratives

ReportModel = ComplaintsReportNarratives
from noveintel_complaints.narratives import writer
from noveintel_complaints.narratives.prompts import narrative_system_prompt, translation_system_prompt
from noveintel_complaints.narratives.rules import HARD_RULES, STYLE_RULES
from noveintel_complaints.narratives.terms import (
    APPROVED_REPLACEMENTS,
    BANNED_TERMS,
    banned_in,
    banned_words,
    prompt_line,
)


class TestMatching:
    @pytest.mark.parametrize("text, word", [
        ("وتهيمن القنوات الهاتفية", "وتهيمن"),
        ("هيمنت الخدمة", "هيمنت"),
        ("بسبب الهَيْمَنة", "الهَيْمَنة"),
        ("طغى الطلب", "طغى"),
        ("وطغيان الحالات", "وطغيان"),
        ("استأثرت الخدمة", "استأثرت"),
        ("بالاستئثار", "بالاستئثار"),
        ("Phone dominated the mix", "dominated"),
        ("a Predominantly digital share", "Predominantly"),
        ("cases surged in June", "surged"),
        ("volumes skyrocketed", "skyrocketed"),
        ("the share plummeted", "plummeted"),
        ("an overwhelming majority", "overwhelming"),
    ])
    def test_every_form_is_caught_as_written(self, text, word):
        assert banned_words(text) == [word]

    @pytest.mark.parametrize("text", [
        "سيطرة القنوات الهاتفية", "سيطرت الخدمة", "تفوّق القناة", "ضغط العمل", "تأثير الإشعار", "طغمة",
        "surgery", "abdominal", "the surgeon", "domain", "the dome",
    ])
    def test_allowed_and_lookalike_words_are_not(self, text):
        assert banned_words(text) == []

    def test_replacements_pass_the_check(self):
        for lang in ("ar", "en"):
            assert all(not banned_words(w) for w in APPROVED_REPLACEMENTS[lang])

    def test_every_listed_term_is_caught(self):
        for lang in ("ar", "en"):
            assert all(banned_words(w) == [w] for w in BANNED_TERMS[lang])

    def test_fields_and_list_items_are_named(self):
        found = banned_in({"executive_summary": "وهيمنت القنوات", "key_findings": ["ok", "surged"],
                           "initiatives": [{"title": "x", "description": "طغى", "bundle_ref": "هيمنة"}]})
        assert found == {"executive_summary": ["وهيمنت"], "key_findings[1]": ["surged"],
                         "initiatives[0].description": ["طغى"]}


def _prompts() -> list[str]:
    prompts = [narrative_system_prompt("ar", root_causes=with_roots, section_fields=s) for with_roots in (True, False) for s in (True, False)]
    prompts.append(translation_system_prompt())
    prompts.append(analysis_system_prompt("Entity", "Task: group the cases."))
    return prompts


class TestPrompts:
    def test_one_line_names_the_words_and_no_other_line_uses_one(self):
        lines = {prompt_line("ar"), prompt_line("en")}
        for prompt in _prompts():
            listing = [line for line in prompt.splitlines() if line in lines]
            assert len(listing) == 1, prompt[:80]
            others = [line for line in prompt.splitlines() if line not in lines and banned_words(line)]
            assert others == [], others

    def test_the_listing_is_built_from_the_constants(self):
        for lang in ("ar", "en"):
            assert all(w in prompt_line(lang) for w in BANNED_TERMS[lang] + APPROVED_REPLACEMENTS[lang])

    def test_rules_and_templates_use_no_banned_word(self):
        texts = [*HARD_RULES.values(),
                 *(line for v in STYLE_RULES.values() for line in v.splitlines() if line not in (prompt_line("ar"), prompt_line("en")))]
        for model in (ComplaintsReportNarratives, SectionNarratives):
            texts += [f.description or "" for f in model.model_fields.values()]
        for lang in ("ar", "en"):
            note = writer._retry_note(lang, ["12"], {"x": "y"}, None)
            texts.append(note)
        assert [t for t in texts if banned_words(t)] == []


class TestRetry:
    def _rounds(self, answers):
        calls = []

        def call(note):
            calls.append(note)
            return answers[min(len(calls) - 1, len(answers) - 1)]

        draft, offenders, error = writer._rounds(call, lang="ar", model=ComplaintsReportNarratives, required=["a"],
                                                 asked=["a"], context={"KPI": {"x": 5}}, label="t")
        return draft, calls

    def test_a_banned_word_goes_to_the_retry_with_its_field(self):
        draft, calls = self._rounds([{"a": "وهيمنت القنوات"}, {"a": "وشكّلت القنوات النسبة الأكبر"}])
        assert len(calls) == 2 and "«وهيمنت»" in calls[1] and "(في الحقول a)" in calls[1]
        assert draft == {"a": "وشكّلت القنوات النسبة الأكبر"}

    def test_a_retry_that_keeps_it_is_kept_but_reported(self):
        draft, calls = self._rounds([{"a": "وهيمنت القنوات"}])
        assert len(calls) == 2 and banned_in(draft) == {"a": ["وهيمنت"]}

    def test_a_retry_that_adds_a_figure_is_not_kept(self):
        draft, _ = self._rounds([{"a": "وهيمنت القنوات 5"}, {"a": "وشكّلت القنوات 77"}])
        assert draft == {"a": "وهيمنت القنوات 5"}

    def test_no_word_and_no_figure_means_no_retry(self):
        _, calls = self._rounds([{"a": "وشكّلت القنوات 5"}])
        assert calls == [None]


class TestCombinedFigures:
    """A sentence that adds figures into a sum the engine did not return is held."""

    CONTEXT = {"KPI": {"total_cases": 10630, "digital_share_pct": 16.6, "period": "الربع الثاني 2026"},
               "DAYS": {"labels": ["Tuesday", "Wednesday"], "pct": [20.1, 26.5, 46.6]}, "PEAK": [1120, 560]}

    def _held(self, *texts):
        allowed = writer._allowed_numbers(self.CONTEXT)
        from noveintel_complaints.narratives.grounding import combined_sentences

        return combined_sentences(list(texts), self.CONTEXT, allowed)

    @pytest.mark.parametrize("text", [
        "Wednesday and Tuesday together accounted for 46.6%.",          # lands on a registered figure
        "The two peak months together came to 1,120.",                    # the exemption trap
        "Phone and chat combined reached 75%.",
        "Phone, together with chat, carried 75% of contacts.",            # "together with" is combining
        "وبلغت حصة اليومين معاً 46.6%.",
        "وشكّلت القناتان مجتمعتين 75%.",
        "In total 500 and 300 cases were analysed.",                       # totalling over two counts
    ])
    def test_held(self, text):
        assert self._held(text) == [text]

    @pytest.mark.parametrize("text", [
        "Phone (60%) and chat (40%) together made up 100% of contacts.",  # parts written out, exact sum
        "In total, 10,630 cases were analysed, 16.6% of them through digital channels.",
        "The phone channel, combined with chat, carried most contacts.",  # joins clauses, no sum
        "Taken together, the findings point to the procedures umbrella.",
        "سجّلت الخدمة 1,120 معاملة في الربع الثاني 2026.",                 # no combining word
        "تمت المعاملة معاً مع الجهة دون أرقام.",                              # combining word, no figure
        "الحالات في الربع الثاني 2026 معاً.",                               # a year in a name is not a figure
    ])
    def test_passes(self, text):
        assert self._held(text) == []

    def test_the_held_sentence_goes_to_the_retry(self):
        calls = []

        def call(note):
            calls.append(note)
            return ({"a": "The two peak months together came to 1,120."} if len(calls) == 1
                    else {"a": "The peak month recorded 1,120 cases."})

        draft, offenders, _ = writer._rounds(call, lang="en", model=ReportModel, required=["a"], asked=["a"],
                                             context=self.CONTEXT, label="t")
        assert len(calls) == 2 and "two peak months together came to 1,120" in calls[1]
        assert draft == {"a": "The peak month recorded 1,120 cases."}

    def test_no_prompt_line_uses_a_combining_word(self):
        from noveintel_complaints.narratives.grounding import _JOIN, _MARKS, _NOT, _TOTAL

        for prompt in _prompts():
            for line in prompt.splitlines():
                plain = _NOT.sub(" ", _MARKS.sub("", line))
                assert not any(p.search(plain) for p in _JOIN + _TOTAL), line


def test_a_combining_word_far_from_any_figure_adds_nothing_up():
    """The live Q2 run (2026-12-21) held this sentence: "combined" describes an approach,
    and the only figure is a count elsewhere in the sentence."""
    from noveintel_complaints.narratives.grounding import combined_sentences

    text = ("Cases were routed to the model, with no cases recorded under “model_unavailable”, while only 17 "
            "cases were “Unclassified”, which reinforces the reliability of the results based on this combined "
            "approach of automated processing and AI review.")
    assert combined_sentences([text], {"X": [17]}, {"17"}) == []
    assert combined_sentences(["Phone and chat combined reached 75%."], {}, set()) != []


def test_the_translator_knows_the_deep_review_is_not_a_person():
    from noveintel_complaints.narratives.prompts import FIXED_TERMS_EN, translation_system_prompt

    assert FIXED_TERMS_EN["آلي - مراجعة معمّقة"] == "Reviewed — deep AI review"
    assert "نموذج" not in FIXED_TERMS_EN
    assert "never a human" in translation_system_prompt()


def test_a_change_written_without_its_sign_is_grounded():
    """The live 2025 complaints run (2026-12-21): August fell by -58.1%, and the checker
    read the figure without its sign."""
    context = {"MONTHLY": {"change_pct": [-58.1, 30.8]}}
    assert writer.check_figures({"a": "وتراجع العدد في أغسطس بنسبة -58.1%، ثم ارتفع بنسبة 30.8%."}, context) == []
    assert writer.check_figures({"a": "تراجع بنسبة 58.2%"}, context) == ["58.2"]


def test_the_deep_review_is_never_called_manual():
    """Lena (2026-12-21): no «يدوي» in any report or output. A labelled master's old label
    is still read as the deep review."""
    from noveintel_complaints.classification.labels import provenance_key
    from noveintel_complaints.engine.wording import PROVENANCE

    assert PROVENANCE["deep_review"] == "آلي - مراجعة معمّقة"
    assert all("يدوي" not in v for v in PROVENANCE.values())
    assert provenance_key("آلي - مراجعة معمّقة") == provenance_key("يدوي - مُراجع") == "deep_review"
    assert provenance_key("آلي - موثوق") == "auto"
