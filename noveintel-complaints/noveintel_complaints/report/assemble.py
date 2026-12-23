"""
Assembling the report — the sections as data, in one language.

Every table and chart here is drawn from the engine output; every paragraph is a
narrative field; every heading and header is static text from ``labels``. Nothing is
computed and nothing is written here — this module only places.

A table whose optional column was not supplied, or was sent blank on every record, is
replaced by a fixed note under its heading, with its paragraph and chart
(``engine.gaps``); a section all of whose tables are so is printed as that one note.
An input that is not a column (the deadline registry, the status values, the
guidebook) leaves its subsection with a note of its own.

Each section is one builder in ``BUILDERS``, keyed as in ``sections.SECTIONS``, reading
the run through a ``_Page``. ``assemble_report`` calls the builders of the shown
sections in report order, leaves out what ``options.sections`` turned off, and numbers
what they return by each section's place in the full report.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from ..models.charts import ALLOWED_KINDS, DEFAULT_KINDS, ChartKey, ChartKind
from ..models.display import SectionDisplay
from ..models.entity import TIMELINESS_COLORS
from ..models.enums import METHODOLOGY, ReportSection as RS
from ..models.narratives import ReportNarratives
from ..engine.gaps import section_gap, structural_gap_for
from ..engine.localize import Localizer, has_arabic
from ..models.catalogue import CATALOGUE_FAMILIES
from ..engine.wording import CONTACT_TYPE_AR, PROVENANCE, SLA_LABELS
from ..sections import SECTIONS
from .labels import (
    AXIS, CATEGORY, DIAGNOSIS, EFFORT, GAP_TYPE, GUIDEBOOK_STATUS, HORIZON, PRIORITY, PUBLISHED,
    SECTION_NUMBER, comparison_name, gap_note, t,
)

__all__ = ["BUILDERS", "assemble_report", "fmt_int", "fmt_pct", "categorical_palette"]


def fmt_int(value: Any) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{int(number):,}" if number.is_integer() else f"{number:,.1f}"


def fmt_pct(value: Any) -> str:
    if value is None:
        return "—"
    return f"{value}%"


def categorical_palette(primary: str, secondary: str) -> list[str]:
    return [primary, secondary, "#2F6F8F", "#C9A227", "#6B8E23", "#8C564B",
            "#5B6C8F", "#B07AA1", "#4E9A8A", "#9C755F"]


# Drawn round: one series, one colour per slice.
_ROUND = (ChartKind.PIE, ChartKind.DONUT)


class _Builder:
    def __init__(self, lang: str, loc: Localizer, primary: str, secondary: str,
                 chart_kinds: dict[ChartKey, ChartKind] | None = None, keep_gaps: bool = False) -> None:
        self.lang = lang
        #: Keep a missing value as None in a chart's series (the bundle's ``outputs``),
        #: rather than the 0 the Word renderer draws.
        self.keep_gaps = keep_gaps
        self.chart_kinds = chart_kinds or {}
        self.loc = loc
        self.ar_loc = loc.in_arabic()
        self.primary = primary
        self.secondary = secondary
        self.palette = categorical_palette(primary, secondary)
        #: Each table's stable id (``ReportSectionItems.tables``), by the table's identity:
        #: the report data itself carries no id.
        self.table_names: dict[int, str] = {}
        #: Nodes that always print in full, whatever ``options.sections`` turns off: the methodology.
        self.whole: set[int] = set()
        #: Each withheld table's or chart's stub → the names with no name in the report's
        #: language that withheld it, by family (``assemble_report``'s ``withheld``).
        self.withheld: dict[int, dict[str, list[str]]] = {}

    # ── primitives ──
    def t(self, key: str) -> str:
        return t(key, self.lang)

    def L(self, label: Any) -> str | None:
        return self.loc.name(label)

    def heading(self, label: Any, kind: str, i: int) -> str:
        """A heading that is an entry's name: in English, the entry's type and number when
        the name has no English (template text names an entry by its type)."""
        return self.L(label) or f"{_TYPE_TITLE[kind]} {i}"

    def unnamed(self, names: dict[str, Any] | None) -> dict[str, list[str]]:
        """Of ``names`` (family → the labels a table or chart prints), those with no name in
        the report's language: in English, any with no English; in Arabic, a recorded
        value (a catalogue family) in English with no Arabic name. The bundle's outputs
        (``keep_gaps``) withhold nothing in Arabic: the dashboard is given every value."""
        if not names or (self.lang == "ar" and self.keep_gaps):
            return {}
        out: dict[str, list[str]] = {}
        for family, labels in names.items():
            if self.lang == "ar" and family not in CATALOGUE_FAMILIES:
                continue
            missing = [str(x) for x in labels or [] if x not in (None, "") and self.loc.unnamed(x)]
            if missing:
                out.setdefault(family, []).extend(x for x in dict.fromkeys(missing) if x not in out.get(family, []))
        return out

    def table(self, name: str, columns: list[str], rows: list[list[Any]], note: str | None = None,
              names: dict[str, Any] | None = None, missing: dict[str, list[str]] | None = None) -> dict:
        """One table. ``name`` is its stable id in the bundle's ``sections``. ``names`` are
        the labels it prints, by family (``missing``: already found to have no English):
        in English, a table printing a name with no English is withheld — the note
        replaces it, its heading stays."""
        unnamed = _merge(self.unnamed(names), missing if self.lang == "en" else None)
        if unnamed:
            stub = {"withheld": True, "note": self.t("note_names_withheld")}
            self.withheld[id(stub)] = unnamed
            return self.named(name, stub)
        heads = [self.t(c) if c in _T_KEYS else c for c in columns]
        table = {
            "columns": heads,
            "rows": [dict(zip(heads, ["" if v is None else str(v) for v in row])) for row in rows],
            **({"note": note} if note else {}),
        }
        return self.named(name, table)

    def named(self, name: str, table: dict) -> dict:
        """A table built by hand, given its stable id."""
        self.table_names[id(table)] = name
        return table

    def kind(self, key: str) -> ChartKind:
        """The kind a chart is drawn as: the one ``options.chart_kinds`` asks for when the
        chart's data can take it, else its default (``models.charts``)."""
        chart = ChartKey(key)
        wanted = self.chart_kinds.get(chart)
        return wanted if wanted in ALLOWED_KINDS[chart] else DEFAULT_KINDS[chart]

    def chart(self, key: str, title: tuple[str, str], categories_ar: list[str], categories_en: list[str | None],
              series: list[tuple[str, str, list[float]]], colors: list[str] | None = None,
              names: dict[str, Any] | None = None, missing: dict[str, list[str]] | None = None) -> dict:
        """One chart, as ``ChartSpec`` carries it. ``colors`` are one per series for a bar
        or line chart and one per slice for a pie or donut. They land on the series: a
        pie's or donut's one series takes one per slice; any other series ``i`` takes
        ``colors[i]``. Drawn round when its default is a bar, the chart takes the
        categorical palette per slice; drawn as bars when its default is round, its one
        series keeps the slice colours per bar, so a status colour stays on its status.

        ``names`` are the labels it plots, by family, as for ``table``: in English, a chart
        plotting a name with no English (or a category with none) is withheld — a stub
        the Word document does not draw. ``categories_en`` carries ``None`` for a category
        with no English name."""
        unnamed = _merge(self.unnamed(names), missing if self.lang == "en" else None)
        if self.lang == "en" and not unnamed and any(c is None for c in categories_en):
            unnamed = {"names": [str(a) for a, e in zip(categories_ar, categories_en) if e is None]}
        if unnamed:
            stub = {"key": key, "withheld": True, "render_in_document": False}
            self.withheld[id(stub)] = unnamed
            return stub
        kind, default = self.kind(key), DEFAULT_KINDS[ChartKey(key)]
        given = list(colors or [])
        if kind in _ROUND or (default in _ROUND and len(series) == 1):
            per_slice = given if default in _ROUND else self.palette
            series_colors = [[per_slice[i % len(per_slice)] for i in range(len(categories_ar))] if per_slice else []]
        else:
            series_colors = [[given[i]] if i < len(given) else [] for i in range(len(series))]
        return {
            "key": key,
            "type": kind.value,
            "title_ar": title[0],
            "title_en": title[1],
            "categories_ar": [self.ar_loc.name(c) for c in categories_ar],
            "categories_en": [None if c is None else str(c) for c in categories_en],
            "series": [{"name_ar": a, "name_en": e or "",
                        "data": [(None if v is None else float(v)) if self.keep_gaps else float(v or 0) for v in vals],
                        "colors": series_colors[i] if i < len(series_colors) else []}
                       for i, (a, e, vals) in enumerate(series)],
        }

    def section(self, key: str | None, sid: str, title: str, **parts: Any) -> dict:
        section = {"id": sid, "title": title}
        if key:
            section["key"] = key
        for name, value in parts.items():
            if value:
                section[name] = value
        return section

    def dist_rows(self, block: dict) -> list[list[Any]]:
        return [[self.L(lab), fmt_int(v), fmt_pct(p)] for lab, v, p in zip(block["labels"], block["values"], block["pct"])]


def _merge(a: dict[str, list[str]], b: dict[str, list[str]] | None) -> dict[str, list[str]]:
    out = {k: list(v) for k, v in a.items()}
    for family, values in (b or {}).items():
        if values:
            out.setdefault(family, []).extend(v for v in values if v not in out[family])
    return out


#: How a heading names an entry with no English: by its type.
_TYPE_TITLE = {"main_services": "Main service", "umbrellas": "Thematic bundle", "categories": "Complaint category",
               "names": "Entry"}

#: Initiative / use-case source kinds → the family their names come from.
_SOURCE_FAMILY = {"bundle": "umbrellas", "friction": "frictions", "gap": "gaps", "notification": "notifications",
                  "faq": "faqs"}


