"""
The report's static text, in both languages (Prerequisites §4).

Section titles, table headers, category names and data notes — everything the
report prints that no model writes. Kept in one place so the Arabic and English
reports cannot drift, and so a wording ruling is a one-line change. No client is
named here (BO v1.1 §0).
"""
from __future__ import annotations

from ..models.enums import METHODOLOGY_TITLES, SECTION_TITLES as _SECTION_TITLES

__all__ = ["SECTION_TITLES", "SECTION_NUMBER", "T", "CATEGORY", "GAP_TYPE", "GUIDEBOOK_STATUS", "PRIORITY",
           "HORIZON", "EFFORT", "PUBLISHED", "AXIS", "COMPARISON_NAMES", "GAP_TOPICS", "comparison_name", "gap_note",
           "t"]

# The section titles are part of the contract (a request names sections by them).
SECTION_TITLES = _SECTION_TITLES

# "القسم 01 — …" / "Section 01 — …", numbered among the shown numbered sections.
SECTION_NUMBER = {"ar": "القسم {n:02d} — {title}", "en": "Section {n:02d} — {title}"}

# Every other fixed string, keyed for lookup with ``t(key, lang)``.
T: dict[str, dict[str, str]] = {
    "doc_title": {"ar": "تقرير تحليل شكاوى المتعاملين", "en": "Customer Complaints Analysis Report"},
    "footer": {"ar": "سري — للاستخدام الداخلي  |  صفحة ", "en": "Confidential — Internal Use Only  |  Page "},
    "end_of_report": {"ar": "نهاية التقرير", "en": "End of report"},
    "toc": {"ar": "المحتويات", "en": "Contents"},
    "prepared_by": {"ar": "تحليل NoveIntelligence", "en": "Analysis by NoveIntelligence"},
    # KPI tiles (the cover)
    "kpi_total": {"ar": "إجمالي الشكاوى", "en": "Total complaints"},
    "kpi_closed": {"ar": "الشكاوى المغلقة", "en": "Closed complaints"},
    "kpi_digital": {"ar": "نسبة التقديم الرقمي", "en": "Digital submission rate"},
    "kpi_rejection": {"ar": "نسبة الرفض الرسمي", "en": "Formal rejection rate"},
    "kpi_on_time": {"ar": "الإغلاق ضمن المهلة", "en": "On-time closure"},
    "kpi_on_time_crm": {"ar": "الإغلاق ضمن المهلة كما سجّله النظام", "en": "On-time closure as recorded by the CRM"},
    "kpi_top": {"ar": "الفئة الأعلى", "en": "Top category"},
    "kpi_preventable": {"ar": "حالات قابلة للتجنب بالإشعار الاستباقي", "en": "Cases preventable by proactive notification"},
    "kpi_misrouted": {"ar": "تواصل وارد في غير مساره", "en": "Mis-routed contacts"},
    "kpi_classified": {"ar": "الشكاوى المصنفة", "en": "Classified complaints"},
    "kpi_categories": {"ar": "فئات الشكاوى", "en": "Complaint categories"},
    "kpi_bundles": {"ar": "الحزم الموضوعية", "en": "Thematic bundles"},
    "indicator": {"ar": "المؤشر", "en": "Indicator"},
    "value": {"ar": "القيمة", "en": "Value"},
    # Common headers
    "count": {"ar": "العدد", "en": "Count"},
    "cases": {"ar": "الحالات", "en": "Cases"},
    "share": {"ar": "النسبة", "en": "Share"},
    "month": {"ar": "الشهر", "en": "Month"},
    "change": {"ar": "التغير", "en": "Change"},
    "channel": {"ar": "القناة", "en": "Channel"},
    "digital": {"ar": "رقمية", "en": "Digital"},
    "yes": {"ar": "نعم", "en": "Yes"},
    "no": {"ar": "لا", "en": "No"},
    "category": {"ar": "فئة الشكوى", "en": "Complaint category"},
    "category_description": {"ar": "الوصف", "en": "Description"},
    "transformability": {"ar": "قابلية التحويل الرقمي", "en": "Digital transformation potential"},
    "service": {"ar": "الخدمة", "en": "Service"},
    "contact_type": {"ar": "نوع التواصل", "en": "Contact type"},
    "case_id": {"ar": "رقم الطلب", "en": "Case ID"},
    "status": {"ar": "الحالة", "en": "Status"},
    "outcome": {"ar": "نتيجة المعالجة", "en": "Handling outcome"},
    "reason": {"ar": "سبب الرفض", "en": "Reason for rejection"},
    "pct_of_rejected": {"ar": "من المرفوضة", "en": "% of rejected"},
    "diagnosis": {"ar": "التشخيص", "en": "Diagnosis"},
    "sla_class": {"ar": "فئة مستوى الخدمة", "en": "SLA class"},
    "target": {"ar": "المستهدف", "en": "Target"},
    "kpi_target": {"ar": "مستهدف الالتزام", "en": "KPI target"},
    "closed": {"ar": "المغلقة", "en": "Closed"},
    "on_time": {"ar": "ضمن المهلة", "en": "On time"},
    "late": {"ar": "متجاوزة المهلة", "en": "Late"},
    "open": {"ar": "قيد المعالجة", "en": "Open"},
    "overdue": {"ar": "متأخرة في نهاية الفترة", "en": "Overdue at period end"},
    "compliance": {"ar": "نسبة الالتزام", "en": "Compliance"},
    "met": {"ar": "تحقق المستهدف", "en": "Target met"},
    "recommendation": {"ar": "التوصية", "en": "Recommendation"},
    "department": {"ar": "الإدارة", "en": "Department"},
    "dominant_category": {"ar": "الفئة الغالبة", "en": "Predominant category"},
    "severity": {"ar": "شدة الطلب", "en": "Severity"},
    "friction": {"ar": "نقطة الاحتكاك", "en": "Friction point"},
    "root_cause_category": {"ar": "السبب الجذري", "en": "Root cause"},
    "remedy": {"ar": "الإجراء التصحيحي", "en": "Corrective action"},
    "topic": {"ar": "الموضوع", "en": "Topic"},
    "guidebook_status": {"ar": "القناة الرسمية في دليل الخدمات", "en": "Official channel in the service guide"},
    "excerpt": {"ar": "مقتطف من الدليل", "en": "Guide excerpt"},
    "gap_type": {"ar": "نوع الفجوة", "en": "Gap type"},
    "priority": {"ar": "الأولوية", "en": "Priority"},
    "question": {"ar": "السؤال", "en": "Question"},
    "frequency": {"ar": "التكرار", "en": "Frequency"},
    "published": {"ar": "منشور في الأسئلة المعتمدة", "en": "Published"},
    "notification": {"ar": "نوع الإشعار", "en": "Notification type"},
    "eliminated": {"ar": "الحالات القابلة للإلغاء", "en": "Eliminated cases"},
    "sample_message": {"ar": "محتوى الإشعار (مثال)", "en": "Notification content (example)"},
    "expected_impact": {"ar": "الأثر المتوقع", "en": "Expected impact"},
    "use_case": {"ar": "الأداة", "en": "Tool"},
    "function": {"ar": "الوظيفة", "en": "Function"},
    "source_ref": {"ar": "المصدر", "en": "Source"},
    "effort": {"ar": "الجهد", "en": "Effort"},
    "impact_cases": {"ar": "الحالات المستهدفة", "en": "Cases addressed"},
    "initiative": {"ar": "التوصية", "en": "Recommendation"},
    "horizon": {"ar": "الأفق الزمني", "en": "Time horizon"},
    "description": {"ar": "الوصف", "en": "Description"},
    "bundle": {"ar": "الحزمة الموضوعية", "en": "Thematic bundle"},
    "root_cause": {"ar": "السبب الجذري", "en": "Root cause"},
    "late_share": {"ar": "نسبة المتجاوزة للمهلة", "en": "Late share"},
    "provenance": {"ar": "مصدر التصنيف", "en": "Classification source"},
    "previous": {"ar": "الفترة السابقة", "en": "Previous period"},
    "current": {"ar": "الفترة الحالية", "en": "This period"},
    "owner": {"ar": "المالك", "en": "Owner"},
    "source": {"ar": "المصدر", "en": "Source"},
    "nature": {"ar": "الطبيعة", "en": "Nature"},
    "size": {"ar": "الحجم", "en": "Size"},
    "period": {"ar": "الفترة", "en": "Period"},
    "field": {"ar": "الحقل", "en": "Field"},
    "role": {"ar": "الدور في التحليل", "en": "Role in the analysis"},
    "item": {"ar": "البند", "en": "Item"},
    "severity_values": {"ar": "قيم شدة الطلب", "en": "Severity values"},
    "axis_accuracy": {"ar": "المحور الأول: الدقة", "en": "Pillar one: accuracy"},
    "axis_availability": {"ar": "المحور الثاني: الإتاحة", "en": "Pillar two: availability"},
    "axis_intelligence": {"ar": "المحور الثالث: الذكاء", "en": "Pillar three: intelligence"},
    "kpi_volume": {"ar": "خفض الحجم", "en": "Volume reduction"},
    "kpi_quality": {"ar": "جودة المعالجة", "en": "Handling quality"},
    "kpi_avoidable": {"ar": "القابل للتجنب", "en": "Preventable"},
    # Subsection titles
    "comparison_with": {"ar": "المقارنة مع {period}", "en": "Comparison with {period}"},
    "st_monthly": {"ar": "التوزيع الشهري للشكاوى", "en": "Monthly distribution of complaints"},
    "st_categories": {"ar": "التوزيع الفعلي للشكاوى", "en": "Actual complaint distribution"},
    "st_channels": {"ar": "تحليل قنوات التواصل", "en": "Communication channel analysis"},
    "st_handling": {"ar": "تحليل معالجة الشكاوى — الموافقة والرفض والإنجاز",
                    "en": "Complaint handling analysis — approval, rejection and completion"},
    "st_rejection": {"ar": "أسباب الرفض", "en": "Reasons for rejection"},
    "st_timeliness": {"ar": "الالتزام بمستويات الخدمة حسب الفئة", "en": "SLA compliance by class"},
    "st_departments": {"ar": "توزيع الشكاوى الواردة حسب الإدارات", "en": "Distribution of complaints by department"},
    "st_misrouted": {"ar": "التواصل الوارد في غير مساره", "en": "Mis-routed contacts"},
    "st_agents": {"ar": "التوزيع على مستوى الموظفين", "en": "Owner-level distribution"},
    "rc_matrix": {"ar": "ارتباط الحزم بفئات الشكاوى", "en": "Bundles by complaint category"},
    "rc_per_bundle": {"ar": "الحزم بالتفصيل", "en": "Bundles in detail"},
    "rc_top": {"ar": "الأسباب الجذرية الأكثر تكراراً", "en": "Most frequent root causes"},
    "rc_timeliness": {"ar": "الالتزام بالمهلة حسب الحزمة", "en": "Timeliness by bundle"},
    "dt_faqs": {"ar": "الأسئلة الشائعة ذات الأولوية", "en": "Priority frequently asked questions"},
    "dt_notifications": {"ar": "مسار إلغاء {n} حالة تواصل بالإشعار الاستباقي",
                         "en": "Pathway for eliminating {n} contact cases via proactive notification"},
    "dt_notifications_none": {"ar": "مسار الإشعار الاستباقي", "en": "Proactive-notification pathway"},
    "jr_frictions": {"ar": "نقاط الاحتكاك", "en": "Friction points"},
    "gp_table": {"ar": "جدول الفجوات المُدمج", "en": "Merged gaps table"},
    "gp_roots": {"ar": "الأسباب الجذرية لاستمرار المشكلات", "en": "Root causes of continued issues"},
    "rm_immediate": {"ar": "الأفق الفوري — أول 30 يوماً", "en": "Immediate horizon — the first 30 days"},
    "rm_short": {"ar": "الأفق القصير — من شهر إلى ثلاثة أشهر", "en": "Short horizon — one to three months"},
    "rm_medium": {"ar": "الأفق المتوسط — من ثلاثة إلى ستة أشهر", "en": "Medium horizon — three to six months"},
    "cn_findings": {"ar": "أبرز النتائج", "en": "Key findings"},
    "cn_recommendations": {"ar": "التوصيات", "en": "Recommendations"},
    "cn_axes": {"ar": "المحاور الثلاثة للتحول", "en": "Three transformation pillars"},
    "cn_kpis": {"ar": "ملخص مؤشرات الأداء", "en": "KPI summary"},
    "ap_methodology": METHODOLOGY_TITLES,
    "ap_events": {"ar": "رصد نوعي", "en": "Qualitative observations"},
    "ap_frictions": {"ar": "نقاط الاحتكاك في رحلة المتعامل", "en": "Friction points in the customer journey"},
    "ap_sources": {"ar": "المصادر المُحلَّلة", "en": "Analysed sources"},
    "ap_method": {"ar": "منهجية التصنيف", "en": "Classification methodology"},
    "ap_registry": {"ar": "سجل مستويات الخدمة المعتمد", "en": "The SLA registry used"},
    "ap_fields": {"ar": "الحقول المُحلَّلة", "en": "Analysed fields"},
    "data_note": {"ar": "ملاحظة البيانات", "en": "Data note"},
    # A table withheld from one report: a name it prints has no name in that language (platform ruling,
    # 2026-11-24; the Arabic side, 2026-12-23).
    "note_names_withheld": {"ar": "يظهر هذا الجدول في التقرير الإنجليزي فقط، لعدم توفر أسماء باللغة العربية لبنوده.",
                            "en": "This table appears in the Arabic report only, because English names have not been "
                                  "provided for its entries."},
    # A table (or a whole section) an optional column left empty: in place of the table
    # and its paragraph. ``{columns}`` is the column names, quoted and joined.
    "note_table_not_supplied_one": {"ar": "لم يُزوَّد حقل {columns}؛ وعليه لا يحتوي هذا الجدول على بيانات.",
                                    "en": "The {columns} column was not supplied, so the table has no rows."},
    "note_table_not_supplied_many": {"ar": "لم تُزوَّد الحقول: {columns}؛ وعليه لا يحتوي هذا الجدول على بيانات.",
                                     "en": "The {columns} columns were not supplied, so the table has no rows."},
    "note_section_not_supplied_one": {"ar": "لم يُزوَّد حقل {columns}؛ وعليه هذا القسم فارغ.",
                                      "en": "The {columns} column was not supplied, so this section is empty."},
    "note_section_not_supplied_many": {"ar": "لم تُزوَّد الحقول: {columns}؛ وعليه هذا القسم فارغ.",
                                       "en": "The {columns} columns were not supplied, so this section is empty."},
    "note_table_empty_one": {"ar": "أُرسل حقل {columns} دون أي قيمة مسجّلة؛ وعليه لا يحتوي هذا الجدول على بيانات.",
                             "en": "The {columns} column was supplied but holds no values, so the table has no rows."},
    "note_table_empty_many": {"ar": "أُرسلت الحقول: {columns} دون أي قيمة مسجّلة؛ وعليه لا يحتوي هذا الجدول على بيانات.",
                              "en": "The {columns} columns were supplied but hold no values, so the table has no rows."},
    "note_section_empty_one": {"ar": "أُرسل حقل {columns} دون أي قيمة مسجّلة؛ وعليه هذا القسم فارغ.",
                               "en": "The {columns} column was supplied but holds no values, so this section is empty."},
    "note_section_empty_many": {"ar": "أُرسلت الحقول: {columns} دون أي قيمة مسجّلة؛ وعليه هذا القسم فارغ.",
                                "en": "The {columns} columns were supplied but hold no values, so this section is empty."},
    # The comparison asked for (``options.comparison_basis``) with no baseline sent.
    "note_no_baseline": {"ar": "لا تتوفر بيانات الفترة السابقة للمقارنة.",
                         "en": "No prior-period data was available for comparison."},
}

