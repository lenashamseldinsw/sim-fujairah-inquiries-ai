"""
The input contract: universal columns, header recognition, requiredness, settings,
reference lists and the identity pack.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from noveintel_complaints.models import (
    COLUMNS,
    LABEL_COLUMNS,
    NOVEAI_MAGENTA,
    NOVEAI_NAVY,
    REQUIRED_COLUMNS,
    SENSITIVE_COLUMNS,
    EntityInfo,
    GenerateComplaintsReportRequest,
    ComplaintRecord,
    ReferenceLists,
    TenantSettings,
    missing_fields_message,
    missing_required_fields,
    resolve_header,
)
from noveintel_complaints.models.columns import HeaderMatch


def _variants(spelling: str) -> list[str]:
    """The spellings real exports produce for one header (header normalisation)."""
    out = {spelling, spelling + " ", " " + spelling, spelling.replace(" ", "_"), spelling.upper(), spelling.lower()}
    for a, b in (("ة", "ه"), ("أ", "ا"), ("إ", "ا"), ("ي", "ى"), ("ه", "ة")):
        if a in spelling:
            out.add(spelling.replace(a, b))
    out.add(spelling.replace(" ", "  "))
    return sorted(out)


class TestHeaderNormalisation:
    """Platformisation requirement: headers are matched by normalisation, not a spelling list."""

    @pytest.mark.parametrize("spec", COLUMNS + LABEL_COLUMNS + SENSITIVE_COLUMNS, ids=lambda s: s.name)
    def test_every_spelling_variant_of_every_column_maps(self, spec):
        for spelling in spec.all_spellings():
            for variant in _variants(spelling):
                resolved, _ = resolve_header(variant)
                assert resolved is not None and resolved.name == spec.name, (variant, spec.name)

    def test_the_department_spelling_that_was_unmapped_now_maps(self):
        # The Atlas's gap: «الإداره العامة» (ه) left admin blank on every case.
        assert resolve_header("الإداره العامة")[0].name == "department"
        assert resolve_header("الاداره العامه")[0].name == "department"

    def test_english_export_headers_map(self):
        for header, name in [("Case Number", "case_id"), ("Resolution Response", "resolution_text"),
                             ("Case Type", "case_type"), ("SLA Color", "sla_status"), ("Date Opened", "opened_datetime"),
                             ("Service Name", "crm_service"), ("Next Escalation Date", "escalation_datetime")]:
            assert resolve_header(header)[0].name == name

    def test_system_columns_are_recognised(self):
        assert resolve_header("(Do Not Modify) Row Checksum")[1] is HeaderMatch.SYSTEM

    def test_an_unknown_header_is_unmapped(self):
        assert resolve_header("something else")[1] is HeaderMatch.UNMAPPED


class TestRecords:
    def test_the_crm_headers_map(self, record_dicts):
        record = ComplaintRecord.model_validate(record_dicts[0])
        assert record.case_id == record_dicts[0]["رقم الطلب"]
        assert record.department == record_dicts[0]["الإداره العامة"]
        assert record.sla_status == "نعم" and record.severity == "طلب روتينى"

    def test_known_headers_and_legacy_names_are_renamed(self):
        record = ComplaintRecord.model_validate({
            "رقم الطلب": "1", "case_details": "x", "الحل": "y", "نوع المكالمة": "استفسار",
            "تاريخ_الإنشاء": "2026-01-01", "Owner": "SM-ND queue",
        })
        assert (record.case_id, record.description, record.resolution_text, record.case_type) == ("1", "x", "y", "استفسار")
        assert record.opened_datetime == "2026-01-01"
        assert record.owner == "SM-ND queue"

    def test_system_columns_are_dropped_and_listed(self):
        record = ComplaintRecord.model_validate({"case_id": "1", "(Do Not Modify) Case": "guid"})
        assert record.system_columns() == ["(Do Not Modify) Case"]
        assert "(Do Not Modify) Case" not in record.supplied_columns()

    def test_sensitive_values_are_captured_but_never_dumped(self):
        record = ComplaintRecord.model_validate({"case_id": "1", "Customer": "Ali Ahmed", "رقم الهوية": "784-1990-1234567-1"})
        assert record.sensitive_values() == ["Ali Ahmed", "784-1990-1234567-1"]
        assert "Ali Ahmed" not in record.model_dump_json()

    def test_unknown_columns_pass_through(self):
        record = ComplaintRecord.model_validate({"case_id": "1", "tenant_extra": "v"})
        assert record.extras() == {"tenant_extra": "v"}

    def test_frozen_labels_by_the_delivered_workbook_headers(self):
        record = ComplaintRecord.model_validate({
            "رقم_الطلب": "1", "نوع_الشكوى": "شكاوى مكررة (مرفوضة)", "ثقة النموذج": "96%",
            "مصدر التصنيف": "يدوي - مُراجع", "حزمة السبب الجذري": "x",
        })
        assert record.case_id == "1"
        assert record.label_category == "شكاوى مكررة (مرفوضة)"
        assert record.label_confidence == pytest.approx(0.96)
        assert record.label_bundle == "x"

    def test_a_nested_value_is_refused(self):
        with pytest.raises(ValidationError):
            ComplaintRecord.model_validate({"case_id": {"id": "1"}})


class TestRequiredInputs:
    def test_a_complete_request_has_nothing_missing(self, analysis_request):
        assert missing_required_fields(analysis_request) == []

    def test_the_required_set_is_what_classification_needs(self):
        """Lena's ruling of 2026-12-23: only what classification cannot run without is
        required; the recorded type and the recorded service are optional."""
        assert [c.name for c in REQUIRED_COLUMNS] == [
            "case_id", "description", "resolution_text", "opened_datetime"]

    @pytest.mark.parametrize("spec", REQUIRED_COLUMNS, ids=lambda s: s.name)
    def test_a_required_column_absent_everywhere_is_named(self, request_body, spec):
        for record in request_body["records"]:
            record.pop(spec.label_ar, None)
        missing = missing_required_fields(GenerateComplaintsReportRequest.model_validate(request_body))
        assert [m.field for m in missing] == [spec.name]
        message = missing_fields_message(missing)
        assert message.startswith("The following input field(s) were missing or unmapped:")
        assert spec.label_ar in message and spec.label_en in message

    def test_a_column_present_in_one_record_is_present(self, request_body):
        for record in request_body["records"][1:]:
            record.pop("الحل")
        assert missing_required_fields(GenerateComplaintsReportRequest.model_validate(request_body)) == []

    def test_no_reference_list_is_required(self, request_body):
        assert "reference_lists" not in request_body
        assert missing_required_fields(GenerateComplaintsReportRequest.model_validate(request_body)) == []

    def test_the_settings_object_is_refused_with_where_it_went(self, request_body):
        request_body["settings"] = {"root_cause_extraction": True}
        with pytest.raises(ValidationError, match="settings moved into reference_lists"):
            GenerateComplaintsReportRequest.model_validate(request_body)

    def test_a_revision_refuses_the_settings_object_too(self):
        from noveintel_complaints.models import ReviseSectionRequest

        with pytest.raises(ValidationError, match="settings moved into reference_lists"):
            ReviseSectionRequest.model_validate({"settings": {}})

    def test_the_context_fields_sit_beside_the_lists(self, request_body):
        request_body["reference_lists"] = {"root_cause_extraction": True, "focus_categories_count": 3,
                                           "status_values": {"مرفوض": "rejected"}}
        lists = GenerateComplaintsReportRequest.model_validate(request_body).reference_lists
        assert (lists.root_cause_extraction, lists.focus_categories_count) == (True, 3)
        assert lists.status_vocabulary().rejected == ["مرفوض"]

    def test_every_missing_field_is_named_in_one_message(self, request_body):
        for record in request_body["records"]:
            record.pop("رقم الطلب")
            record.pop("تاريخ الإنشاء")
        message = missing_fields_message(missing_required_fields(GenerateComplaintsReportRequest.model_validate(request_body)))
        for name in ("case_id", "opened_datetime"):
            assert name in message


class TestSettings:
    def test_documented_defaults(self):
        s = TenantSettings()
        assert (s.llm_threshold, s.review_threshold) == (0.75, 0.65)
        assert s.umbrella_range() == (6, 10)
        assert s.focus_categories_count == 2
        assert s.calendar().weekdays == [0, 1, 2, 3, 4]   # the UAE federal working week
        assert not s.root_cause_extraction and not s.agent_level_reporting   # root-cause extraction off for complaints (the BO's root-cause ruling)
        assert not hasattr(s, "sla_classes") and not hasattr(s, "status_vocabulary")   # reference lists now
        assert (s.frictions_count, s.priority_faqs, s.initiatives_count) == (6, 6, 6)
        assert s.duplicate_keywords == ["مكرر"] and s.acknowledgement_target_hours == 24

    def test_review_threshold_cannot_exceed_llm_threshold(self):
        with pytest.raises(ValidationError):
            TenantSettings(llm_threshold=0.6, review_threshold=0.7)

    def test_a_single_gate_is_allowed(self):
        assert TenantSettings(llm_threshold=0.9, review_threshold=0.9).review_threshold == 0.9

    @pytest.mark.parametrize("value", ["6-10", "6–10", "3 to 5"])
    def test_umbrella_range_forms(self, value):
        assert TenantSettings(umbrella_count_range=value)

    def test_the_calendar_is_the_client_profile_shape(self):
        s = TenantSettings(working_calendar={
            "weekend_days": ["Sat", "Sun"],
            "holidays": [{"name": "New Year's Day", "from": "2026-01-01", "to": "2026-01-01"},
                         {"name": "Commemoration Day and National Day", "from": "2026-12-01", "to": "2026-12-03"}],
        })
        cal = s.calendar()
        assert cal.weekdays == [0, 1, 2, 3, 4]
        assert cal.label() == "Mon–Fri 07:30–15:30"
        assert [d.isoformat() for d in cal.holiday_dates()] == ["2026-01-01", "2026-12-01", "2026-12-02", "2026-12-03"]

    def test_the_default_calendar_is_monday_to_friday_with_no_holidays(self):
        cal = TenantSettings().calendar()
        assert cal.label() == "Mon–Fri 07:30–15:30" and cal.holiday_dates() == []

    @pytest.mark.parametrize("weekend, label", [
        (["fri", "sat"], "Sun–Thu 07:30–15:30"),
        (["Friday"], "Sat–Thu 07:30–15:30"),
        ([], "Mon–Sun 07:30–15:30"),
        (["wed", "sun"], "Mon, Tue, Thu, Fri, Sat 07:30–15:30"),
    ])
    def test_any_weekend_reads_back_as_its_working_week(self, weekend, label):
        assert TenantSettings(working_calendar={"weekend_days": weekend}).calendar().label() == label

    def test_working_hours_are_optional_and_read_back(self):
        cal = TenantSettings(working_calendar={"working_hours": {"from": "08:00", "to": "14:30"}}).calendar()
        assert cal.label() == "Mon–Fri 08:00–14:30"

    @pytest.mark.parametrize("calendar", [
        {"weekend_days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]},
        {"weekend_days": ["someday"]},
        {"working_hours": {"from": "15:30", "to": "07:30"}},
        {"holidays": [{"name": "Backwards", "from": "2026-12-03", "to": "2026-12-01"}]},
        {"holidays": [{"from": "2026-12-01", "to": "2026-12-01"}]},
        {"weekends": ["sat"]},
    ])
    def test_a_bad_calendar_is_refused(self, calendar):
        with pytest.raises(ValidationError):
            TenantSettings(working_calendar=calendar)

    @pytest.mark.parametrize("old, replacement", [
        ({"working_calendar": "Mon–Fri 07:30–15:30"}, "weekend_days"),
        ({"public_holidays": ["2025-12-02"]}, "working_calendar.holidays"),
    ])
    def test_the_old_calendar_forms_are_refused_naming_the_new_one(self, old, replacement):
        with pytest.raises(ValidationError, match=replacement):
            TenantSettings(**old)

    def test_the_calendar_survives_a_round_trip(self):
        s = TenantSettings(working_calendar={"weekend_days": ["sat", "sun"],
                                             "holidays": [{"name": "National Day", "from": "2026-12-02", "to": "2026-12-03"}]})
        for dumped in (s.model_dump(mode="json"), s.model_dump(mode="json", by_alias=True)):
            assert TenantSettings.model_validate(dumped).calendar() == s.calendar()

    def test_sla_class_keys_are_unique(self):
        with pytest.raises(ValidationError):
            ReferenceLists(deadline_registry=[{"key": "a", "name_ar": "أ", "target": 1, "unit": "working_days"},
                                              {"key": "a", "name_ar": "ب", "target": 2, "unit": "working_days"}])

    def test_an_sla_class_needs_a_known_unit(self):
        with pytest.raises(ValidationError):
            ReferenceLists(deadline_registry=[{"key": "a", "name_ar": "أ", "target": 1, "unit": "fortnights"}])


class TestReferenceLists:
    def test_a_list_is_accepted_and_a_preset_name_refused(self, request_body):
        """BO (2026-12-18): no client presets."""
        request_body["reference_lists"] = {"taxonomy": {"categories": [{"name_ar": "فئة", "rejection_reason": "duplicate"}]}}
        GenerateComplaintsReportRequest.model_validate(request_body)
        for name in ("complaint_categories_v1", "no_such_preset"):
            request_body["reference_lists"] = {"taxonomy": name}
            with pytest.raises(ValidationError):
                GenerateComplaintsReportRequest.model_validate(request_body)

    def test_no_categories_means_the_neutral_set(self):
        from noveintel_complaints.engine.taxonomy import load_taxonomy

        tax = load_taxonomy(None)
        assert [c.name_en for c in tax.taxonomy.categories] == [
            "Service quality", "Delay in completion", "Staff conduct", "Digital channels and systems",
            "Policies and fees", "Other"]
        assert tax.other == "أخرى"

    def test_status_values_and_keywords_take_the_bo_shape(self):
        refs = ReferenceLists(status_values={"تم الموافقة على الحل": "approved", "طلب مرفوض": "rejected"},
                              rejection_keywords={"مكرر": "duplicate", "خارج الاختصاص": "out_of_jurisdiction"})
        vocab = refs.status_vocabulary()
        assert vocab.approved == ["تم الموافقة على الحل"] and vocab.rejected == ["طلب مرفوض"] and vocab.completed == []
        assert vocab.rejection_keywords == {"duplicate": ["مكرر"], "out_of_jurisdiction": ["خارج الاختصاص"]}
        with pytest.raises(ValidationError):
            ReferenceLists(status_values={"مغلق": "closed"})

    def test_the_bo_sample_is_a_valid_request(self, request_body):
        from .sample_lists import from_bo_sample

        request_body["reference_lists"] = from_bo_sample()
        request = GenerateComplaintsReportRequest.model_validate(request_body)
        refs = request.reference_lists
        assert [c.key for c in refs.deadline_registry] == ["urgent", "normal", "complex"]
        assert refs.deadline_registry[0].unit.value == "calendar_hours"
        assert len(refs.taxonomy.categories) == 6


class TestEntity:
    def test_names_are_required(self):
        with pytest.raises(ValidationError):
            EntityInfo(name_ar="أ")

    def test_two_logo_sources_are_rejected(self):
        with pytest.raises(ValidationError):
            EntityInfo(name_ar="أ", name_en="A", logo_path="/x.png", logo_base64="aGk=")

    def test_brand_defaults_are_the_documented_palette(self):
        brand = EntityInfo(name_ar="أ", name_en="A").brand
        assert (brand.primary, brand.secondary) == (NOVEAI_NAVY, NOVEAI_MAGENTA) == ("#201853", "#7E2362")

    def test_a_bad_hex_colour_is_rejected(self):
        with pytest.raises(ValidationError):
            EntityInfo(name_ar="أ", name_en="A", brand={"primary": "navy"})

    def test_bad_base64_raises(self):
        with pytest.raises(ValueError):
            EntityInfo(name_ar="أ", name_en="A", logo_base64="not base64!!").logo_bytes()


class TestRequest:
    def test_an_empty_record_list_is_rejected(self, entity):
        with pytest.raises(ValidationError):
            GenerateComplaintsReportRequest(records=[], entity=entity)

    def test_entity_has_no_default(self, record_dicts):
        with pytest.raises(ValidationError):
            GenerateComplaintsReportRequest(records=[ComplaintRecord.model_validate(record_dicts[0])])