_T_KEYS = {
    "count", "cases", "share", "month", "change", "channel", "digital", "category", "category_description",
    "transformability", "service", "contact_type", "case_id", "status", "outcome", "reason", "pct_of_rejected",
    "diagnosis", "sla_class", "target", "kpi_target", "closed", "on_time", "late", "open", "overdue", "compliance",
    "met", "recommendation", "department", "dominant_category", "severity", "friction", "root_cause_category",
    "remedy", "topic", "guidebook_status", "excerpt", "gap_type", "priority", "question", "frequency", "published",
    "notification", "eliminated", "sample_message", "expected_impact", "use_case", "function", "source_ref",
    "effort", "impact_cases", "initiative", "horizon", "description", "bundle", "root_cause", "late_share",
    "provenance", "previous", "current", "owner", "source", "nature", "size", "period", "field", "role",
    "indicator", "value", "item", "severity_values",
}


@dataclass
class _Page:
    """What every section builder reads: one run, in one language."""

    b: _Builder
    m: dict[str, Any]
    n: Any                      # the report part of the narrative
    s: Any                      # the optional sections' part
    lang: str
    en_loc: Localizer
    entity: Any
    period: Any
    settings: Any
    method: dict[str, Any]
    sources_meta: dict[str, Any]
    initiative_sources: list[dict[str, Any]]
    umbrella_meta: list[dict[str, Any]]
    primary: str
    secondary: str
    #: ``options.comparison_basis``: with no ``COMPARISON``, the summary notes it is missing.
    comparison_basis: str | None = None

    @property
    def ar(self) -> bool:
        return self.lang == "ar"

    @property
    def kpi(self) -> dict[str, Any]:
        return self.m["KPI"]

    @property
    def comp(self) -> dict[str, Any] | None:
        return self.m.get("COMPARISON")

    def gap(self, table: str) -> str | None:
        """The note printed in place of a table an optional column left empty, or None."""
        found = structural_gap_for(self.m.get("DATA_GAPS") or [], table)
        return gap_note(found, self.lang) if found else None

    def E(self, labels: list[Any]) -> list[str | None]:
        """English names, for a chart's English categories — ``None`` where there is none."""
        return [self.en_loc.name(x) for x in labels]

    def E1(self, label: Any, kind: str, i: int) -> str:
        """One English name for a chart title: the entry's type and number when it has none."""
        return self.en_loc.name(label) or f"{_TYPE_TITLE[kind]} {i}"

    def title(self, key: Any) -> str:
        return SECTIONS[str(getattr(key, "value", key))].title[self.lang]

    def pick(self, item: dict, field: str) -> str:
        """An analysis item's field in the report language — in English, never the Arabic."""
        if self.ar:
            return item.get(f"{field}_ar") or ""
        return item.get(f"{field}_en") or ""

    def unpicked(self, family: str, items: list[dict], field: str) -> dict[str, list[str]]:
        """The items whose ``field`` has no English, by family — for ``table(missing=…)``."""
        if self.ar:
            return {}
        return {family: [x.get(f"{field}_ar") or "" for x in items if not x.get(f"{field}_en")]}

    def source_name(self, x: dict) -> str | None:
        """An initiative source's name in the report language; in English, None when it has
        no English (an umbrella or event cluster is looked up, never read from the Arabic)."""
        if self.ar:
            return x["name_ar"]
        if x["kind"] == "bundle":
            return self.en_loc.name(x["name_ar"])
        if x["kind"] == "event" and x.get("cluster"):
            cluster = self.en_loc.name(x["cluster"])
            return f"{cluster} — {x['month_en']}" if cluster else None
        name = x.get("name_en") or ""
        return name if name and not has_arabic(name) else None

    @property
    def source_names(self) -> dict[str, str | None]:
        return {x["id"]: self.source_name(x) for x in self.initiative_sources}

    def unnamed_sources(self, refs: list[str]) -> dict[str, list[str]]:
        """The sources these references cite that have no English name, by family."""
        out: dict[str, list[str]] = {}
        by_id = {x["id"]: x for x in self.initiative_sources}
        for ref in dict.fromkeys(refs):
            x = by_id.get(ref)
            if x is None or self.ar or self.source_name(x) is not None:
                continue
            if x["kind"] == "event":
                family, name = self.en_loc.family(x.get("cluster") or x["name_ar"]), x.get("cluster") or x["name_ar"]
            else:
                family, name = _SOURCE_FAMILY.get(x["kind"], "names"), x["name_ar"]
            out.setdefault(family, []).append(name)
        return out


def assemble_report(
    *,
    lang: str,
    metrics: dict[str, Any],
    narratives: ReportNarratives,
    loc: Localizer,
    en_loc: Localizer,
    entity: Any,
    period: Any,
    settings: Any,
    method: dict[str, Any],
    sources_meta: dict[str, Any],
    initiative_sources: list[dict[str, Any]],
    umbrella_meta: list[dict[str, Any]],
    primary: str,
    secondary: str,
    branding: dict[str, Any],
    shown: list[Any] | None = None,
    chart_kinds: dict[ChartKey, ChartKind] | None = None,
    display: dict[Any, SectionDisplay] | None = None,
    numbers: dict[str, int] | None = None,
    contents: dict[str, dict[str, list]] | None = None,
    withheld: dict[str, set[str]] | None = None,
    keep_gaps: bool = False,
    comparison_basis: Any = None,
) -> dict[str, Any]:
    """The report as data — what the Word document is rendered from.

    ``shown`` is the tenant's section list; a section outside it is left out, and with
    no list every enabled section is built. The cover is always present, and so is the
    methodology: alone, after the last section, when the appendices are hidden.
    ``display`` is ``options.sections``: a section's tables or charts turned off are
    left out. ``numbers`` is ``sections.numbers`` — each numbered section's number in
    the full report; without it the sections are numbered among those shown.
    ``contents``, when given, receives what each printed section holds, by section key:
    its table ids, chart keys and data notes, in print order. ``withheld``, when given,
    receives the names with no English that withheld a printed table or chart of the
    English report, by family. ``keep_gaps`` keeps a missing chart value as None rather
    than the 0 Word draws — for the bundle's ``outputs``, never for a document.
    """
    p = _Page(
        b=_Builder(lang, loc, primary, secondary, chart_kinds, keep_gaps), m=metrics, n=narratives.report,
        s=narratives.sections, lang=lang, en_loc=en_loc, entity=entity, period=period, settings=settings, method=method,
        sources_meta=sources_meta, initiative_sources=initiative_sources, umbrella_meta=umbrella_meta,
        primary=primary, secondary=secondary, comparison_basis=getattr(comparison_basis, "value", comparison_basis),
    )
    keep = ({str(getattr(x, "value", x)) for x in shown} if shown is not None
            else {k for k, s in SECTIONS.items() if s.enabled})
    views = {str(getattr(k, "value", k)): v for k, v in (display or {}).items()}
    if numbers is None:
        numbers = {k: i for i, k in enumerate([k for k, s in SECTIONS.items() if s.numbered and k in keep], 1)}

    # Built in report order; a builder returns None when its section has nothing to
    # show this run. A numbered section prints the number it has in the full report, so
    # a section hidden or without data leaves a gap in the numbering.
    sections: list[dict] = []
    for key, spec in SECTIONS.items():
        if key == RS.COVER.value or key not in keep:
            continue
        view = views.get(key) or SectionDisplay()
        emptied = section_gap(metrics.get("DATA_GAPS") or [], key)
        if emptied:   # every table of the section has a gap of one kind: the section is one note
            section = p.b.section(key, "", p.title(key), notes=[gap_note(emptied, lang)])
        else:
            section = BUILDERS[key](_for_display(p, spec, view))
        if section is None:
            continue
        _apply_display(section, view, p.b.whole)
        if spec.numbered:
            number = numbers[key]
            section["id"] = f"{number:02d}"
            section["title"] = SECTION_NUMBER[lang].format(n=number, title=section["title"])
        else:
            section["id"] = key
        _number_subsections(section)
        sections.append(section)
    # The methodology always prints: alone, when the appendices are hidden.
    if RS.APPENDICES.value not in keep:
        methodology = _methodology(p)
        methodology["id"] = methodology["key"] = METHODOLOGY
        _number_subsections(methodology)
        sections.append(methodology)
    if contents is not None:
        contents[RS.COVER.value] = {"tables": ["cover_indicators"], "charts": [], "notes": []}
        contents.update({s["key"]: _contents(s, p.b.table_names) for s in sections})
    cover = _cover(p)
    if withheld is not None:
        for section in sections:
            _withheld_in(section, p.b.withheld, withheld)
        for family, names in p.b.withheld.get(id(p.b), {}).items():   # the cover's tile
            withheld.setdefault(family, set()).update(names)

    kpi = p.kpi
    return {
        "document_name": f"{p.b.t('doc_title')} — {period.label(lang)}",
        "language": lang,
        "rtl": p.ar,
        "entity": entity.name(lang),
        "period": period.label(lang),
        "cover": cover,
        "metadata": {
            "total_cases": kpi["total_cases"],
            "closed_cases": kpi.get("closed_cases"),
            "on_time_pct": kpi.get("on_time_pct"),
            "formal_rejection_rate": kpi.get("formal_rejection_rate"),
            "period_date_range": kpi["period_date_range"],
        },
        "branding": branding,
        "sections": sections,
    }


