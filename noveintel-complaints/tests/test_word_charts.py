"""
Every chart Word opens must validate against ISO/IEC 29500's chart schema (dml-chart.xsd):
Word repairs some invalid charts and refuses others, and LibreOffice draws both. Both
languages, every chart in a whole run's documents.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import pytest
from lxml import etree

from noveintel_complaints.models import Language

from .test_pipeline import _request, _run

SCHEMA = etree.XMLSchema(etree.parse(str(Path(__file__).parent / "schemas" / "ooxml" / "dml-chart.xsd")))


def _chart_parts(document: bytes) -> list[tuple[str, etree._Element]]:
    with zipfile.ZipFile(io.BytesIO(document)) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"word/charts/chart\d+\.xml", n)),
                       key=lambda n: int(re.search(r"\d+", n).group()))
        return [(n, etree.fromstring(z.read(n))) for n in names]


@pytest.fixture(scope="module")
def documents(request, tmp_path_factory):
    from .fakes import FakeGateway, install

    mp = pytest.MonkeyPatch()
    install(mp, FakeGateway())
    try:
        fixture = request.getfixturevalue("reference_2025")
        bundle, _ = _run(_request(fixture), tmp_path_factory.mktemp("charts"))
    finally:
        mp.undo()
    out = {}
    for lang in (Language.AR, Language.EN):
        ref = bundle.documents.report[lang]
        out[lang] = Path(ref.url.removeprefix("file://")).read_bytes()
    return out


@pytest.mark.parametrize("lang", [Language.AR, Language.EN])
def test_every_chart_in_the_report_is_schema_valid(documents, lang):
    parts = _chart_parts(documents[lang])
    assert parts, "the report draws charts"
    for name, part in parts:
        assert SCHEMA.validate(part), f"{lang.value} {name}: {SCHEMA.error_log.last_error}"
