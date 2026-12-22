"""
The entry points: a request in, a bundle out.

``validate_records`` parses only — no model call, no cost — and answers "will this be
accepted, and what will the run see?" before a caller commits to minutes of work.

``generate_report`` runs the three layers (Prerequisites §0):

    parse ─► classify (rules → model → review; root-cause extraction: root causes → umbrellas)
          ─► the handling rules (SLA class and timeliness, handling outcome, rejection
             reason, duplicate indicator — on the tenant's registry and status values)
          ─► analyse (frictions, notifications, guidebook gaps) + detect FAQs, beside
             each other (as labels on the cases)
          ─► compute (every number, on frozen labels); the preventable cases are
             summed from the notification labels once the analysis is in
          ─► narrate (AR, prose only, checked against the numbers; EN translated)
          ─► assemble the shown sections ─► Word ×2, report JSON ×2, workbook, per-case labels

What lives here besides the wiring: the run id, per-step logging, the tenant identity
pack, usage accounting, failure classification, and storing artefacts softly.
"""
from __future__ import annotations

import asyncio
import binascii
import json
import logging
import re
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from pathlib import Path
from typing import Any, Callable, Iterator

from .models import (
    DOCX_CONTENT_TYPE,
    JSON_CONTENT_TYPE,
    XLSX_CONTENT_TYPE,
    BundleWarning,
    ChartKey,
    ChartKind,
    ChartSeries,
    ChartSpec,
    ClassificationSummary,
    DeepReview,
    EntityInfo,
    GenerateComplaintsReportRequest,
    ComplaintsBundle,
    Language,
    Period,
    ReportNarratives,
    RunDocuments,
    FieldDiff,
    ReviseSectionRequest,
    RevisionBasis,
    RevisionBundle,
    RevisionUmbrella,
    RunUsage,
    SectionRevision,
    StageUsage,
    UmbrellaProposal,
    missing_revision_fields,
    missing_required_fields,
)
from .models.charts import ALLOWED_KINDS, DEFAULT_KINDS
from .models.display import ReportSectionItems
from .models.enums import ReportSection
from . import sections
from .config import get_pricing_settings
from .engine.period import period_from_datetimes
from .exceptions import MissingInputs, RunAbandoned, StageFailure, UpstreamFailure
from .storage import DocumentStore, StorageError, build_key

__all__ = ["generate_report", "new_run_id", "validate_records", "check_inputs", "resolve_period", "revise_section", "RevisionBasisUnusable", "SectionNotRevisable"]

logger = logging.getLogger(__name__)

_ARTEFACT_TYPES = {".docx": DOCX_CONTENT_TYPE, ".xlsx": XLSX_CONTENT_TYPE, ".json": JSON_CONTENT_TYPE}
_REVIEW_IDS_INLINE = 500


def new_run_id() -> str:
    """Twelve hex characters: the job id, the log correlation id and part of every key."""
    return uuid.uuid4().hex[:12]


@contextmanager
def _step(run_id: str, description: str) -> Iterator[None]:
    logger.info("[%s] %s…", run_id, description)
    started = time.monotonic()
    try:
        yield
    except asyncio.CancelledError:
        logger.info("[%s] %s cancelled after %.1fs.", run_id, description, time.monotonic() - started)
        raise
    except Exception as exc:
        logger.error("[%s] %s failed after %.1fs: %s", run_id, description, time.monotonic() - started, exc)
        raise
    else:
        logger.info("[%s] %s done in %.1fs.", run_id, description, time.monotonic() - started)


# ── Inputs ────────────────────────────────────────────────────────────────────


def check_inputs(request: GenerateComplaintsReportRequest) -> None:
    """Refuse a request missing a required column, setting or the taxonomy."""
    missing = missing_required_fields(request)
    if missing:
        raise MissingInputs(missing)


def resolve_period(request: GenerateComplaintsReportRequest) -> Period:
    """The reporting window from the opening dates. ``ValueError`` when none is readable."""
    values = [r.opened_datetime for r in request.records if r.opened_datetime]
    return period_from_datetimes(values, request.options.granularity)


# ── Tenant identity ───────────────────────────────────────────────────────────


def _materialise_branding(entity: EntityInfo, workdir: Path) -> dict[str, Any]:
    """The identity pack as the renderers read it. A bad logo is dropped, not fatal."""
    branding: dict[str, Any] = {
        "name_ar": entity.name_ar,
        "name_en": entity.name_en,
        "name_short": entity.name_short,
        "center_name_ar": entity.center_name_ar,
        "center_name_en": entity.center_name_en,
        "brand": {"primary": entity.brand.primary, "secondary": entity.brand.secondary},
        "logo_path": None,
    }
    try:
        data = entity.logo_bytes()
    except (ValueError, OSError, binascii.Error) as exc:
        logger.warning("Ignoring an unreadable tenant logo: %s", exc)
        return branding
    if not data:
        return branding
    if entity.logo_path:
        branding["logo_path"] = entity.logo_path
        return branding
    logo = workdir / "logo.png"
    try:
        logo.write_bytes(data)
        branding["logo_path"] = str(logo)
    except OSError as exc:
        logger.warning("Could not write the tenant logo to %s: %s", logo, exc)
    return branding


# ── Usage ─────────────────────────────────────────────────────────────────────


def _summarise_usage(ledger: dict[str, Any]) -> tuple[RunUsage, list[BundleWarning]]:
    """Tokens and cost, priced from this deployment's configured rates (or null)."""
    pricing = get_pricing_settings()
    warnings: list[BundleWarning] = []
    input_tokens = int(ledger.get("input_tokens") or 0)
    output_tokens = int(ledger.get("output_tokens") or 0)
    calls = int(ledger.get("calls") or 0)

    def price(inp: int, out: int) -> float | None:
        if not pricing.configured:
            return None
        return inp / 1_000_000 * (pricing.input_cost_per_1m or 0.0) + out / 1_000_000 * (pricing.output_cost_per_1m or 0.0)

    if calls and not pricing.configured:
        warnings.append(BundleWarning(
            code="pricing_not_configured",
            message="The run's tokens were counted but could not be priced: set CORE42_INPUT_COST_PER_1M "
                    "and CORE42_OUTPUT_COST_PER_1M. The token figures are unaffected.",
        ))
    by_stage = {
        str(stage): StageUsage(
            calls=int(f.get("calls") or 0),
            input_tokens=int(f.get("input_tokens") or 0),
            output_tokens=int(f.get("output_tokens") or 0),
            cost=price(int(f.get("input_tokens") or 0), int(f.get("output_tokens") or 0)),
        )
        for stage, f in (ledger.get("by_stage") or {}).items()
    }
    return RunUsage(
        tokens=input_tokens + output_tokens, cost=price(input_tokens, output_tokens),
        input_tokens=input_tokens, output_tokens=output_tokens, calls=calls,
        model=ledger.get("model"), by_stage=by_stage,
    ), warnings


# ── Charts ────────────────────────────────────────────────────────────────────

CHART_KIND_NOT_SUPPORTED = "chart_kind_not_supported"


def _collect_charts(report: dict[str, Any]) -> list[ChartSpec]:
    """Every chart the report places, as renderer-agnostic specs, by key — drawn as the
    report draws it, so ``charts`` and the Word document agree."""
    known = {k.value for k in ChartKey}
    specs: list[ChartSpec] = []
    seen: set[str] = set()

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for chart in node.get("charts") or []:
                key = chart.get("key")
                if key in known and key not in seen:
                    seen.add(key)
                    specs.append(ChartSpec(
                        key=key,
                        kind=chart["type"],
                        title_ar=chart.get("title_ar", ""),
                        title_en=chart.get("title_en", ""),
                        categories_ar=chart.get("categories_ar", []),
                        categories_en=chart.get("categories_en", []),
                        series=[ChartSeries(name_ar=s.get("name_ar", ""), name_en=s.get("name_en", ""),
                                            values=[float(v or 0) for v in s.get("data", [])],
                                            colors=s.get("colors", []))
                                for s in chart.get("series", [])],
                    ))
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(report)
    return specs


def _chart_kind_warnings(report: dict[str, Any], requested: dict[ChartKey, ChartKind]) -> list[BundleWarning]:
    """CDA's ``chart_kind_not_supported``: a kind asked for in ``options.chart_kinds`` that
    the chart's data cannot take, so the chart was drawn as its default. A chart this run
    does not draw gets no warning — its absence is the data's, not the request's."""
    drawn = {spec.key for spec in _collect_charts(report)}
    warnings: list[BundleWarning] = []
    for key, wanted in requested.items():
        key, wanted = ChartKey(key), ChartKind(wanted)
        allowed = ALLOWED_KINDS[key]
        if key not in drawn or wanted in allowed:
            continue
        returned = DEFAULT_KINDS[key]
        warnings.append(BundleWarning(
            code=CHART_KIND_NOT_SUPPORTED,
            message=(f"'{key.value}' cannot be drawn as '{wanted.value}'; it was returned as its "
                     f"default '{returned.value}'. Allowed: {', '.join(k.value for k in allowed)}."),
            detail={"output": key.value, "requested": wanted.value, "returned": returned.value,
                    "allowed": [k.value for k in allowed]},
        ))
    return warnings


# ── Storage ───────────────────────────────────────────────────────────────────


async def _store_artefacts(run_id: str, entity: EntityInfo, period: Period, files: dict[str, Path],
                           store: DocumentStore | None) -> tuple[RunDocuments, list[BundleWarning]]:
    """Upload what the run produced. A storage failure is a warning, never a lost run."""
    documents = RunDocuments()
    warnings: list[BundleWarning] = []
    if store is None:
        warnings.append(BundleWarning(
            code="document_storage_failed",
            message="No document store is configured, so the run's artefacts were not kept. The analysis "
                    "is complete and is in this result; the files are not retrievable.",
            detail={"artefacts": sorted(files)},
        ))
        return documents, warnings

    async def upload(slot: str, path: Path):
        data = await asyncio.to_thread(path.read_bytes)
        key = build_key(entity, period, run_id, path.name)
        return slot, await store.put(key, data, _ARTEFACT_TYPES.get(path.suffix, "application/octet-stream"))

    pending = [upload(slot, p) for slot, p in files.items() if p.exists() and p.stat().st_size > 0]
    failed: list[str] = []
    for outcome in await asyncio.gather(*pending, return_exceptions=True):
        if isinstance(outcome, BaseException):
            if isinstance(outcome, (StorageError, OSError)):
                logger.error("[%s] Could not store an artefact: %s", run_id, outcome)
                failed.append(str(outcome))
                continue
            raise outcome
        slot, ref = outcome
        if slot == "workbook":
            documents.workbook = ref
        elif slot == "labels":
            documents.labels = ref
        elif slot.startswith("report_data_"):
            documents.report_data[Language(slot.rsplit("_", 1)[1])] = ref
        elif slot.startswith("report_"):
            documents.report[Language(slot.rsplit("_", 1)[1])] = ref
    if failed:
        warnings.append(BundleWarning(
            code="document_storage_failed",
            message=f"{len(failed)} artefact(s) were built but could not be stored and are absent from "
                    "``documents``. The analysis in this result is complete and unaffected.",
            detail={"failures": failed},
        ))
    return documents, warnings