#: A friction's root-cause category (BO v1.1 §2, the root-cause extraction row).
CATEGORY = {
    "no_proactive_notification": {"ar": "غياب الإشعار الاستباقي", "en": "Absence of proactive notification"},
    "platform_fault": {"ar": "خلل تقني في المنصة", "en": "Technical platform malfunction"},
    "policy_complexity": {"ar": "تعقيد الإجراءات أو السياسات", "en": "Procedure or policy complexity"},
    "processing_delay": {"ar": "تأخر المعالجة", "en": "Processing delay"},
    "wrong_channel": {"ar": "التقديم عبر قناة غير مناسبة", "en": "Submission through the wrong channel"},
}
GAP_TYPE = {
    "true_gap": {"ar": "فجوة حقيقية", "en": "True gap"},
    "awareness_gap": {"ar": "فجوة وعي واستخدام", "en": "Awareness and usage gap"},
    "unclear_content": {"ar": "محتوى غير واضح", "en": "Unclear content"},
    "not_digital": {"ar": "خدمة غير مرقمنة", "en": "Not digitised"},
    "not_proactive": {"ar": "غياب الإشعار الاستباقي", "en": "Not proactive"},
}
GUIDEBOOK_STATUS = {
    "Covered": {"ar": "موثّق", "en": "Documented"},
    "Partially Covered": {"ar": "موثّق جزئياً", "en": "Partially documented"},
    "Missing": {"ar": "غير موثّق", "en": "Undocumented"},
}
PRIORITY = {
    "high": {"ar": "أولوية عالية", "en": "High priority"},
    "medium": {"ar": "أولوية متوسطة", "en": "Medium priority"},
    "low": {"ar": "موثّق — للمتابعة", "en": "Documented — monitor"},
}
HORIZON = {
    "immediate": {"ar": "🚨 فوري", "en": "🚨 Immediate"},
    "short": {"ar": "قصير (1–3 أشهر)", "en": "Short (1–3 months)"},
    "medium": {"ar": "متوسط (3–6 أشهر)", "en": "Medium (3–6 months)"},
}
EFFORT = {
    "low": {"ar": "منخفض", "en": "Low"},
    "medium": {"ar": "متوسط", "en": "Medium"},
    "high": {"ar": "مرتفع", "en": "High"},
}
#: A priority FAQ against the tenant's catalogue (the BO's FAQ ruling). Without a catalogue the column is omitted.
PUBLISHED = {
    "published": {"ar": "منشور", "en": "Published"},
    "not_published": {"ar": "غير منشور", "en": "Not published"},
}
AXIS = {
    "accuracy": {"ar": "الدقة", "en": "Accuracy"},
    "availability": {"ar": "الإتاحة", "en": "Availability"},
    "intelligence": {"ar": "الذكاء", "en": "Intelligence"},
}
#: The rejection-reason diagnosis printed beside each reason.
DIAGNOSIS = {
    "duplicate": {"ar": "طلبات مطابقة أو شديدة التشابه سبق استلامها ومعالجتها",
                  "en": "Identical or very similar requests already received and handled"},
    "out_of_jurisdiction": {"ar": "شكاوى تتعلق بجهات أو خدمات خارج اختصاص الجهة",
                            "en": "Complaints about entities or services outside the entity's remit"},
    "other": {"ar": "أسباب رفض أخرى وردت في رد المعالجة", "en": "Other reasons stated in the resolution"},
}


