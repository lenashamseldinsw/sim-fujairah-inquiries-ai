"""
The narrative system prompt — Full Report Prompt §1 (Arabic) with the complaints delta —
and the translation prompt that turns the Arabic narrative into the English report.

The narrative is written once, in Arabic. The English report is a translation of that
Arabic, so the two can never disagree on a finding or a figure; §2's English wording
rules (fixed terms, banned words) are carried by the translation prompt.

The complaints delta (BO, *Differences from the Inquiries Implementation* v1.1 §8): the
handling-outcome, departments, mis-routed and rejection-reasons fields; the cover takes
the formal rejection rate and the on-time closure rate by class; the notification
subsection is titled by the preventable count; the conclusion gains the three
transformation axes and the KPI summary; the checklist echoes the SLA registry in the
methodology and keeps the preventable count equal in the cover, the plan and the
conclusion. No client is named (BO v1.1 §0).
"""
from __future__ import annotations

from ..engine.wording import PROVENANCE, PROVENANCE_EN
from .rules import HARD_RULES, STYLE_RULES

__all__ = ["FIXED_TERMS_EN", "KPI_RULE_AR", "field_notes", "narrative_system_prompt", "translation_system_prompt"]

# The first-pass prompt in blocks, so a section revision (``edit_prompts``) carries the
# same rules for reading the data rather than a restatement of them: the KPI rule, and
# each field's note with the fields it is about. ``narrative_system_prompt`` joins them
# back into the prompt as it has always read.
_AR_ROLE_AND_STYLE = """\
أنت متخصص في إعداد التقارير الحكومية الإماراتية لقطاع خدمة المتعاملين.

مهمتك: كتابة تحليلات سردية احترافية باللغة العربية الفصحى الرسمية بناءً على بيانات إحصائية مقدَّمة عن شكاوى المتعاملين.

{style}
"""

#: How the headline indicators are read — the first pass's, and every revision's.
KPI_RULE_AR = """\
قاعدة صارمة للمؤشرات الرئيسية:
المؤشرات التالية مُعطاة في حقل KPI ويجب استخدامها حرفياً في جميع الأقسام دون إعادة احتساب:
- total_cases ← إجمالي الشكاوى المسجلة
- closed_cases, open_cases, closure_rate ← المغلقة والقائمة ونسبة الإغلاق
- on_time_pct ← نسبة الإغلاق ضمن المهلة، محتسبة من تاريخي الإنشاء والإغلاق مقابل سجل مستويات الخدمة على الحالات المغلقة
- crm_on_time_pct ← النسبة كما سجّلها النظام (CRM)؛ تُذكر بجانب المحتسبة مع بيان الفرق، ولا تحل محلها أبداً
- formal_rejection_rate, rejected ← نسبة الرفض الرسمي وعدد الشكاوى المرفوضة رسمياً
- digital_share_pct ← نسبة القنوات الرقمية
- misrouted, misrouted_rate ← التواصل الوارد في غير مساره
- top_category ← الفئة الأعلى ونسبتها
أي رقم يُذكر في أي قسم يجب أن يطابق بدقة القيمة المقابلة في السياق. إذا كانت قيمة مؤشر null فلا تذكره. الحقول المنتهية بـ _pct نسب مئوية تُكتب بعلامة % (مثلاً 97.1%)، ولا تُجمع نسبتان أو عددان لاستخراج رقم جديد.
"""

_FIELD_NOTES_HEAD = "تعليمات حقول خاصة:\n"