# ── Validation ────────────────────────────────────────────────────────────────


def validate_records(request: GenerateComplaintsReportRequest) -> dict[str, Any]:
    """Parse only. No model call, no cost.

    Raises ``MissingInputs`` for a missing required field and ``ValueError`` when no
    opening date is readable — the same refusals a run would hit, found in milliseconds.
    """
    from .engine.parse import parse_records

    _tolerate_arabic_output()
    check_inputs(request)
    period = resolve_period(request)
    parsed = parse_records(request.records, request.settings,
                           (request.entity.name_ar, request.entity.name_en, request.entity.name_short or ""))
    return {
        "total_cases": parsed.log.in_scope_total,
        "period": period,
        "parse_log": parsed.log.as_dict(),
        "taxonomy": ((request.reference_lists.taxonomy.id or "tenant categories") if request.reference_lists.taxonomy
                     else "neutral_categories"),
        "root_cause_extraction": request.settings.root_cause_extraction,
    }


# ── The run ───────────────────────────────────────────────────────────────────


@dataclass
class _RunOutput:
    metrics: dict[str, Any]
    narratives: dict[Language, ReportNarratives]
    reports: dict[Language, dict[str, Any]]
    classification: ClassificationSummary
    snapshot: dict[str, Any]
    files: dict[str, Path]
    warnings: list[BundleWarning] = field(default_factory=list)
    total_cases: int = 0
    sections: dict[ReportSection, ReportSectionItems] = field(default_factory=dict)
    basis: RevisionBasis | None = None


async def generate_report(
    request: GenerateComplaintsReportRequest,
    *,
    store: DocumentStore | None = None,
    progress: Callable[..., None] | None = None,
    run_id: str | None = None,
) -> ComplaintsBundle:
    """Run the analysis and return the bundle.

    Raises ``MissingInputs`` / ``ValueError`` when the request cannot be analysed,
    ``UpstreamFailure`` when the model gateway failed the run, and ``StageFailure`` when
    a step could not finish for another reason. Everything else — storage, pricing, an
    English report that could not be written — is a warning in the bundle.
    """
    check_inputs(request)
    run_id = run_id or new_run_id()
    period = resolve_period(request)
    language = request.options.language
    logger.info("[%s] Starting a complaints run: %d records, %s, english=%s, root causes=%s.",
                run_id, len(request.records), period.label_en, request.options.include_english,
                request.settings.root_cause_extraction)

    with tempfile.TemporaryDirectory(prefix=f"complaints-{run_id}-") as tmp:
        workdir = Path(tmp)
        branding = _materialise_branding(request.entity, workdir)
        output, ledger = await asyncio.to_thread(_run_scoped, request, run_id, period, workdir, branding, progress)
        documents, store_warnings = await _store_artefacts(run_id, request.entity, period, output.files, store)

    warnings = output.warnings + store_warnings
    usage, usage_warnings = _summarise_usage(ledger)
    warnings += usage_warnings
    charts = _collect_charts(output.reports.get(Language.AR) or {})
    from .models import PeriodSnapshot

    logger.info("[%s] Finished: %d cases, %d chart(s), %d token(s) over %d call(s).",
                run_id, output.total_cases, len(charts), usage.tokens, usage.calls)
    return ComplaintsBundle(
        run_id=run_id,
        period=period,
        total_cases=output.total_cases,
        metrics=output.metrics,
        narratives=output.narratives,
        classification=output.classification,
        charts=charts,
        report=output.reports,
        sections=output.sections,
        revision_basis=output.basis,
        documents=documents,
        snapshot=PeriodSnapshot.model_validate(output.snapshot),
        usage=usage,
        warnings=warnings,
        primary_language=language,
    )


def _read_ledger() -> dict[str, Any]:
    from .core42 import token_summary

    try:
        return token_summary()
    except Exception as exc:
        logger.warning("Could not read the token ledger: %s", exc)
        return {}


