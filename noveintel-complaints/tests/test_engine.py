"""
Layer 1 — the parser, the handling rules and ``compute``.

The reference periods (BO, *Differences from the Inquiries Implementation* v1.1 §9) are
reproduced on the frozen label set — the delivered classification workbooks' categories —
exactly where the BO lists an engine figure: totals, closed and open, the digital share,
channels, categories, departments, the formal rejection rate, the rejection reasons, the
duplicate indicator and the raw severity. On-time closure and the handling outcome
follow the v1.1 rules (timestamps against the registry
over closed cases; four exclusive outcomes), and the values this engine states for the
fixtures are pinned here.
"""
from __future__ import annotations

from datetime import date, datetime

import pytest

from noveintel_complaints.classification.labels import UmbrellaRegistry, apply_frozen
from noveintel_complaints.engine.compute import ComputeInputs, compute, pct, preventable
from noveintel_complaints.engine.handling import Calendar, apply_handling, deadline_for, period_close, sla_class_of
from noveintel_complaints.engine.parse import parse_records, read_on_time_flag
from noveintel_complaints.engine.period import period_from_datetimes
from noveintel_complaints.engine.taxonomy import load_taxonomy
from noveintel_complaints.engine.text import clean_label, fold_text
from noveintel_complaints.models import ComplaintRecord, ReferenceLists, SlaClass, TenantSettings
from noveintel_complaints.models.settings import WorkingCalendar
from .sample_lists import fujairah_lists


def _engine(rows, settings=None, refs=None):
    settings = settings or TenantSettings()
    refs = refs or ReferenceLists.model_validate(fujairah_lists())
    records = [ComplaintRecord.model_validate(r) for r in rows]
    parsed = parse_records(records, settings)
    tax = load_taxonomy(refs.taxonomy)
    apply_frozen(parsed.cases, tax, UmbrellaRegistry([]))
    period = period_from_datetimes([r.opened_datetime for r in records])
    apply_handling(parsed.cases, settings, tax, period_close(period), refs)
    metrics = compute(ComputeInputs(cases=parsed.cases, settings=settings, taxonomy=tax, period=period,
                                    parse_log=parsed.log, reference=refs))
    return metrics, parsed.cases


def _by_label(block, translate=None):
    return dict(zip(block["labels"], block["values"]))


CATEGORY = {
    "duplicate": "شكاوى مكررة (مرفوضة)", "security": "شكاوى أمنية وجنائية", "traffic": "شكاوى على الخدمات المرورية",
    "jurisdiction": "شكاوى خارج الاختصاص والأخرى", "no_service": 'شكاوى بلا تصنيف خدمي ("أخرى")',
    "certificates": "شكاوى شهادات وتصاريح",
}
DEPARTMENT = {"operations": "الإدارة العامة لعمليات الشرطية", "traffic": "إدارة المرور وترخيص الاليات",
              "correctional": "المنشآت العقابية و الإصلاحية", "other": "أخرى"}


@pytest.fixture(scope="module")
def year_2025(reference_2025):
    return _engine(reference_2025)


@pytest.fixture(scope="module")
def q1_2026(reference_q1_2026):
    return _engine(reference_q1_2026)