def t(key: str, lang: str) -> str:
    return T[key][lang]


# The baseline a comparison is measured against, by comparison basis and then the
# report's granularity. A year's "same period last year" is the previous year.
COMPARISON_NAMES: dict[str, dict[str, dict[str, str]]] = {
    "ar": {
        "previous_period": {"monthly": "الشهر السابق", "quarterly": "الربع السابق",
                            "semi_annual": "النصف السابق", "annual": "العام السابق"},
        "same_period_last_year": {"monthly": "الشهر نفسه من العام الماضي", "quarterly": "الربع نفسه من العام الماضي",
                                  "semi_annual": "النصف نفسه من العام الماضي", "annual": "العام السابق"},
    },
    "en": {
        "previous_period": {"monthly": "the previous month", "quarterly": "the previous quarter",
                            "semi_annual": "the previous half-year", "annual": "the previous year"},
        "same_period_last_year": {"monthly": "the same month last year", "quarterly": "the same quarter last year",
                                  "semi_annual": "the same half-year last year", "annual": "the previous year"},
    },
}


def comparison_name(lang: str, basis: str | None, granularity: str) -> str:
    """The baseline's name: «الربع السابق» / "the previous quarter"."""
    names = COMPARISON_NAMES[lang][basis or "previous_period"]
    return names.get(granularity) or names["quarterly"]


#: The subsection heading that names each table an optional column can leave empty —
#: how the narrative is told what the report leaves out (``OMITTED_TOPICS``).
GAP_TOPICS: dict[str, str | None] = {
    "channels": "st_channels", "outcomes": "st_handling", "sla_by_class": "st_timeliness",
    "departments": "st_departments", "owners": "st_agents", "late_by_bundle": "rc_timeliness",
}


def gap_note(gap: dict, lang: str) -> str:
    """The fixed note printed in place of a table or section a column left empty."""
    from ..models.columns import COLUMN_BY_NAME

    names = [COLUMN_BY_NAME[c].label_ar if lang == "ar" else COLUMN_BY_NAME[c].label_en
             for c in gap["columns"] if c in COLUMN_BY_NAME]
    columns = ("، " if lang == "ar" else ", ").join(f"«{n}»" if lang == "ar" else f"'{n}'" for n in names)
    kind = "section" if gap["code"].startswith("section") else "table"
    state = "not_supplied" if gap["code"].endswith("not_supplied") else "empty"
    return t(f"note_{kind}_{state}_{'one' if len(names) == 1 else 'many'}", lang).format(columns=columns)
