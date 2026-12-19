"""
The section registry (``sections.SECTIONS``): that it agrees with the contract, the
assembler and the narrative schema; that the core is shown unless hidden and the
optional sections only when switched on (the BO's sections ruling, as re-ruled on
2026-12-18).
"""
from __future__ import annotations

from noveintel_complaints import sections
from noveintel_complaints.models import OPTIONAL_SECTIONS, AnalysisOptions, ChartKey, ReportSection
from noveintel_complaints.narratives.prompts import narrative_system_prompt
from noveintel_complaints.report.assemble import BUILDERS
from noveintel_complaints.sections import ANALYSIS_ITEMS, EARLY_GROUPS, LATE_GROUP, PARTS, SECTIONS



class TestRegistry:
    def test_the_enabled_sections_are_the_contract(self):
        """A tenant can ask for exactly the enabled sections, in the same order."""
        assert [k for k, s in SECTIONS.items() if s.enabled] == [s.value for s in ReportSection]

    def test_every_section_has_a_builder(self):
        assert set(BUILDERS) == set(SECTIONS) - {ReportSection.COVER.value}

    def test_every_narrative_field_belongs_to_one_section(self):
        for part, model in PARTS.items():
            owners: dict[str, list[str]] = {}
            for s in SECTIONS.values():
                for f in s.fields(part):
                    owners.setdefault(f, []).append(s.key)
            assert set(owners) == set(model.model_fields), part
            assert all(len(v) == 1 for v in owners.values()), {f: v for f, v in owners.items() if len(v) > 1}

    def test_groups_and_analysis_items_are_known(self):
        groups = set(EARLY_GROUPS) | {LATE_GROUP}
        for s in SECTIONS.values():
            assert s.group in groups and set(s.group_of.values()) <= groups, s.key
            assert set(s.group_of) <= {f for part in PARTS for f in s.fields(part)}, s.key
            assert s.analysis <= set(ANALYSIS_ITEMS), s.key

    def test_the_two_writer_runs_split_the_shown_fields(self):
        """Every field a shown section prints is asked for by exactly one of the two runs."""
        shown = list(SECTIONS)
        calls = sections.narrative_calls(shown)
        for part, model in PARTS.items():
            every = set(model.model_fields)
            early = every - calls["early_hidden"][part]
            late = every - calls["late_hidden"][part]
            assert not early & late
            assert early | late == every - sections.hidden_fields(shown)[part]

    def test_the_optional_sections_are_the_contracts(self):
        assert {k for k, s in SECTIONS.items() if s.optional} == {s.value for s in OPTIONAL_SECTIONS}

    def test_the_core_unless_hidden_and_the_optional_only_when_asked(self):
        class Settings:
            root_cause_extraction = True

        core = [s.value for s in ReportSection if s not in OPTIONAL_SECTIONS]
        assert sections.resolve(AnalysisOptions(), Settings(), []) == core
        # A core section named is shown as before; hidden, it is left out; an optional one named is switched on.
        assert sections.resolve(AnalysisOptions(sections={"statistics": {}}), Settings(), []) == core
        hidden = sections.resolve(AnalysisOptions(sections={"statistics": {"show": False}}), Settings(), [])
        assert hidden == [k for k in core if k != "statistics"]
        on = AnalysisOptions(sections={s.value: {"show": True} for s in OPTIONAL_SECTIONS})
        assert sections.resolve(on, Settings(), []) == [s.value for s in ReportSection]
        off = AnalysisOptions(sections={"customer_journey": {"show": False}})
        assert "customer_journey" not in sections.resolve(off, Settings(), [])

    def test_root_cause_sections_need_root_cause_extraction(self):
        class Settings:
            root_cause_extraction = False

        warnings: list = []
        resolved = sections.resolve(AnalysisOptions(sections={"root_causes": {}}), Settings(), warnings)
        assert "root_causes" not in resolved and "category_focus" not in resolved
        assert warnings and warnings[0].code == "section_omitted"

    def test_numbers_are_fixed_by_the_full_report_with_the_optional_sections_switched_on(self):
        class Settings:
            root_cause_extraction = True

        core = AnalysisOptions(sections={"category_focus": {"show": False}})
        assert sections.numbers(core, Settings()) == {
            "statistics": 1, "category_focus": 2, "root_causes": 3, "digital_transformation": 4, "improvement_roadmap": 5}
        journey = AnalysisOptions(sections={"customer_journey": {}})
        assert sections.numbers(journey, Settings())["digital_transformation"] == 5
        Settings.root_cause_extraction = False
        assert sections.numbers(core, Settings()) == {"statistics": 1, "digital_transformation": 2, "improvement_roadmap": 3}

    def test_the_section_titles_name_no_client(self):
        for s in SECTIONS.values():
            for title in s.title.values():
                assert "Fujairah" not in title and "الفجيرة" not in title

    def test_the_optional_fields_prompt_is_added_only_when_asked(self):
        assert "journey_narrative" not in narrative_system_prompt(root_causes=True)
        assert "journey_narrative" in narrative_system_prompt(root_causes=True, section_fields=True)

    def test_fields_that_print_when_hidden_and_fields_tied_to_a_chart_are_the_sections_own(self):
        keys = {k.value for k in ChartKey}
        for s in SECTIONS.values():
            own = {f for part in PARTS for f in s.fields(part)}
            assert s.always <= own and set(s.chart_text) <= own, s.key
            assert set(s.chart_text.values()) <= keys, s.key
        # The methodology note is the one field that prints whatever is hidden.
        assert [f for s in SECTIONS.values() for f in s.always] == ["methodology_note"]


def test_blocks_name_the_sections_own_fields():
    """``Section.blocks``: each field is one of the section's, each key a context key."""
    from noveintel_complaints import sections

    for s in sections.SECTIONS.values():
        for name, keys in s.blocks.items():
            assert any(name in s.fields(part) for part in sections.PARTS), (s.key, name)
            assert keys and all(k.isupper() or k == "previous_period" for k in keys), (s.key, name)
    withheld = sections.english_withheld({"DEPARTMENT", "ROOT_CAUSE_TOP"})
    assert withheld["report"] == {"departments_narrative", "bundle_narratives", "top_root_causes_narrative"}
