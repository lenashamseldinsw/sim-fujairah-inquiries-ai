"""
Arabic signed numbers and ranges in Word (the platform's document rules). In a
right-to-left run Word moves a sign behind its digits («-49.6%» shows as «49.6-%») and
reverses a range; each must be its own left-to-right run. Arabic only — the marks never
reach the English document, the metrics or the narratives.
"""
from __future__ import annotations

import re
import zipfile

from noveintel_complaints.report.word import build_document

LRM = "‎"


def _report(lang: str) -> dict:
    ar = lang == "ar"
    text = ("انخفض المؤشر بنسبة -49.6% في الفئة العمرية 18 - 25 خلال الفترة 01/04/2026 – 30/06/2026." if ar
            else "The indicator fell by -49.6% in the 18 - 25 band over 01/04/2026 – 30/06/2026.")
    return {
        "language": lang, "rtl": ar, "period": "Q2 2026", "document_name": "t",
        "cover": {"title": "T", "entity": "E", "period": "Q2 2026", "date_range": "01/04/2026 – 30/06/2026",
                  "tiles": [{"label": "L", "value": "-3.5%"}]},
        "sections": [{"id": "01", "title": "S", "content": text}],
        "branding": {},
    }


def _xml(tmp_path, lang: str) -> str:
    path = tmp_path / f"{lang}.docx"
    build_document(_report(lang), path)
    with zipfile.ZipFile(path) as z:
        return z.read("word/document.xml").decode("utf-8")


def test_arabic_signed_numbers_and_ranges_are_their_own_left_to_right_runs(tmp_path):
    xml = _xml(tmp_path, "ar")
    ltr = re.findall(r'<w:rtl w:val="0"/></w:rPr><w:t[^>]*>([^<]*)</w:t>', xml)
    assert f"{LRM}-49.6%{LRM}" in ltr and f"{LRM}18 - 25{LRM}" in ltr


def test_an_arabic_date_range_is_never_marked_mid_date(tmp_path):
    xml = _xml(tmp_path, "ar")
    assert "01/04/2026 إلى 30/06/2026" in xml
    assert not re.search(rf"\d{{4}} – \d\d{LRM}", xml) and "2026 – 30" not in xml


def test_the_english_document_carries_no_marks(tmp_path):
    xml = _xml(tmp_path, "en")
    assert LRM not in xml and "-49.6%" in xml and "01/04/2026 – 30/06/2026" in xml