class TestReference2025:
    """§9, the 2025 column."""

    def test_total_and_closed(self, year_2025):
        m = year_2025[0]
        assert m["KPI"]["total_cases"] == 241
        assert (m["CLOSED"]["closed_cases"], m["CLOSED"]["open_cases"]) == (234, 7)

    def test_digital_share_and_channels(self, year_2025):
        m = year_2025[0]
        assert m["KPI"]["digital_share_pct"] == 95.9
        assert _by_label(m["CHANNEL"]) == {"تطبيق الهاتف": 155, "موقع الكترونى": 66, "اتصال": 10, "NCRM": 8, "بريد الكترونى": 2}

    def test_categories(self, year_2025):
        m = year_2025[0]
        assert _by_label(m["CATEGORY"]) == {
            CATEGORY["duplicate"]: 92, CATEGORY["security"]: 90, CATEGORY["traffic"]: 23,
            CATEGORY["jurisdiction"]: 17, CATEGORY["no_service"]: 10, CATEGORY["certificates"]: 9,
        }
        assert m["CATEGORY"]["pct"][:2] == [38.2, 37.3]

    def test_departments(self, year_2025):
        m = year_2025[0]
        assert _by_label(m["DEPARTMENT"]) == {DEPARTMENT["operations"]: 185, DEPARTMENT["traffic"]: 32,
                                             DEPARTMENT["correctional"]: 23, DEPARTMENT["other"]: 1}
        # The delivered report's predominant category per department.
        assert m["DEPARTMENT"]["dominant_category"][DEPARTMENT["operations"]] == CATEGORY["security"]
        assert m["DEPARTMENT"]["dominant_category"][DEPARTMENT["correctional"]] == CATEGORY["jurisdiction"]

    def test_handling_outcome_four_exclusive_outcomes(self, year_2025):
        m = year_2025[0]
        outcome = dict(zip(m["OUTCOME"]["keys"], m["OUTCOME"]["values"]))
        assert outcome == {"approved": 133, "rejected": 85, "completed": 16, "open": 7}
        assert sum(outcome.values()) == 241

    def test_formal_rejection_rate_reads_the_status(self, year_2025):
        """The BO's rejection-rate ruling / Lena's ruling: 90 rejected-status complaints over 241,
        the five still open included — so the formal rejection rate is 37.3% while the
        handling outcome shows 85 rejected."""
        r = year_2025[0]["REJECTION"]
        assert (r["rejected"], r["rate"], r["rejected_open"]) == (90, 37.3, 5)
        assert r["not_rejected_pct"] == 62.7
        assert (r["duplicate_category"], r["duplicate_category_pct"]) == (92, 38.2)

    def test_rejection_reasons(self, year_2025):
        rr = year_2025[0]["REJECTION_REASONS"]
        assert (rr["keys"], rr["values"], rr["pct_of_rejected"]) == (["duplicate"], [90], [100.0])

    def test_duplicate_indicator(self, year_2025):
        d = year_2025[0]["DUPLICATES"]
        assert (d["category_count"], d["keyword_count"]) == (92, 36)

    def test_raw_severity(self, year_2025):
        assert _by_label(year_2025[0]["SEVERITY"]) == {"طلب روتينى": 222, "طلب حرج": 17, "طلب معقد": 2}

    def test_on_time_closure_from_the_timestamps(self, year_2025):
        """v1.1 rule 2: timestamps against the registry, over closed complaints. The
        CRM's own flag is the separate figure (98.7%), over the same closed complaints."""
        t = year_2025[0]["TIMELINESS"]
        assert (t["on_time"], t["measured"], t["on_time_pct"]) == (209, 234, 89.3)
        assert t["crm_flag"]["on_time_pct"] == 98.7
        assert t["crm_flag"]["flagged_on_time_computed_late"] == 23

    def test_sla_compliance_by_class(self, year_2025):
        classes = {c["key"]: c for c in year_2025[0]["SLA_BY_CLASS"]}
        urgent, normal, complex_ = classes["urgent"], classes["normal"], classes["complex"]
        assert (urgent["cases"], urgent["on_time"], urgent["late"], urgent["met"]) == (17, 0, 17, False)
        assert (normal["cases"], normal["closed"], normal["on_time"], normal["open"], normal["overdue"]) == (222, 215, 207, 7, 7)
        assert (complex_["cases"], complex_["compliance_pct"], complex_["met"]) == (2, 100.0, True)
        assert "unspecified" not in classes


class TestReferenceQ1:
    """§9, the Q1 2026 column."""

    def test_figures(self, q1_2026):
        m = q1_2026[0]
        assert m["KPI"]["total_cases"] == 174
        assert (m["CLOSED"]["closed_cases"], m["CLOSED"]["open_cases"]) == (167, 7)
        assert m["KPI"]["digital_share_pct"] == 98.9
        assert _by_label(m["CHANNEL"]) == {"تطبيق الهاتف": 120, "موقع الكترونى": 43, "NCRM": 9, "اتصال": 2}
        assert _by_label(m["CATEGORY"]) == {
            CATEGORY["traffic"]: 103, CATEGORY["security"]: 50, CATEGORY["certificates"]: 6,
            CATEGORY["duplicate"]: 6, CATEGORY["no_service"]: 5, CATEGORY["jurisdiction"]: 4,
        }
        assert _by_label(m["DEPARTMENT"]) == {DEPARTMENT["traffic"]: 109, DEPARTMENT["operations"]: 62,
                                             DEPARTMENT["correctional"]: 2, DEPARTMENT["other"]: 1}
        assert (m["REJECTION"]["rejected"], m["REJECTION"]["rate"]) == (0, 0.0)
        assert m["REJECTION_REASONS"]["values"] == []
        assert (m["DUPLICATES"]["category_count"], m["DUPLICATES"]["keyword_count"]) == (6, 5)
        assert _by_label(m["SEVERITY"]) == {"طلب روتينى": 170, "طلب حرج": 4}

    def test_handling_outcome_and_on_time_closure(self, q1_2026):
        m = q1_2026[0]
        assert dict(zip(m["OUTCOME"]["keys"], m["OUTCOME"]["values"])) == {
            "approved": 151, "rejected": 0, "completed": 16, "open": 7}
        t = m["TIMELINESS"]
        assert (t["on_time"], t["measured"], t["on_time_pct"]) == (157, 167, 94.0)
        assert t["crm_flag"]["on_time_pct"] == 100.0