def _cover(p: _Page) -> dict:
    """The cover: total complaints · digital share · formal rejection rate · on-time closure ·
    top category — the reference cover (BO v1.1 §6)."""
    b, n, lang, kpi, entity, period, settings, m = p.b, p.n, p.lang, p.kpi, p.entity, p.period, p.settings, p.m
    tiles = [(b.t("kpi_total"), fmt_int(kpi["total_cases"]))]
    if kpi.get("digital_share_pct") is not None:
        tiles.append((b.t("kpi_digital"), fmt_pct(kpi["digital_share_pct"])))
    if kpi.get("formal_rejection_rate") is not None:
        tiles.append((b.t("kpi_rejection"), fmt_pct(kpi["formal_rejection_rate"])))
    if kpi.get("on_time_pct") is not None:
        tiles.append((b.t("kpi_on_time"), fmt_pct(kpi["on_time_pct"])))
    if kpi.get("top_category"):
        short = n.top_category_short or b.L(kpi["top_category"]["name"])
        if short:
            tiles.append((b.t("kpi_top"), f"{short} ({fmt_pct(kpi['top_category']['pct'])})"))
        else:   # a name with no English: the tile is left out of the English cover
            b.withheld[id(b)] = b.unnamed({"categories": [kpi["top_category"]["name"]]})
    extras = []
    if kpi.get("closed_cases") is not None:
        extras.append((b.t("kpi_closed"), f"{fmt_int(kpi['closed_cases'])} ({fmt_pct(kpi['closure_rate'])})"))
    prev = m.get("PREVENTABLE")
    if prev and prev.get("count"):
        extras.append((b.t("kpi_preventable"), f"{fmt_int(prev['count'])} ({fmt_pct(prev['pct'])})"))
    if kpi.get("crm_on_time_pct") is not None:
        extras.append((b.t("kpi_on_time_crm"), fmt_pct(kpi["crm_on_time_pct"])))
    extras.append((b.t("kpi_misrouted"), fmt_int(kpi["misrouted"])))
    if kpi.get("bundles"):
        extras.append((b.t("kpi_bundles"), fmt_int(kpi["bundles"])))
    return {
        "id": "cover",
        "key": RS.COVER.value,
        "title": b.t("doc_title"),
        "entity": entity.name(lang),
        "center": entity.center_name(lang),
        "name_short": entity.name_short or "",
        "period": period.label(lang),
        "date_range": kpi["period_date_range"],
        "source_system": _template(settings.source_system, lang) or "",
        "tiles": [{"label": a, "value": v} for a, v in tiles],
        "extra_tiles": [{"label": a, "value": v} for a, v in extras],
    }


def _executive_summary(p: _Page) -> dict | None:
    b, n, ar, title, comp = p.b, p.n, p.ar, p.title, p.comp
    subs: list[dict] = []
    if comp:
        changes = comp.get("changes") or {}
        rows = [[b.t(label), fmt(changes[key]["baseline"]), fmt(changes[key]["current"])]
                for key, label, fmt in (("total_cases", "kpi_total", fmt_int), ("on_time_pct", "kpi_on_time", fmt_pct),
                                        ("formal_rejection_rate", "kpi_rejection", fmt_pct),
                                        ("digital_share_pct", "kpi_digital", fmt_pct)) if key in changes]
        subs.append(b.section(None, "", b.t("comparison_with").format(period=comp["label"] if ar else comp["label_en"]),
                              content=n.comparative_analysis,
                              tables=[b.table("comparison", ["indicator", "previous", "current"], rows)] if rows else []))
    elif p.comparison_basis:   # asked for, with no baseline sent: the heading and a note
        name = comparison_name(p.lang, p.comparison_basis, p.kpi.get("granularity") or "")
        subs.append(b.section(None, "", b.t("comparison_with").format(period=name), notes=[b.t("note_no_baseline")]))
    return b.section(RS.EXECUTIVE_SUMMARY.value, "", title(RS.EXECUTIVE_SUMMARY),
                     content="\n".join(x for x in (n.intro_statement, n.executive_summary) if x),
                     subsections=subs)


def _statistics(p: _Page) -> dict | None:
    """Section 01 — the delivered report's classification map: the monthly distribution,
    3.1 categories, 3.2 channels, 3.3 handling outcome (rejection reasons, the duplicate
    indicator, SLA by class), 3.4 departments, 3.5 mis-routed contacts."""
    b, m, n, lang, ar, E, title, comp, primary, secondary = p.b, p.m, p.n, p.lang, p.ar, p.E, p.title, p.comp, p.primary, p.secondary
    st: list[dict] = []
    mon = m["MONTHLY"]
    month_labels = mon["labels"] if ar else mon["labels_en"]
    if mon["values"]:
        st.append(b.section(
            None, "", b.t("st_monthly"), content=n.monthly_narrative,
            tables=[b.table("monthly", ["month", "cases", "share", "change"], [
                [lab, fmt_int(v), fmt_pct(pc), fmt_pct(d)] for lab, v, pc, d in zip(month_labels, mon["values"], mon["pct"], mon["delta_pct"])
            ])],
            charts=[b.chart("monthly_bar", ("التوزيع الشهري للشكاوى", "Monthly distribution of complaints"),
                            mon["labels"], mon["labels_en"], [("الشكاوى", "Complaints", mon["values"])], [primary])],
        ))

    # 3.1 — the categories, with their description and transformation potential.
    cat = m["CATEGORY"]
    rows = [[b.L(lab), fmt_int(v), fmt_pct(pc), cat[f"description_{lang}"][i] or "—", cat[f"transformability_{lang}"][i] or "—"]
            for i, (lab, v, pc) in enumerate(zip(cat["labels"], cat["values"], cat["pct"]))]
    cat_names = {"categories": cat["labels"]}
    charts = [b.chart("category_bar", ("التوزيع الفعلي للشكاوى", "Actual complaint distribution"),
                      cat["labels"], E(cat["labels"]), [("الشكاوى", "Complaints", cat["values"])], [primary], names=cat_names)]
    if m.get("SERVICE"):
        sv = m["SERVICE"]
        charts.append(b.chart("service_distribution", ("التوزيع حسب الخدمة المسجَّلة", "Distribution by recorded service"),
                              sv["labels"][:12], [en or E([x])[0] for x, en in zip(sv["labels"][:12], sv["labels_en"][:12])],
                              [("الشكاوى", "Complaints", sv["values"][:12])], [secondary],
                              names={"services": [x for x, en in zip(sv["labels"][:12], sv["labels_en"][:12]) if not en]}))
    if m.get("CRM_MAIN_SERVICE"):
        ms = m["CRM_MAIN_SERVICE"]
        charts.append(b.chart("crm_main_service_bar", ("التوزيع حسب الخدمة الرئيسية المسجَّلة", "Distribution by recorded main service"),
                              ms["labels"][:12], E(ms["labels"][:12]), [("الشكاوى", "Complaints", ms["values"][:12])], [secondary],
                              names={"services": ms["labels"][:12]}))
    st.append(b.section(None, "", b.t("st_categories"), content=n.category_narrative,
                        tables=[b.table("categories", ["category", "count", "share", "category_description", "transformability"], rows,
                                        names=cat_names)],
                        charts=charts))

    # 3.2 — channels and the digital share.
    ch = m.get("CHANNEL", {})
    if p.gap("channels"):
        st.append(b.section(None, "", b.t("st_channels"), notes=[p.gap("channels")]))
    elif ch.get("labels"):
        ch_rows = [[b.L(lab), fmt_int(v), fmt_pct(pc), b.t("yes") if d else b.t("no")]
                   for lab, v, pc, d in zip(ch["labels"], ch["values"], ch["pct"], ch["digital"])]
        ch_names = {"channels": ch["labels"]}
        ch_charts = [b.chart("channel_donut", ("توزيع قنوات التواصل", "Channel mix"),
                             ch["labels"], E(ch["labels"]), [("الشكاوى", "Complaints", ch["values"])], b.palette[: len(ch["labels"])],
                             names=ch_names)]
        if comp and comp.get("channels"):
            labels = [c["label"] for c in comp["channels"]]
            ch_charts.append(b.chart("channel_comparison_bar", ("القنوات مقارنة بالفترة السابقة", "Channels vs the previous period"),
                                     labels, E(labels),
                                     [("الفترة السابقة", "Previous period", [c["baseline_pct"] for c in comp["channels"]]),
                                      ("الفترة الحالية", "This period", [c["current_pct"] for c in comp["channels"]])],
                                     [secondary, primary], names={"channels": labels}))
        st.append(b.section(None, "", b.t("st_channels"), content=n.channel_narrative,
                            tables=[b.table("channels", ["channel", "count", "share", "digital"], ch_rows, names=ch_names)], charts=ch_charts))

    # 3.3 — the handling outcome, the formal rejection rate, the rejection reasons,
    # the duplicate indicator and SLA compliance by class (with the SLA bands).
    st.append(_handling(p))
    st.append(_timeliness(p))

    # 3.4 — departments.
    if p.gap("departments"):
        st.append(b.section(None, "", b.t("st_departments"), notes=[p.gap("departments")]))
    elif m.get("DEPARTMENT"):
        dp = m["DEPARTMENT"]
        st.append(b.section(None, "", b.t("st_departments"), content=n.departments_narrative,
                            tables=[b.table("departments", ["department", "count", "share", "dominant_category"],
                                            [[b.L(x), fmt_int(v), fmt_pct(pc), b.L(dp["dominant_category"].get(x, "")) or "—"]
                                             for x, v, pc in zip(dp["labels"], dp["values"], dp["pct"])][:15],
                                            names={"departments": dp["labels"][:15],
                                                   "categories": [dp["dominant_category"].get(x, "") for x in dp["labels"][:15]]})],
                            charts=[b.chart("department_distribution", ("التوزيع حسب الإدارات", "Distribution by department"),
                                            dp["labels"][:12], E(dp["labels"][:12]), [("الشكاوى", "Complaints", dp["values"][:12])], [primary],
                                            names={"departments": dp["labels"][:15]})]))

    # 3.5 — mis-routed contacts: counted and listed by redacted id, never analysed.
    st.append(_misrouted(p))
    if p.gap("owners"):
        st.append(b.section(None, "", b.t("st_agents"), notes=[p.gap("owners")]))
    elif m.get("AGENT"):
        st.append(b.section(None, "", b.t("st_agents"),
                            notes=["عرض محايد غير تقييمي؛ تُستبعد قوائم الانتظار ولا يُرتَّب الأفراد." if ar else
                                   "A neutral, non-evaluative view; queues are excluded and people are not ranked."],
                            tables=[b.table("owners", ["owner", "cases", "share", "on_time"],
                                            [[a["owner"] if ar else b.L(a["owner"]), fmt_int(a["count"]), fmt_pct(a["pct"]), fmt_pct(a["on_time_pct"])] for a in m["AGENT"]],
                                            names={"staff": [a["owner"] for a in m["AGENT"]]})]))
    return b.section(RS.STATISTICS.value, "", title(RS.STATISTICS), content=n.statistics_intro,
                     subsections=[x for x in st if x])