# Each note: the narrative fields it is about, and its line. The placeholders are filled
# per run (``field_notes``); the root-cause notes sit between the mis-routed and the
# digital-transformation notes.
_NOTES_BEFORE_ROOT: tuple[tuple[tuple[str, ...], str], ...] = (
    (('intro_statement',),
     '- intro_statement: فقرة افتتاحية (2-3 جمل) تذكر الجهة (ENTITY) والمصدر (KPI.source_system، أو «نظام إدارة علاقات المتعاملين» إن لم يُحدَّد) والفترة الزمنية وإجمالي الشكاوى، وتشير إلى أن التحليل اعتمد على قراءة النص الفعلي للشكوى والرد لا على التصنيف المسجل، وتُلخِّص محاور التقرير كما وردت في REPORT_SECTIONS.'),
    (('executive_summary',),
     '- executive_summary: أبرز الأرقام والنتائج: الحجم، والفئة الأعلى، ونسبة الرفض الرسمي، والإغلاق ضمن المهلة، والقنوات الرقمية{preventable_ar}.'),
    (('comparative_analysis',),
     '- comparative_analysis: فقط إذا وُجد previous_period في السياق: 3-5 جمل تقارن الحجم والقنوات والإغلاق ضمن المهلة ونسبة الرفض.{comparison_ar} وإلا فاتركه فارغاً تماماً.'),
    (('statistics_intro',),
     '- statistics_intro: جملتان تمهّدان للقسم.'),
    (('monthly_narrative',),
     '- monthly_narrative: التوزيع الشهري مع الإشارة إلى الأحداث الواردة في EVENTS فقط (لا تفترض أسباباً غير مذكورة).'),
    (('category_narrative',),
     '- category_narrative: توزيع الشكاوى على الفئات (CATEGORY) وأكبر فئتين وما تستدعيانه.'),
    (('channel_narrative',),
     '- channel_narrative: القنوات (CHANNEL) ونسبة القنوات الرقمية.'),
    (('handling_outcome_narrative',),
     '- handling_outcome_narrative: نتائج المعالجة الأربع من OUTCOME (موافقة، رفض، إنجاز، قيد المعالجة) وهي حصرية مجموعها إجمالي الشكاوى، ونسبة الرفض الرسمي من REJECTION (من حقل الحالة، ولذا قد تختلف عن عدد المرفوضة في OUTCOME بعدد rejected_open)، ومؤشر التكرار من DUPLICATES: عدد فئة الشكاوى المكررة بجانب عدد الحالات التي ورد فيها لفظ التكرار في الرد، بوصفه مؤشراً لجودة البيانات لا إعادة تصنيف.'),
    (('rejection_reasons_narrative',),
     '- rejection_reasons_narrative: أسباب الرفض من REJECTION_REASONS ونسبة كل سبب من المرفوضة. فارغ إذا لم تُرفض أي شكوى رسمياً.'),
    (('timeliness_narrative',),
     '- timeliness_narrative: الإغلاق ضمن المهلة لكل فئة من SLA_BY_CLASS (المستهدف، والمغلقة، وضمن المهلة، ونسبة الالتزام، وهل تحقق المستهدف، والمتأخرة القائمة في نهاية الفترة)، ثم النسبة الإجمالية من TIMELINESS، ثم النسبة كما سجّلها النظام (TIMELINESS.crm_flag) مع بيان أن الفرق ناتج عن احتساب المهلة من التواريخ وفق سجل الجهة. فارغ إذا كان TIMELINESS غير متاح.'),
    (('departments_narrative',),
     '- departments_narrative: فقط إذا وُجد DEPARTMENT: التوزيع على الإدارات والفئة الغالبة في كل منها؛ وإلا فارغ.'),
    (('misrouted_narrative',),
     '- misrouted_narrative: التواصل الوارد في غير مساره من MISROUTED (استفسارات واقتراحات وثناء وردت ضمن الشكاوى): العدد والنسبة وتوزيعه، وأنه يُحصى ويُدرج بأرقام الحالات ولا يُحلَّل في هذا التقرير. إذا كان العدد صفراً فجملة واحدة تذكر ذلك.'),
)

_NOTES_ROOT_ON: tuple[tuple[tuple[str, ...], str], ...] = (
    (('category_focus_narratives',),
     '- category_focus_narratives: لكل فئة في CATEGORY_FOCUS: overview (الحجم والحصة وذروة الشهر والالتزام بالمهلة)، why_this_category (سبب الأولوية من واقع بياناتها فقط)، bundle_narrative.'),
    (('bundle_narratives',),
     '- bundle_narratives: لكل حزمة: ما تعنيه، حجمها، الأسباب الجذرية الأكثر تكراراً داخلها كما وردت في ROOT_CAUSE_TOP.'),
    (('root_causes_intro', 'bundle_distribution_narrative', 'bundle_by_category_narrative', 'top_root_causes_narrative', 'timeliness_by_bundle_narrative'),
     '- root_causes_intro، bundle_distribution_narrative، bundle_by_category_narrative، top_root_causes_narrative، timeliness_by_bundle_narrative: من BUNDLE و BUNDLE_BY_CATEGORY و ROOT_CAUSE_TOP و LATE_BY_BUNDLE.'),
)