def _tolerate_arabic_output() -> None:
    """Let stdout/stderr carry Arabic on a cp1252 Windows stream."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower()
        if encoding.replace("-", "").replace("_", "") == "utf8":
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass


def _run_scoped(request, run_id, period, workdir, branding, progress):
    """The blocking run, inside its own token ledger."""
    from .core42.tokens import run_scope


    _tolerate_arabic_output()
    with run_scope():
        try:
            output = _run(request, run_id, period, workdir, branding, progress)
        except (StageFailure, MissingInputs, ValueError, RunAbandoned):
            raise
        except Exception as exc:
            stage = getattr(exc, "_stage", "pipeline")
            logger.exception("[%s] %s failed", run_id, stage)
            if int(_read_ledger().get("gateway_failures") or 0):
                raise UpstreamFailure(stage) from exc
            raise StageFailure(stage, _caller_safe(stage, run_id)) from exc
        return output, _read_ledger()


def _caller_safe(stage: str, run_id: str) -> str:
    """Exception text can carry a fragment of a record; the caller gets the run id instead."""
    return f"{stage} failed with an internal error. The detail is in the service log under run id {run_id}."


@contextmanager
def _named(stage: str) -> Iterator[None]:
    try:
        yield
    except (StageFailure, MissingInputs):
        raise
    except Exception as exc:
        try:
            exc._stage = stage  # type: ignore[attr-defined]
        except AttributeError:
            pass
        raise


def _run(request: GenerateComplaintsReportRequest, run_id: str, period: Period, workdir: Path,
         branding: dict[str, Any], progress: Callable[..., None] | None) -> _RunOutput:
    """The stages in order. The analysis and FAQ detection run beside umbrella discovery,
    the figures and the early narrative; the English translation runs beside the Arabic
    documents."""
    from .core42.tokens import ScopedThreadPoolExecutor

    run = _Run(request, run_id, period, workdir, branding, progress)
    run.parse()
    run.classify()
    run.apply_rules()
    run.choose_sections()

    # Two workers: the journey analysis and FAQ detection, both from stage 3.
    analysis_pool = ScopedThreadPoolExecutor(max_workers=2)
    translation_pool = ScopedThreadPoolExecutor(max_workers=4)
    try:
        analysis_job = run.start_analysis(analysis_pool)
        faq_job = run.start_faqs(analysis_pool)
        run.discover_umbrellas()
        run.compute()
        run.settle_sections()
        outcome_ar = run.narrate(analysis_job, faq_job, translation_pool)
    except BaseException:
        run._stop_umbrellas()
        analysis_pool.shutdown(wait=False, cancel_futures=True)
        translation_pool.shutdown(wait=False, cancel_futures=True)
        raise
    analysis_pool.shutdown(wait=False)

    if outcome_ar.narratives is None:
        translation_pool.shutdown(wait=False, cancel_futures=True)
        if int(_read_ledger().get("gateway_failures") or 0):
            raise UpstreamFailure("narratives")
        raise StageFailure("narratives", "The Arabic narrative could not be written. The detail is in the service log under run id " + run_id + ".")
    try:
        run.render(outcome_ar)
    finally:
        translation_pool.shutdown(wait=True, cancel_futures=True)
    return run.output()


class _Run:
    """One run's state, handed from stage to stage.

    Each method is a stage of ``_run`` and sets what the later ones read. Two stages
    report at once from stage 3 on (umbrellas beside the analysis, the translation
    beside the documents), so progress only ever moves forward.
    """

    def __init__(self, request: GenerateComplaintsReportRequest, run_id: str, period: Period, workdir: Path,
                 branding: dict[str, Any], progress: Callable[..., None] | None) -> None:
        self.request, self.run_id, self.period, self.workdir, self.branding = request, run_id, period, workdir, branding
        self.settings = request.settings
        self.refs = request.reference_lists
        self.entity = request.entity
        self.warnings: list[BundleWarning] = []
        self._progress = progress
        self._progress_lock = threading.Lock()
        self._reached = 0.0

    def report(self, fraction: float, ar: str, en: str) -> None:
        if not self._progress:
            return
        with self._progress_lock:
            if fraction < self._reached:
                return
            self._reached = fraction
        self._progress(fraction, ar, en)

    # ── Layer 1a: parse ───────────────────────────────────────────────────────

    def parse(self) -> None:
        from .engine.parse import parse_records
        from .engine.taxonomy import load_taxonomy

        entity = self.entity
        self.report(0.05, "التحقق من البيانات وتنقيتها", "Stage 1: Parsing and cleansing the cases")
        with _step(self.run_id, "Parsing"), _named("parsing"):
            self.parsed = parse_records(self.request.records, self.settings, (entity.name_ar, entity.name_en, entity.name_short or ""))
            self.cases = self.parsed.cases
            if not self.cases:
                raise ValueError(
                    "No complaint remained after removing rows without a case id, duplicates and recorded types "
                    f"other than complaints. The parse log: {json.dumps(self.parsed.log.as_dict(), ensure_ascii=False)[:600]}"
                )
            self.tax = load_taxonomy(self.refs.taxonomy)

    # ── Layer 2: classify ─────────────────────────────────────────────────────

    def classify(self) -> None:
        from .classification.classify import classify_cases
        from .engine.compute import Umbrella

        carried = [
            Umbrella(id=u.id, name_ar=u.name_ar, name_en=u.name_en or "", meaning_ar=u.meaning_ar or "",
                     meaning_en=u.meaning_en or "", carried=True)
            for u in (self.refs.umbrellas.umbrellas if self.refs.umbrellas else [])
        ]
        self.report(0.1, "تصنيف الحالات", "Stage 2: Classifying the cases")
        with _step(self.run_id, "Classification"), _named("classification"):
            try:
                classified = classify_cases(self.cases, self.tax, self.settings, entity_name=self.entity.name_en,
                                            carried_umbrellas=carried, progress=self.report,
                                            before_review=self._start_umbrellas)
            except BaseException:
                self._stop_umbrellas()
                raise
            if classified.routed_to_model and classified.model_unavailable == classified.routed_to_model:
                self._stop_umbrellas()
                if int(_read_ledger().get("gateway_failures") or 0):
                    raise UpstreamFailure("classification")
                raise StageFailure("classification", "The model returned no usable classification for any routed case.")
        self.classified = classified

    # ── Layer 1: the rules over the columns ──────────────────────────

    def apply_rules(self) -> None:
        """SLA class, deadline, on time and overdue (as of the period end), the handling
        outcome, the rejection reason and the duplicate indicator. The rejection reason reads the category,
        so this follows classification."""
        from .engine.handling import apply_handling, period_close

        with _step(self.run_id, "Handling rules"), _named("computing"):
            apply_handling(self.cases, self.settings, self.tax, period_close(self.period), self.refs)

    # Umbrella discovery starts on the first pass's root causes and runs beside the deep
    # review; ``discover_umbrellas`` files what the review rewrote and bundles every case.
    _umbrella_pool = None
    _umbrella_job = None
    _discovery = None

    def _start_umbrellas(self, registry, counts) -> None:
        from .classification.umbrellas import UmbrellaDiscovery
        from .core42.tokens import ScopedThreadPoolExecutor

        self._discovery = UmbrellaDiscovery(registry, self.settings.umbrella_range(),
                                            service_names=list(self.tax.names))
        self._umbrella_pool = ScopedThreadPoolExecutor(max_workers=1)
        self._umbrella_job = self._umbrella_pool.submit(self._discovery.file, counts)

    def _stop_umbrellas(self) -> None:
        if self._umbrella_pool is not None:
            self._umbrella_pool.shutdown(wait=False, cancel_futures=True)

    def choose_sections(self) -> None:
        """Which sections the tenant asked for, and what they need from the analysis."""
        self.shown = sections.resolve(self.request.options, self.settings, self.warnings)
        self.numbers = sections.numbers(self.request.options, self.settings)
        self.needs = sections.analysis_needed(self.shown)

    # ── Stage 3: the qualitative analysis, in the background ──────────────────
    # Only the sections in ``sections.SECTIONS`` that declare an analysis item use it.
    # Everything else — umbrella grouping, the figures, and the narrative of the sections
    # that do not need it — goes ahead without waiting.

    def start_analysis(self, pool) -> Any:
        from .analysis.analyse import analyse

        self.report(0.44, "تحليل رحلة المتعامل وتجميع الحزم", "Stage 3: Analysis and umbrella discovery")
        return pool.submit(
            _staged, "analysis", analyse, self.cases, settings=self.settings, entity=self.entity.name_en,
            guidebook=self.refs.guidebook, progress=self.report,
            journey=self.needs["journey"], gaps=self.needs["gaps"],
        )

    # ── Stage 3b: FAQ detection, beside the analysis ──────────────────────────

    def start_faqs(self, pool) -> Any:
        """The priority FAQs, beside compute and the early narrative. Its labels are
        written on the cases; ``narrate`` reads them once the job is in."""
        from .analysis.faqs import detect_faqs

        if not self.needs["faqs"]:
            return None
        return pool.submit(
            _staged, "analysis", detect_faqs, self.cases, settings=self.settings,
            catalogue=self.refs.faq_catalogue, entity=self.entity.name_en,
            progress=self.report,
        )

    def discover_umbrellas(self) -> None:
        from .classification.classify import group_umbrellas

        with _step(self.run_id, "Umbrella discovery"):
            try:
                if self._umbrella_job is not None:
                    _staged("classification", self._umbrella_job.result)
            finally:
                self._stop_umbrellas()
            _staged("classification", group_umbrellas, self.cases, self.classified, self.tax, self.settings,
                    progress=self.report, discovery=self._discovery)
        self.umbrellas = self.classified.umbrellas

    # ── Layer 1b: compute — needs the umbrellas, never the analysis ───────────

    def compute(self) -> None:
        from .analysis.analyse import recurring_patterns
        from .engine.compute import ComputeInputs, compute

        refs, log = self.refs, self.parsed.log
        self.report(0.62, "احتساب المؤشرات", "Stage 4: Computing the figures")
        with _step(self.run_id, "Computing"), _named("computing"):
            metrics = compute(ComputeInputs(
                cases=self.cases, settings=self.settings, taxonomy=self.tax, period=self.period, parse_log=log,
                reference=refs, history=self.request.history, umbrellas=self.umbrellas,
                umbrella_set_version=(refs.umbrellas.version if refs.umbrellas else None),
                entity_name_ar=self.entity.name_ar, entity_name_en=self.entity.name_en,
            ))
            metrics["PATTERNS"] = recurring_patterns(self.cases)
            metrics["CLASSIFICATION_QUALITY"]["routed_to_model"] = self.classified.routed_to_model
            metrics["CLASSIFICATION_QUALITY"]["model_unavailable"] = self.classified.model_unavailable
            self.snapshot = metrics.pop("_SNAPSHOT")
        # The figures without the analysis: frozen from here on, so the early narrative
        # and its translation read a dict nothing else writes to.
        self.metrics_early = metrics
        self.metrics = metrics

    def settle_sections(self) -> None:
        """English availability, and the sections this run can actually produce.

        The English report is always produced when asked for: a name with no English
        withholds only the table that prints it (platform ruling of 2026-11-24, in place
        of Domain 01's whole-report rule — Lena, 2026-12-18)."""
        metrics = self.metrics_early
        self.english_on = bool(self.request.options.include_english)
        # The English halves recorded beside Arabic values ("Information - معلومات").
        self.recorded_en = {c.crm_service_ar: c.crm_service_en for c in self.cases if c.crm_service_ar and c.crm_service_en}

        self.shown = sections.present(self.shown, metrics)
        self._frame(metrics)

    def _frame(self, metrics: dict[str, Any]) -> None:
        """What the narrative reads of the sections shown: their titles, whether the
        root-cause instructions apply, and the Arabic localizer."""
        from .engine.localize import Localizer

        body = [k for k in self.shown if k != ReportSection.COVER]
        self.titles = {lang: [sections.section(k).title[lang] for k in body] for lang in ("ar", "en")}
        self.root_causes = bool(metrics.get("BUNDLE")) and any(sections.section(k).needs_bundles for k in self.shown)
        self.ar_loc = Localizer("ar", self.tax, self.umbrellas, {}, self.refs.sla_classes())

    # ── Layer 3: the Arabic narrative ─────────────────────────────────────────

    def narrate(self, analysis_job, faq_job, translation_pool) -> Any:
        """The Arabic narrative in three calls, each translated the moment it is final.

        Groups A and B need no analysis and start at once; group C (``sections.LATE_GROUP``)
        waits for it. ``self.metrics`` becomes the full figures once the analysis is in.
        """
        from .core42.tokens import ScopedThreadPoolExecutor
        from .narratives.translate import translate_labels
        from .narratives.writer import combine, write_narratives

        calls = sections.narrative_calls(self.shown)
        english = _English(self, translation_pool)
        english.add_stage("early", self.metrics_early, [])

        self.report(0.68, "كتابة التحليلات السردية", "Stage 5: Writing the narrative")
        with _step(self.run_id, "Arabic narrative"), ScopedThreadPoolExecutor(max_workers=3) as pool:
            to_translate = _labels_to_translate(self.metrics_early, self.umbrellas, self.tax, self.shown)
            english.ai_labels = set(to_translate) if self.english_on else set()
            if self.english_on and to_translate:
                english.labels_job = pool.submit(_staged, "narratives", translate_labels, to_translate)
            early_job = pool.submit(
                _staged, "narratives", write_narratives, self.arabic_context(self.metrics_early, []),
                root_causes=self.root_causes, sources=[], hidden=calls["early_hidden"],
                groups=calls["early_groups"], on_part=english.translator("early"),
            )

            with _step(self.run_id, "Waiting for the analysis"):
                analysis = analysis_job.result()
                faqs = self._faq_result(faq_job)
            self.analysis, self.faqs = analysis, faqs
            for message in analysis.warnings + faqs.warnings + self.classified.warnings:
                self.warnings.append(BundleWarning(code="partial_analysis", message=message))
            # The full figures: a new dict, so the early narrative's never changes under it.
            from .engine.compute import preventable

            prevented = preventable(self.cases, analysis.notifications) if analysis.notifications else None
            self.metrics = {
                **self.metrics_early,
                "JOURNEY_MAP": analysis.frictions,
                "NOTIFICATION_OPPORTUNITIES": analysis.notifications,
                "VALIDATED_FAQS": [q | {"evidence_case_ids": q["evidence_case_ids"][:20]} for q in faqs.priority],
                "GAP_TABLE": analysis.gaps,
                "PATTERNS": analysis.patterns,
                **({"PREVENTABLE": prevented} if prevented else {}),
                **({"GUIDEBOOK": analysis.guidebook} if analysis.guidebook else {}),
            }
            if prevented:
                self.snapshot["preventable_cases"] = prevented["count"]
            self.sources = _initiative_sources(self.metrics, self.umbrellas)
            english.add_stage("late", self.metrics, self.sources)
            late_job = pool.submit(
                _staged, "narratives", write_narratives, self.arabic_context(self.metrics, self.sources),
                root_causes=self.root_causes,                 sources=[{**x, "name": x["name_ar"]} for x in self.sources], hidden=calls["late_hidden"],
                on_part=english.translator("late"),
            )
            early, late = early_job.result(), late_job.result()
        self.english = english
        self.en_loc = english.side("late")["loc"]
        return combine(early.units + late.units)

    def _faq_result(self, faq_job) -> Any:
        """The FAQ job's result; a failure leaves the plan without FAQs, with a warning."""
        from .analysis.faqs import FaqResult

        if faq_job is None:
            return FaqResult()
        try:
            return faq_job.result()
        except RunAbandoned:
            raise
        except Exception as exc:
            logger.warning("[%s] FAQ detection failed: %s", self.run_id, exc)
            for case in self.cases:
                case.faq_id = case.faq_status = case.faq_match = None
            return FaqResult(warnings=[f"FAQ detection failed ({type(exc).__name__}); the transformation plan has no FAQs."])

    def arabic_context(self, metrics: dict[str, Any], sources: list[dict[str, Any]]) -> dict[str, Any]:
        from .narratives.context import build_context

        return sections.prune_context(build_context(
            metrics, "ar", self.ar_loc, entity_name=self.entity.name_ar, vision=self.entity.closing_statement,
            sections=self.titles["ar"], initiative_sources=sources,
            initiatives_count=self.settings.initiatives_count,
        ), self.shown)

    # ── Assemble and render — the Arabic side while the translation runs ──────

    def render(self, outcome_ar) -> None:
        from .analysis.analyse import guidebook_meta
        from .narratives.writer import combine
        from .report.workbook import write_workbook

        _narrative_warnings(self.warnings, "ar", outcome_ar)
        self.narratives: dict[Language, ReportNarratives] = {Language.AR: outcome_ar.narratives}
        self.reports: dict[Language, dict[str, Any]] = {}
        self.contents: dict[Language, dict[str, dict[str, list]]] = {}
        self.files: dict[str, Path] = {}
        refs, tax, umbrellas, classified = self.refs, self.tax, self.umbrellas, self.classified

        self.report(0.82, "إعداد التقارير والملفات", "Stage 6: Building the documents")
        with _step(self.run_id, "Assembling the documents"), _named("documents"):
            gb_meta = guidebook_meta(refs.guidebook) if refs.guidebook else None
            self.sources_meta = {
                "taxonomy": {"label": tax.label, "categories": len(tax.names)},
                "guidebook": gb_meta,
                "faq_catalogue": len(refs.faq_catalogue or []),
                "umbrella_set": {"count": len(refs.umbrellas.umbrellas), "version": refs.umbrellas.version} if refs.umbrellas and refs.umbrellas.umbrellas else None,
            }
            self.new_umbrellas = [u for u in umbrellas if u.new]
            self.method = {
                "frozen": classified.frozen.cases_with_frozen_labels, "routed": classified.routed_to_model,
                "corrected": classified.corrected + classified.root_cause_fixes,
                "duplicates": classified.duplicates_reused, "deep_reviewed": classified.deep_reviewed,
                "low_confidence": classified.low_confidence,
                "root_causes": bool(self.metrics.get("BUNDLE")), "umbrellas": len(umbrellas), "new_umbrellas": len(self.new_umbrellas),
            }
            self.umbrella_meta = [
                {"id": u.id, "order": i, "meaning_ar": u.meaning_ar, "meaning_en": u.meaning_en}
                for i, u in enumerate(umbrellas)
            ]

            self._render(Language.AR, outcome_ar.narratives, self.ar_loc)
            names = {u.id: u.name_ar for u in umbrellas}
            workbook_path = self.workdir / "cases.xlsx"
            # Owner names are staff names: carried only when agent-level reporting is on.
            workbook_columns = [
                c for c in self.parsed.log.columns_mapped
                if c != "owner" or self.settings.agent_level_reporting
            ]
            write_workbook(workbook_path, self.cases, workbook_columns, self.metrics, names, self.entity.brand.primary)
            self.files["workbook"] = workbook_path
            labels_path = self.workdir / "labels.json"
            labels_path.write_text(json.dumps(_labels_document(self.run_id, self.cases, tax, self.settings, umbrellas, refs),
                                              ensure_ascii=False, default=str), encoding="utf-8")
            self.files["labels"] = labels_path

            if self.english_on:
                with _step(self.run_id, "Waiting for the English translation"):
                    translated = [job.result() for job in self.english.jobs]
                # Complete only when every Arabic unit came back translated.
                outcome_en = combine(translated) if len(translated) == len(outcome_ar.units) else None
                if outcome_en is None or outcome_en.narratives is None:
                    self.warnings.append(BundleWarning(
                        code="english_export_unavailable",
                        message="The English translation did not complete, so no English report was produced. "
                                "The Arabic report is unaffected; retrying the run is safe.",
                    ))
                else:
                    self.narratives[Language.EN] = outcome_en.narratives
                    _narrative_warnings(self.warnings, "en", outcome_en)
                    withheld = {k: set(v) for k, v in self.english.names_withheld.items()}
                    self._render(Language.EN, outcome_en.narratives, self.en_loc, withheld)
                    if withheld:
                        self.warnings.append(_withheld_warning(self.run_id, withheld))

    def _render(self, lang: Language, narr: ReportNarratives, loc, withheld: dict[str, set[str]] | None = None) -> None:
        from .report.assemble import assemble_report
        from .report.word import build_document

        data = assemble_report(
            lang=lang.value, metrics=self.metrics, narratives=narr, loc=loc, en_loc=self.en_loc,
            entity=self.entity, period=self.period, settings=self.settings, method=self.method,
            sources_meta=self.sources_meta, initiative_sources=self.sources, umbrella_meta=self.umbrella_meta,
            primary=self.entity.brand.primary, secondary=self.entity.brand.secondary,
            branding=self.branding, shown=self.shown, chart_kinds=self.request.options.chart_kinds,
            display=self.request.options.sections, numbers=self.numbers, contents=self.contents.setdefault(lang, {}),
            withheld=withheld,
        )
        if lang is Language.AR:   # each chart once, whichever languages are drawn
            self.warnings += _chart_kind_warnings(data, self.request.options.chart_kinds)
        self.reports[lang] = data
        json_path = self.workdir / f"report_{lang.value}_data.json"
        json_path.write_text(json.dumps({k: v for k, v in data.items() if k != "branding"}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        docx_path = self.workdir / f"report_{lang.value}.docx"
        build_document(data, docx_path)
        self.files[f"report_{lang.value}"] = docx_path
        self.files[f"report_data_{lang.value}"] = json_path

    # ── The result ────────────────────────────────────────────────────────────

    def output(self) -> _RunOutput:
        from .engine.wording import PROVENANCE

        cases, settings, refs, warnings = self.cases, self.settings, self.refs, self.warnings
        classified, umbrellas, metrics = self.classified, self.umbrellas, self.metrics
        queue = [c for c in cases if c.low_confidence]

        # Warnings worth surfacing.
        if queue:
            warnings.append(BundleWarning(
                code="low_confidence_after_review",
                message=f"{len(queue)} case(s) stayed below the review threshold ({settings.review_threshold}) even "
                        "after the deep AI review. They are counted with their best available labels, the methodology "
                        "states how many, and the per-case labels document flags each one.",
                detail={"count": len(queue)},
            ))
        if self.new_umbrellas:
            warnings.append(BundleWarning(
                code="umbrellas_pending_confirmation",
                message=f"{len(self.new_umbrellas)} umbrella(s) were proposed this run. Store the run's umbrella set "
                        "and send it back as reference_lists.umbrellas next period, so the next run assigns to "
                        "the same umbrellas first. Nothing needs an admin's entry.",
                detail={"umbrellas": [u.name_ar for u in self.new_umbrellas]},
            ))
        if "digital_gaps" in self.shown and not refs.guidebook:
            warnings.append(BundleWarning(
                code="section_omitted",
                message="No service guidebook was provided, so the digital-gap table is omitted.",
                detail={"section": "digital_gaps", "input": "reference_lists.guidebook"},
            ))
        elif "digital_gaps" in self.shown and not _has_text(refs.guidebook):
            warnings.append(BundleWarning(
                code="section_omitted",
                message="The service guidebook arrived without its text (only its document details), so the "
                        "digital-gap table is omitted.",
                detail={"section": "digital_gaps", "input": "reference_lists.guidebook"},
            ))
        if not metrics["TIMELINESS"]["available"]:
            warnings.append(BundleWarning(
                code="section_not_available",
                message="Severity (severity), the closure date (closed_datetime) or the deadline registry is missing, so SLA classes "
                        "and timeliness read 'not available'. The run is otherwise complete.",
                detail={"outputs": ["TIMELINESS", "SLA_BANDS", "SLA_BY_CLASS"], "inputs": [
                    i for i, ok in (("severity", "severity" in self.parsed.log.columns_mapped),
                                    ("closed_datetime", "closed_datetime" in self.parsed.log.columns_mapped),
                                    ("reference_lists.deadline_registry", bool(refs.deadline_registry))) if not ok
                ] or ["severity", "closed_datetime"]},
            ))
        if not metrics["OUTCOME"]["available"]:
            warnings.append(BundleWarning(
                code="section_not_available",
                message="Status (status) or the status values are missing, so the handling outcome and the formal "
                        "rejection rate read 'not available'. The run is otherwise complete.",
                detail={"outputs": ["OUTCOME", "REJECTION", "REJECTION_REASONS"], "inputs": [
                    i for i, ok in (("status", "status" in self.parsed.log.columns_mapped),
                                    ("reference_lists.status_values", bool(refs.status_values))) if not ok
                ] or ["status"]},
            ))

        classification = ClassificationSummary(
            taxonomy=self.tax.label, llm_threshold=settings.llm_threshold, review_threshold=settings.review_threshold,
            provenance={PROVENANCE.get(k, k): v for k, v in _count(c.provenance for c in cases).items() if k},
            mean_confidence=metrics["CLASSIFICATION_QUALITY"]["mean_confidence"],
            deep_review=DeepReview(
                reviewed=classified.deep_reviewed, low_confidence=len(queue),
                duplicates_reused=classified.duplicates_reused,
                low_confidence_case_ids=[c.case_id for c in queue[:_REVIEW_IDS_INLINE]],
                truncated=len(queue) > _REVIEW_IDS_INLINE,
            ),
            umbrella_set_version=refs.umbrellas.version if refs.umbrellas else None,
            umbrellas=[
                UmbrellaProposal(
                    id=u.id, name_ar=u.name_ar, name_en=u.name_en or u.name_ar, meaning_ar=u.meaning_ar,
                    meaning_en=u.meaning_en, cases=sum(1 for c in cases if c.bundle == u.id), new=u.new,
                    member_root_causes=[rc for rc, _ in _count(c.root_cause for c in cases if c.bundle == u.id and c.root_cause).most_common(5)],
                )
                for u in umbrellas
            ] if metrics.get("BUNDLE") else [],
        )
        self.report(1.0, "اكتمل التحليل", "Stage 6: Analysis complete")
        return _RunOutput(metrics=metrics, narratives=self.narratives, reports=self.reports, classification=classification,
                          snapshot=self.snapshot, files=self.files, warnings=warnings, total_cases=len(cases),
                          sections=sections.items(self.request.options, settings, self.contents),
                          basis=self.basis())

    def basis(self) -> RevisionBasis:
        """What a section revision needs from this run besides its figures and prose."""
        side = self.english.side("late")
        return RevisionBasis(
            sections=[ReportSection(k) for k in self.shown],
            umbrellas=[RevisionUmbrella(id=u.id, name_ar=u.name_ar, name_en=u.name_en or "", meaning_ar=u.meaning_ar or "",
                                        meaning_en=u.meaning_en or "", new=u.new, carried=u.carried)
                       for u in self.umbrellas],
            label_translations=dict(side.get("translations") or {}),
            ai_labels=sorted(self.english.ai_labels),
            recorded_english=dict(self.recorded_en),
            initiative_sources=self.sources,
            method=self.method,
            sources_meta=self.sources_meta,
            umbrella_meta=self.umbrella_meta,
        )

    # ── A section revision: the run restored from what its bundle sent back ───

    @classmethod
    def restore(cls, request: ReviseSectionRequest, run_id: str, workdir: Path, branding: dict[str, Any]) -> "_Run":
        """The finished run a revision edits, rebuilt from its bundle's ``metrics`` and
        ``revision_basis`` and the run's own inputs — no case is parsed, classified or
        analysed again, so the figures are exactly the report's."""
        from .engine.compute import Umbrella
        from .engine.taxonomy import load_taxonomy

        basis = request.revision_basis
        run = cls(request, run_id, request.period, workdir, branding, None)  # type: ignore[arg-type]
        run.tax = load_taxonomy(run.refs.taxonomy)
        run.umbrellas = [Umbrella(**u.model_dump()) for u in basis.umbrellas]
        run.metrics = run.metrics_early = request.metrics
        run.shown = [s.value for s in basis.sections]
        run.numbers = sections.numbers(request.options, run.settings)
        run.sources = list(basis.initiative_sources)
        run.method, run.sources_meta, run.umbrella_meta = basis.method, basis.sources_meta, basis.umbrella_meta
        run.recorded_en = dict(basis.recorded_english)
        run.english_on = Language.EN in request.narratives
        run._frame(run.metrics)
        english = _English(run, None)
        english.translations = dict(basis.label_translations)
        english.ai_labels = set(basis.ai_labels)
        english.add_stage("late", run.metrics, run.sources)
        run.english = english
        run.en_loc = english.side("late")["loc"]
        run.reports, run.contents, run.files = {}, {}, {}
        return run

    def rebuild(self) -> "_RevisionOutput":
        """The documents, drawn from the narratives as sent — a person's edit is theirs to
        make — and the prose held to the checks a run's is, so the caller learns before
        publishing what a run would have flagged."""
        narratives = self.request.narratives
        self.report(0.5, "إعداد التقارير", "Rebuilding the documents")
        with _step(self.run_id, "Rebuilding the documents"):
            if Language.AR in narratives:
                self._render(Language.AR, narratives[Language.AR], self.ar_loc)
            if Language.EN in narratives:
                withheld: dict[str, set[str]] = {}
                self._render(Language.EN, narratives[Language.EN], self.en_loc, withheld)
                if withheld:
                    self.warnings.append(_withheld_warning(self.run_id, withheld))
        hidden = sections.hidden_fields(self.shown)
        for lang, narr in narratives.items():
            printed = {f: v for part in sections.PARTS for f, v in getattr(narr, part).model_dump(mode="json").items()
                       if f not in hidden[part]}
            self._sent_prose_warnings(lang, printed, self._context(lang))
        return _RevisionOutput(files=self.files, warnings=self.warnings)

    def _context(self, lang: Language) -> dict[str, Any]:
        """The data context the prose of one language is checked against — the run's."""
        if lang is Language.AR:
            return self.arabic_context(self.metrics, self.sources)
        return self.english.side("late")["late"]["context"]

    def _sent_prose_warnings(self, lang: Language, printed: dict[str, Any], context: dict[str, Any]) -> None:
        from .narratives.terms import banned_in
        from .narratives.writer import check_combined, check_figures

        name = "Arabic" if lang is Language.AR else "English"
        figures, combined, banned = check_figures(printed, context), check_combined(printed, context), banned_in(printed)
        if figures or combined:
            self.warnings.append(BundleWarning(
                code="narrative_unverified_figures",
                message=f"The {name} narrative sent carries figure(s) that are not in the run's figures, or adds "
                        "figures into a sum they do not give. It was printed as sent; check them before publishing.",
                detail={"language": lang.value, "figures": figures[:50], "combined": combined[:20]},
            ))
        if banned:
            self.warnings.append(BundleWarning(
                code="narrative_banned_term",
                message=f"The {name} narrative sent uses banned word(s). It was printed as sent; reword them before "
                        "publishing.",
                detail={"language": lang.value, "fields": banned},
            ))

    def propose(self) -> "_RevisionOutput":
        """One section's revision, proposed: the Arabic revised, its changes translated."""
        from .narratives.edit_prompts import build_edit_context, build_edit_system_prompt
        from .narratives.revision import revise_arabic, scope_fields
        from .narratives.writer import must_write

        request, key = self.request, self.request.section.value
        context = self._context(Language.AR)
        hidden = sections.hidden_fields(self.shown)
        direct, pool = sections.revision_scope(key, self.shown)
        absent = {part: set(model.model_fields) - set(must_write(context, model)) for part, model in sections.PARTS.items()}
        fields = scope_fields(direct, pool, absent)
        if not fields:
            raise SectionNotRevisable(
                f"The {key} section cannot be revised: none of its fields, nor the summary fields, can be written "
                "from this run's data."
            )
        arabic = request.narratives[Language.AR]
        current = {part: getattr(arabic, part).model_dump(mode="json") for part in sections.PARTS}
        printed = {f: v for part in sections.PARTS for f, v in current[part].items() if f not in hidden[part]}
        in_scope = {f for names in fields.values() for f in names}
        system = build_edit_system_prompt(
            key, direct=[f for f in direct if f in in_scope], pool=[f for f in pool if f in in_scope],
            absent=[f for f in direct if f not in in_scope], root_causes=self.root_causes,
        )
        content = build_edit_context(context, printed, key, request.instruction or "")
        self.report(0.2, "مراجعة القسم", "Revising the section")
        with _step(self.run_id, f"Revising {key}"):
            try:
                revision = revise_arabic(
                    system=system, content=content, fields=fields, current=current, context=context,
                    sources=[{**x, "name": x["name_ar"]} for x in self.sources], hidden=hidden,
                )
            except RunAbandoned:
                raise
            except Exception as exc:
                logger.warning("[%s] The revision call failed: %s", self.run_id, exc)
                raise UpstreamFailure("revision") from exc

        def kind(name: str) -> str:
            return "direct" if name in direct else "coherence"

        changes = {f: FieldDiff(before=current[sections.part_of(f)].get(f), after=revision.changes[f], kind=kind(f))
                   for f in revision.order}
        proposal = {Language.AR: SectionRevision(changed_fields=list(changes), change_rationale=revision.rationale,
                                                 changes=changes)}
        if revision.unusable:
            self.warnings.append(BundleWarning(
                code=REVISION_FIELD_UNUSABLE,
                message="The model revised field(s) in a shape the report cannot print; they are left out of the "
                        "proposal.",
                detail={"fields": sorted(revision.unusable)},
            ))
        _narrative_warnings(self.warnings, "ar", SimpleNamespace(
            unverified=revision.unverified, combined=revision.combined, incomplete=[], banned=revision.banned))
        if Language.EN in request.narratives and revision.changes:
            english = self._translate_revision(revision, kind)
            if english is not None:
                proposal[Language.EN] = english
        elif Language.EN in request.narratives:
            proposal[Language.EN] = SectionRevision(changed_fields=[], change_rationale=revision.rationale_en
                                                    or revision.rationale)
        if not revision.changes:
            self.warnings.append(BundleWarning(
                code=NO_CHANGES,
                message="No change was proposed. Read change_rationale: the request may have conflicted with the "
                        "data or a report rule, or asked for something the section already says.",
                detail={lang.value: rev.change_rationale for lang, rev in proposal.items()},
            ))
        return _RevisionOutput(proposal=proposal, warnings=self.warnings)

    def _translate_revision(self, revision: Any, kind: Callable[[str], str]) -> SectionRevision | None:
        """The English of the revised Arabic fields, as the run translated its own: the
        same glossary, stand-ins and withheld fields. None when the translation failed."""
        from .narratives.writer import translate_part

        side = self.english.side("late")["late"]
        before = self.request.narratives[Language.EN]
        after: dict[str, Any] = {}
        for part, model in sections.PARTS.items():
            arabic = {f: revision.changes[f] for f in revision.order if sections.part_of(f) == part}
            if not arabic:
                continue
            withheld = side["withheld"][part]
            send = {f: v for f, v in arabic.items() if v not in ("", []) and f not in withheld}
            self.english._note_withheld(side["gaps"], [f for f, v in arabic.items() if f in withheld and v not in ("", [])])
            outcome = None
            if send:
                with _step(self.run_id, f"Translating the revision ({part})"):
                    outcome = translate_part(part, send, context=side["context"], glossary=side["glossary"],
                                             sources=side["sources"], unit=f"revision.{part}", withheld=withheld,
                                             stand_ins=side["stand_ins"])
                if outcome.data is None:
                    self.warnings.append(BundleWarning(
                        code="english_export_unavailable",
                        message="The English translation of the proposal did not complete, so there is no English "
                                "proposal. The Arabic proposal is unaffected; retrying is safe.",
                    ))
                    return None
                _narrative_warnings(self.warnings, "en", outcome)
            for f in arabic:
                empty = [] if str(model.model_fields[f].annotation).startswith("list") else ""
                after[f] = outcome.data[f] if outcome is not None and f in send else empty
        if self.english.names_withheld:
            self.warnings.append(_withheld_warning(self.run_id, self.english.names_withheld))
        changes: dict[str, FieldDiff] = {}
        for f in revision.order:
            was = getattr(before, sections.part_of(f)).model_dump(mode="json").get(f)
            if after.get(f) != was:
                changes[f] = FieldDiff(before=was, after=after[f], kind=kind(f))
        return SectionRevision(changed_fields=list(changes), change_rationale=revision.rationale_en or revision.rationale,
                               changes=changes)


# ── Section revision ──────────────────────────────────────────────────────────

NO_CHANGES = "no_changes_proposed"
REVISION_FIELD_UNUSABLE = "revision_field_unusable"


class SectionNotRevisable(ValueError):
    """Nothing in the named section can be written from this run's data."""

    code = "section_not_revisable"


class RevisionBasisUnusable(ValueError):
    """The bundle parts sent back do not describe a report this service can rebuild."""

    code = "revision_basis_unusable"


@dataclass
class _RevisionOutput:
    proposal: dict[Language, SectionRevision] = field(default_factory=dict)
    files: dict[str, Path] = field(default_factory=dict)
    warnings: list[BundleWarning] = field(default_factory=list)


async def revise_section(request: ReviseSectionRequest, *, store: DocumentStore | None = None) -> RevisionBundle:
    """Propose a revision to one section, or rebuild the documents from an accepted one.

    Two modes on one function, selected by ``request.instruction``, because both need
    the run restored from what its bundle sent back, and doing that twice is how two
    copies drift apart. Propose makes one Arabic call (two with a corrective retry) and
    a translation call per part changed, and writes nothing; rebuild makes no call and
    writes the Word reports and their report JSON under a fresh run id. Nothing is read
    or kept beyond the request.

    Raises ``MissingInputs`` for a missing required setting or the taxonomy,
    ``SectionNotRevisable`` when none of the section's fields can be written from the
    data, ``RevisionBasisUnusable`` when the bundle parts do not fit together, and
    ``UpstreamFailure`` when the model gave no usable revision.
    """
    missing = missing_revision_fields(request)
    if missing:
        raise MissingInputs(missing)
    run_id = new_run_id()
    proposing = request.instruction is not None
    started = time.monotonic()
    logger.info("[%s] Starting a %s of the %s section (%s).", run_id, "revision" if proposing else "document rebuild",
                request.section.value, ", ".join(lang.value for lang in request.narratives))

    with tempfile.TemporaryDirectory(prefix=f"revision-{run_id}-") as tmp:
        workdir = Path(tmp)
        branding = {} if proposing else _materialise_branding(request.entity, workdir)
        output, ledger = await asyncio.to_thread(_revise_scoped, request, run_id, workdir, branding)
        documents, store_warnings = RunDocuments(), []
        if not proposing:
            documents, store_warnings = await _store_artefacts(run_id, request.entity, request.period, output.files, store)

    warnings = output.warnings + store_warnings
    usage, usage_warnings = _summarise_usage(ledger)
    warnings += usage_warnings
    if not usage.calls:
        usage.cost = 0.0   # no call made: free, not unpriced
    logger.info("[%s] %s in %.1fs — %s; %d token(s) over %d call(s)%s.", run_id,
                "Revision" if proposing else "Rebuild", time.monotonic() - started,
                "; ".join(f"{lang.value}: {len(rev.changes)} field(s)" for lang, rev in sorted(output.proposal.items()))
                if proposing else ", ".join(sorted(lang.value for lang in documents.report)) or "nothing stored",
                usage.tokens, usage.calls, f"; {len(warnings)} warning(s)" if warnings else "")
    return RevisionBundle(run_id=run_id, section=request.section, period=request.period, proposal=output.proposal,
                          documents=documents, usage=usage, warnings=warnings)


# A bundle part that does not fit the others fails as one of these while the run is
# restored or drawn — the caller's to fix, never the service's.
_SHAPE_ERRORS = (KeyError, TypeError, AttributeError, IndexError, ValueError)


def _revise_scoped(request: ReviseSectionRequest, run_id: str, workdir: Path,
                   branding: dict[str, Any]) -> tuple[_RevisionOutput, dict[str, Any]]:
    """The blocking revision, inside its own token ledger."""
    from .core42.tokens import run_scope

    _tolerate_arabic_output()
    with run_scope():
        try:
            run = _Run.restore(request, run_id, workdir, branding)
            output = run.propose() if request.instruction is not None else run.rebuild()
        except (StageFailure, MissingInputs, SectionNotRevisable, RunAbandoned):
            raise
        except _SHAPE_ERRORS as exc:
            logger.warning("[%s] The revision basis could not be used: %s: %s", run_id, type(exc).__name__, exc)
            raise RevisionBasisUnusable(
                "The bundle parts sent back (period, metrics, narratives, revision_basis) do not fit together, or do "
                "not fit the settings and reference lists sent. Send them unchanged from the run's bundle, with the "
                f"run's own inputs. The detail is in the service log under run id {run_id}."
            ) from exc
        except Exception as exc:
            logger.exception("[%s] The revision failed", run_id)
            if int(_read_ledger().get("gateway_failures") or 0):
                raise UpstreamFailure("revision") from exc
            raise StageFailure("revision", _caller_safe("revision", run_id)) from exc
        return output, _read_ledger()


    # ── A section revision: the run restored from what its bundle sent back ───

    @classmethod
    def restore(cls, request: ReviseSectionRequest, run_id: str, workdir: Path, branding: dict[str, Any]) -> "_Run":
        """The finished run a revision edits, rebuilt from its bundle's ``metrics`` and
        ``revision_basis`` and the run's own inputs — no case is parsed, classified or
        analysed again, so the figures are exactly the report's."""
        from .engine.compute import Umbrella
        from .engine.taxonomy import load_taxonomy

        basis = request.revision_basis
        run = cls(request, run_id, request.period, workdir, branding, None)  # type: ignore[arg-type]
        run.tax = load_taxonomy(run.refs.taxonomy)
        run.umbrellas = [Umbrella(**u.model_dump()) for u in basis.umbrellas]
        run.metrics = run.metrics_early = request.metrics
        run.shown = [s.value for s in basis.sections]
        run.numbers = sections.numbers(request.options, run.settings)
        run.sources = list(basis.initiative_sources)
        run.method, run.sources_meta, run.umbrella_meta = basis.method, basis.sources_meta, basis.umbrella_meta
        run.recorded_en = dict(basis.recorded_english)
        run.english_on = Language.EN in request.narratives
        run._frame(run.metrics)
        english = _English(run, None)
        english.translations = dict(basis.label_translations)
        english.ai_labels = set(basis.ai_labels)
        english.add_stage("late", run.metrics, run.sources)
        run.english = english
        run.en_loc = english.side("late")["loc"]
        run.reports, run.contents, run.files = {}, {}, {}
        return run

    def rebuild(self) -> "_RevisionOutput":
        """The documents, drawn from the narratives as sent — a person's edit is theirs to
        make — and the prose held to the checks a run's is, so the caller learns before
        publishing what a run would have flagged."""
        narratives = self.request.narratives
        self.report(0.5, "إعداد التقارير", "Rebuilding the documents")
        with _step(self.run_id, "Rebuilding the documents"):
            if Language.AR in narratives:
                self._render(Language.AR, narratives[Language.AR], self.ar_loc)
            if Language.EN in narratives:
                withheld: dict[str, set[str]] = {}
                self._render(Language.EN, narratives[Language.EN], self.en_loc, withheld)
                if withheld:
                    self.warnings.append(_withheld_warning(self.run_id, withheld))
        hidden = sections.hidden_fields(self.shown)
        for lang, narr in narratives.items():
            printed = {f: v for part in sections.PARTS for f, v in getattr(narr, part).model_dump(mode="json").items()
                       if f not in hidden[part]}
            self._sent_prose_warnings(lang, printed, self._context(lang))
        return _RevisionOutput(files=self.files, warnings=self.warnings)

    def _context(self, lang: Language) -> dict[str, Any]:
        """The data context the prose of one language is checked against — the run's."""
        if lang is Language.AR:
            return self.arabic_context(self.metrics, self.sources)
        return self.english.side("late")["late"]["context"]

    def _sent_prose_warnings(self, lang: Language, printed: dict[str, Any], context: dict[str, Any]) -> None:
        from .narratives.terms import banned_in
        from .narratives.writer import check_combined, check_figures

        name = "Arabic" if lang is Language.AR else "English"
        figures, combined, banned = check_figures(printed, context), check_combined(printed, context), banned_in(printed)
        if figures or combined:
            self.warnings.append(BundleWarning(
                code="narrative_unverified_figures",
                message=f"The {name} narrative sent carries figure(s) that are not in the run's figures, or adds "
                        "figures into a sum they do not give. It was printed as sent; check them before publishing.",
                detail={"language": lang.value, "figures": figures[:50], "combined": combined[:20]},
            ))
        if banned:
            self.warnings.append(BundleWarning(
                code="narrative_banned_term",
                message=f"The {name} narrative sent uses banned word(s). It was printed as sent; reword them before "
                        "publishing.",
                detail={"language": lang.value, "fields": banned},
            ))

    def propose(self) -> "_RevisionOutput":
        """One section's revision, proposed: the Arabic revised, its changes translated."""
        from .narratives.edit_prompts import build_edit_context, build_edit_system_prompt
        from .narratives.revision import revise_arabic, scope_fields
        from .narratives.writer import must_write

        request, key = self.request, self.request.section.value
        context = self._context(Language.AR)
        hidden = sections.hidden_fields(self.shown)
        direct, pool = sections.revision_scope(key, self.shown)
        absent = {part: set(model.model_fields) - set(must_write(context, model)) for part, model in sections.PARTS.items()}
        fields = scope_fields(direct, pool, absent)
        if not fields:
            raise SectionNotRevisable(
                f"The {key} section cannot be revised: none of its fields, nor the summary fields, can be written "
                "from this run's data."
            )
        arabic = request.narratives[Language.AR]
        current = {part: getattr(arabic, part).model_dump(mode="json") for part in sections.PARTS}
        printed = {f: v for part in sections.PARTS for f, v in current[part].items() if f not in hidden[part]}
        in_scope = {f for names in fields.values() for f in names}
        system = build_edit_system_prompt(
            key, direct=[f for f in direct if f in in_scope], pool=[f for f in pool if f in in_scope],
            absent=[f for f in direct if f not in in_scope], root_causes=self.root_causes,
            # The field notes filled as the run's writer filled them.
            initiatives_count=context.get("INITIATIVES_COUNT", 6),
            catalogue=any("published" in q for q in context.get("VALIDATED_FAQS", [])),
        )
        content = build_edit_context(context, printed, key, request.instruction or "")
        self.report(0.2, "مراجعة القسم", "Revising the section")
        with _step(self.run_id, f"Revising {key}"):
            try:
                revision = revise_arabic(
                    system=system, content=content, fields=fields, current=current, context=context,
                    sources=[{**x, "name": x["name_ar"]} for x in self.sources], hidden=hidden,
                )
            except RunAbandoned:
                raise
            except Exception as exc:
                logger.warning("[%s] The revision call failed: %s", self.run_id, exc)
                raise UpstreamFailure("revision") from exc

        def kind(name: str) -> str:
            return "direct" if name in direct else "coherence"

        changes = {f: FieldDiff(before=current[sections.part_of(f)].get(f), after=revision.changes[f], kind=kind(f))
                   for f in revision.order}
        proposal = {Language.AR: SectionRevision(changed_fields=list(changes), change_rationale=revision.rationale,
                                                 changes=changes)}
        if revision.unusable:
            self.warnings.append(BundleWarning(
                code=REVISION_FIELD_UNUSABLE,
                message="The model revised field(s) in a shape the report cannot print; they are left out of the "
                        "proposal.",
                detail={"fields": sorted(revision.unusable)},
            ))
        _narrative_warnings(self.warnings, "ar", SimpleNamespace(
            unverified=revision.unverified, combined=revision.combined, incomplete=[], banned=revision.banned))
        if Language.EN in request.narratives and revision.changes:
            english = self._translate_revision(revision, kind)
            if english is not None:
                proposal[Language.EN] = english
        elif Language.EN in request.narratives:
            proposal[Language.EN] = SectionRevision(changed_fields=[], change_rationale=revision.rationale_en
                                                    or revision.rationale)
        if not revision.changes:
            self.warnings.append(BundleWarning(
                code=NO_CHANGES,
                message="No change was proposed. Read change_rationale: the request may have conflicted with the "
                        "data or a report rule, or asked for something the section already says.",
                detail={lang.value: rev.change_rationale for lang, rev in proposal.items()},
            ))
        return _RevisionOutput(proposal=proposal, warnings=self.warnings)

    def _translate_revision(self, revision: Any, kind: Callable[[str], str]) -> SectionRevision | None:
        """The English of the revised Arabic fields, as the run translated its own: the
        same glossary, stand-ins and withheld fields. None when the translation failed."""
        from .narratives.writer import translate_part

        side = self.english.side("late")["late"]
        before = self.request.narratives[Language.EN]
        after: dict[str, Any] = {}
        for part, model in sections.PARTS.items():
            arabic = {f: revision.changes[f] for f in revision.order if sections.part_of(f) == part}
            if not arabic:
                continue
            withheld = side["withheld"][part]
            send = {f: v for f, v in arabic.items() if v not in ("", []) and f not in withheld}
            self.english._note_withheld(side["gaps"], [f for f, v in arabic.items() if f in withheld and v not in ("", [])])
            outcome = None
            if send:
                with _step(self.run_id, f"Translating the revision ({part})"):
                    outcome = translate_part(part, send, context=side["context"], glossary=side["glossary"],
                                             sources=side["sources"], unit=f"revision.{part}", withheld=withheld,
                                             stand_ins=side["stand_ins"])
                if outcome.data is None:
                    self.warnings.append(BundleWarning(
                        code="english_export_unavailable",
                        message="The English translation of the proposal did not complete, so there is no English "
                                "proposal. The Arabic proposal is unaffected; retrying is safe.",
                    ))
                    return None
                _narrative_warnings(self.warnings, "en", outcome)
            for f in arabic:
                empty = [] if str(model.model_fields[f].annotation).startswith("list") else ""
                after[f] = outcome.data[f] if outcome is not None and f in send else empty
        if self.english.names_withheld:
            self.warnings.append(_withheld_warning(self.run_id, self.english.names_withheld))
        changes: dict[str, FieldDiff] = {}
        for f in revision.order:
            was = getattr(before, sections.part_of(f)).model_dump(mode="json").get(f)
            if after.get(f) != was:
                changes[f] = FieldDiff(before=was, after=after[f], kind=kind(f))
        return SectionRevision(changed_fields=list(changes), change_rationale=revision.rationale_en or revision.rationale,
                               changes=changes)


# ── Section revision ──────────────────────────────────────────────────────────

NO_CHANGES = "no_changes_proposed"
REVISION_FIELD_UNUSABLE = "revision_field_unusable"


class SectionNotRevisable(ValueError):
    """Nothing in the named section can be written from this run's data."""

    code = "section_not_revisable"


class RevisionBasisUnusable(ValueError):
    """The bundle parts sent back do not describe a report this service can rebuild."""

    code = "revision_basis_unusable"


@dataclass
class _RevisionOutput:
    proposal: dict[Language, SectionRevision] = field(default_factory=dict)
    files: dict[str, Path] = field(default_factory=dict)
    warnings: list[BundleWarning] = field(default_factory=list)


async def revise_section(request: ReviseSectionRequest, *, store: DocumentStore | None = None) -> RevisionBundle:
    """Propose a revision to one section, or rebuild the documents from an accepted one.

    Two modes on one function, selected by ``request.instruction``, because both need
    the run restored from what its bundle sent back, and doing that twice is how two
    copies drift apart. Propose makes one Arabic call (two with a corrective retry) and
    a translation call per part changed, and writes nothing; rebuild makes no call and
    writes the Word reports and their report JSON under a fresh run id. Nothing is read
    or kept beyond the request.

    Raises ``MissingInputs`` for a missing required setting or the taxonomy,
    ``SectionNotRevisable`` when none of the section's fields can be written from the
    data, ``RevisionBasisUnusable`` when the bundle parts do not fit together, and
    ``UpstreamFailure`` when the model gave no usable revision.
    """
    missing = missing_revision_fields(request)
    if missing:
        raise MissingInputs(missing)
    run_id = new_run_id()
    proposing = request.instruction is not None
    started = time.monotonic()
    logger.info("[%s] Starting a %s of the %s section (%s).", run_id, "revision" if proposing else "document rebuild",
                request.section.value, ", ".join(lang.value for lang in request.narratives))

    with tempfile.TemporaryDirectory(prefix=f"revision-{run_id}-") as tmp:
        workdir = Path(tmp)
        branding = {} if proposing else _materialise_branding(request.entity, workdir)
        output, ledger = await asyncio.to_thread(_revise_scoped, request, run_id, workdir, branding)
        documents, store_warnings = RunDocuments(), []
        if not proposing:
            documents, store_warnings = await _store_artefacts(run_id, request.entity, request.period, output.files, store)

    warnings = output.warnings + store_warnings
    usage, usage_warnings = _summarise_usage(ledger)
    warnings += usage_warnings
    if not usage.calls:
        usage.cost = 0.0   # no call made: free, not unpriced
    logger.info("[%s] %s in %.1fs — %s; %d token(s) over %d call(s)%s.", run_id,
                "Revision" if proposing else "Rebuild", time.monotonic() - started,
                "; ".join(f"{lang.value}: {len(rev.changes)} field(s)" for lang, rev in sorted(output.proposal.items()))
                if proposing else ", ".join(sorted(lang.value for lang in documents.report)) or "nothing stored",
                usage.tokens, usage.calls, f"; {len(warnings)} warning(s)" if warnings else "")
    return RevisionBundle(run_id=run_id, section=request.section, period=request.period, proposal=output.proposal,
                          documents=documents, usage=usage, warnings=warnings)


# A bundle part that does not fit the others fails as one of these while the run is
# restored or drawn — the caller's to fix, never the service's.
_SHAPE_ERRORS = (KeyError, TypeError, AttributeError, IndexError, ValueError)


def _revise_scoped(request: ReviseSectionRequest, run_id: str, workdir: Path,
                   branding: dict[str, Any]) -> tuple[_RevisionOutput, dict[str, Any]]:
    """The blocking revision, inside its own token ledger."""
    from .core42.tokens import run_scope

    _tolerate_arabic_output()
    with run_scope():
        try:
            run = _Run.restore(request, run_id, workdir, branding)
            output = run.propose() if request.instruction is not None else run.rebuild()
        except (StageFailure, MissingInputs, SectionNotRevisable, RunAbandoned):
            raise
        except _SHAPE_ERRORS as exc:
            logger.warning("[%s] The revision basis could not be used: %s: %s", run_id, type(exc).__name__, exc)
            raise RevisionBasisUnusable(
                "The bundle parts sent back (period, metrics, narratives, revision_basis) do not fit together, or do "
                "not fit the settings and reference lists sent. Send them unchanged from the run's bundle, with the "
                f"run's own inputs. The detail is in the service log under run id {run_id}."
            ) from exc
        except Exception as exc:
            logger.exception("[%s] The revision failed", run_id)
            if int(_read_ledger().get("gateway_failures") or 0):
                raise UpstreamFailure("revision") from exc
            raise StageFailure("revision", _caller_safe("revision", run_id)) from exc
        return output, _read_ledger()


class _English:
    """The English side of the narrative: each finished Arabic unit is translated at once.

    Built lazily and once — the localizer when the first unit needs it (it waits for
    the label translations), and per stage ("early", "late") its context and glossary.
    Units finish on the writer's threads, hence the lock.
    """

    def __init__(self, run: _Run, pool) -> None:
        self.run = run
        self.pool = pool
        self.labels_job: Any = None
        #: A revision's English: the run's label translations, given rather than translated.
        self.translations: dict[str, str] | None = None
        self.ai_labels: set[str] = set()
        #: Names with no English behind a narrative field the English does not write, by family.
        self.names_withheld: dict[str, set[str]] = {}
        self.jobs: list[Any] = []
        self._stages: dict[str, dict[str, Any]] = {}
        self._side: dict[str, Any] = {}
        self._lock = threading.Lock()

    def add_stage(self, stage: str, metrics: dict[str, Any], sources: list[dict[str, Any]]) -> None:
        self._stages[stage] = {"metrics": metrics, "sources": sources}

    def side(self, stage: str) -> dict[str, Any]:
        """The English localizer, and per stage its context, glossary, the narrative fields
        it does not write and the stand-ins for names with no English — built once."""
        from .engine.localize import Localizer, unmark
        from .narratives.context import build_context

        run = self.run
        with self._lock:
            if "loc" not in self._side:
                translations = self.labels_job.result() if self.labels_job else dict(self.translations or {})
                for u in run.umbrellas:
                    if not u.name_en and u.name_ar in translations:
                        u.name_en = translations[u.name_ar]
                self._side.update(translations=translations, loc=Localizer(
                    "en", run.tax, run.umbrellas, translations, run.refs.sla_classes(), catalogue=run.entity.catalogue,
                    recorded=run.recorded_en, ai=self.ai_labels))
            if run.english_on and stage not in self._side:
                m, src, en_loc = self._stages[stage]["metrics"], self._stages[stage]["sources"], self._side["loc"]
                # Built with every name that has no English marked: which blocks carry one
                # decides the fields not written; the marks then come off, so the checks
                # read the context as before.
                full = build_context(
                    m, "en", en_loc.marked(), entity_name=run.entity.name_en, vision=run.entity.closing_statement,
                    sections=run.titles["en"], initiative_sources=src,
                    initiatives_count=run.settings.initiatives_count,
                )
                gaps, stand_ins = _english_gaps(full, en_loc)
                self._side[stage] = {
                    "context": sections.prune_context(unmark(full), run.shown),
                    "glossary": _glossary(m, run.tax, run.umbrellas, self._side["translations"], run.entity, run.period,
                                          run.ar_loc, en_loc),
                    "sources": [{**x, "name": _source_name_en(x)} for x in src],
                    "gaps": gaps,
                    "withheld": sections.english_withheld(gaps),
                    "stand_ins": stand_ins,
                }
            return self._side

    def translator(self, stage: str) -> Callable[[Any], None] | None:
        """The writer's ``on_part`` hook for this stage: queue the unit's translation."""
        if not self.run.english_on:
            return None
        from .narratives.writer import translate_part

        def start(unit) -> None:
            side = self.side(stage)[stage]
            self.run.report(0.78, "ترجمة التقرير إلى الإنجليزية", "Stage 5: Writing the narrative; translating the finished parts")
            withheld = side["withheld"][unit.part]
            self._note_withheld(side["gaps"], [f for f in withheld if unit.data.get(f) not in (None, "", [])])
            self.jobs.append(self.pool.submit(
                _staged, "translation", translate_part, unit.part, unit.data, context=side["context"],
                glossary=side["glossary"], sources=side["sources"], unit=unit.unit,
                withheld=withheld, stand_ins=side["stand_ins"],
            ))
        return start

    def _note_withheld(self, gaps: dict[str, dict[str, set[str]]], fields: list[str]) -> None:
        """The names behind the fields the English does not write, for the warning."""
        blocks = sections.field_blocks()
        with self._lock:
            for name in fields:
                for key in blocks.get(name, ()):
                    for family, names in gaps.get(key, {}).items():
                        self.names_withheld.setdefault(family, set()).update(names)


ENGLISH_TABLES_WITHHELD = "english_tables_withheld"

# Families whose English comes from somewhere other than ``entity.catalogue``.
_NOT_CATALOGUE = {
    "categories": "the categories' name_en",
    "umbrellas": "the run's umbrella translation (retry the run, or confirm the umbrella with its name_en)",
    "root_causes": "the run's root-cause translation (retry the run)",
    "frictions": "the journey analysis", "notifications": "the journey analysis", "faqs": "FAQ detection",
    "gaps": "the guidebook analysis", "names": "a recorded value no family covers",
}


def _english_gaps(full: dict[str, Any], loc) -> tuple[dict[str, dict[str, set[str]]], dict[str, str]]:
    """From the marked English context: each block's names with no English, by family,
    and the stand-in the translator sees for each such name inside free prose."""
    from .engine.localize import RECORDED_BLOCKS, STAND_INS, unnamed_in

    gaps: dict[str, dict[str, set[str]]] = {}
    stand_ins: dict[str, str] = {}
    for key, value in full.items():
        for name in unnamed_in(value):
            family = loc.family(name, RECORDED_BLOCKS.get(key))
            gaps.setdefault(key, {}).setdefault(family, set()).add(name)
            if family != "names" and name.strip():
                stand_ins[name] = STAND_INS[family]
    return gaps, stand_ins


def _source_name_en(source: dict[str, Any]) -> str:
    """An initiative source's English name, or the stand-in for its type — never the Arabic."""
    from .engine.localize import STAND_INS, has_arabic

    name = source.get("name_en") or ""
    if name and not has_arabic(name):
        return name
    family = {"bundle": "umbrellas", "friction": "frictions", "gap": "gaps", "notification": "notifications",
              "faq": "faqs"}.get(source.get("kind", ""), "names")
    return STAND_INS[family]


def _withheld_warning(run_id: str, withheld: dict[str, set[str]]) -> BundleWarning:
    """CDA's ``english_tables_withheld``: the names with no English, by family."""
    families = ", ".join(
        f"{'catalogue.' if family not in _NOT_CATALOGUE else ''}{family} ({len(names)})"
        for family, names in sorted(withheld.items())
    )
    logger.warning("[%s] The English report withholds what prints %d name(s) with no English — %s.",
                   run_id, sum(len(v) for v in withheld.values()), families)
    return BundleWarning(
        code=ENGLISH_TABLES_WITHHELD,
        message=(
            "The English report was produced with the tables (and their charts and narrative blocks) that print "
            "the names below withheld: they have no English name, and the engine never translates a tenant "
            "name. Supply them — entity.catalogue for recorded values, name_en on the categories for theirs — "
            f"and run again. Missing — {families}."
        ),
        detail={family: sorted(names) for family, names in sorted(withheld.items())},
    )


def _has_text(guidebook) -> bool:
    """Whether the guidebook arrived with text to check against, not only its document details."""
    from .analysis.analyse import guidebook_entries

    return bool(guidebook and guidebook_entries(guidebook))


def _staged(stage: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run ``fn`` on a worker thread, tagging any failure with its stage name."""
    with _named(stage):
        return fn(*args, **kwargs)


def _narrative_warnings(warnings: list[BundleWarning], lang: str, outcome) -> None:
    """What the narrative checks left standing, as caller-facing warnings."""
    if outcome.unverified or outcome.combined:
        warnings.append(BundleWarning(
            code="narrative_unverified_figures",
            message=f"The {'Arabic' if lang == 'ar' else 'English'} narrative still carries figure(s) that are not in "
                    "the engine output, or adds figures into a sum it does not give, after a corrective retry. "
                    "Check them before publishing.",
            detail={"language": lang, "figures": outcome.unverified[:50], "combined": outcome.combined[:20]},
        ))
    if outcome.incomplete:
        left = getattr(outcome, "arabic_left", [])
        warnings.append(BundleWarning(
            code="narrative_incomplete",
            message=f"The model left {len(outcome.incomplete)} {'Arabic' if lang == 'ar' else 'English'} narrative "
                    "field(s) unwritten even after a retry; they are empty in the report."
                    + (" Of them, the English of these still carried Arabic text after the corrective retry: "
                       + ", ".join(left) + "." if left else ""),
            detail={"language": lang, "fields": outcome.incomplete, **({"language_check": left} if left else {})},
        ))
    if outcome.banned:
        warnings.append(BundleWarning(
            code="narrative_banned_term",
            message=f"The {'Arabic' if lang == 'ar' else 'English'} narrative still uses banned word(s) after a "
                    "corrective retry. Reword them before publishing.",
            detail={"language": lang, "fields": outcome.banned},
        ))


def _glossary(metrics: dict[str, Any], tax, umbrellas, translations: dict[str, str], entity: EntityInfo,
              period: Period, ar_loc, en_loc) -> dict[str, str]:
    """Arabic term → the English the report already prints for it.

    The translation is told to use these exactly, so a service, umbrella, friction or
    table label reads the same in the English prose as in the English tables beside it.
    The translator receives only the entries its text contains.
    """
    from .engine.wording import (
        CONTACT_TYPE_AR, CONTACT_TYPE_EN, OUTCOME_LABELS, PROVENANCE, PROVENANCE_EN, REJECTION_REASON_LABELS, SLA_LABELS,
    )
    from .narratives.prompts import FIXED_TERMS_EN

    glossary: dict[str, str] = dict(FIXED_TERMS_EN)
    glossary.update({CONTACT_TYPE_AR[k]: CONTACT_TYPE_EN[k] for k in CONTACT_TYPE_AR})
    glossary.update({PROVENANCE[k]: PROVENANCE_EN[k] for k in PROVENANCE})
    for table in (OUTCOME_LABELS, REJECTION_REASON_LABELS, SLA_LABELS):
        glossary.update({v["ar"]: v["en"] for v in table.values()})
    for cls in metrics.get("SLA_REGISTRY", {}).get("classes", []):
        glossary[cls["name_ar"]] = cls["name_en"]
        glossary[cls["target_ar"]] = cls["target_en"]
    for name in tax.names:
        if tax.en(name):
            glossary[name] = tax.en(name)
    for u in umbrellas:
        if u.name_en:
            glossary[u.name_ar] = u.name_en
    glossary.update({k: v for k, v in translations.items() if v})
    pairs = (
        ("JOURNEY_MAP", "name_ar", "name_en"),
        ("GAP_TABLE", "topic_ar", "topic_en"),
        ("NOTIFICATION_OPPORTUNITIES", "type_ar", "type_en"),
        ("VALIDATED_FAQS", "question_ar", "question_en"),
    )
    for key, ar_field, en_field in pairs:
        for row in metrics.get(key) or []:
            if row.get(ar_field) and row.get(en_field):
                glossary[row[ar_field]] = row[en_field]
    for key in ("CHANNEL", "DEPARTMENT", "SEVERITY", "SERVICE"):
        for label in (metrics.get(key) or {}).get("labels", []):
            english = en_loc.name(label)
            if label and english and english != label:
                glossary[str(label)] = english
    if entity.name_ar and entity.name_en:
        glossary[entity.name_ar] = entity.name_en
    glossary[period.label_ar] = period.label_en
    return {k: v for k, v in glossary.items() if k and v and k != v}


def _count(values):
    from collections import Counter

    return Counter(values)


def _initiative_sources(metrics: dict[str, Any], umbrellas) -> list[dict[str, Any]]:
    """What an initiative or a use case may cite, each with its engine count."""
    sources: list[dict[str, Any]] = []
    if metrics.get("BUNDLE"):
        names = {u.id: u for u in umbrellas}
        for uid, count in zip(metrics["BUNDLE"]["ids"], metrics["BUNDLE"]["values"]):
            u = names.get(uid)
            sources.append({"id": uid, "kind": "bundle", "name_ar": u.name_ar if u else uid, "name_en": (u.name_en if u else "") or "", "cases": count})
    for f in metrics.get("JOURNEY_MAP", []):
        sources.append({"id": f["id"], "kind": "friction", "name_ar": f.get("name_ar", ""), "name_en": f.get("name_en", ""), "cases": f["case_count"]})
    for g in metrics.get("GAP_TABLE", []):
        sources.append({"id": g["id"], "kind": "gap", "name_ar": g.get("topic_ar", ""), "name_en": g.get("topic_en", ""), "cases": g["case_count"]})
    for n in metrics.get("NOTIFICATION_OPPORTUNITIES", []):
        sources.append({"id": n["id"], "kind": "notification", "name_ar": n.get("type_ar", ""), "name_en": n.get("type_en", ""), "cases": n["cases_eliminated"]})
    for q in metrics.get("VALIDATED_FAQS", [])[:10]:
        sources.append({"id": q["id"], "kind": "faq", "name_ar": q.get("question_ar", ""), "name_en": q.get("question_en", ""), "cases": q["frequency"]})
    dup = metrics.get("DUPLICATES", {})
    if dup.get("category_count"):
        sources.append({"id": "DUPLICATES", "kind": "duplicates", "name_ar": "الشكاوى المكررة",
                        "name_en": "Duplicate complaints", "cases": dup["category_count"]})
    for i, event in enumerate(metrics.get("EVENTS", []), 1):
        sources.append({"id": f"E{i}", "kind": "event", "name_ar": f"{event['cluster']} — {event['month']}",
                        "name_en": f"{event['cluster']} — {event['month_en']}", "cases": event["to"],
                        "cluster": event["cluster"], "month_en": event["month_en"]})
    return sources


def _labels_to_translate(metrics: dict[str, Any], umbrellas, tax, shown=None) -> list[str]:
    """AI-generated labels the English report prints — only for shown sections. Never a
    recorded value: the engine does not translate a tenant name (its English comes from
    ``entity.catalogue``)."""
    shown = set(shown) if shown is not None else {k for k, s in sections.SECTIONS.items() if s.enabled}
    labels: list[str] = []
    if metrics.get("ROOT_CAUSE_TOP") and ReportSection.ROOT_CAUSES in shown:
        labels += metrics["ROOT_CAUSE_TOP"]["labels"]
        for block in metrics["ROOT_CAUSE_TOP"]["per_bundle"].values():
            labels += block["labels"]
    # Umbrella names appear wherever bundles do: Sections 02 and 03, the roadmap's
    # sources and the executive summary's motives.
    if shown & {ReportSection.ROOT_CAUSES, ReportSection.CATEGORY_FOCUS, ReportSection.EXECUTIVE_SUMMARY,
                ReportSection.IMPROVEMENT_ROADMAP}:
        labels += [u.name_ar for u in umbrellas if not u.name_en]
    # Event clusters name the appendix's observations and the roadmap's event sources.
    if shown & {ReportSection.APPENDICES, ReportSection.IMPROVEMENT_ROADMAP}:
        for event in metrics.get("EVENTS", []):
            labels.append(event["cluster"])
    catalogue = set(tax.names)
    return [x for x in labels if x and x not in catalogue and re.search(r"[؀-ۿ]", x)]


def _labels_document(run_id, cases, tax, settings, umbrellas, refs) -> dict[str, Any]:
    """Per-case labels — what the platform stores, and sends back frozen next period
    (the classification labels). The handling labels and the analysis labels are recomputed every run; they are here for
    the platform's case views."""
    from .analysis.faqs import faq_entries
    from .engine.wording import PROVENANCE

    names = {u.id: u for u in umbrellas}
    # ``faq_match`` indexes the catalogue entries FAQ detection judged against, in this order.
    faq_questions = [e["question_ar"] for e in faq_entries(refs.faq_catalogue)]
    return {
        "run_id": run_id,
        "taxonomy": tax.label,
        "llm_threshold": settings.llm_threshold,
        "review_threshold": settings.review_threshold,
        "umbrella_set_version": refs.umbrellas.version if refs.umbrellas else None,
        "umbrellas": [{"id": u.id, "name_ar": u.name_ar, "name_en": u.name_en, "new": u.new} for u in umbrellas],
        "cases": [
            {
                "case_id": c.case_id,
                "label_contact_type": c.contact_type,
                "label_category": c.category,
                "label_reason": c.reason or c.evidence,
                "misrouted": c.misrouted,
                "label_confidence": c.confidence,
                "label_provenance": PROVENANCE.get(c.provenance or "", c.provenance),
                "label_root_cause": c.root_cause,
                "label_bundle": names[c.bundle].name_ar if c.bundle in names else c.bundle,
                "bundle_id": c.bundle,
                "sla_class": c.sla_class,
                "deadline": c.deadline,
                "on_time": c.on_time,
                "overdue": c.overdue,
                "outcome": c.outcome,
                "status_rejected": c.status_rejected,
                "rejection_reason": c.rejection_reason,
                "duplicate_flag": c.duplicate_flag,
                "friction_id": c.friction_id,
                "notification_id": c.notification_id,
                "deep_reviewed": c.deep_reviewed,
                "low_confidence": c.low_confidence,
                "duplicate_of": c.duplicate_of,
                "faq_id": c.faq_id,
                "faq_status": c.faq_status,
                "faq_catalogue_question": faq_questions[c.faq_match] if c.faq_match is not None else None,
                "corrections": c.corrections,
            }
            for c in cases
        ],
    }