def _handling(p: _Page) -> dict:
    b, m, n, lang, ar, E = p.b, p.m, p.n, p.lang, p.ar, p.E
    oc, rj, dup, rr = m["OUTCOME"], m["REJECTION"], m["DUPLICATES"], m["REJECTION_REASONS"]
    if p.gap("outcomes"):
        return b.section(None, "", b.t("st_handling"), notes=[p.gap("outcomes")])
    if not oc["available"]:
        return b.section(None, "", b.t("st_handling"), notes=[_omitted(lang, "status")])
    colours = {"approved": TIMELINESS_COLORS["on_time"], "rejected": TIMELINESS_COLORS["late"],
               "completed": p.primary, "open": TIMELINESS_COLORS["open"], "unspecified": TIMELINESS_COLORS["unspecified"]}
    indicator_rows = [
        [b.t("kpi_rejection"), f"{fmt_pct(rj['rate'])} ({fmt_int(rj['rejected'])})"],
        [("شكاوى مرفوضة رسمياً وما زالت قيد المعالجة" if ar else "Formally rejected and still open"), fmt_int(rj["rejected_open"])],
        [("فئة الشكاوى المكررة" if ar else "Duplicate-complaint category"), f"{fmt_int(dup['category_count'])} ({fmt_pct(dup['category_pct'])})"],
        [(f"ورود لفظ «{'، '.join(dup['keywords'])}» في الرد" if ar else
          (f"'{', '.join(dup['keywords'])}' in the resolution" if all(_template(k, lang) for k in dup["keywords"])
           else "The duplicate keyword in the resolution")),
         f"{fmt_int(dup['keyword_count'])} ({fmt_pct(dup['keyword_pct'])})"],
    ]
    notes = []
    if rj["rejected"] != rj["duplicate_category"]:
        notes.append(
            f"نسبة الرفض الرسمي محتسبة من حقل الحالة ({fmt_int(rj['rejected'])})، وعدد فئة الشكاوى المكررة تصنيفٌ لموضوع الشكوى ({fmt_int(rj['duplicate_category'])})؛ يُعرض الرقمان معاً لاختلاف مصدرهما."
            if ar else
            f"The formal rejection rate is read from the status field ({fmt_int(rj['rejected'])}); the duplicate category is a classification of the complaint's subject ({fmt_int(rj['duplicate_category'])}). Both are shown because they come from different sources."
        )
    if rj["rejected_open"]:
        notes.append(
            f"من الشكاوى المرفوضة رسمياً {fmt_int(rj['rejected_open'])} بلا تاريخ إغلاق، فتُحسب «قيد المعالجة» في نتائج المعالجة إلى أن تُغلق."
            if ar else
            f"{fmt_int(rj['rejected_open'])} formally rejected complaint(s) have no closure date, so they count as open in the handling outcome until they close."
        )
    subs = []
    if rr["values"]:
        subs.append(b.section(None, "", b.t("st_rejection"), content=n.rejection_reasons_narrative, tables=[b.table("rejection_reasons",
            ["reason", "count", "pct_of_rejected", "diagnosis"],
            [[b.L(lab), fmt_int(v), fmt_pct(pc), DIAGNOSIS.get(k, DIAGNOSIS["other"])[lang]]
             for k, lab, v, pc in zip(rr["keys"], rr["labels"], rr["values"], rr["pct_of_rejected"])],
            names={"names": rr["labels"]},
        )]))
    return b.section(
        None, "", b.t("st_handling"), content=n.handling_outcome_narrative,
        tables=[b.table("outcomes", ["outcome", "count", "share"], b.dist_rows(oc)), b.table("handling_indicators", ["indicator", "value"], indicator_rows)],
        charts=[b.chart("outcome_donut", ("نتائج معالجة الشكاوى", "Complaint handling outcomes"),
                        oc["labels"], E(oc["labels"]), [("الشكاوى", "Complaints", oc["values"])], [colours[k] for k in oc["keys"]])],
        notes=notes, subsections=subs,
    )


def _timeliness(p: _Page) -> dict:
    """SLA compliance per class, on-time closure overall, and the CRM's own figure beside it
    (the BO's CRM-flag ruling)."""
    b, m, n, lang, ar = p.b, p.m, p.n, p.lang, p.ar
    tl = m["TIMELINESS"]
    if p.gap("sla_by_class"):
        return b.section(None, "", b.t("st_timeliness"), notes=[p.gap("sla_by_class")])
    if not tl["available"]:
        return b.section(None, "", b.t("st_timeliness"), notes=[_omitted(lang, "timeliness")])
    classes = [c for c in m["SLA_BY_CLASS"] if c["cases"]]
    yes, no = b.t("yes"), b.t("no")
    rows = [[c["name_ar"] if ar else c["name_en"], c[f"target_{lang}"], fmt_int(c["cases"]), fmt_int(c["closed"]),
             fmt_int(c["on_time"]), fmt_int(c["late"]), fmt_int(c["overdue"]), fmt_pct(c["compliance_pct"]),
             fmt_pct(c["kpi_target_pct"]), "—" if c["met"] is None else (yes if c["met"] else no)] for c in classes]
    summary = [
        [b.t("kpi_on_time"), f"{fmt_pct(tl['on_time_pct'])} ({fmt_int(tl['on_time'])} / {fmt_int(tl['measured'])})"],
    ]
    flag = tl["crm_flag"]
    if flag["available"]:
        summary.append([b.t("kpi_on_time_crm"), f"{fmt_pct(flag['on_time_pct'])} ({fmt_int(flag['on_time'])} / {fmt_int(flag['flagged'])})"])
    summary.append([b.t("open"), fmt_int(tl["open"])])
    summary.append([b.t("overdue"), fmt_int(tl["overdue"])])
    notes = [
        "تُحتسب نسبة الإغلاق ضمن المهلة من تاريخي الإنشاء والإغلاق مقابل مستهدف فئة الشكوى في سجل مستويات الخدمة، على الشكاوى المغلقة؛ أما النسبة كما سجّلها النظام فتُعرض للمقارنة فقط."
        if ar else
        "On-time closure is computed from the opening and closure timestamps against each class's target in the SLA registry, over closed complaints; the CRM's own figure is shown for comparison only."
    ]
    if flag["available"] and flag["flagged_on_time_computed_late"]:
        notes.append(
            f"سجّل النظام {fmt_int(flag['flagged_on_time_computed_late'])} شكوى «ضمن الوقت المحدد» تجاوزت مهلة فئتها وفق التواريخ."
            if ar else
            f"The CRM flags {fmt_int(flag['flagged_on_time_computed_late'])} complaint(s) as on time that the timestamps show past their class target."
        )
    tables = [b.table("sla_by_class", ["sla_class", "target", "cases", "closed", "on_time", "late", "overdue", "compliance", "kpi_target", "met"], rows),
              b.table("sla_summary", ["indicator", "value"], summary)]
    charts = [b.chart("sla_by_class_stacked", ("الالتزام بالمهلة حسب فئة مستوى الخدمة", "Timeliness by SLA class"),
                      m["SLA_BANDS"]["classes"], [c["name_en"] for c in classes],
                      [(SLA_LABELS["on_time"]["ar"], SLA_LABELS["on_time"]["en"], m["SLA_BANDS"]["on_time"]),
                       (SLA_LABELS["late"]["ar"], SLA_LABELS["late"]["en"], m["SLA_BANDS"]["late"]),
                       (SLA_LABELS["open"]["ar"], SLA_LABELS["open"]["en"], m["SLA_BANDS"]["open"])],
                      [TIMELINESS_COLORS["on_time"], TIMELINESS_COLORS["late"], TIMELINESS_COLORS["open"]])]
    if m.get("SEVERITY"):
        sv = m["SEVERITY"]
        tables.append(b.table("severity", ["severity", "count", "share"], b.dist_rows(sv), names={"severities": sv["labels"]}))
        charts.append(b.chart("severity_mix", ("شدة الطلب", "Severity"), sv["labels"], p.E(sv["labels"]),
                              [("الشكاوى", "Complaints", sv["values"])], b.palette[: len(sv["labels"])],
                              names={"severities": sv["labels"]}))
    if m.get("ACKNOWLEDGEMENT", {}).get("available"):
        ack = m["ACKNOWLEDGEMENT"]
        tables[1]["rows"].append(dict(zip(tables[1]["columns"], [
            "الإقرار بالاستلام ضمن المهلة" if ar else "Acknowledged within target",
            f"{fmt_pct(ack['within_pct'])} ({fmt_int(ack['within'])} / {fmt_int(ack['measured'])})"])))
    sat = m.get("SATISFACTION", {})
    tables[1]["rows"].append(dict(zip(tables[1]["columns"], [
        "رضا المتعاملين بعد المعالجة" if ar else "Post-resolution satisfaction",
        (f"{fmt_pct(sat['result_pct'])}" + (f" / {fmt_pct(sat['target_pct'])}" if sat.get("target_pct") else ""))
        if sat.get("measured") else ("لم يُقَس في هذه الفترة" if ar else "Not measured this period")])))
    return b.section(None, "", b.t("st_timeliness"), content=n.timeliness_narrative, tables=tables, charts=charts, notes=notes)


def _misrouted(p: _Page) -> dict:
    b, m, n, lang, ar, E = p.b, p.m, p.n, p.lang, p.ar, p.E
    mr, at = m["MISROUTED"], m["ACTUAL_TYPE"]
    tables = [b.table("contact_types", ["contact_type", "count", "share"], b.dist_rows(at))]
    ids = mr["case_ids"]
    if ids:
        types = mr["types_by_id"]
        tables.append(b.table("misrouted_cases", ["case_id", "contact_type"],
                              [[cid, b.L(CONTACT_TYPE_AR.get(types.get(cid, ""), "")) or "—"] for cid in ids[:50]]))
    notes = []
    if len(ids) > 50:
        notes.append(f"تُدرج القائمة الكاملة ({fmt_int(len(ids))} حالة) في ورقة العمل المرافقة." if ar else
                     f"The full list ({fmt_int(len(ids))} cases) is in the companion workbook.")
    return b.section(None, "", b.t("st_misrouted"), content=n.misrouted_narrative, tables=tables, notes=notes,
                     charts=[b.chart("actual_type_mix", ("التوزيع الفعلي لأنواع التواصل", "Actual contact-type distribution"),
                                     at["labels"], E(at["labels"]), [("الحالات", "Cases", at["values"])], b.palette[: len(at["labels"])])])