_NOTES_ROOT_OFF: tuple[tuple[tuple[str, ...], str], ...] = (
    (('category_focus_narratives', 'root_causes_intro', 'bundle_distribution_narrative', 'bundle_by_category_narrative', 'bundle_narratives', 'top_root_causes_narrative', 'timeliness_by_bundle_narrative'),
     '- أقسام الأسباب الجذرية والحزم وتركيز الفئات ليست ضمن هذا التقرير: اترك فارغة تماماً الحقول category_focus_narratives و root_causes_intro و bundle_distribution_narrative و bundle_by_category_narrative و bundle_narratives و top_root_causes_narrative و timeliness_by_bundle_narrative.'),
)

_NOTES_AFTER_ROOT: tuple[tuple[tuple[str, ...], str], ...] = (
    (('digital_transformation_narrative',),
     '- digital_transformation_narrative: تمهيد لخطة التحويل الرقمي: الأسئلة الشائعة ذات الأولوية في VALIDATED_FAQS (أسئلة فقط مع تكرارها، دون أي إجابة){published_ar}.'),
    (('notifications_narrative',),
     '- notifications_narrative: مسار الإشعار الاستباقي: عدد الحالات القابلة للتجنب ونسبتها من PREVENTABLE كما وردت، وفرص الإشعار في NOTIFICATION_OPPORTUNITIES.'),
    (('roadmap_intro',),
     '- roadmap_intro: تمهيد لخارطة الطريق يذكر أنها مشتقة من نتائج التحليل.'),
    (('initiatives',),
     '- initiatives: {initiatives_count} مبادرات بالضبط إن توافرت مراجعها، لكل مبادرة عنوان قصير (title) من 3 إلى 8 كلمات، ووصف (description)، مرتبطة بمرجع محدد من INITIATIVE_SOURCES (bundle_ref = معرّف المرجع)، وأفق زمني (immediate | short | medium)، والأثر المتوقع (expected_impact) في جملة، والجهد (low | medium | high)، مع عدد الحالات (addresses_cases) مساوياً لعدد حالات المرجع كما ورد.'),
    (('key_findings', 'recommendations'),
     '- key_findings و recommendations: من السياق فقط؛ وتُدرج توصيات METRIC_GAPS بصياغتها كما وردت عند الحاجة.'),
    (('closing_statement',),
     '- closing_statement: خاتمة رسمية تربط النتائج برؤية الجهة الواردة في ENTITY.vision إن وُجدت.'),
    (('transformation_axes',),
     '- transformation_axes: ثلاثة محاور بالترتيب: accuracy (الدقة)، availability (الإتاحة)، intelligence (الذكاء)؛ لكل محور من 2 إلى 4 بنود قصيرة مستمدة من JOURNEY_MAP والمبادرات وحالات الاستخدام.'),
    (('kpi_summary',),
     '- kpi_summary: ثلاثة بنود بالترتيب: خفض الحجم (من PREVENTABLE)، وجودة المعالجة (من KPI.on_time_pct و KPI.not_rejected_pct)، والحالات القابلة للتجنب أو المتكررة (من DUPLICATES أو PREVENTABLE)؛ كل بند جملة قصيرة بالأرقام كما وردت.'),
    (('methodology_note',),
     '- methodology_note: {steps_ar} (استخراج البيانات، التنقية، التصنيف، {roots_step_ar}التدقيق)، وقيم سجل مستويات الخدمة المستخدمة كما وردت في SLA_REGISTRY (الفئات ومستهدفاتها ووحداتها)، وسطر مؤشر التكرار من DUPLICATES، مع ذكر فئتي «غير مصنَّف» و«لم يُزوَّد» إن وُجدتا.'),
    (('top_category_short',),
     '- top_category_short: اسم الفئة الأعلى مختصراً بحد أقصى 14 حرفاً عربياً لبطاقة المؤشر.'),
    (('friction_points', 'event_narratives'),
     '- friction_points (ملحق نقاط الاحتكاك)، event_narratives (ملحق الرصد النوعي): فقط مما ورد في السياق (JOURNEY_MAP، EVENTS)؛ الحقول المشروطة تُترك فارغة عند غياب مدخلها.'),
)

# The optional sections' own fields (the ``sections`` part), added when one is shown.
_SECTION_FIELDS_HEAD = 'حقول الأقسام الاختيارية (القواعد نفسها):\n'

