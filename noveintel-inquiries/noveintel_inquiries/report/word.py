"""
Rendering the report data as a Word document — one renderer, both languages.

Draws only what ``assemble`` placed: the cover from ``report["cover"]``, then each
section's paragraphs, bullet lists, tables, charts and data notes. Arabic renders
right-to-left in Dubai, English left-to-right in Calibri.

**Colours (Prerequisites §5).** The tenant's brand when the request sent one, and
NoveAI Navy / Magenta when it did not — the documented default. Status colours
(within / near / over deadline) are platform-locked and come with the chart, never
from the brand. Nothing on the cover or in a footer names an organisation the request
did not name.

**The builder** is sword-word-builder, the release wheel vendored in ``vendor/`` and
upgraded with ``scripts/update_swb.*``. The options below that SWB leaves off by default
keep the look of the vendored copy it replaced: charts in Word's own look, left to right
with the first horizontal bar at the bottom, value labels on pies only (their share, at
the best-fit position); table of contents entries flush at every level. Right-to-left tables keep their columns in logical order — SWB's
``w:bidiVisual`` puts the first column on the right. This file is the same in both
services.
"""
from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

from sword_word_builder import (
    ChartStyle,
    CoverPage,
    DocumentConfig,
    TableStyle,
    TextStyle,
    TocStyle,
    WordBuilder,
)

from ..models.entity import NOVEAI_MAGENTA, NOVEAI_NAVY
from .labels import t

__all__ = ["build_document", "theme_of", "Theme", "DEFAULT_THEME"]

DARK_GRAY = "404040"
MID_GRAY = "555555"
SOFT_GRAY = "6B6B6B"
_HEX_RE = re.compile(r"^[0-9a-fA-F]{6}$")


@dataclasses.dataclass(frozen=True)
class Theme:
    primary: str
    secondary: str


DEFAULT_THEME = Theme(primary=NOVEAI_NAVY.lstrip("#").upper(), secondary=NOVEAI_MAGENTA.lstrip("#").upper())


