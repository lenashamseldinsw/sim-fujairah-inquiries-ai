"""
The report's sections — one entry each, and everything a run needs to know about one.

A section declares its title, whether it is numbered (fixed: a hidden section's number
is left unused), whether it is optional (a section the tenant switches on) or needs
root causes (root-cause extraction), what it needs from the qualitative analysis, the narrative fields it
prints and which narrative call writes them, the context keys only it reads, the
fields that print even when it is hidden and the fields that go with its charts. The
pipeline, the narrative writer and the assembler all read this table, so adding a
section is an entry here, a builder in ``report/assemble.BUILDERS`` and its prompt
lines; ``tests/test_sections.py`` fails when one of the three is missing.

The core (the BO's sections ruling) is the Inquiries core with the complaints content: Section
01 carries the delivered report's classification map — categories, channels, handling
outcome and SLA by class, departments, mis-routed contacts — and Section 04 the
digital-transformation plan (the priority FAQs and the preventable cases). The
customer journey, the guidebook gaps and the AI use cases are optional: off unless
``options.sections`` shows them. Any core section may be hidden but the cover and the
methodology (Lena's ruling of 2026-12-18, superseding the BO's mandatory core).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import BundleWarning
from .models.display import AbsenceReason, ReportSectionItems, SectionStatus
from .models.outputs import SECTION_OUTPUTS
from .models.enums import METHODOLOGY, SECTION_TITLES, ReportSection as RS
from .models.narratives import ComplaintsReportNarratives, SectionNarratives

__all__ = [
    "Section", "SECTIONS", "PARTS", "ANALYSIS_ITEMS", "EARLY_GROUPS", "LATE_GROUP",
    "section", "resolve", "numbers", "present", "items", "analysis_needed", "prune_context", "hidden_fields", "narrative_calls",
    "withheld_fields", "field_blocks", "gap_fields", "merge_fields", "COHERENCE_FIELDS", "NOT_REVISABLE", "part_of", "revision_scope",
]

#: The narrative's two parts: the core report's fields, and the optional sections' prose.
PARTS: dict[str, Any] = {"report": ComplaintsReportNarratives, "sections": SectionNarratives}

#: What the qualitative analysis (stage 3) can produce. Gaps need the journey's frictions.
ANALYSIS_ITEMS = ("journey", "faqs", "gaps")

# The narrative is written in calls that run side by side. Every field is written from
# the same figures and none reads another field's text, so the calls are independent:
#   A — the descriptive sections, before the analysis is in;
#   B — Sections 02 and 03 (root-cause extraction), before the analysis is in;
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
    #: Sections 02–03: shown only with root-cause extraction and umbrellas.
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
    #: Narrative fields that print even when the section is hidden: the methodology
    #: note, which prints alone when the appendices are hidden.
    always: frozenset[str] = frozenset()
    #: A narrative field that only describes one of the section's charts → that chart's
    #: key: it goes with the charts when ``show_chart`` is off. None does today — every
    #: paragraph states figures the tables carry too — so the map is empty.
    chart_text: dict[str, str] = field(default_factory=dict)
    #: A narrative field that describes particular context blocks → those keys. The field
    #: is not written in a language when one of them carries a name with none in it — in
    #: English a name with no English, in Arabic a value recorded in English with no Arabic
    #: name (``withheld_fields``) — decided from the inputs, never from the display flags.
    #: A field not listed (a summary, an intro) is free prose: such a name inside it
    #: reaches the writer or the translator as a stand-in for its type.
    blocks: dict[str, frozenset[str]] = field(default_factory=dict)
    #: A table an optional column can leave empty (``engine.gaps``) → the narrative fields
    #: that describe it. With the table's gap they are not written: a fixed note prints in
    #: their place. A gap on the whole section takes every field of it.
    gap_fields: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def fields(self, part: str) -> tuple[str, ...]:
        return self.narrative.get(part, ())

    def field_group(self, name: str) -> str:
        return self.group_of.get(name, self.group)


def _active(key: RS, **kwargs: Any) -> Section:
    return Section(key=key.value, title=SECTION_TITLES[key], **kwargs)


# In report order.
_ALL: tuple[Section, ...] = (
    _active(RS.COVER, narrative={"report": ("top_category_short",)}, blocks={"top_category_short": frozenset({"KPI"})}),
    _active(
        RS.EXECUTIVE_SUMMARY,
        narrative={"report": ("intro_statement", "executive_summary", "comparative_analysis")},
        blocks={"comparative_analysis": frozenset({"previous_period"})},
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
        blocks={"monthly_narrative": frozenset({"MONTHLY"}), "category_narrative": frozenset({"CATEGORY"}),
                "channel_narrative": frozenset({"CHANNEL"}),
                "handling_outcome_narrative": frozenset({"OUTCOME", "REJECTION", "DUPLICATES"}),
                "rejection_reasons_narrative": frozenset({"REJECTION_REASONS"}),
                "timeliness_narrative": frozenset({"TIMELINESS", "SLA_BY_CLASS", "LATE_BY_CATEGORY"}),
                "departments_narrative": frozenset({"DEPARTMENT"}),
                "misrouted_narrative": frozenset({"MISROUTED", "ACTUAL_TYPE"})},
        gap_fields={"channels": ("channel_narrative",),
                    "outcomes": ("handling_outcome_narrative", "rejection_reasons_narrative"),
                    "sla_by_class": ("timeliness_narrative",), "departments": ("departments_narrative",)},
    ),
    _active(
        RS.CATEGORY_FOCUS, numbered=True, needs_bundles=True, group="B",
        narrative={"report": ("category_focus_narratives",)},
        reads=frozenset({"CATEGORY_FOCUS", "ROOT_CAUSE_TOP", "BUNDLE_BY_CATEGORY", "LATE_BY_BUNDLE"}),
        blocks={"category_focus_narratives": frozenset({"CATEGORY_FOCUS"})},
    ),
    _active(
        RS.ROOT_CAUSES, numbered=True, needs_bundles=True, group="B",
        narrative={"report": ("root_causes_intro", "bundle_distribution_narrative", "bundle_by_category_narrative",
                              "bundle_narratives", "top_root_causes_narrative", "timeliness_by_bundle_narrative")},
        reads=frozenset({"ROOT_CAUSE_TOP", "BUNDLE_BY_CATEGORY", "LATE_BY_BUNDLE"}),
        blocks={"bundle_distribution_narrative": frozenset({"BUNDLE"}),
                "bundle_by_category_narrative": frozenset({"BUNDLE_BY_CATEGORY"}),
                "bundle_narratives": frozenset({"BUNDLE", "ROOT_CAUSE_TOP"}),
                "top_root_causes_narrative": frozenset({"ROOT_CAUSE_TOP"}),
                "timeliness_by_bundle_narrative": frozenset({"LATE_BY_BUNDLE"})},
        gap_fields={"late_by_bundle": ("timeliness_by_bundle_narrative",)},
    ),
    _active(
        RS.CUSTOMER_JOURNEY, numbered=True, optional=True, analysis=frozenset({"journey"}), group=LATE_GROUP,
        narrative={"sections": ("journey_narrative",)},
        blocks={"journey_narrative": frozenset({"JOURNEY_MAP"})},
    ),
    _active(
        RS.DIGITAL_GAPS, numbered=True, optional=True, analysis=frozenset({"journey", "gaps"}), group=LATE_GROUP,
        narrative={"sections": ("digital_gaps_narrative", "gap_root_causes_narrative")},
        reads=frozenset({"GAP_TABLE"}),
        blocks={"digital_gaps_narrative": frozenset({"GAP_TABLE"}), "gap_root_causes_narrative": frozenset({"JOURNEY_MAP"})},
    ),
    # 6.1 the priority FAQs · 6.2 the proactive notifications, titled by the preventable count.
    _active(
        RS.DIGITAL_TRANSFORMATION, numbered=True, analysis=frozenset({"journey", "faqs"}), group=LATE_GROUP,
        narrative={"report": ("digital_transformation_narrative", "notifications_narrative")},
        blocks={"digital_transformation_narrative": frozenset({"VALIDATED_FAQS"}),
                "notifications_narrative": frozenset({"NOTIFICATION_OPPORTUNITIES", "PREVENTABLE"})},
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
        always=frozenset({"methodology_note"}),
        blocks={"event_narratives": frozenset({"EVENTS"}), "friction_points": frozenset({"JOURNEY_MAP"})},
    ),
)

#: Every section, enabled or not, by key, in report order.
SECTIONS: dict[str, Section] = {s.key: s for s in _ALL}


def section(key: Any) -> Section:
    """The entry for a ``ReportSection`` or a key."""
    return SECTIONS[str(getattr(key, "value", key))]


def _enabled() -> list[Section]:
    return [s for s in SECTIONS.values() if s.enabled]


def resolve(options: Any, settings: Any, warnings: list[BundleWarning]) -> list[str]:
    """The sections this run builds, in report order: the cover always; every core
    section the tenant did not hide and every optional one it switched on
    (``options.sections``); the root-cause sections only with root-cause extraction."""
    wanted = [s.key for s in _enabled() if s.key == RS.COVER.value or options.section_display(s.key).show]
    if not settings.root_cause_extraction:
        dropped = [s.key for s in _enabled() if s.needs_bundles and s.key in wanted and s.key in options.sections]
        if dropped:
            warnings.append(BundleWarning(
                code="section_omitted",
                message="Root-cause sections were requested but root-cause extraction (reference_lists.root_cause_extraction) is off, so they are left out.",
                detail={"sections": dropped, "input": "reference_lists.root_cause_extraction"},
            ))
        wanted = [k for k in wanted if not SECTIONS[k].needs_bundles]
    return wanted


def numbers(options: Any, settings: Any) -> dict[str, int]:
    """Each numbered section's number: its place among the numbered sections of the full
    report — the core and the optional sections switched on, less the root-cause
    sections when root-cause extraction is off. A section hidden, or left out for want of data, keeps its
    number unused, so the gap shows."""
    full = [s.key for s in _enabled() if s.numbered
            and (not s.optional or options.section_display(s.key).show)
            and (settings.root_cause_extraction or not s.needs_bundles)]
    return {key: i for i, key in enumerate(full, 1)}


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
        for part in PARTS:
            if s.key in keys:
                printed[part].update(s.fields(part))
            elif s.enabled:
                printed[part].update(f for f in s.fields(part) if f in s.always)
    return {part: set(model.model_fields) - printed[part] for part, model in PARTS.items()}


def gap_fields(metrics: dict[str, Any]) -> dict[str, set[str]]:
    """Per part, the narrative fields not written because the table (or the whole
    section) they describe was left empty by an optional column (``DATA_GAPS``)."""
    scopes = {g.get("scope") for g in metrics.get("DATA_GAPS") or []}
    out: dict[str, set[str]] = {part: set() for part in PARTS}
    for s in SECTIONS.values():
        if s.key in scopes:
            for part in PARTS:
                out[part].update(s.fields(part))
            continue
        for table, names in s.gap_fields.items():
            if table in scopes:
                for name in names:
                    out[part_of(name)].add(name)
    return out


def merge_fields(*parts: dict[str, set[str]] | None) -> dict[str, set[str]]:
    """Per part, the union of field sets."""
    out: dict[str, set[str]] = {part: set() for part in PARTS}
    for fields in parts:
        for part, names in (fields or {}).items():
            out[part] |= set(names)
    return out


def field_blocks() -> dict[str, frozenset[str]]:
    """Each narrative field → the context keys it describes (``Section.blocks``)."""
    return {name: keys for s in SECTIONS.values() for name, keys in s.blocks.items()}


def withheld_fields(unnamed_keys: Any) -> dict[str, set[str]]:
    """Per part, the narrative fields a language does not write: those that describe a
    context block carrying a name with none in that language. From the inputs only —
    hiding a table's section does not make its names safe for a block elsewhere."""
    keys = set(unnamed_keys)
    out: dict[str, set[str]] = {part: set() for part in PARTS}
    for s in SECTIONS.values():
        for name, reads in s.blocks.items():
            if reads & keys:
                out[next(part for part in PARTS if name in s.fields(part))].add(name)
    return out