class TestOneDenominator:
    def test_one_denominator(self, year_2025):
        m = year_2025[0]
        total = m["KPI"]["total_cases"]
        assert sum(m["CATEGORY"]["values"]) + m["MISROUTED"]["count"] == total
        assert sum(m["OUTCOME"]["values"]) == total
        assert sum(m["CHANNEL"]["values"]) == total
        assert sum(c["cases"] for c in m["SLA_BY_CLASS"]) == total

    def test_misrouted_cases_leave_the_category_map(self, reference_2025):
        rows = [dict(r) for r in reference_2025[:20]]
        rows[0]["label_contact_type"] = "استفسار"
        rows[1]["label_contact_type"] = "ثناء"
        rows[2]["label_contact_type"] = "بلاغ"          # an incident stays in scope
        rows[3]["label_contact_type"] = "طلب خدمة"      # so does a service request
        m, _ = _engine(rows)
        assert m["MISROUTED"]["count"] == 2
        assert m["MISROUTED"]["by_type"] == {"inquiry": 1, "suggestion": 0, "compliment": 1}
        assert sum(m["CATEGORY"]["values"]) == 18
        assert m["KPI"]["total_cases"] == 20


class TestParse:
    def test_recorded_types_other_than_complaints_are_excluded_and_counted(self, reference_2025):
        rows = [dict(r) for r in reference_2025[:10]]
        rows[0]["case_type"] = "استفسار"
        rows[1]["case_type"] = None
        parsed = parse_records([ComplaintRecord.model_validate(r) for r in rows], TenantSettings())
        assert parsed.log.in_scope_total == 9
        assert parsed.log.scope_excluded == {"inquiry": 1}
        assert parsed.log.unspecified_type_kept == 1

    def test_the_crm_flag(self):
        assert [read_on_time_flag(v) for v in ("نعم", "لا", "", None, "🟢 Green", True)] == [True, False, None, None, True, True]

    def test_invisible_marks_are_folded_away(self):
        assert fold_text("‏‏تم الموافقة على الحل ") == fold_text("تم الموافقة على الحل")
        assert clean_label("‏طلب منجز‏") == "طلب منجز"

    def test_resolved_by_is_excluded_at_ingest(self):
        record = ComplaintRecord.model_validate({"رقم الطلب": "1", "تم الحل بواسطة": "A Staff Member"})
        assert "A Staff Member" in record.sensitive_values()
        assert "resolved_by" not in record.model_dump()


