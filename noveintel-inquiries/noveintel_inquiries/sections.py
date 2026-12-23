"""
The report's sections — one entry each, and everything a run needs to know about one.

A section declares its title, whether it is numbered (01–05, fixed: a hidden section's
number is left unused), whether it needs root causes (root-cause extraction), what it needs from the
qualitative analysis, the narrative fields it prints and which narrative call writes
them, the context keys only it reads, the fields that print even when it is hidden and
the fields that go with its charts. The pipeline, the narrative writer and the assembler all read this table, so
adding a section is an entry here, a builder in ``report/assemble.BUILDERS`` and its
prompt lines; ``tests/test_sections.py`` fails when one of the three is missing.

``enabled=False`` marks the Definition Sheet sections the sample output does not have
(BO, 2026-10-14): the classification map's Fujairah subsections, the customer journey,
the guidebook digital gaps, the digital-transformation plan and the AI use cases. They
are real code — built and prompted — but never shown. Bringing one back is
``enabled=True`` here and its key in ``models.enums.ReportSection`` (with its title in
``SECTION_TITLES``), which is what lets a tenant ask for it; the test that pins the
enum to the enabled entries says so if one half is done without the other. No test
runs a disabled section, so test one before enabling it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import BundleWarning
from .models.display import AbsenceReason, ReportSectionItems, SectionStatus
from .models.outputs import SECTION_OUTPUTS
from .models.enums import METHODOLOGY, SECTION_TITLES, ReportSection as RS
from .models.narratives import InquiriesReportNarratives, SectionNarratives

__all__ = [
    "Section", "SECTIONS", "PARTS", "ANALYSIS_ITEMS", "EARLY_GROUPS", "LATE_GROUP",
    "section", "resolve", "numbers", "present", "items", "analysis_needed", "prune_context", "hidden_fields", "narrative_calls",
    "withheld_fields", "field_blocks", "gap_fields", "merge_fields", "COHERENCE_FIELDS", "NOT_REVISABLE", "part_of", "revision_scope",
]

#: The narrative's two parts: the Full Report Prompt's 29 fields, and the prose of the
#: retired sections, which that schema has no slot for.
PARTS: dict[str, Any] = {"report": InquiriesReportNarratives, "sections": SectionNarratives}

#: What the qualitative analysis (stage 3) can produce. Gaps need the journey's frictions.
ANALYSIS_ITEMS = ("journey", "faqs", "gaps")

# The narrative is written in calls that run side by side. Every field is written from
# the same figures and none reads another field's text, so the calls are independent:
#   A — the descriptive sections, before the analysis is in;
#   B — Sections 02 and 03 (root-cause extraction), before the analysis is in;
#   C — once the analysis is in: what uses it, and the conclusion, kept with the roadmap
#       so the recommendations and the initiatives are written together.
EARLY_GROUPS = ("A", "B")
LATE_GROUP = "C"


@dataclass(frozen=True)
class Section:
    key: str
    title: dict[str, str]
    numbered: bool = False
    enabled: bool = True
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
    #: A table an optional column can leave empty (``engine.gaps``) → the narrative field
    #: that describes it. With the table's gap the field is not written: a fixed note
    #: prints in its place. A gap on the whole section takes every field of it.
    gap_fields: dict[str, str] = field(default_factory=dict)

    def fields(self, part: str) -> tuple[str, ...]:
        return self.narrative.get(part, ())

    def field_group(self, name: str) -> str:
        return self.group_of.get(name, self.group)


def _active(key: RS, **kwargs: Any) -> Section:
    return Section(key=key.value, title=SECTION_TITLES[key], **kwargs)


# In report order. Retired entries sit where they would print if they came back.
_ALL: tuple[Section, ...] = (
    _active(RS.COVER, narrative={"report": ("top_service_short",)}, blocks={"top_service_short": frozenset({"KPI"})}),
    _active(
        RS.EXECUTIVE_SUMMARY,
        narrative={"report": ("intro_statement", "executive_summary", "comparative_analysis")},
        blocks={"comparative_analysis": frozenset({"previous_period"})},
    ),
    _active(
        RS.STATISTICS, numbered=True,
        narrative={"report": ("statistics_intro", "monthly_narrative", "main_service_narrative",
                              "sub_service_narrative", "transactions_ratio_narrative", "channel_narrative",
                              "recorded_vs_true_narrative", "timeliness_narrative")},
        reads=frozenset({"EVENTS"}),
        blocks={"monthly_narrative": frozenset({"MONTHLY"}), "main_service_narrative": frozenset({"MAIN_SERVICE"}),
                "sub_service_narrative": frozenset({"SUB_CLASS"}),
                "transactions_ratio_narrative": frozenset({"INQ_PER_100_TX"}),
                "channel_narrative": frozenset({"CHANNEL"}), "recorded_vs_true_narrative": frozenset({"RECORDED_VS_TRUE"}),
                "timeliness_narrative": frozenset({"TIMELINESS", "NEAR_OVER_BY_SERVICE"})},
        gap_fields={"channels": "channel_narrative", "recorded_vs_true": "recorded_vs_true_narrative",
                    "timeliness": "timeliness_narrative"},
    ),
    # The Definition Sheet's classification-map subsections Section 01 does not have: contact types and
    # reclassification, sub-classes by type, out-of-scope detections, severity,
    # departments and the owner level.
    Section(
        key="classification_map", title={"ar": "خريطة تصنيف الطلبات", "en": "Classification map"},
        numbered=True, enabled=False,
        narrative={"sections": ("contact_type_narrative", "reclassification_narrative",
                                "out_of_scope_narrative", "department_narrative")},
        reads=frozenset({"ACTUAL_TYPE", "RECORDED_VS_ACTUAL", "SUB_CLASS_BY_TYPE", "OUT_OF_SCOPE_DETECTED",
                         "DEPARTMENT", "SEVERITY"}),
        blocks={"contact_type_narrative": frozenset({"ACTUAL_TYPE", "SUB_CLASS_BY_TYPE"}),
                "out_of_scope_narrative": frozenset({"OUT_OF_SCOPE_DETECTED"}),
                "department_narrative": frozenset({"DEPARTMENT"})},
    ),
    _active(
        RS.SERVICE_FOCUS, numbered=True, needs_bundles=True, group="B",
        narrative={"report": ("service_focus_narratives",)},
        # The root-cause instructions are given whenever Section 02 or 03 is shown.
        reads=frozenset({"SERVICE_FOCUS", "ROOT_CAUSE_TOP", "BUNDLE_BY_SERVICE", "NEAR_OVER_BY_BUNDLE"}),
        blocks={"service_focus_narratives": frozenset({"SERVICE_FOCUS"})},
    ),
    _active(
        RS.ROOT_CAUSES, numbered=True, needs_bundles=True, group="B",
        narrative={"report": ("root_causes_intro", "bundle_distribution_narrative", "bundle_by_service_narrative",
                              "bundle_narratives", "top_root_causes_narrative", "timeliness_by_bundle_narrative")},
        reads=frozenset({"ROOT_CAUSE_TOP", "BUNDLE_BY_SERVICE", "NEAR_OVER_BY_BUNDLE"}),
        blocks={"bundle_distribution_narrative": frozenset({"BUNDLE"}),
                "bundle_by_service_narrative": frozenset({"BUNDLE_BY_SERVICE"}),
                "bundle_narratives": frozenset({"BUNDLE", "ROOT_CAUSE_TOP"}),
                "top_root_causes_narrative": frozenset({"ROOT_CAUSE_TOP"}),
                "timeliness_by_bundle_narrative": frozenset({"NEAR_OVER_BY_BUNDLE"})},
        gap_fields={"near_over_by_bundle": "timeliness_by_bundle_narrative"},
    ),
    Section(
        key="customer_journey", title={"ar": "التحديات في رحلة المتعامل", "en": "Customer journey frictions"},
        numbered=True, enabled=False, analysis=frozenset({"journey"}), group=LATE_GROUP,
        narrative={"sections": ("journey_narrative",)},
        reads=frozenset({"JOURNEY_MAP"}),
        blocks={"journey_narrative": frozenset({"JOURNEY_MAP"})},
    ),
    _active(
        RS.DIGITAL_CONTENT_OPPORTUNITIES, numbered=True, analysis=frozenset({"faqs"}), group=LATE_GROUP,
        narrative={"report": ("digital_opportunity_narrative", "priority_faqs")},
        reads=frozenset({"VALIDATED_FAQS", "FAQ_COVERAGE"}),
        blocks={"digital_opportunity_narrative": frozenset({"FAQ_COVERAGE", "DEFLECTABLE_PCT"}),
                "priority_faqs": frozenset({"VALIDATED_FAQS"})},
    ),
    # The guidebook gap table and the root causes behind the gaps. Its
    # digital-content part is Section 04.
    Section(
        key="digital_gaps", title={"ar": "تحليل الفجوات الرقمية", "en": "Digital gap analysis"},
        numbered=True, enabled=False, analysis=frozenset({"journey", "gaps"}), group=LATE_GROUP,
        narrative={"sections": ("digital_gaps_narrative", "gap_root_causes_narrative")},
        reads=frozenset({"JOURNEY_MAP", "GAP_TABLE"}),
        blocks={"digital_gaps_narrative": frozenset({"GAP_TABLE"}), "gap_root_causes_narrative": frozenset({"JOURNEY_MAP"})},
    ),
    Section(
        key="digital_transformation", title={"ar": "خطة التحويل الرقمي", "en": "Digital transformation plan"},
        numbered=True, enabled=False, analysis=frozenset({"journey", "faqs"}), group=LATE_GROUP,
        narrative={"sections": ("digital_transformation_narrative",)},
        reads=frozenset({"VALIDATED_FAQS", "NOTIFICATION_OPPORTUNITIES"}),
        blocks={"digital_transformation_narrative": frozenset({"VALIDATED_FAQS", "NOTIFICATION_OPPORTUNITIES"})},
    ),
    Section(
        key="ai_use_cases", title={"ar": "حالات الاستخدام بالذكاء الاصطناعي", "en": "Artificial intelligence use cases"},
        numbered=True, enabled=False, analysis=frozenset({"journey", "faqs"}), group=LATE_GROUP,
        narrative={"sections": ("ai_use_cases_intro", "ai_use_cases")},
        reads=frozenset({"INITIATIVE_SOURCES", "JOURNEY_MAP", "NOTIFICATION_OPPORTUNITIES", "VALIDATED_FAQS"}),
    ),
    # Initiatives cite frictions, notifications and FAQs.
    _active(
        RS.IMPROVEMENT_ROADMAP, numbered=True, analysis=frozenset({"journey", "faqs"}), group=LATE_GROUP,
        narrative={"report": ("roadmap_intro", "initiatives")},
        reads=frozenset({"INITIATIVE_SOURCES", "JOURNEY_MAP", "NOTIFICATION_OPPORTUNITIES", "VALIDATED_FAQS"}),
    ),
    _active(
        RS.CONCLUSION, group=LATE_GROUP,
        narrative={"report": ("key_findings", "recommendations", "closing_statement")},
    ),
    # Methodology · qualitative observations · the journey friction points. Only the
    # friction points wait for the analysis.
    _active(
        RS.APPENDICES, analysis=frozenset({"journey"}),
        narrative={"report": ("methodology_note", "event_narratives", "friction_points")},
        group_of={"friction_points": LATE_GROUP},
        reads=frozenset({"EVENTS", "JOURNEY_MAP"}),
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
    """The sections this run builds, in report order: the cover always; every other
    section the tenant did not hide (``options.sections``); the root-cause sections only
    with root-cause extraction; a section that is not enabled never."""
    wanted = [s.key for s in _enabled() if s.key == RS.COVER.value or options.section_display(s.key).show]
    if not settings.root_cause_extraction:
        asked = [s.key for s in _enabled() if s.needs_bundles and s.key in wanted and s.key in options.sections]
        if asked:
            warnings.append(BundleWarning(
                code="section_omitted",
                message="Root-cause sections were requested but root-cause extraction (reference_lists.root_cause_extraction) is off, so they are left out.",
                detail={"sections": asked, "input": "reference_lists.root_cause_extraction"},
            ))
        wanted = [k for k in wanted if not SECTIONS[k].needs_bundles]
    return wanted


def numbers(options: Any, settings: Any) -> dict[str, int]:
    """Each numbered section's number: its place among the numbered sections of the full
    report — every enabled one, less the root-cause sections when root-cause extraction is off. A section
    hidden, or left out for want of data, keeps its number unused, so the gap shows."""
    full = [s.key for s in _enabled() if s.numbered and (settings.root_cause_extraction or not s.needs_bundles)]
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
        for table, name in s.gap_fields.items():
            if table in scopes:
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

#: Written from the data rather than revised: the cover tile's short service name.
NOT_REVISABLE: frozenset[str] = frozenset({"top_service_short"})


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