def _category_focus(p: _Page) -> dict | None:
    """Section 02 (root-cause extraction)."""
    b, m, n, ar, E, title, primary, secondary = p.b, p.m, p.n, p.ar, p.E, p.title, p.primary, p.secondary
    if not m.get("BUNDLE"):
        return None
    focus_narr = {f.category: f for f in n.category_focus_narratives}
    subs = []
    for i, f in enumerate(m.get("CATEGORY_FOCUS", []), 1):
        fn = focus_narr.get(b.L(f["category"])) or focus_narr.get(f["category"])
        months_ar, months_en = list(f["months"]), list(f["months_en"])
        category_en = p.E1(f["category"], "categories", i)
        charts = [
            b.chart(f"focus_{i}_monthly_bar", (f"{f['category']} — التوزيع الشهري", f"{category_en} — monthly"),
                    months_ar, months_en, [("الشكاوى", "Complaints", list(f["months"].values()))], [primary]),
            b.chart(f"focus_{i}_bundle_bar", (f"{f['category']} — الحزم", f"{category_en} — bundles"),
                    f["bundles"]["labels"], E(f["bundles"]["labels"]), [("الشكاوى", "Complaints", f["bundles"]["values"])], [secondary],
                    names={"umbrellas": f["bundles"]["labels"]}),
        ]
        facts = [[b.t("cases"), fmt_int(f["count"])], [b.t("share"), fmt_pct(f["share_pct"])],
                 [b.t("kpi_on_time"), fmt_pct(f["on_time_pct"])]]
        body = [fn.overview, fn.why_this_category, fn.bundle_narrative] if fn else []
        subs.append(b.section(None, "", b.heading(f["category"], "categories", i), content="\n".join(x for x in body if x),
                              tables=[b.table(f"focus_{i}_facts", ["indicator", "value"], facts)], charts=charts))
    return b.section(RS.CATEGORY_FOCUS.value, "", title(RS.CATEGORY_FOCUS), subsections=subs) if subs else None


def _root_causes(p: _Page) -> dict | None:
    """Section 03 (root-cause extraction)."""
    b, m, n, lang, E, title, primary, umbrella_meta = p.b, p.m, p.n, p.lang, p.E, p.title, p.primary, p.umbrella_meta
    if not m.get("BUNDLE"):
        return None
    bd = m["BUNDLE"]
    meta = {u["id"]: u for u in umbrella_meta}
    colours = {uid: b.palette[i % len(b.palette)] for i, uid in enumerate(sorted(bd["ids"], key=lambda x: (meta.get(x, {}).get("order", 99), x)))}
    bd_names = {"umbrellas": bd["labels"]}
    subs = [b.section(None, "", "", content=n.bundle_distribution_narrative,
                      tables=[b.table("bundles", ["bundle", "cases", "share"], b.dist_rows(bd), names=bd_names)],
                      charts=[b.chart("bundle_bar", ("توزيع دوافع الشكوى (الحزم الموضوعية)", "Complaint motives (thematic bundles)"),
                                      bd["labels"], E(bd["labels"]), [("الشكاوى", "Complaints", bd["values"])],
                                      [colours[x] for x in bd["ids"]], names=bd_names)])]
    matrix = m["BUNDLE_BY_CATEGORY"]["counts"]
    names = list(matrix)[:10]
    matrix_names = {"categories": names, **bd_names}
    heat = b.chart("bundle_category_heatmap", ("الحزم حسب فئة الشكوى", "Bundles by complaint category"),
                   names, E(names), [(lab, E([lab])[0], [matrix[c].get(lab, 0) for c in names]) for lab in bd["labels"]],
                   names=matrix_names)
    heat["render_in_document"] = False
    subs.append(b.section(None, "", b.t("rc_matrix"), content=n.bundle_by_category_narrative,
                          tables=[b.table("bundle_by_category", ["category", *[b.L(x) or "" for x in bd["labels"]]],
                                          [[b.L(c), *[fmt_int(matrix[c].get(lab, 0)) for lab in bd["labels"]]] for c in names],
                                          names=matrix_names)],
                          charts=[heat]))
    per = m["ROOT_CAUSE_TOP"]["per_bundle"]
    narr = {x.bundle: x.narrative for x in n.bundle_narratives}
    bundle_subs = []
    for i, (uid, lab) in enumerate(zip(bd["ids"], bd["labels"]), 1):
        u = meta.get(uid, {})
        meaning = u.get(f"meaning_{lang}") or u.get("meaning_ar") or ""
        inner = per.get(lab, {"labels": [], "values": []})
        bundle_subs.append(b.section(None, "", b.heading(lab, "umbrellas", i),
                                     content="\n".join(x for x in (meaning, narr.get(b.L(lab)) or narr.get(lab, "")) if x),
                                     tables=[b.table(f"bundle_{i}_root_causes", ["root_cause", "cases"], [[b.L(r), fmt_int(v)] for r, v in zip(inner["labels"], inner["values"])],
                                                     names={"root_causes": inner["labels"]})] if inner["labels"] else []))
    subs.append(b.section(None, "", b.t("rc_per_bundle"), subsections=bundle_subs))
    top = m["ROOT_CAUSE_TOP"]
    subs.append(b.section(None, "", b.t("rc_top"), content=n.top_root_causes_narrative,
                          tables=[b.table("top_root_causes", ["root_cause", "cases"], [[b.L(r), fmt_int(v)] for r, v in zip(top["labels"], top["values"])],
                                          names={"root_causes": top["labels"]})],
                          charts=[b.chart("top_root_causes_bar", ("الأسباب الجذرية الأكثر تكراراً", "Most frequent root causes"),
                                          top["labels"], E(top["labels"]), [("الشكاوى", "Complaints", top["values"])], [primary],
                                          names={"root_causes": top["labels"]})]))
    if p.gap("late_by_bundle"):
        subs.append(b.section(None, "", b.t("rc_timeliness"), notes=[p.gap("late_by_bundle")]))
    elif m.get("LATE_BY_BUNDLE", {}).get("labels"):
        lb = m["LATE_BY_BUNDLE"]
        subs.append(b.section(None, "", b.t("rc_timeliness"), content=n.timeliness_by_bundle_narrative,
                              tables=[b.table("late_by_bundle", ["bundle", "late_share", "cases"], [[b.L(x), fmt_pct(pc), fmt_int(c)] for x, pc, c in zip(lb["labels"], lb["pct"], lb["counts"])],
                                              names={"umbrellas": lb["labels"]})],
                              charts=[b.chart("late_by_bundle_bar", ("المتجاوزة للمهلة حسب الحزمة", "Late share by bundle"),
                                              lb["labels"], E(lb["labels"]), [("النسبة", "Share", lb["pct"])], [TIMELINESS_COLORS["late"]],
                                              names={"umbrellas": lb["labels"]})]))
    return b.section(RS.ROOT_CAUSES.value, "", title(RS.ROOT_CAUSES), content=n.root_causes_intro, subsections=subs)


def _frictions_table(p: _Page, jm: list[dict]) -> dict:
    rows = [[p.pick(f, "name"), fmt_int(f["case_count"]), CATEGORY.get(f["root_cause_category"], {}).get(p.lang, ""), p.pick(f, "remedy")]
            for f in jm]
    return p.b.table("friction_points", ["friction", "cases", "root_cause_category", "remedy"], rows,
                     missing=p.unpicked("frictions", jm, "name"))


def _customer_journey(p: _Page) -> dict | None:
    """Optional — the journey frictions."""
    b, m, s, ar, E = p.b, p.m, p.s, p.ar, p.E
    jm = m.get("JOURNEY_MAP", [])
    if not jm:
        return b.section(RS.CUSTOMER_JOURNEY.value, "", p.title(RS.CUSTOMER_JOURNEY),
                         notes=["لم تُرصد نقاط احتكاك قابلة للتجميع في بيانات هذه الفترة." if ar else
                                "No groupable friction points were found in this period's data."])
    names_ar = [f["name_ar"] for f in jm]
    names_en = [f.get("name_en") or None for f in jm]
    return b.section(RS.CUSTOMER_JOURNEY.value, "", p.title(RS.CUSTOMER_JOURNEY), content=s.journey_narrative,
                     tables=[_frictions_table(p, jm)],
                     charts=[b.chart("frictions_bar", ("نقاط الاحتكاك في رحلة المتعامل", "Friction points in the customer journey"),
                                     names_ar, names_en, [("الشكاوى", "Complaints", [f["case_count"] for f in jm])], [p.primary],
                                     missing=p.unpicked("frictions", jm, "name"))])


def _digital_gaps(p: _Page) -> dict | None:
    """Optional — the merged gap table against the guidebook and the root causes behind it."""
    b, m, s, lang = p.b, p.m, p.s, p.lang
    subs: list[dict] = []
    gaps = m.get("GAP_TABLE", [])
    if gaps:
        rows = [[p.pick(g, "topic"), fmt_int(g["case_count"]),
                 GUIDEBOOK_STATUS[g["guidebook_status"]][lang] + (f" — {g['guidebook_excerpt']}" if g["guidebook_excerpt"] else ""),
                 GAP_TYPE.get(g["gap_type"], {}).get(lang, ""), p.pick(g, "recommendation")] for g in gaps]
        subs.append(b.section(None, "", b.t("gp_table"),
                              tables=[b.table("digital_gaps", ["topic", "cases", "guidebook_status", "gap_type", "recommendation"], rows,
                                              missing=p.unpicked("gaps", gaps, "topic"))]))
        by_cat: dict[str, int] = {}
        for f in m.get("JOURNEY_MAP", []):
            by_cat[f["root_cause_category"]] = by_cat.get(f["root_cause_category"], 0) + f["case_count"]
        subs.append(b.section(None, "", b.t("gp_roots"), content=s.gap_root_causes_narrative,
                              tables=[b.table("gap_root_causes", ["root_cause_category", "cases"], [[CATEGORY.get(k, {}).get(lang, k), fmt_int(v)] for k, v in sorted(by_cat.items(), key=lambda x: -x[1])])]))
    return b.section(RS.DIGITAL_GAPS.value, "", p.title(RS.DIGITAL_GAPS), content=s.digital_gaps_narrative,
                     notes=[] if gaps else [_omitted(lang, "guidebook_text" if (p.sources_meta.get("guidebook") or {}).get("entries") == 0 else "guidebook")],
                     subsections=subs)


