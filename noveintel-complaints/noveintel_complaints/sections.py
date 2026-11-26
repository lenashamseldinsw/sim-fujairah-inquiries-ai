"""
The report's sections — one entry each, and everything a run needs to know about one.

A section declares its title, whether it is numbered, whether it is optional (a
section the tenant switches on) or needs root causes (X8), what it needs from the
qualitative analysis, the narrative fields it prints and which narrative call writes
them, and the context keys only it reads. The pipeline, the narrative writer and the
assembler all read this table, so adding a section is an entry here, a builder in
``report/assemble.BUILDERS`` and its prompt lines; ``tests/test_sections.py`` fails
when one of the three is missing.

The core (BO ruling C-12) is the Inquiries core with the complaints content: Section
01 carries the delivered report's classification map — categories, channels, handling
outcome and SLA by class, departments, mis-routed contacts — and Section 04 the
digital-transformation plan (the priority FAQs and the preventable cases). The
customer journey, the guidebook gaps and the AI use cases are optional.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import BundleWarning
from .models.enums import SECTION_TITLES, ReportSection as RS
from .models.narratives import ComplaintsReportNarratives, SectionNarratives

__all__ = [
    "Section", "SECTIONS", "PARTS", "ANALYSIS_ITEMS", "EARLY_GROUPS", "LATE_GROUP",
    "section", "resolve", "present", "analysis_needed", "prune_context", "hidden_fields", "narrative_calls",
]

#: The narrative's two parts: the core report's fields, and the optional sections' prose.
PARTS: dict[str, Any] = {"report": ComplaintsReportNarratives, "sections": SectionNarratives}

#: What the qualitative analysis (stage 3) can produce. Gaps need the journey's frictions.
ANALYSIS_ITEMS = ("journey", "faqs", "gaps")

# The narrative is written in calls that run side by side. Every field is written from
# the same figures and none reads another field's text, so the calls are independent:
#   A — the descriptive sections, before the analysis is in;
#   B — Sections 02 and 03 (X8), before the analysis is in;
#   C — once the analysis is in: what uses it, and the conclusion, kept with the roadmap
#       so the recommendations, the initiatives and the axes are written together.
EARLY_GROUPS = ("A", "B")
LATE_GROUP = "C"


@dataclass(frozen=True)
class Section:
    key: str
    title: dict[str, str]
    numbered: bool = False
    enabled: bool = True
    #: A section the tenant switches on (Module 06); the rest is the mandatory core.
    optional: bool = False
    #: Sections 02–03: shown only with root-cause extraction (X8) and umbrellas.
    needs_bundles: bool = False
    #: Items of ``ANALYSIS_ITEMS`` this section prints.
    analysis: frozenset[str] = frozenset()
    #: Narrative part → the fields this section prints.
    narrative: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: The narrative call that writes this section's fields…
    group: str = "A"
    #: …except these, written in another call (field → group).
    group_of: dict[str, str] = field(default_factory=dict)
    #: Narrative context keys only some sections read. A key is dropped from the prompt
    #: when none of its readers is shown; a key no section lists is always kept (the KPI
    #: block and the figures every section may cite).
    reads: frozenset[str] = frozenset()

    def fields(self, part: str) -> tuple[str, ...]:
        return self.narrative.get(part, ())

    def field_group(self, name: str) -> str:
        return self.group_of.get(name, self.group)


def _active(key: RS, **kwargs: Any) -> Section:
    return Section(key=key.value, title=SECTION_TITLES[key], **kwargs)


# In report order.
_ALL: tuple[Section, ...] = (
    _active(RS.COVER, narrative={"report": ("top_category_short",)}),
    _active(
        RS.EXECUTIVE_SUMMARY,
        narrative={"report": ("intro_statement", "executive_summary", "comparative_analysis")},
    ),
    # The delivered report's §3: categories (3.1), channels (3.2), handling outcome with
    # the rejection reasons, the duplicate indicator and SLA by class (3.3), departments
    # (3.4) and the mis-routed contacts (3.5), after the monthly distribution.
    _active(
        RS.STATISTICS, numbered=True,
        narrative={"report": ("statistics_intro", "monthly_narrative", "category_narrative", "channel_narrative",
                              "handling_outcome_narrative", "rejection_reasons_narrative", "timeliness_narrative",
                              "departments_narrative", "misrouted_narrative")},
        reads=frozenset({"EVENTS"}),
    ),
    _active(
        RS.CATEGORY_FOCUS, numbered=True, needs_bundles=True, group="B",
        narrative={"report": ("category_focus_narratives",)},
        reads=frozenset({"CATEGORY_FOCUS", "ROOT_CAUSE_TOP", "BUNDLE_BY_CATEGORY", "LATE_BY_BUNDLE"}),
    ),
    _active(
        RS.ROOT_CAUSES, numbered=True, needs_bundles=True, group="B",
        narrative={"report": ("root_causes_intro", "bundle_distribution_narrative", "bundle_by_category_narrative",
                              "bundle_narratives", "top_root_causes_narrative", "timeliness_by_bundle_narrative")},
        reads=frozenset({"ROOT_CAUSE_TOP", "BUNDLE_BY_CATEGORY", "LATE_BY_BUNDLE"}),
    ),
    _active(
        RS.CUSTOMER_JOURNEY, numbered=True, optional=True, analysis=frozenset({"journey"}), group=LATE_GROUP,
        narrative={"sections": ("journey_narrative",)},
    ),
    _active(
        RS.DIGITAL_GAPS, numbered=True, optional=True, analysis=frozenset({"journey", "gaps"}), group=LATE_GROUP,
        narrative={"sections": ("digital_gaps_narrative", "gap_root_causes_narrative")},
        reads=frozenset({"GAP_TABLE"}),
    ),
    # 6.1 the priority FAQs · 6.2 the proactive notifications, titled by the preventable count.
    _active(
        RS.DIGITAL_TRANSFORMATION, numbered=True, analysis=frozenset({"journey", "faqs"}), group=LATE_GROUP,
        narrative={"report": ("digital_transformation_narrative", "notifications_narrative")},
    ),
    _active(
        RS.AI_USE_CASES, numbered=True, optional=True, analysis=frozenset({"journey", "faqs"}), group=LATE_GROUP,
        narrative={"sections": ("ai_use_cases_intro", "ai_use_cases")},
    ),
    # Initiatives cite frictions, notifications and FAQs.
    _active(
        RS.IMPROVEMENT_ROADMAP, numbered=True, analysis=frozenset({"journey", "faqs"}), group=LATE_GROUP,
        narrative={"report": ("roadmap_intro", "initiatives")},
    ),
    _active(
        RS.CONCLUSION, analysis=frozenset({"journey"}), group=LATE_GROUP,
        narrative={"report": ("key_findings", "recommendations", "closing_statement", "transformation_axes",
                              "kpi_summary")},
    ),
    # Methodology · qualitative observations · the journey friction points. Only the
    # friction points wait for the analysis.
    _active(
        RS.APPENDICES, analysis=frozenset({"journey"}),
        narrative={"report": ("methodology_note", "event_narratives", "friction_points")},
        group_of={"friction_points": LATE_GROUP},
        reads=frozenset({"EVENTS"}),
    ),
)

#: Every section, enabled or not, by key, in report order.
SECTIONS: dict[str, Section] = {s.key: s for s in _ALL}


def section(key: Any) -> Section:
    """The entry for a ``ReportSection`` or a key."""
    return SECTIONS[str(getattr(key, "value", key))]


def _enabled() -> list[Section]:
    return [s for s in SECTIONS.values() if s.enabled]


def resolve(requested: list[Any] | None, settings: Any, warnings: list[BundleWarning]) -> list[str]:
    """The run's section list, in report order: the core always (C-12), the optional
    sections the tenant switched on, the root-cause sections only with X8."""
    asked = {str(getattr(x, "value", x)) for x in requested or []}
    wanted = {s.key for s in _enabled() if not s.optional} | {s.key for s in _enabled() if s.optional and s.key in asked}
    if not settings.root_cause_extraction:
        dropped = [s.key for s in _enabled() if s.needs_bundles and s.key in asked]
        if dropped:
            warnings.append(BundleWarning(
                code="section_omitted",
                message="Root-cause sections were requested but root-cause extraction (X8) is off, so they are left out.",
                detail={"sections": dropped, "input": "settings.root_cause_extraction"},
            ))
        wanted -= {s.key for s in SECTIONS.values() if s.needs_bundles}
    return [s.key for s in _enabled() if s.key in wanted]


def present(shown: list[str], metrics: dict[str, Any]) -> list[str]:
    """Of the shown sections, those this run can produce. Sections 02–03 need bundles."""
    return [k for k in shown if not SECTIONS[k].needs_bundles or metrics.get("BUNDLE")]


def analysis_needed(shown: list[str]) -> dict[str, bool]:
    """Which analysis items any shown section prints."""
    needed: set[str] = set()
    for key in shown:
        needed |= SECTIONS[key].analysis
    return {item: item in needed for item in ANALYSIS_ITEMS}


def prune_context(context: dict[str, Any], shown: list[str]) -> dict[str, Any]:
    """The narrative context without the data only hidden or disabled sections read."""
    readers: dict[str, set[str]] = {}
    for s in SECTIONS.values():
        for key in s.reads:
            readers.setdefault(key, set()).add(s.key)
    visible = set(shown)
    return {k: v for k, v in context.items() if k not in readers or readers[k] & visible}


def hidden_fields(shown: list[Any] | set[Any]) -> dict[str, set[str]]:
    """Per part, every narrative field that no shown section prints."""
    keys = {str(getattr(x, "value", x)) for x in shown}
    printed: dict[str, set[str]] = {part: set() for part in PARTS}
    for s in SECTIONS.values():
        if s.key in keys:
            for part in PARTS:
                printed[part].update(s.fields(part))
    return {part: set(model.model_fields) - printed[part] for part, model in PARTS.items()}


def _fields_in(groups: set[str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {part: set() for part in PARTS}
    for s in SECTIONS.values():
        for part in PARTS:
            out[part].update(f for f in s.fields(part) if s.field_group(f) in groups)
    return out


def narrative_calls(shown: list[str]) -> dict[str, Any]:
    """How the narrative is split for ``narratives.writer.write_narratives``.

    ``early_groups`` are the report-part field sets of groups A and B (one call each);
    ``early_hidden`` and ``late_hidden`` are what each of the two writer runs leaves out:
    everything hidden, plus the other run's fields.
    """
    hidden = hidden_fields(shown)
    early, late = _fields_in(set(EARLY_GROUPS)), _fields_in({LATE_GROUP})
    every = {part: set(model.model_fields) for part, model in PARTS.items()}
    return {
        "early_groups": [_fields_in({g})["report"] for g in EARLY_GROUPS],
        "early_hidden": {part: hidden[part] | (every[part] - early[part]) for part in PARTS},
        "late_hidden": {part: hidden[part] | (every[part] - late[part]) for part in PARTS},
    }
