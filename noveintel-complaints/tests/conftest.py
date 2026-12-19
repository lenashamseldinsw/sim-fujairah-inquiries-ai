"""
Shared fixtures.

The service is self-contained: no test reaches outside this project. Model calls are
answered by ``tests.fakes.FakeGateway``, so the suite needs no network and no key.
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from noveintel_complaints.models import EntityInfo, GenerateComplaintsReportRequest

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PROJECT_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def entity() -> EntityInfo:
    """A tenant identity with no logo — the minimum a request must carry. No client is
    named in a test either (BO v1.1 §0)."""
    return EntityInfo(name_ar="الجهة المرجعية", name_en="Reference Entity")


def _record(case_id: str, opened: str, closed: str | None, description: str, resolution: str, *,
            severity: str = "طلب روتينى", status: str = "‏‏تم الموافقة على الحل ", channel: str = "تطبيق الهاتف ",
            service: str = "أخرى", department: str = "الإدارة العامة للعمليات", flag: str | None = "نعم") -> dict[str, Any]:
    return {
        "رقم الطلب": case_id,
        "تاريخ الإنشاء": opened,
        "تاريخ إغلاق الطلب": closed,
        "نوع المكالمة": "شكاوى",
        "تفاصيل الطلب": description,
        "الحل": resolution,
        "شدة الطلب": severity,
        "الحالة": status,
        "قناه تقديم الخدمة": channel,
        "الخدمة": service,
        "الإداره العامة": department,
        "إغلاق الطلب خلال الوقت المحدد": flag,
    }


@pytest.fixture
def record_dicts() -> list[dict[str, Any]]:
    """A small complaints export, keyed by the CRM's own headers (as the platform may
    forward them), covering every handling outcome and every SLA class."""
    return [
        _record("CASE-1001", "2026-01-05 09:00:00", "2026-01-07 10:00:00",
                "قدمت بلاغاً عن سرقة ولم يتم التواصل معي حتى الآن، أرجو المتابعة",
                "تم التواصل مع المتعامل وإفادته بإحالة البلاغ إلى النيابة"),
        _record("CASE-1002", "2026-01-06 09:00:00", "2026-01-06 15:00:00",
                "شكوى مكررة بخصوص بلاغ سابق لم يتم الرد عليه",
                "الطلب مكرر وسبق تقديم الشكوى وجاري معالجتها", status="طلب مرفوض"),
        _record("CASE-1003", "2026-01-10 08:00:00", "2026-01-13 08:00:00",
                "اعتراض على مخالفة مرورية صدرت بالخطأ على مركبتي",
                "بعد التدقيق تبين صحة المخالفة وتم إبلاغ المتعامل", severity="طلب حرج", channel="موقع الكترونى ",
                service="إعتراض على المخالفات المرورية"),
        _record("CASE-1004", "2026-02-02 11:00:00", "2026-02-20 11:00:00",
                "تأخر إصدار شهادة حسن سيرة وسلوك دون توضيح السبب",
                "تم إصدار الشهادة وإرسالها", severity="طلب معقد", status="طلب منجز", channel="اتصال "),
        _record("CASE-1005", "2026-02-15 10:00:00", None,
                "misrouted كيف يمكنني الاستعلام عن مخالفات مركبتي؟",
                "يرجى الدخول على التطبيق الذكي للاستعلام", channel="NCRM", flag=None),
        _record("CASE-1006", "2026-03-01 10:00:00", "2026-03-02 10:00:00",
                "شكوى خارج الاختصاص تتعلق بجهة أخرى",
                "الشكوى خارج الاختصاص وتم توجيه المتعامل إلى الجهة المختصة", status="طلب مرفوض",
                channel="بريد الكترونى "),
    ]


@pytest.fixture
def request_body(record_dicts, entity) -> dict[str, Any]:
    """A ready-to-POST body: every setting and reference list at its default."""
    return {
        "records": record_dicts,
        "entity": entity.model_dump(exclude_none=True),
        "options": {"include_english": False},
    }


@pytest.fixture
def analysis_request(request_body) -> GenerateComplaintsReportRequest:
    return GenerateComplaintsReportRequest.model_validate(request_body)


@pytest.fixture
def gateway(monkeypatch):
    """Every Core42 call answered locally."""
    from .fakes import install

    return install(monkeypatch)


def _reference(period: str) -> list[dict[str, Any]]:
    path = FIXTURES / f"reference_{period}_labels.json.gz"
    if not path.is_file():
        pytest.skip("The reference-period fixtures are not in this checkout (scripts/make_reference_fixtures.py).")
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="session")
def reference_2025() -> list[dict[str, Any]]:
    """The reference tenant's 2025 export (241 complaints) with the delivered workbook's
    categories as frozen labels — structured columns only; the resolution reduced to the
    duplicate and rejection keywords it carried."""
    return _reference("2025")


@pytest.fixture(scope="session")
def reference_q1_2026() -> list[dict[str, Any]]:
    """The reference tenant's Q1 2026 export (174 complaints), likewise."""
    return _reference("q1_2026")