class TestRules:
    """The handling rules and the timeliness they imply (BO v1.1 §4–§5)."""

    @staticmethod
    def _calendar(holidays=()):
        return Calendar(WorkingCalendar(), list(holidays))

    def test_sla_class_through_the_registry(self):
        registry = ReferenceLists.model_validate(fujairah_lists()).sla_classes()
        assert sla_class_of("طلب حرج", registry) == "urgent"
        assert sla_class_of("طلب روتيني", registry) == "normal"   # ي / ى fold alike
        assert sla_class_of("طلب معقد", registry) == "complex"
        assert sla_class_of("عاجل جداً", registry) == "unspecified"
        assert sla_class_of("", registry) == "unspecified"

    def test_calendar_hours(self):
        cls = SlaClass(key="u", name_ar="عاجلة", target=24, unit="calendar_hours")
        assert deadline_for(datetime(2026, 1, 9, 10), cls, self._calendar()) == datetime(2026, 1, 10, 10)

    def test_working_days_skip_the_weekend_and_holidays(self):
        cls = SlaClass(key="n", name_ar="عادية", target=5, unit="working_days")
        # Opened on a Thursday: Fri, Mon, Tue, Wed, Thu are the five working days.
        assert deadline_for(datetime(2026, 1, 8, 10), cls, self._calendar()).date() == date(2026, 1, 15)
        # A Saturday opening: Monday is day one.
        assert deadline_for(datetime(2026, 1, 10, 10), cls, self._calendar()).date() == date(2026, 1, 16)
        # A holiday on the Monday pushes the deadline a day.
        assert deadline_for(datetime(2026, 1, 10, 10), cls, self._calendar([date(2026, 1, 12)])).date() == date(2026, 1, 19)

    def test_the_settings_calendar_drives_the_deadline(self):
        """The client profile's shape: a weekend and a holiday run of several days."""
        cls = SlaClass(key="n", name_ar="عادية", target=2, unit="working_days")
        settings = TenantSettings(working_calendar={
            "weekend_days": ["fri", "sat"],
            "holidays": [{"name": "National Day", "from": "2026-12-01", "to": "2026-12-03"}],
        })
        # Opened Monday 30 Nov: Tue 1 – Thu 3 are holidays and Fri–Sat the weekend, so
        # Sunday 6 is day one and Monday 7 day two.
        assert deadline_for(datetime(2026, 11, 30, 10), cls, Calendar.of(settings)).date() == date(2026, 12, 7)

    def test_working_hours(self):
        cls = SlaClass(key="w", name_ar="س", target=4, unit="working_hours")
        # Friday 14:00: 1.5 hours left that day, 2.5 more from Monday 07:30.
        assert deadline_for(datetime(2026, 1, 9, 14), cls, self._calendar()) == datetime(2026, 1, 12, 10)

    def test_a_single_target_tenant_is_a_one_class_registry(self, reference_2025):
        """§5 rule 5: the Inquiries case — one target — is the same engine."""
        refs = ReferenceLists.model_validate({**fujairah_lists(), "deadline_registry": [
            SlaClass(key="all", name_ar="الكل", name_en="All", severity_values=["طلب روتينى", "طلب حرج", "طلب معقد"],
                     target=2, unit="working_days")]})
        m, _ = _engine(reference_2025, refs=refs)
        assert [c["key"] for c in m["SLA_BY_CLASS"]] == ["all"]
        assert m["SLA_BY_CLASS"][0]["cases"] == 241

    def test_outcome_rejection_reason_and_duplicate_flag(self, reference_2025):
        rows = [dict(r) for r in reference_2025 if r["status"] and "مرفوض" in r["status"]][:3]
        rows[0]["label_category"] = "شكاوى أمنية وجنائية"
        rows[0]["resolution_text"] = "الشكوى خارج الاختصاص"
        rows[1]["label_category"] = "شكاوى على الخدمات المرورية"
        rows[1]["resolution_text"] = "لا شيء"
        m, cases = _engine(rows)
        by_id = {c.case_id: c for c in cases}
        assert by_id[rows[0]["case_id"]].rejection_reason == "out_of_jurisdiction"   # keywords second
        assert by_id[rows[1]["case_id"]].rejection_reason == "other"                 # else other
        assert by_id[rows[2]["case_id"]].rejection_reason == "duplicate"             # category first
        assert not by_id[rows[1]["case_id"]].duplicate_flag

    def test_an_unknown_status_is_unspecified_not_dropped(self, reference_2025):
        rows = [dict(r) for r in reference_2025[:5]]
        rows[0]["status"] = "حالة جديدة"
        rows[0]["closed_datetime"] = "2025-03-01 10:00:00"
        m, _ = _engine(rows)
        outcome = dict(zip(m["OUTCOME"]["keys"], m["OUTCOME"]["values"]))
        assert outcome["unspecified"] == 1 and sum(outcome.values()) == 5

    def test_overdue_is_measured_at_the_period_end(self, reference_2025):
        """An open complaint whose deadline passed before the period closed is overdue,
        whenever the run happens."""
        rows = [dict(r) for r in reference_2025[:3]]
        rows[0].update(opened_datetime="2025-12-01 09:00:00", closed_datetime=None, severity="طلب روتينى")
        rows[1].update(opened_datetime="2025-12-30 09:00:00", closed_datetime=None, severity="طلب روتينى")
        _, cases = _engine(rows)
        overdue = {c.case_id: c.overdue for c in cases}
        assert overdue[rows[0]["case_id"]] is True and overdue[rows[1]["case_id"]] is False

    def test_period_close(self):
        quarter = period_from_datetimes(["2026-01-03", "2026-03-20"])
        assert period_close(quarter) == datetime(2026, 3, 31, 23, 59, 59)
        year = period_from_datetimes(["2025-01-03", "2025-12-30"])
        assert period_close(year).date() == date(2025, 12, 31)


