"""
Revising one section of a report that already exists.

A run classifies every case, analyses the journey, detects the FAQs and writes the whole
narrative — minutes of model calls. Changing one paragraph should not cost that, so
this contract carries one section and one plain-language instruction, and the model
returns a *sparse patch*: the fields it actually changed, and nothing else.

The two halves of an edit are two calls to the same route, because the decision in
between is the caller's. ``instruction`` present asks for a proposal — a per-field
before/after diff and the reasoning, with no document written. ``instruction`` absent
asks for the Word reports to be rebuilt from the narratives supplied, which is where an
accepted change becomes a ``.docx``. Splitting it that way keeps a revision nobody
approved out of a downloadable report.

Nothing is stored between the calls. Where module 01 re-analyses the records on each
call, this service cannot do so cheaply or reproducibly (classification, umbrellas and
FAQs come from the model), so a revise request carries the run instead: the bundle's
``period``, ``metrics``, ``narratives`` and ``revision_basis``, sent back unchanged,
with the ``reference_lists``, ``options`` and ``entity`` the run was made with. The edit is grounded in those figures — the ones the report printed.

The narrative is written in Arabic and the English report is its translation, so a
revision is too: the Arabic is revised, and the fields it changed are translated with
the run's glossary. The two languages can therefore never disagree on a finding.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from .basis import RevisionBasis
from .entity import EntityInfo
from .enums import Language, ReportSection
from .narratives import ReportNarratives
from .period import Period
from .reference import ReferenceLists
from .requests import AnalysisOptions, MissingField, settings_moved
from .responses import BundleWarning, RunDocuments
from .settings import REQUIRED_SETTINGS
from .usage import RunUsage

__all__ = [
    "SECTION_NOT_REVISABLE",
    "FieldDiff",
    "ReviseSectionRequest",
    "RevisionBundle",
    "SectionRevision",
    "missing_revision_fields",
]

#: The validation error type, and the API error code it is reported under.
SECTION_NOT_REVISABLE = "section_not_revisable"

_INSTRUCTION_MAX = 4000


class ReviseSectionRequest(BaseModel):
    """Everything needed to revise one section, or to rebuild from an accepted one."""

    period: Period = Field(description="The bundle's ``period``, unchanged.")
    metrics: dict[str, Any] = Field(
        description="The bundle's ``metrics``, unchanged — the figures the report printed "
        "and the only ones a revision may quote."
    )
    revision_basis: RevisionBasis = Field(description="The bundle's ``revision_basis``, unchanged.")
    narratives: dict[Language, ReportNarratives] = Field(
        min_length=1,
        description="The report as it stands, keyed by language — the bundle's "
        "``narratives``, or that with an earlier revision merged in. A proposal revises "
        "the Arabic and translates what changed for each other language sent, so ``ar`` "
        "is required to propose; send ``en`` too to get its translation. A rebuild draws "
        "a document for each language sent.",
    )
    section: ReportSection = Field(
        description="Which section to revise. This bounds the edit: only the section's own "
        "fields may change to satisfy the instruction, plus the report-wide summary fields "
        "(executive summary, comparison, key findings, recommendations, closing statement) "
        "where the change left them inconsistent. In rebuild mode it is echoed and "
        "otherwise unused."
    )
    instruction: str | None = Field(
        default=None,
        max_length=_INSTRUCTION_MAX,
        description="What to change, in plain Arabic or English — 'lead with the digital "
        "share', 'shorten the timeliness paragraph'. Supplied: propose a revision and write "
        "no document. Omitted: rebuild the documents from ``narratives`` as sent, with no "
        "model call. A part that contradicts the data or a report rule is declined and "
        "explained in ``change_rationale``; the rest is carried out.",
    )
    reference_lists: ReferenceLists = Field(
        default_factory=ReferenceLists,
        description="The run's ``reference_lists``, as sent — ``taxonomy`` is required "
        "(the English names come from it), and the other fields a run requires.",
    )
    options: AnalysisOptions = Field(
        default_factory=AnalysisOptions,
        description="The run's ``options``, as sent: ``sections`` decides which sections "
        "may be revised and which summary fields a knock-on edit may touch; "
        "``chart_kinds`` how a rebuild draws the charts.",
    )
    entity: EntityInfo = Field(description="The run's ``entity``, as sent — the rebuilt cover's identity and logo.")

    @field_validator("instruction")
    @classmethod
    def _blank_instruction_is_none(cls, value: str | None) -> str | None:
        """A whitespace-only instruction is no instruction: an empty text box on the
        caller's side reads as a rebuild, not as a model call with nothing to do."""
        if value is None:
            return None
        return value.strip() or None

    @model_validator(mode="before")
    @classmethod
    def _settings_moved(cls, data):
        return settings_moved(data)

    @model_validator(mode="after")
    def _section_is_revisable(self) -> "ReviseSectionRequest":
        """Refuse a section there is nothing to revise in — before any model call.

        The cover holds display items and figures, not prose. A section hidden through
        ``options.sections`` prints nothing, and one the run did not print (root-cause
        extraction off, or no data) has no prose to revise.
        """
        section = self.section
        if section is ReportSection.COVER:
            raise PydanticCustomError(
                SECTION_NOT_REVISABLE,
                "The cover section cannot be revised: it holds display items and figures from the data, "
                "not model-written prose.",
                {"section": section.value},
            )
        if not self.options.section_display(section).show:
            raise PydanticCustomError(
                SECTION_NOT_REVISABLE,
                "The {section} section cannot be revised: it is hidden by options.sections, so the report "
                "does not print it.",
                {"section": section.value},
            )
        if section not in self.revision_basis.sections:
            raise PydanticCustomError(
                SECTION_NOT_REVISABLE,
                "The {section} section cannot be revised: the run did not print it (root-cause extraction "
                "was off, or it had no data).",
                {"section": section.value},
            )
        if self.instruction is not None and Language.AR not in self.narratives:
            raise ValueError(
                "A revision is written in Arabic and translated, so narratives must include 'ar' to propose one."
            )
        return self


