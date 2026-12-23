"""The public contract for the Complaints Analytics API — input and output.

One flat namespace. Everything a caller needs to build a request or read a result is
importable from here, and importing it pulls in nothing but pydantic — no FastAPI, no
pandas.
"""
from __future__ import annotations

from ._coercion import OptionalFlag, OptionalNumber, OptionalStr, RequiredStr, is_blank
from .basis import RevisionBasis, RevisionUmbrella
from .charts import ChartKey, ChartKind, ChartSeries, ChartSpec
from .outputs import OutputAbsence, OutputKey, OutputStatus, ReportOutput
from .columns import (
    COLUMNS,
    LABEL_COLUMNS,
    REQUIRED_COLUMNS,
    SENSITIVE_COLUMNS,
    ColumnSpec,
    resolve_header,
)
from .display import AbsenceReason, ReportSectionItems, SectionDisplay, SectionStatus
from .catalogue import CATALOGUE_FAMILIES, TenantCatalogue
from .documents import (
    DOCX_CONTENT_TYPE,
    JSON_CONTENT_TYPE,
    XLSX_CONTENT_TYPE,
    DocumentRef,
)
from .entity import (
    NOVEAI_MAGENTA,
    NOVEAI_NAVY,
    STATUS_COLORS,
    TIMELINESS_COLORS,
    BrandColors,
    EntityInfo,
)
from .enums import METHODOLOGY, METHODOLOGY_TITLES, OPTIONAL_SECTIONS, SECTION_TITLES, JobStatus, Language, PeriodGranularity, ReportSection
from .jobs import JobAccepted, JobError, JobState
from .narratives import (
    AiUseCase,
    Axis,
    BundleNarrative,
    CategoryFocusNarrative,
    ComplaintsReportNarratives,
    Effort,
    Horizon,
    Initiative,
    ReportNarratives,
    SectionNarratives,
    TransformationAxis,
)
from .period import Period
from .records import HARD_REQUIRED_COLUMNS, ComplaintRecord, canonical_key
from .reference import (
    ComplaintCategory,
    ComplaintTaxonomy,
    FaqEntry,
    Guidebook,
    ComparisonBaseline,
    PeriodSnapshot,
    ReferenceLists,
    TaxonomyExample,
    Umbrella,
    UmbrellaSet,
)
from .requests import (
    LARGE_RUN_RECORDS,
    AnalysisOptions,
    GenerateComplaintsReportRequest,
    MissingField,
    missing_fields_message,
    missing_required_fields,
)
from .responses import (
    BundleWarning,
    ClassificationSummary,
    ComplaintsBundle,
    DeepReview,
    RunDocuments,
    UmbrellaProposal,
)
from .revisions import (
    SECTION_NOT_REVISABLE,
    FieldDiff,
    ReviseSectionRequest,
    RevisionBundle,
    SectionRevision,
    missing_revision_fields,
)
from .settings import (
    ComparisonBasis,
    DigitalChannelDefinition,
    RecordedType,
    SlaClass,
    SlaUnit,
    StatusVocabulary,
    TenantSettings,
    TimelinessFramework,
)
from .usage import RunUsage, StageUsage

__all__ = [
    "COLUMNS",
    "DOCX_CONTENT_TYPE",
    "HARD_REQUIRED_COLUMNS",
    "JSON_CONTENT_TYPE",
    "LABEL_COLUMNS",
    "LARGE_RUN_RECORDS",
    "METHODOLOGY",
    "METHODOLOGY_TITLES",
    "NOVEAI_MAGENTA",
    "NOVEAI_NAVY",
    "OPTIONAL_SECTIONS",
    "REQUIRED_COLUMNS",
    "SECTION_TITLES",
    "SENSITIVE_COLUMNS",
    "STATUS_COLORS",
    "TIMELINESS_COLORS",
    "XLSX_CONTENT_TYPE",
    "AbsenceReason",
    "AiUseCase",
    "AnalysisOptions",
    "Axis",
    "BrandColors",
    "BundleNarrative",
    "BundleWarning",
    "CategoryFocusNarrative",
    "ChartKey",
    "ChartKind",
    "ChartSeries",
    "ChartSpec",
    "OutputAbsence",
    "OutputKey",
    "OutputStatus",
    "ReportOutput",
    "ClassificationSummary",
    "ColumnSpec",
    "ComparisonBasis",
    "ComplaintCategory",
    "ComplaintRecord",
    "ComplaintTaxonomy",
    "ComplaintsBundle",
    "ComplaintsReportNarratives",
    "DeepReview",
    "DigitalChannelDefinition",
    "DocumentRef",
    "Effort",
    "EntityInfo",
    "TenantCatalogue",
    "CATALOGUE_FAMILIES",
    "FaqEntry",
    "GenerateComplaintsReportRequest",
    "Guidebook",
    "ComparisonBaseline",
    "Horizon",
    "Initiative",
    "JobAccepted",
    "JobError",
    "JobState",
    "JobStatus",
    "Language",
    "MissingField",
    "OptionalFlag",
    "OptionalNumber",
    "OptionalStr",
    "Period",
    "PeriodGranularity",
    "PeriodSnapshot",
    "RecordedType",
    "ReferenceLists",
    "ReportNarratives",
    "ReportSection",
    "ReviseSectionRequest",
    "RevisionBasis",
    "RevisionBundle",
    "RevisionUmbrella",
    "SECTION_NOT_REVISABLE",
    "SectionRevision",
    "FieldDiff",
    "missing_revision_fields",
    "ReportSectionItems",
    "RequiredStr",
    "RunDocuments",
    "RunUsage",
    "SectionDisplay",
    "SectionNarratives",
    "SectionStatus",
    "SlaClass",
    "SlaUnit",
    "StageUsage",
    "StatusVocabulary",
    "TaxonomyExample",
    "TenantSettings",
    "TimelinessFramework",
    "TransformationAxis",
    "Umbrella",
    "UmbrellaProposal",
    "UmbrellaSet",
    "canonical_key",
    "is_blank",
    "missing_fields_message",
    "missing_required_fields",
    "resolve_header",
]