#: The fields a section revision may change as a knock-on effect, on top of its own
#: section's: the ones that summarise or conclude over the whole report, so an edit
#: anywhere can leave them quoting prose that no longer exists. Every other section's
#: fields are out of reach — a revision's tool carries its section's fields and these,
#: and nothing else, so editing Section 01 can never rewrite Section 03.
COHERENCE_FIELDS: tuple[str, ...] = (
    "executive_summary", "comparative_analysis", "key_findings", "recommendations", "closing_statement",
)

#: Written from the data rather than revised: the cover tile's short category name.
NOT_REVISABLE: frozenset[str] = frozenset({"top_category_short"})


def part_of(name: str) -> str:
    """The narrative part a field belongs to."""
    return next(part for part, model in PARTS.items() if name in model.model_fields)


def revision_scope(key: Any, shown: list[str]) -> tuple[list[str], list[str]]:
    """What a revision of one section may change: the section's own fields, and the
    coherence fields a shown section prints (``COHERENCE_FIELDS``), each once."""
    spec = section(key)
    direct = [f for part in PARTS for f in spec.fields(part) if f not in NOT_REVISABLE]
    hidden = hidden_fields(shown)
    pool = [f for f in COHERENCE_FIELDS if f not in direct and f not in hidden[part_of(f)]]
    return direct, pool