class FieldDiff(BaseModel):
    """One field's before and after, and why it was touched."""

    before: Any = Field(
        description="The value as sent — a string for most fields, a list for the list "
        "fields (key findings, recommendations, initiatives, …)."
    )
    after: Any = Field(
        description="The value proposed. Apply it to accept the change, ignore it to "
        "decline: nothing is applied server-side."
    )
    kind: Literal["direct", "coherence"] = Field(
        description="'direct': the field belongs to the section named in the request. "
        "'coherence': a report-wide summary field the edit left inconsistent — accepting "
        "the direct changes without it can leave the executive summary quoting prose that "
        "no longer exists. ``change_rationale`` explains each one."
    )


class SectionRevision(BaseModel):
    """What is proposed for one language."""

    changed_fields: list[str] = Field(
        description="The fields revised — the keys of ``changes``, in the model's order. "
        "Recomputed, not echoed: a field named but not returned, or returned unchanged, "
        "is dropped from both."
    )
    change_rationale: str = Field(
        description="One or two sentences on any field touched beyond the section, and "
        "why; also where a declined part of the instruction is explained, citing the "
        "correct fact from the data. Read it whenever ``changes`` is empty or smaller "
        "than expected."
    )
    changes: dict[str, FieldDiff] = Field(
        default_factory=dict,
        description="The patch, keyed by narrative field name. Empty when nothing was "
        "changed — a valid answer, not a failure.",
    )


class RevisionBundle(BaseModel):
    """The complete output of one revise call, in either mode."""

    run_id: str = Field(
        description="Identifies this call: every log line it produced carries it, and in "
        "rebuild mode each stored document's key does. Fresh per call, so a rebuild files "
        "beside the original run's documents, never over them."
    )
    section: ReportSection = Field(description="The section named in the request, echoed.")
    period: Period = Field(description="The period sent, echoed.")
    proposal: dict[Language, SectionRevision] = Field(
        default_factory=dict,
        description="The proposed patch per language. Empty in rebuild mode. The English "
        "entry is the translation of the Arabic changes, field for field — except a field "
        "the English report does not write for want of English names, which stays empty.",
    )
    documents: RunDocuments = Field(
        default_factory=RunDocuments,
        description="Rebuild mode: the rebuilt Word reports and their report JSON, per "
        "language. Empty in propose mode — a proposal produces no document. The workbook "
        "and the labels are the run's and are not rebuilt.",
    )
    usage: RunUsage = Field(
        description="What this call's model calls consumed — one Arabic revision call (two "
        "with a corrective retry) and one translation call per language part in propose "
        "mode; none in rebuild mode, where the counts are zero and the cost is 0.0."
    )
    warnings: list[BundleWarning] = Field(
        default_factory=list,
        description="Non-fatal problems, with a run's codes. Beyond them, "
        "'no_changes_proposed': the model changed nothing — read ``change_rationale``; "
        "'revision_field_unusable': a revised field did not fit its shape and was left out "
        "of the proposal (``detail.fields``).",
    )


def missing_revision_fields(request: ReviseSectionRequest) -> list[MissingField]:
    """The run inputs a revision cannot do without: the required reference lists, as a
    run is refused without them (no records are sent)."""
    missing = [MissingField(f"reference_lists.{name}", label)
               for name, label in REQUIRED_SETTINGS.items() if getattr(request.reference_lists, name) is None]
    if request.reference_lists.taxonomy is None:
        missing.append(MissingField("reference_lists.taxonomy", "Classification taxonomy / التصنيف"))
    return missing
