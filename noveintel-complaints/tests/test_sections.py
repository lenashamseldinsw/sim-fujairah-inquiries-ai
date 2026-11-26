"""
The section registry (``sections.SECTIONS``): that it agrees with the contract, the
assembler and the narrative schema; that the core is always shown and the optional
sections only when switched on (BO ruling C-12).
"""
from __future__ import annotations

from noveintel_complaints import sections
from noveintel_complaints.models import OPTIONAL_SECTIONS, ReportSection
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

    def test_the_core_always_and_the_optional_only_when_asked(self):
        class Settings:
            root_cause_extraction = True

        core = [s.value for s in ReportSection if s not in OPTIONAL_SECTIONS]
        assert sections.resolve(None, Settings(), []) == core
        # A core name is accepted and changes nothing; an optional one switches it on.
        assert sections.resolve(["statistics"], Settings(), []) == core
        everything = sections.resolve([s.value for s in OPTIONAL_SECTIONS], Settings(), [])
        assert everything == [s.value for s in ReportSection]

    def test_root_cause_sections_need_x8(self):
        class Settings:
            root_cause_extraction = False

        warnings: list = []
        resolved = sections.resolve(["root_causes"], Settings(), warnings)
        assert "root_causes" not in resolved and "category_focus" not in resolved
        assert warnings and warnings[0].code == "section_omitted"

    def test_the_section_titles_name_no_client(self):
        for s in SECTIONS.values():
            for title in s.title.values():
                assert "Fujairah" not in title and "الفجيرة" not in title

    def test_the_optional_fields_prompt_is_added_only_when_asked(self):
        assert "journey_narrative" not in narrative_system_prompt(root_causes=True, vocabulary={})
        assert "journey_narrative" in narrative_system_prompt(root_causes=True, vocabulary={}, section_fields=True)