def _fields_in(groups: set[str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {part: set() for part in PARTS}
    for s in SECTIONS.values():
        for part in PARTS:
            out[part].update(f for f in s.fields(part) if s.field_group(f) in groups)
    return out


def narrative_calls(shown: list[str], absent: dict[str, set[str]] | None = None) -> dict[str, Any]:
    """How the narrative is split for ``narratives.writer.write_narratives``.

    ``early_groups`` are the report-part field sets of groups A and B (one call each);
    ``early_hidden`` and ``late_hidden`` are what each of the two writer runs leaves out:
    everything hidden, the fields whose data is absent (``gap_fields``), plus the other
    run's fields.
    """
    hidden = merge_fields(hidden_fields(shown), absent)
    early, late = _fields_in(set(EARLY_GROUPS)), _fields_in({LATE_GROUP})
    every = {part: set(model.model_fields) for part, model in PARTS.items()}
    return {
        "early_groups": [_fields_in({g})["report"] for g in EARLY_GROUPS],
        "early_hidden": {part: hidden[part] | (every[part] - early[part]) for part in PARTS},
        "late_hidden": {part: hidden[part] | (every[part] - late[part]) for part in PARTS},
    }


def items(options: Any, settings: Any, contents: dict[str, dict[str, dict[str, list]]],
          metrics: dict[str, Any] | None = None) -> dict[RS, ReportSectionItems]:
    """The bundle's ``sections``: every section the tenant can ask for, printed or not.

    ``contents`` is what ``report.assemble.assemble_report`` printed, per language and
    section key. A section is available when the report printed it; otherwise it was
    hidden, needs root-cause extraction, or had no data. With the appendices hidden, the methodology still
    prints, and what it holds is listed on the appendices.
    """
    out: dict[RS, ReportSectionItems] = {}
    for key in RS:
        spec, view = section(key), options.section_display(key)
        held = {lang: c.get(key.value) or (c.get(METHODOLOGY) if key is RS.APPENDICES else None)
                for lang, c in contents.items()}
        first = next(iter(held.values()), None)
        if key is RS.COVER or any(key.value in c for c in contents.values()):
            reason = None
        elif not view.show:
            reason = AbsenceReason.HIDDEN
        elif spec.needs_bundles and not settings.root_cause_extraction:
            reason = AbsenceReason.ROOT_CAUSE_EXTRACTION_OFF
        else:
            reason = AbsenceReason.NO_DATA
        out[key] = ReportSectionItems(
            section=key, title_ar=spec.title["ar"], title_en=spec.title["en"],
            status=SectionStatus.ABSENT if reason else SectionStatus.AVAILABLE, absence_reason=reason,
            narrative_fields=[f for part in PARTS for f in spec.fields(part)],
            outputs=[k.value for k in SECTION_OUTPUTS.get(key, ())],
            tables=first["tables"] if first else [], charts=first["charts"] if first else [],
            display=view, data_notes={lang: h["notes"] for lang, h in held.items() if h},
            # The comparison prints in the executive summary: its changes, as CDA's comparison section returns them.
            changes=((metrics or {}).get("COMPARISON") or {}).get("changes") if key is RS.EXECUTIVE_SUMMARY else None,
        )
    return out