def _hex(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    token = value.strip().lstrip("#")
    if len(token) == 3:
        token = "".join(c * 2 for c in token)
    return token.upper() if _HEX_RE.match(token) else None


def theme_of(report: dict) -> Theme:
    """The brand colours in the report's branding pack, or the documented default."""
    brand = (report.get("branding") or {}).get("brand")
    if not isinstance(brand, dict):
        return DEFAULT_THEME
    primary = _hex(brand.get("primary"))
    if primary is None:
        return DEFAULT_THEME
    return Theme(primary=primary, secondary=_hex(brand.get("secondary")) or primary)


def _font(rtl: bool) -> str:
    return "Dubai" if rtl else "Calibri"


# Arabic is drawn with its complex-script size and bold (complex_script_formatting), which
# signed numbers and ranges need: only then is each isolated number its own left-to-right
# run that Word draws as written. The sizes are pinned to what Word drew before, when the
# Arabic took the document's base size whatever the style asked: 12 pt for every
# paragraph and 16 pt for the cover title. Bold Arabic (table headers, bold lines) now
# prints bold, as asked.
_AR_TEXT_PT = 12
_AR_COVER_TITLE_PT = 16


def _pt(rtl: bool, size: float) -> float:
    """A paragraph's size: as asked in English, today's 12 pt in Arabic."""
    return _AR_TEXT_PT if rtl else size


def _config(report: dict, theme: Theme) -> DocumentConfig:
    rtl = report["rtl"]
    lang = report["language"]
    return DocumentConfig(
        page_size="Letter",
        margin_top=2.54, margin_bottom=2.54, margin_left=2.54, margin_right=2.54,
        default_font=_font(rtl), default_font_size=12 if rtl else 11, default_rtl=rtl,
        accent_color=theme.primary, secondary_color=theme.secondary, heading_color=theme.primary,
        heading1_size=16, heading2_size=13, heading3_size=12, heading_bold=True,
        heading1_separator=False, heading2_separator=False, heading3_separator=False,
        header_type="text", header_text=f"{t('doc_title', lang)}  ·  {report['period']}",
        header_alignment="CENTER", header_text_color=theme.primary, header_font_size=10,
        header_bottom_border_color=theme.primary,
        footer_type="text_and_page_number", footer_text=t("footer", lang),
        footer_alignment="CENTER", footer_text_color=MID_GRAY, footer_font_size=9,
        footer_top_border_color=theme.primary, skip_first_page_header_footer=False,
        # Arabic only: signed numbers and ranges in their own left-to-right runs, so «-49.6%»
        # does not print as «49.6-%». The English document is written as before.
        complex_script_formatting=rtl,
        isolate_numbers_in_rtl=rtl,
    )


def _table_style(theme: Theme, rtl: bool) -> TableStyle:
    return TableStyle(
        header_bg_color=theme.primary, header_text_color="FFFFFF", header_bold=True,
        header_font_size=10, row_bg_color="FFFFFF", alt_row_bg_color="EEEEF3",
        border_color="CCCCCC", border_width_pt=0.5, font_size=9 if not rtl else 10,
        text_alignment="RIGHT" if rtl else "LEFT", rtl=rtl,
        # The replaced copy's table layout: no repeated, unsplittable or kept-with-next
        # header row (each moved tables, and sections, a page later), and the edges drawn
        # by the "Table Grid" style.
        header_repeat=False, header_cant_split=False, header_keep_with_next=False,
        table_borders="style",
        # Right-to-left tables placed as the replaced copy placed them, inside the margins.
        edge_alignment="ltr_position",
    )


def _chart_style(word_kind: str) -> ChartStyle:
    base = ChartStyle(
        width_cm=15, height_cm=9, show_legend=True, legend_position="b", show_data_labels=False,
        show_gridlines=True, axis_font_size=9, legend_font_size=9, title_font_size=12,
        bar_category_order="first_at_bottom",
        # Word's own chart look and no chart font, as the replaced copy wrote: Word then
        # draws chart text in Arial. With Dubai it drops half the Arabic bar labels.
        chart_look="word_default",
    )
    if word_kind in _ROUND:
        base = dataclasses.replace(
            base, show_data_labels=True, show_data_label_values=False, show_data_label_percentages=True,
            data_label_font_size=8,
            # Word takes no label position on a doughnut.
            data_label_position="bestFit" if word_kind == "pie" else None,
        )
    return base


def _cover(builder: WordBuilder, report: dict, theme: Theme, logo_path: str | None) -> None:
    rtl = report["rtl"]
    cover_data = report["cover"]
    cover = CoverPage()
    cover.add_spacer(10)
    if logo_path:
        cover.add_picture(logo_path, width_cm=4.2, height_cm=2.7, alignment="CENTER")
    cover.add_horizontal_separator(native=True, color=theme.primary)
    cover.add_heading(cover_data["title"], level=1, rtl=rtl,
                      style=TextStyle(size=_AR_COVER_TITLE_PT if rtl else 20, alignment="CENTER", color=theme.primary,
                                      space_before=10, space_after=6))
    cover.add_paragraph(cover_data["entity"], rtl=rtl,
                        style=TextStyle(size=_pt(rtl, 16), bold=True, alignment="CENTER", color=theme.secondary, space_after=2))
    if cover_data.get("center"):
        cover.add_paragraph(cover_data["center"], rtl=rtl, style=TextStyle(size=_pt(rtl, 12), alignment="CENTER", color=SOFT_GRAY))
    if cover_data.get("name_short"):
        cover.add_paragraph(cover_data["name_short"], rtl=False, style=TextStyle(size=11, alignment="CENTER", color=SOFT_GRAY))
    cover.add_horizontal_separator(native=True, color=theme.primary)
    cover.add_paragraph(f"{cover_data['period']}  ·  {cover_data['date_range']}", rtl=rtl,
                        style=TextStyle(size=_pt(rtl, 13), bold=True, alignment="CENTER", color=theme.primary, space_before=6, space_after=10))
    rows = [{t("indicator", report["language"]): tile["label"], t("value", report["language"]): tile["value"]}
            for tile in cover_data["tiles"]]
    cover.add_table(rows, style=_table_style(theme, rtl), rtl=rtl)
    if cover_data.get("source_system"):
        cover.add_paragraph(cover_data["source_system"], rtl=rtl, style=TextStyle(size=_pt(rtl, 10), alignment="CENTER", color=SOFT_GRAY))
    cover.add_paragraph(f"{cover_data['entity']}  |  {t('prepared_by', report['language'])}", rtl=rtl,
                        style=TextStyle(size=_pt(rtl, 9), alignment="CENTER", color=SOFT_GRAY, space_before=12))
    builder.add_cover_page(cover)


def _table(builder: WordBuilder, table: dict, theme: Theme, rtl: bool) -> None:
    if table.get("withheld"):
        # A table the English report withholds: the note in its place, under its heading.
        builder.add_paragraph(table.get("note", ""), rtl=rtl, italic=True, style=TextStyle(size=_pt(rtl, 9), color=SOFT_GRAY))
        return
    columns, rows = table.get("columns", []), table.get("rows", [])
    if not columns or not rows:
        return
    builder.add_table([{c: row.get(c, "") for c in columns} for row in rows], style=_table_style(theme, rtl), rtl=rtl)
    if table.get("note"):
        builder.add_paragraph(table["note"], rtl=rtl, italic=True, style=TextStyle(size=_pt(rtl, 9), color=SOFT_GRAY))


# ``ChartKind`` → the Word chart type. ``bar`` is vertical columns (CDA's meaning) and
# ``horizontal_bar`` Word's bar; a heatmap or gauge is data only, never drawn here.
_WORD_KINDS = {
    "bar": "column", "horizontal_bar": "bar", "pie": "pie", "donut": "doughnut",
    "line": "line", "stacked_bar": "stacked_column",
}
_ROUND = ("pie", "doughnut")


def _chart(builder: WordBuilder, chart: dict, lang: str, rtl: bool) -> None:
    word_kind = _WORD_KINDS.get(chart.get("type", ""))
    if chart.get("render_in_document") is False or word_kind is None:
        return
    if any(c is None for c in chart.get(f"categories_{lang}", [])):
        return   # a category with no name in this language (CDA's ``drawable``)
    series = []
    for s in chart.get("series", []):
        entry = {"name": s.get(f"name_{lang}") or s.get("name_ar", ""), "values": s.get("data", [])}
        colors = [c.lstrip("#") for c in s.get("colors") or []]
        if word_kind not in _ROUND and colors:
            # One colour for the series, or one per bar (a round chart drawn as bars).
            entry["color"] = colors[0] if len(colors) == 1 else colors
        series.append(entry)
    style = _chart_style(word_kind)
    slices = [c.lstrip("#") for c in (chart.get("series") or [{}])[0].get("colors") or []]
    if word_kind in _ROUND and slices:
        style = dataclasses.replace(style, series_colors=slices)
    builder.add_chart(
        {"title": chart.get(f"title_{lang}", ""), "categories": chart.get(f"categories_{lang}", []), "series": series},
        chart_type=word_kind, style=style, rtl=False,
    )


def _section(builder: WordBuilder, section: dict, depth: int, theme: Theme, lang: str, rtl: bool) -> None:
    if section.get("title"):
        builder.add_heading(section["title"], level=min(depth, 3), rtl=rtl)
    for para in (section.get("content") or "").split("\n"):
        if para.strip():
            builder.add_paragraph(para.strip(), rtl=rtl, style=TextStyle(alignment="JUSTIFY", color="000000"))
    for item in section.get("bullets") or []:
        builder.add_paragraph(f"•  {item}", rtl=rtl, style=TextStyle(alignment="JUSTIFY", color="000000"))
    for table in section.get("tables") or []:
        _table(builder, table, theme, rtl)
    for chart in section.get("charts") or []:
        _chart(builder, chart, lang, rtl)
    for note in section.get("notes") or []:
        builder.add_paragraph(f"{t('data_note', lang)}: {note}", rtl=rtl, italic=True, style=TextStyle(size=_pt(rtl, 9), color=SOFT_GRAY))
    for sub in section.get("subsections") or []:
        _section(builder, sub, depth + 1, theme, lang, rtl)


# A slash-date range («01/04/2026 – 30/06/2026»): sword-word-builder 0.2.7's number
# isolation marks it mid-date («2026 – 30»), and marking it ourselves does not stop it.
# The Arabic document prints such a range with «إلى» instead, which it leaves alone and
# Word reads in order. The report data, metrics and narratives keep the dash.
_DATE_RANGE = re.compile(r"(\d{1,2}/\d{1,2}/\d{4})\s*[–—-]\s*(\d{1,2}/\d{1,2}/\d{4})")


def _for_arabic(node):
    if isinstance(node, str):
        return _DATE_RANGE.sub(r"\1 إلى \2", node)
    if isinstance(node, list):
        return [_for_arabic(x) for x in node]
    if isinstance(node, dict):
        return {k: _for_arabic(v) for k, v in node.items()}
    return node


def build_document(report: dict, output_path: str | Path) -> None:
    """Render one language's report data to a .docx."""
    theme = theme_of(report)
    rtl, lang = report["rtl"], report["language"]
    if rtl:
        report = _for_arabic(report)
    builder = WordBuilder(_config(report, theme))
    _cover(builder, report, theme, (report.get("branding") or {}).get("logo_path"))
    builder.add_toc(TocStyle(
        heading_text=t("toc", lang), heading_bg_color=theme.primary, heading_text_color="FFFFFF",
        heading_font=_font(rtl), entry_font=_font(rtl), rtl=rtl, exclude_cover_page=True,
        entry_indent=0,  # every level flush, as in the replaced copy
    ))
    for section in report.get("sections", []):
        _section(builder, section, 1, theme, lang, rtl)
    builder.save(str(output_path))


def build_from_json(json_path: str | Path, output_path: str | Path) -> None:
    build_document(json.loads(Path(json_path).read_text(encoding="utf-8")), output_path)