def _digital_transformation(p: _Page) -> dict | None:
    """Section 04 — 6.1 the priority FAQs (questions only), 6.2 the proactive
    notifications, titled by the preventable count."""
    b, m, n, lang, ar = p.b, p.m, p.n, p.lang, p.ar
    subs: list[dict] = []
    faqs = m.get("VALIDATED_FAQS", [])
    if faqs:
        catalogue = any(q.get("published") for q in faqs)
        columns = ["item", "question", "frequency"] + (["published"] if catalogue else [])
        subs.append(b.section(None, "", b.t("dt_faqs"), tables=[b.table("faqs", columns, [
            [str(i), p.pick(q, "question"), fmt_int(q["frequency"])] + ([PUBLISHED[q["published"]][lang]] if catalogue else [])
            for i, q in enumerate(faqs, 1)
        ], missing=p.unpicked("faqs", faqs, "question"))]))
    notes = m.get("NOTIFICATION_OPPORTUNITIES", [])
    prev = m.get("PREVENTABLE") or {}
    if notes:
        heading = b.t("dt_notifications").format(n=fmt_int(prev.get("count", 0))) if prev.get("count") else b.t("dt_notifications_none")
        subs.append(b.section(
            None, "", heading, content=n.notifications_narrative,
            tables=[b.table("notifications", ["notification", "eliminated", "sample_message", "channel", "expected_impact"], [
                [p.pick(x, "type"), fmt_int(x["cases_eliminated"]), p.pick(x, "message"), p.pick(x, "channel"), p.pick(x, "impact")]
                for x in notes
            ], missing=p.unpicked("notifications", notes, "type"))],
            charts=[b.chart("preventable_bar", ("الحالات القابلة للتجنب حسب نوع الإشعار", "Preventable cases by notification"),
                            [x["type_ar"] for x in notes], [x.get("type_en") or None for x in notes],
                            [("الحالات", "Cases", [x["cases_eliminated"] for x in notes])], [p.secondary],
                            missing=p.unpicked("notifications", notes, "type"))],
        ))
    return b.section(RS.DIGITAL_TRANSFORMATION.value, "", p.title(RS.DIGITAL_TRANSFORMATION),
                     content=n.digital_transformation_narrative, subsections=subs,
                     notes=[] if subs else ["لم تُستخرج أسئلة شائعة أو فرص إشعارات بأدلة كافية في هذه الفترة." if ar else
                                            "No FAQs or notification opportunities with enough evidence were found this period."])


def _ai_use_cases(p: _Page) -> dict | None:
    """Optional — AI use cases, each tied to a source the engine counted, and the period comparison."""
    b, s, lang, comp, ar = p.b, p.s, p.lang, p.comp, p.ar
    rows = [[u.title, u.function,
             f"{p.source_names.get(u.source_ref, u.source_ref)} ({fmt_int(u.impact_cases)})", EFFORT[u.effort.value][lang]]
            for u in s.ai_use_cases]
    subs = []
    if comp:
        changes = comp.get("changes") or {}
        cmp_rows = [[b.t(label), fmt(changes[key]["baseline"]), fmt(changes[key]["current"])]
                    for key, label, fmt in (("total_cases", "kpi_total", fmt_int), ("on_time_pct", "kpi_on_time", fmt_pct),
                                            ("formal_rejection_rate", "kpi_rejection", fmt_pct),
                                            ("digital_share_pct", "kpi_digital", fmt_pct)) if key in changes]
        subs.append(b.section(None, "", b.t("comparison_with").format(period=comp["label"] if ar else comp["label_en"]),
                              tables=[b.table("period_comparison", ["indicator", "previous", "current"], cmp_rows)],
                              charts=[b.chart("period_comparison", ("المقارنة مع الفترة السابقة", "Period comparison"),
                                              ["إجمالي الشكاوى"], ["Total complaints"],
                                              [(comp["label"], comp["label_en"], [changes["total_cases"]["baseline"]]),
                                               (p.period.label_ar, p.period.label_en, [changes["total_cases"]["current"]])],
                                              [p.secondary, p.primary])]))
    return b.section(RS.AI_USE_CASES.value, "", p.title(RS.AI_USE_CASES), content=s.ai_use_cases_intro,
                     tables=[b.table("ai_use_cases", ["use_case", "function", "expected_impact", "effort"], rows,
                                     missing=p.unnamed_sources([u.source_ref for u in s.ai_use_cases]))] if rows else [],
                     subsections=subs)


def _improvement_roadmap(p: _Page) -> dict | None:
    """Section 05 — one table: horizon · recommendation · source · cases · impact · effort."""
    b, n, lang, title = p.b, p.n, p.lang, p.title
    src_names = p.source_names
    order = ["immediate", "short", "medium"]
    items = sorted(n.initiatives, key=lambda i: order.index(i.horizon.value))
    rows = [[HORIZON[i.horizon.value][lang], str(k), "\n".join(x for x in (i.title, i.description) if x),
             src_names.get(i.bundle_ref, i.bundle_ref), fmt_int(i.addresses_cases), i.expected_impact,
             EFFORT[i.effort.value][lang]] for k, i in enumerate(items, 1)]
    return b.section(RS.IMPROVEMENT_ROADMAP.value, "", title(RS.IMPROVEMENT_ROADMAP), content=n.roadmap_intro,
                     tables=[b.table("roadmap", ["horizon", "item", "initiative", "source_ref", "cases", "expected_impact", "effort"], rows,
                                     missing=p.unnamed_sources([i.bundle_ref for i in items]))] if rows else [])


def _conclusion(p: _Page) -> dict | None:
    b, n, lang, title, entity, period = p.b, p.n, p.lang, p.title, p.entity, p.period
    closing = [n.closing_statement] if n.closing_statement else []
    if entity.closing_statement:
        closing.append(entity.closing_statement)
    closing.append(f"{b.t('end_of_report')} | {entity.name(lang)} | {period.label(lang)}")
    subs = [
        b.section(None, "", b.t("cn_findings"), bullets=n.key_findings),
        b.section(None, "", b.t("cn_recommendations"), bullets=n.recommendations),
    ]
    if n.transformation_axes:
        axes = {a.axis.value: a.items for a in n.transformation_axes}
        keys = [k for k in ("accuracy", "availability", "intelligence")]
        depth = max(len(axes.get(k, [])) for k in keys)
        heads = [b.t(f"axis_{k}") for k in keys]
        subs.append(b.section(None, "", b.t("cn_axes"), tables=[b.named("transformation_axes", {
            "columns": heads,
            "rows": [dict(zip(heads, [(axes.get(k, []) + [""] * depth)[r] for k in keys])) for r in range(depth)],
        })]))
    if n.kpi_summary:
        heads = [b.t("kpi_volume"), b.t("kpi_quality"), b.t("kpi_avoidable")][: len(n.kpi_summary)]
        subs.append(b.section(None, "", b.t("cn_kpis"), tables=[b.named("kpi_summary", {"columns": heads, "rows": [dict(zip(heads, n.kpi_summary))]})]))
    subs.append(b.section(None, "", "", content="\n".join(closing)))
    return b.section(RS.CONCLUSION.value, "", title(RS.CONCLUSION), subsections=subs)