_SECTION_NOTES: tuple[tuple[tuple[str, ...], str], ...] = (
    (('journey_narrative',),
     '- journey_narrative: تحديات رحلة المتعامل من JOURNEY_MAP: نقاط الاحتكاك وعدد حالاتها وأسبابها الجذرية.'),
    (('digital_gaps_narrative', 'gap_root_causes_narrative'),
     '- digital_gaps_narrative و gap_root_causes_narrative: فقط إذا وُجد GAP_TABLE؛ لماذا تستمر المشكلات رغم توافر القنوات الرقمية، والأسباب الجذرية لاستمرارها؛ وإلا فارغان.'),
    (('ai_use_cases_intro', 'ai_use_cases'),
     '- ai_use_cases_intro و ai_use_cases: أربع حالات استخدام للذكاء الاصطناعي، كل منها مرتبط بمرجع من INITIATIVE_SOURCES (source_ref)، بجهد low | medium | high، تعالج نقاط الاحتكاك المرصودة.'),
)


# Only when the context carries previous_period: how the comparison is read (the CDA
# domain's rules) — the engine's changes quoted as given, unsigned, the baseline named.
_COMPARISON_AR = (
    ' سمِّ الفترة المرجعية بالاسم الوارد في previous_period.name كما هو (أساس المقارنة previous_period.basis: '
    '"previous_period" الفترة السابقة مباشرةً، و"same_period_last_year" الفترة نفسها من العام الماضي)، واقتصر على المؤشرات '
    'الواردة في previous_period.changes. لكل مؤشر فيه قيمته الحالية (current) والمرجعية (baseline) والفرق (change، وهو نقاط '
    'مئوية في النسب) ونسبة التغيير (change_pct): انقلها كما وردت ولا تحتسب فرقاً أو نسبة بنفسك. عبِّر عن الاتجاه بالكلمات '
    'واكتب الرقم دون إشارة، ولا تضع أبداً علامة سالب أو موجب قبل رقم: «بانخفاض نسبته 23.7%» لا «-23.7%»؛ وإن كانت '
    'change_pct فارغة فلا تذكر نسبة تغيير لذلك المؤشر.'
)

# Only when the context carries OMITTED_TOPICS: a table an optional column left empty
# prints a fixed note in place of its paragraph, so no other field may write about it.
_OMITTED_NOTE: tuple[tuple[str, ...], str] = (
    ('intro_statement', 'executive_summary', 'comparative_analysis', 'statistics_intro', 'root_causes_intro',
     'key_findings', 'recommendations', 'closing_statement'),
    '- OMITTED_TOPICS: إذا ورد فهو يسمّي، لكل قسم، المحاور التي لا يغطيها التقرير لعدم توفر بياناتها، ويشرح التقرير '
    'ذلك بملاحظة ثابتة: لا تكتب عن هذه المحاور، ولا تذكرها في المقدمات أو الملخص أو النتائج، ولا تستنتج منها شيئاً.',
)


def field_notes(root_causes: bool, *, section_fields: bool = False, initiatives_count: int = 6,
                catalogue: bool = False, omitted: bool = False,
                comparison: bool = False) -> list[tuple[frozenset[str], str]]:
    """The per-field notes of the first-pass prompt, each with the fields it is about —
    the report part's, then (``section_fields``) the optional sections' part's. ``omitted``:
    the context names topics the report leaves out (``OMITTED_TOPICS``); ``comparison``: it
    carries a baseline (``previous_period``)."""
    values = {
        "comparison_ar": _COMPARISON_AR if comparison else "",
        "preventable_ar": "، والحالات القابلة للتجنب بالإشعار الاستباقي (PREVENTABLE)",
        "published_ar": " وما نُشر منها في قائمة الأسئلة المعتمدة للجهة وما لم يُنشر" if catalogue else "",
        "initiatives_count": initiatives_count,
        "roots_step_ar": "الجذور والحزم، " if root_causes else "",
        "steps_ar": "خمس خطوات" if root_causes else "أربع خطوات",
    }
    notes = _NOTES_BEFORE_ROOT + (_NOTES_ROOT_ON if root_causes else _NOTES_ROOT_OFF) + _NOTES_AFTER_ROOT
    out = [(frozenset(fields), text.format(**values)) for fields, text in notes]
    if omitted:
        out.append((frozenset(_OMITTED_NOTE[0]), _OMITTED_NOTE[1]))
    if section_fields:
        out += [(frozenset(fields), text) for fields, text in _SECTION_NOTES]
    return out