class TestComputeOthers:
    def test_preventable_counts_distinct_cases(self, reference_2025):
        _, cases = _engine(reference_2025[:10])
        for case in cases[:4]:
            case.notification_id = "N1"
        cases[4].notification_id = "N2"
        p = preventable(cases, [{"id": "N1"}, {"id": "N2"}, {"id": "N3"}])
        assert (p["count"], p["pct"], p["opportunities"]) == (5, 50.0, 2)

    def test_satisfaction_is_not_measured_without_a_figure(self, year_2025):
        assert year_2025[0]["SATISFACTION"]["measured"] is False
        assert any(g["key"] == "satisfaction" for g in year_2025[0]["METRIC_GAPS"])

    def test_satisfaction_against_its_target(self, reference_2025):
        m, _ = _engine(reference_2025[:5], TenantSettings(satisfaction_result_pct=92.5, satisfaction_target_pct=90))
        assert m["SATISFACTION"] == {"measured": True, "result_pct": 92.5, "target_pct": 90, "met": True}

    def test_the_registry_used_is_stamped(self, year_2025):
        reg = year_2025[0]["SLA_REGISTRY"]
        assert [(c["key"], c["target_ar"]) for c in reg["classes"]] == [
            ("urgent", "24 ساعة"), ("normal", "5 أيام عمل"), ("complex", "15 يوم عمل")]

    def test_the_holiday_list_is_noted_when_absent(self, year_2025):
        assert any(n["column"] == "public_holidays" for n in year_2025[0]["DATA_NOTES"])

    def test_pct(self):
        assert pct(1, 3) == 33.3 and pct(0, 0) is None and pct(3999, 4000) == 99.98


class TestReferenceListsNotPresets:
    """BO (2026-12-18): the deadline registry, status values and rejection keywords are the
    tenant's reference lists; there are no client defaults."""

    _KEYS = ("TIMELINESS", "OUTCOME", "REJECTION", "REJECTION_REASONS", "SLA_BY_CLASS")

    @pytest.mark.parametrize("period", ["reference_2025", "reference_q1_2026"])
    def test_the_bo_sample_lists_give_the_same_figures(self, period, request):
        from .sample_lists import from_bo_sample

        rows = request.getfixturevalue(period)
        bo = {**from_bo_sample(), "taxonomy": fujairah_lists()["taxonomy"]}
        a, _ = _engine(rows)
        b, _ = _engine(rows, refs=ReferenceLists.model_validate(bo))
        for key in self._KEYS:
            assert a[key] == b[key], key

    def test_without_a_registry_timeliness_is_not_available(self, reference_2025):
        lists = fujairah_lists()
        lists.pop("deadline_registry")
        m, cases = _engine(reference_2025, refs=ReferenceLists.model_validate(lists))
        assert not m["TIMELINESS"]["available"]
        assert all(c.deadline is None and c.on_time is None for c in cases)

    def test_without_status_values_the_outcome_is_not_available(self, reference_2025):
        lists = fujairah_lists()
        lists.pop("status_values")
        m, _ = _engine(reference_2025, refs=ReferenceLists.model_validate(lists))
        assert not m["OUTCOME"]["available"] and not m["REJECTION"]["available"]

    def test_a_status_with_hidden_direction_marks_and_a_trailing_space_matches(self, reference_2025):
        """The BO's note: «تم الموافقة على الحل» arrives with RTL marks and a trailing space."""
        rows = [dict(r) for r in reference_2025 if r.get("closed_datetime")][:2]
        rows[1]["status"] = "\u061cتم الموافقة على الحل\u00a0"
        rows[0]["status"] = "‏‏تم الموافقة على الحل "
        _, cases = _engine(rows)
        assert [c.outcome for c in cases] == ["approved", "approved"]