def _methodology(p: _Page) -> dict:
    """The first appendix — generated from run data: the sources, the classification
    method, the SLA registry used and the fields, after the note and its classification-quality line."""
    b, m, n, lang, ar, kpi, settings, method, sources_meta = p.b, p.m, p.n, p.lang, p.ar, p.kpi, p.settings, p.method, p.sources_meta
    log = m["PARSE_LOG"]
    crm = _template(settings.source_system, lang) or ("نظام إدارة علاقات المتعاملين" if ar else "CRM case export")
    source_rows: list[list[str]] = [[
        crm,
        "شكاوى المتعاملين بنصوص التفاصيل والرد" if ar else "Customer complaints with detail and resolution text",
        (f"{fmt_int(log['records_received'])} سجلاً مستلماً · {fmt_int(log['in_scope_total'])} شكوى ضمن النطاق" if ar
         else f"{fmt_int(log['records_received'])} records received · {fmt_int(log['in_scope_total'])} complaints in scope"),
        kpi["period_date_range"],
    ]]
    tax = sources_meta["taxonomy"]
    source_rows.append([
        ("فئات الشكاوى المعتمدة: " + tax["label"]) if ar else
        ("Complaint categories" + (f": {tax['label']}" if _template(tax["label"], lang) else "")),
        "قائمة مرجعية للجهة" if ar else "Tenant reference list",
        f"{tax['categories']} " + ("فئات" if ar else "categories"),
        "—",
    ])
    framework = {"entity_methodology": ("منهجية إدارة الشكاوى المعتمدة لدى الجهة", "The entity's complaints management methodology"),
                 "tamm": ("مؤشرات مركز الاتصال الحكومي", "Government contact-centre indicators"),
                 "gsr": ("النظام العالمي لتصنيف الخدمات", "Global Star Rating"),
                 "other": ("إطار الجهة", "The entity's framework")}[settings.timeliness_framework.value]
    source_rows.append([
        framework[0] if ar else framework[1],
        "فئات مستوى الخدمة ومستهدفاتها ومؤشرات الأداء" if ar else "SLA classes, targets and KPIs",
        f"{len(m['SLA_REGISTRY']['classes'])} " + ("فئات" if ar else "classes"),
        "—",
    ])
    gb = sources_meta.get("guidebook")
    if gb:
        source_rows.append([
            gb["title"] if ar else (_template(gb.get("title_en"), lang) or _template(gb["title"], lang) or "Service guide"),
            "دليل الخدمات المعتمد — مرجع تحليل الفجوات" if ar else "Approved service guide — the gap-analysis reference",
            ((f"{fmt_int(gb['pages'])} صفحة" if ar else f"{fmt_int(gb['pages'])} pages") if gb.get("pages") is not None else "—"),
            " · ".join(x for x in (str(gb.get("year") or ""), (f"الإصدار {gb['edition']}" if ar else f"edition {gb['edition']}")
                                   if gb.get("edition") else "") if x) or "—",
        ])
    if sources_meta.get("faq_catalogue"):
        source_rows.append([
            "قائمة الأسئلة الشائعة المنشورة" if ar else "Published FAQ catalogue",
            "قائمة مرجعية للجهة" if ar else "Tenant reference list",
            f"{fmt_int(sources_meta['faq_catalogue'])} " + ("سؤالاً" if ar else "questions"),
            "—",
        ])
    if sources_meta.get("umbrella_set"):
        us = sources_meta["umbrella_set"]
        source_rows.append([
            "الحزم الموضوعية المعتمدة" if ar else "Confirmed thematic bundles",
            "مجموعة الجهة المرحَّلة من الفترات السابقة" if ar else "The tenant's carried-forward set",
            f"{fmt_int(us['count'])} " + ("حزم" if ar else "bundles"),
            us.get("version") or "—",
        ])
    parse_rows = [
        ["السجلات المستلمة" if ar else "Records received", fmt_int(log["records_received"])],
        ["صفوف بلا رقم طلب (مستبعدة)" if ar else "Rows without a case id (excluded)", fmt_int(log["artefact_rows_dropped"])],
        ["حالات مكررة الرقم (مستبعدة)" if ar else "Repeated case ids (excluded)", fmt_int(log["duplicates_removed"])],
    ]
    if log.get("entity_rows_excluded"):
        parse_rows.append(["حالات جهات أخرى (مستبعدة)" if ar else "Other entities' cases (excluded)", fmt_int(log["entity_rows_excluded"])])
    for kind, count in (log.get("scope_excluded") or {}).items():
        parse_rows.append([(f"أنواع مسجلة غير الشكاوى: {kind}" if ar else f"Recorded types other than complaints: {kind}"), fmt_int(count)])
    parse_rows.append(["الشكاوى ضمن النطاق" if ar else "Complaints in scope", fmt_int(log["in_scope_total"])])
    s_sources = b.section(None, "", b.t("ap_sources"), tables=[
        b.table("sources", ["source", "nature", "size", "period"], source_rows),
        b.table("parse_log", ["item", "count"], parse_rows),
    ])
    s_method = b.section(None, "", b.t("ap_method"), content=_method_text(lang, method, settings))
    reg = m["SLA_REGISTRY"]
    reg_rows = [[c["name_ar"] if ar else c["name_en"], "، ".join(c["severity_values"]) if ar else ", ".join(c["severity_values"]),
                 c[f"target_{lang}"], fmt_pct(c["kpi_target_pct"])] for c in reg["classes"]]
    holidays = reg["public_holidays"]
    s_registry = b.section(None, "", b.t("ap_registry"), tables=[b.table("sla_registry", ["sla_class", "severity_values", "target", "kpi_target"], reg_rows,
                                                                        names={"severities": [v for c in reg["classes"] for v in c["severity_values"]]})],
                           notes=[(f"أسبوع العمل: {reg['working_calendar']} · العطل الرسمية المزوَّدة: {fmt_int(holidays)}" if ar
                                   else f"Working week: {reg['working_calendar']} · public holidays supplied: {fmt_int(holidays)}"),
                                  ("قيمة شدة الطلب غير المدرجة في السجل تُحسب «غير محدد» ولا تُستبعد." if ar else
                                   "A severity value the registry does not list is reported as 'unspecified', never dropped.")])
    field_rows = []
    from ..models.columns import COLUMN_BY_NAME

    for name in log["columns_mapped"]:
        spec = COLUMN_BY_NAME[name]
        empty = name in log.get("columns_present_but_empty", [])
        field_rows.append([
            spec.label_ar if ar else spec.label_en,
            (("لم يُزوَّد — " if ar else "Not provided — ") if empty else "") + (_role(spec.name, lang)),
        ])
    for name in log.get("label_columns_supplied", []):
        spec = COLUMN_BY_NAME[name]
        field_rows.append([spec.label_ar if ar else spec.label_en,
                           "تصنيف معتمد سابقاً (مجمَّد)" if ar else "Previously confirmed label (frozen)"])
    excluded_note = []
    if log.get("sensitive_columns_excluded"):
        excluded_note.append(
            f"استُبعدت {len(log['sensitive_columns_excluded'])} حقول هوية عند الاستلام بعد استخدامها لإخفاء البيانات الشخصية من النص."
            if ar else
            f"{len(log['sensitive_columns_excluded'])} identity column(s) were excluded at ingest after being used to redact the free text."
        )
    if log.get("columns_unmapped"):
        excluded_note.append(
            f"{len(log['columns_unmapped'])} حقول غير مطابقة للحقول الموحدة لم تُستخدم في أي قسم." if ar else
            f"{len(log['columns_unmapped'])} column(s) not mapped to a universal column were not read by any section."
        )
    dup = m["DUPLICATES"]
    excluded_note.append(
        f"مؤشر التكرار: {fmt_int(dup['category_count'])} شكوى في فئة الشكاوى المكررة، وورد لفظ التكرار في رد {fmt_int(dup['keyword_count'])} شكوى — مؤشر لجودة البيانات لا يُعاد به التصنيف."
        if ar else
        f"Duplicate indicator: {fmt_int(dup['category_count'])} complaints in the duplicate category; the duplicate keyword appears in {fmt_int(dup['keyword_count'])} resolutions — a data-quality signal, never used to reclassify."
    )
    s_fields = b.section(None, "", b.t("ap_fields"), tables=[b.table("fields", ["field", "role"], field_rows)],
                         notes=excluded_note + [x[lang] for x in m.get("DATA_NOTES", [])])
    # The sample output's one classification-quality line, after the steps — no heading, table or chart.
    content = "\n".join(x for x in (n.methodology_note, _quality_line(lang, m["CLASSIFICATION_QUALITY"])) if x)
    methodology = b.section(None, "", b.t("ap_methodology"), content=content,
                            subsections=[s_sources, s_method, s_registry, s_fields])
    b.whole.add(id(methodology))
    return methodology


def _appendices(p: _Page) -> dict | None:
    """Methodology · qualitative observations · journey friction points."""
    b, m, n, ar, title = p.b, p.m, p.n, p.ar, p.title
    jm = m.get("JOURNEY_MAP", [])
    subs = [_methodology(p)]
    if n.event_narratives:
        subs.append(b.section(None, "", b.t("ap_events"), bullets=n.event_narratives))
    if jm:
        subs.append(b.section(None, "", b.t("ap_frictions"), bullets=n.friction_points, tables=[_frictions_table(p, jm)]))
    else:
        subs.append(b.section(None, "", b.t("ap_frictions"),
                              notes=["لم تُرصد نقاط احتكاك قابلة للتجميع في بيانات هذه الفترة." if ar else
                                     "No groupable friction points were found in this period's data."]))
    return b.section(RS.APPENDICES.value, "", title(RS.APPENDICES), subsections=subs)


#: One builder per section key in ``sections.SECTIONS`` except the cover.
BUILDERS = {
    RS.EXECUTIVE_SUMMARY.value: _executive_summary,
    RS.STATISTICS.value: _statistics,
    RS.CATEGORY_FOCUS.value: _category_focus,
    RS.ROOT_CAUSES.value: _root_causes,
    RS.CUSTOMER_JOURNEY.value: _customer_journey,
    RS.DIGITAL_GAPS.value: _digital_gaps,
    RS.DIGITAL_TRANSFORMATION.value: _digital_transformation,
    RS.AI_USE_CASES.value: _ai_use_cases,
    RS.IMPROVEMENT_ROADMAP.value: _improvement_roadmap,
    RS.CONCLUSION.value: _conclusion,
    RS.APPENDICES.value: _appendices,
}


# ── What the tenant turned off ────────────────────────────────────────────────


def _for_display(p: _Page, spec: Any, view: SectionDisplay) -> _Page:
    """The page a section is built from: with its charts off, without the narrative
    fields that only describe a chart (``Section.chart_text``)."""
    if view.show_chart or not spec.chart_text:
        return p
    blank = {part: {f: type(getattr(node, f))() for f in spec.chart_text if f in spec.fields(part)}
             for part, node in (("report", p.n), ("sections", p.s))}
    return replace(p, n=p.n.model_copy(update=blank["report"]), s=p.s.model_copy(update=blank["sections"]))


def _apply_display(section: dict, view: SectionDisplay, whole: set[int]) -> None:
    """Leaves out the section's tables or charts when turned off, with what prints only
    for them — a table's note, a chart's title — and any sub-heading left with nothing
    under it. A paragraph stays. A node in ``whole`` (the methodology) is left as it is."""
    if not (view.show_table and view.show_chart):
        _strip(section, not view.show_table, not view.show_chart, whole)


def _strip(node: dict, tables: bool, charts: bool, whole: set[int]) -> bool:
    """True when something was left out of ``node`` or below it."""
    if id(node) in whole:
        return False
    cut = False
    for name, off in (("tables", tables), ("charts", charts)):
        if off and node.get(name):
            del node[name]
            cut = True
    if "subsections" in node:
        kept = []
        for sub in node["subsections"]:
            if _strip(sub, tables, charts, whole):
                cut = True
                if _empty(sub):
                    continue
            kept.append(sub)
        if kept:
            node["subsections"] = kept
        else:
            del node["subsections"]
    return cut


def _empty(node: dict) -> bool:
    """Nothing the Word document would print under the node's heading."""
    return (not (node.get("content") or "").strip()
            and not any(node.get(k) for k in ("bullets", "tables", "notes", "subsections"))
            and not any(c.get("render_in_document") is not False for c in node.get("charts") or []))