def narrative_system_prompt(lang: str = "ar", *, root_causes: bool,
                            section_fields: bool = False, initiatives_count: int = 6,
                            catalogue: bool = False, omitted: bool = False, comparison: bool = False) -> str:
    """The narrative writer's system prompt. Arabic only: English is a translation of it.

    ``section_fields`` adds the instructions for the optional sections' fields, for a run
    that shows one."""
    if lang != "ar":
        raise ValueError("The narrative is written in Arabic; the English report is translated from it.")
    notes = field_notes(root_causes, initiatives_count=initiatives_count, catalogue=catalogue, omitted=omitted,
                        comparison=comparison)
    text = (_AR_ROLE_AND_STYLE.format(style=STYLE_RULES["ar"]) + "\n" + KPI_RULE_AR + "\n"
            + _FIELD_NOTES_HEAD + "".join(line + "\n" for _, line in notes))
    if section_fields:
        text += _SECTION_FIELDS_HEAD + "".join(line + "\n" for _, line in _SECTION_NOTES)
    parts = [text, HARD_RULES["ar"]]
    parts.append(CLOSING_AR)
    return "\n\n".join(parts)


#: The first pass's last line: every field through the tool.
CLOSING_AR = "أعد الحقول عبر الأداة فقط؛ كل حقل مطلوب، والحقل المشروط يُعاد نصاً فارغاً أو قائمة فارغة."


# English fixed terms the translation must use (Full Report Prompt §2's wording).
FIXED_TERMS_EN: dict[str, str] = {
    "فئة الشكوى": "complaint category",
    "السبب الجذري للشكوى": "root cause",
    "الحزمة الموضوعية": "thematic bundle",
    "الحزم الموضوعية": "thematic bundles",
    "دوافع الشكوى": "complaint motives",
    "نتيجة المعالجة": "handling outcome",
    "نسبة الرفض الرسمي": "formal rejection rate",
    "الإغلاق ضمن المهلة": "on-time closure",
    "ضمن المهلة": "on time",
    "متجاوزة المهلة": "late",
    "فئة مستوى الخدمة": "SLA class",
    "القنوات الرقمية": "digital channels",
    "فرصة رقمية": "digital opportunity",
    "حالات قابلة للتجنب بالإشعار الاستباقي": "cases preventable by proactive notification",
    "تواصل وارد في غير مساره": "mis-routed contacts",
    "التحويل الرقمي": "digital transformation",
    "الذكاء الاصطناعي": "artificial intelligence",
    "غير مصنَّف": "Unclassified",
    "لم يُزوَّد": "Not provided",
}
# How each case was labelled, as the report prints it. «آلي - مراجعة معمّقة» is the deep AI review
# — a second AI pass — never a person; «نموذج» is left out (it is also an everyday word).
FIXED_TERMS_EN.update({PROVENANCE[k]: PROVENANCE_EN[k] for k in PROVENANCE if k != "llm"})


def translation_system_prompt() -> str:
    """Translating the Arabic narrative into the English report."""
    return "\n\n".join(p for p in (
        "You translate the narrative of a formal UAE government customer-complaints report from Arabic into "
        "formal English. The input is the report's fields as JSON; return the same fields, in English, "
        "through the tool.",
        "Translation rules:\n"
        "- Translate every field; do not summarise, add, drop or reorder content. A field that is empty in "
        "Arabic stays empty.\n"
        "- Every number, percentage and count stays exactly as in the Arabic, written with Western digits "
        "and the % sign; never round, convert or add a figure. A count the Arabic writes in words stays in "
        "words.\n"
        "- Render «مع» as \"with\" or \"and\", never as a phrase that adds the figures up.\n"
        "- «آلي - مراجعة معمّقة» and «المراجعة المعمّقة» are the deep AI review, a second AI pass — never a human or "
        "manual review; no person reviews the cases.\n"
        "- Use the glossary's English for every name it lists — categories, services, umbrellas, root causes, "
        "channels, SLA classes, the entity and the period — exactly as given.\n"
        "- Keep bundle_ref, source_ref, horizon, effort, axis, addresses_cases and impact_cases unchanged.\n"
        "- In category_focus_narratives and bundle_narratives, the category and bundle names come from the "
        "glossary.",
        STYLE_RULES["en"],
    ) if p)