def _contents(section: dict, table_names: dict[int, str]) -> dict[str, list]:
    """A printed section's table ids, chart keys and data notes, in print order."""
    out: dict[str, list] = {"tables": [], "charts": [], "notes": []}
    known = {k.value for k in ChartKey}

    def visit(node: dict) -> None:
        for table in node.get("tables") or []:
            out["tables"].append(table_names.get(id(table), ""))
            if table.get("note"):
                out["notes"].append(table["note"])
        out["charts"] += [c["key"] for c in node.get("charts") or [] if c.get("key") in known]
        out["notes"] += list(node.get("notes") or [])
        for sub in node.get("subsections") or []:
            visit(sub)

    visit(section)
    return out


def _withheld_in(node: dict, stubs: dict[int, dict[str, list[str]]], out: dict[str, set[str]]) -> None:
    """The names behind the withheld tables and charts still in ``node`` after display."""
    for item in (node.get("tables") or []) + (node.get("charts") or []):
        for family, names in stubs.get(id(item), {}).items():
            out.setdefault(family, set()).update(names)
    for sub in node.get("subsections") or []:
        _withheld_in(sub, stubs, out)


def _template(text: Any, lang: str) -> str | None:
    """Tenant text a template prints as given: in English, only when it is in English —
    otherwise the template names the entry by its type."""
    if not text:
        return None
    return None if lang == "en" and has_arabic(text) else str(text)


def _number_subsections(section: dict) -> None:
    """Number subsections under their section: «01.2», «appendices.1»."""
    for i, sub in enumerate(section.get("subsections") or [], 1):
        sub["id"] = f"{section['id']}.{i}"
        _number_subsections(sub)


# ── Static paragraphs ─────────────────────────────────────────────────────────


def _role(column: str, lang: str) -> str:
    from ..models.columns import COLUMN_BY_NAME

    roles_ar = {
        "case_id": "مفتاح إزالة التكرار ورقم الدليل", "description": "مدخل التصنيف (ما اشتكى منه المتعامل)",
        "resolution_text": "مدخل التصنيف الأقوى (ما نفّذته الجهة)، ومصدر مؤشر التكرار وأسباب الرفض",
        "case_type": "تأكيد نطاق الشكاوى", "crm_service": "توزيع الخدمات وجدول الفجوات",
        "crm_service_group": "سياق التصنيف وتوزيع الخدمات الرئيسية", "channel": "مزيج القنوات والحصة الرقمية",
        "opened_datetime": "الفترة والتوزيع الشهري والمهلة", "closed_datetime": "الإغلاق والالتزام بالمهلة",
        "sla_status": "النسبة كما سجّلها النظام — للمقارنة فقط", "status": "نتائج المعالجة ونسبة الرفض الرسمي",
        "department": "التوزيع حسب الإدارات", "owner": "التقارير على مستوى الموظف (عند التفعيل)",
        "severity": "فئة مستوى الخدمة وتوزيع شدة الطلب", "escalation_datetime": "لا يُستخدم", "entity": "تحديد نطاق الجهة",
        "accepted_datetime": "زمن الإقرار بالاستلام", "crm_title": "سياق فقط — لا يُعتمد", "updated_datetime": "لا يُستخدم",
    }
    if lang == "ar":
        return roles_ar.get(column, "حقل إضافي")
    return COLUMN_BY_NAME[column].role.split(".")[0]


def _method_text(lang: str, method: dict[str, Any], settings: Any) -> str:
    model_gate, review_gate = settings.llm_threshold, settings.review_threshold
    if lang == "ar":
        lines = [
            "يعتمد التحليل شجرة قرار من أربعة مستويات، طبيعة الطلب لا صياغته هي المعيار الحاسم: (1) هل يعبّر النص عن استياء أو إبلاغ عن إخفاق أو رغبة في تقديم شكوى أو اعتراض رسمي؟ نعم ← شكوى، ولو تضمّن طلب إجراء؛ (2) وإلا هل يطلب تنفيذ إجراء محدد؟ نعم ← طلب خدمة؛ (3) سؤال عن معلومة ← استفسار؛ (4) رضا وثناء ← ثناء. ويُعامَل ما ورد ضمن الشكاوى وهو استفسار أو اقتراح أو ثناء تواصلاً وارداً في غير مساره: يُحصى ويُدرج ولا يُحلَّل.",
            f"يقرأ التصنيف حقلين فقط: تفاصيل الشكوى ورد المعالجة؛ وعند التعارض يحسم الرد. تُصنَّف الشكوى المكرَّرة النص مرة واحدة وتُنسخ تسمياتها إلى نظيراتها. المستوى الأول سلسلة قواعد على الكلمات الدالّة في فئات الجهة؛ وما تقل ثقته عن {model_gate} يُحال إلى نموذج الذكاء الاصطناعي، وما تقل ثقته بعد ذلك عن {review_gate} يُعاد تحليله في مراجعة معمّقة بنموذج أعلى قدرة.",
            f"في هذا التشغيل: {method['frozen']} شكوى بتصنيف معتمد سابقاً، و{method['duplicates']} شكوى مكرَّرة النص نُسخت تسمياتها، و{method['routed']} شكوى أُحيلت إلى النموذج، و{method['deep_reviewed']} خضعت للمراجعة المعمّقة، بقيت منها {method['low_confidence']} بثقة منخفضة وحُسبت بأفضل تسمياتها.",
            "نتائج المعالجة وفئة مستوى الخدمة وسبب الرفض ومؤشر التكرار قواعد محددة على حقول التصدير، لا تقديرات نموذج.",
        ]
        if method.get("root_causes"):
            lines.append(
                f"كُتب سبب جذري لكل شكوى وفق قواعد الأسباب الجذرية السبع، ثم جُمعت الأسباب في حزم موضوعية: {method['umbrellas']} حزمة، منها {method['new_umbrellas']} مقترحة جديدة بانتظار اعتماد مسؤول المجال."
            )
        return "\n".join(lines)
    lines = [
        "The analysis uses a four-level decision tree in which the nature of the request, not its wording, decides: (1) does the text express dissatisfaction, report a failure, or show a wish to lodge a formal complaint or objection? Yes → complaint, even if it also asks for an action; (2) otherwise, does it ask for a specific action? Yes → service request; (3) a question about information → inquiry; (4) satisfaction and praise → compliment. An inquiry, suggestion or compliment received as a complaint is a mis-routed contact: counted and listed, never analysed.",
        f"Classification reads two fields only — the complaint details and the resolution — and the resolution decides when they disagree. A complaint whose text repeats another's is classified once and its labels copied. Tier one is a rule chain on the categories' keyword signals; a case below {model_gate} confidence goes to the artificial-intelligence model, and one still below {review_gate} is re-analysed in a deep review by a more capable model.",
        f"In this run: {method['frozen']} complaints carried previously confirmed labels, {method['duplicates']} text duplicates had their labels copied, {method['routed']} went to the model and {method['deep_reviewed']} were deep-reviewed, of which {method['low_confidence']} remain low-confidence and are counted with their best labels.",
        "The handling outcome, the SLA class, the rejection reason and the duplicate indicator are fixed rules over the export's fields, never model estimates.",
    ]
    if method.get("root_causes"):
        lines.append(
            f"A root cause was written for every complaint to the seven root-cause rules and grouped into thematic bundles: {method['umbrellas']} bundles, {method['new_umbrellas']} of them newly proposed and awaiting the Domain Admin's confirmation."
        )
    return "\n".join(lines)


def _quality_line(lang: str, cq: dict[str, Any]) -> str:
    parts = "، ".join(f"{k} {pc}%" for k, pc in zip(cq["provenance"], cq["provenance_pct"]))
    if lang == "ar":
        return (f"جودة التصنيف: {parts}. متوسط الثقة {cq['mean_confidence']}، و{cq['pct_ge_threshold']}% من الحالات بثقة "
                f"{cq['llm_threshold']} فأعلى، و{cq['low_confidence']} حالة بثقة منخفضة بعد المراجعة المعمّقة"
                + (f"، و{cq['unclassified']} حالة غير مصنَّفة." if cq.get("unclassified") else "."))
    parts_en = ", ".join(f"{_prov_en(k)} {pc}%" for k, pc in zip(cq["provenance"], cq["provenance_pct"]))
    return (f"Classification quality: {parts_en}. Mean confidence {cq['mean_confidence']}; {cq['pct_ge_threshold']}% of cases at "
            f"{cq['llm_threshold']} or above; {cq['low_confidence']} cases low-confidence after the deep review"
            + (f"; {cq['unclassified']} unclassified." if cq.get("unclassified") else "."))


def _prov_en(label: str) -> str:
    from ..engine.wording import PROVENANCE_EN

    for key, ar in PROVENANCE.items():
        if ar == label:
            return PROVENANCE_EN[key]
    return label


def _omitted(lang: str, what: str) -> str:
    texts = {
        "guidebook": ("لم يُدرج جدول الفجوات الرقمية لعدم تزويد دليل الخدمات المعتمد ضمن القوائم المرجعية.",
                      "The digital gap table is omitted because no approved service guide was provided."),
        "guidebook_text": ("لم يُدرج جدول الفجوات الرقمية لأن دليل الخدمات زُوِّد ببياناته الوصفية دون نصه.",
                           "The digital gap table is omitted because the service guide arrived without its text."),
        # The columns are there (a missing column prints its gap note instead); a reference list is not.
        "timeliness": ("غير متاح: لم يُزوَّد سجل مهل المعالجة، فلا تُحتسب فئة مستوى الخدمة ولا الالتزام بالمهلة.",
                       "Not available: the deadline registry was not provided, so neither the SLA class nor timeliness can be computed."),
        "status": ("غير متاح: لم تُزوَّد قيم الحالة المعتمدة، فلا تُحتسب نتائج المعالجة ولا نسبة الرفض الرسمي.",
                   "Not available: the status values were not provided, so neither the handling outcome nor the formal rejection rate can be computed."),
    }
    return texts[what][0 if lang == "ar" else 1]
