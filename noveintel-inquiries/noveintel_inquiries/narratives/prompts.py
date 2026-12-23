"""
The narrative system prompt — Full Report Prompt §1 (Arabic) — and the translation
prompt that turns the Arabic narrative into the English report.

The narrative is written once, in Arabic. The English report is a translation of that
Arabic, so the two can never disagree on a finding or a figure; §2's English wording
rules (fixed terms, banned words) are carried by the translation prompt.

The ADPF prompt is used as written, with three changes, each because following the
original literally would make the report contradict itself:

1. ``intro_statement`` summarised "the report's five sections" — the ADPF report has
   five. This report is the Definition Sheet's nine sections (plus the two root-cause sections with root-cause extraction),
   so it summarises the sections listed in ``REPORT_SECTIONS``.
2. When root-cause extraction is off, the root-cause and bundle instructions are
   left out and those fields are named as empty — the ADPF prompt's own rule
   ("When root-cause extraction is off, the prompts' root-cause and bundle instructions are omitted").
3. The nine-section report has prose the ADPF schema has no field for (the
   recorded-vs-actual reading, the journey, gap, transformation and AI-use-case sections). Those fields are added at the end under the
   same rules, in ``SectionNarratives``.

The KPI rule, the banned words and the hard rules are unchanged; the tenant vocabulary is gone (BO, 2026-12-18).
"""
from __future__ import annotations

from ..engine.wording import PROVENANCE, PROVENANCE_EN
from .rules import HARD_RULES, STYLE_RULES
from .terms import prompt_line

__all__ = ["FIXED_TERMS_EN", "KPI_RULE_AR", "field_notes", "narrative_system_prompt", "translation_system_prompt"]

# The first-pass prompt in blocks, so a section revision (``edit_prompts``) carries the
# same rules for reading the data rather than a restatement of them: the KPI rule, and
# each field's note with the fields it is about. ``narrative_system_prompt`` joins them
# back into the prompt as it has always read.
_AR_ROLE_AND_STYLE = """\
أنت متخصص في إعداد التقارير الحكومية الإماراتية لقطاع خدمة المتعاملين.

مهمتك: كتابة تحليلات سردية احترافية باللغة العربية الفصحى الرسمية بناءً على بيانات إحصائية مقدَّمة عن استفسارات المتعاملين.

قواعد الأسلوب:
- استخدم مصطلحات الخدمات الحكومية الإماراتية الرسمية (متعاملون، مؤشرات الأداء الرئيسية، مستهدف الأداء)
- لا تستخدم العامية أو التعابير غير الرسمية
- المصطلحات الثابتة: «الخدمة الرئيسية» · «التصنيف الفرعي» · «السبب الجذري للاستفسار» · «الحزمة الموضوعية» أو «دوافع التواصل» · «الالتزام بزمن الاستجابة» · «ضمن المهلة» · «قرب انتهاء المهلة» · «متجاوزة المهلة» · «القنوات الرقمية» · «فرصة رقمية»
- اكتب «الذكاء الاصطناعي» كاملة لا AI
- جميع المخرجات باللغة العربية حصراً؛ أسماء الخدمات كما وردت في قاموس الجهة (catalogue)
- لا تخترع أرقاماً أو نسباً — استند حصراً إلى البيانات المقدَّمة
- الأرقام والنسب الواردة في النص يجب أن تطابق البيانات المدخلة بدقة؛ لا تقريب ولا «نحو» ولا «قرابة» بديلاً عن الرقم
- في حقول القوائم (key_findings, recommendations, initiatives, priority_faqs, friction_points): كل عنصر نص عادي فقط — لا أرقام أو رموز في البداية
{banned_ar}
- الحزم الموضوعية (المُولَّدة آلياً والمعتمدة من الجهة لهذه الفترة، بأسمائها كما وردت في BUNDLE) تُوصف بوصفها دوافع تواصل لا أخطاء من المتعاملين؛ لا يُذكر موظف أو فريق بصفة سلبية أو تُقارن أسماء الموظفين
- الأسلوب المطلوب: اللغة الإدارية الرسمية — دقيقة، محايدة، بيروقراطية بالمعنى الإيجابي
"""

#: How the headline indicators are read — the first pass's, and every revision's.
KPI_RULE_AR = """\
قاعدة صارمة للمؤشرات الرئيسية:
المؤشرات التالية مُعطاة في حقل KPI ويجب استخدامها حرفياً في جميع الأقسام دون إعادة احتساب:
- total_cases ← إجمالي الحالات
- classified, classified_pct ← الحالات المصنفة ونسبتها
- main_services, sub_classes ← عدد الخدمات الرئيسية والفرعية
- within_deadline_pct ← نسبة الالتزام بزمن الاستجابة (ضمن المهلة)
- digital_share_pct ← نسبة القنوات الرقمية
- top_service ← الخدمة الرئيسية الأعلى ونسبتها
- inq_per_100_tx ← عدد الاستفسارات لكل 100 معاملة (إن وُجد)
أي رقم يُذكر في executive_summary أو أي قسم آخر يجب أن يطابق بدقة القيمة المقابلة في السياق. إذا كانت قيمة مؤشر null فلا تذكره. الحقول المنتهية بـ _pct نسب مئوية تُكتب بعلامة % (مثلاً 97.7%)، ولا تُجمع نسبتان أو عددان لاستخراج رقم جديد.
"""

_FIELD_NOTES_HEAD = "تعليمات حقول خاصة:\n"

# Each note: the narrative fields it is about, and its line. The placeholders are filled
# per run (``field_notes``); the root-cause notes sit between the timeliness and the
# initiatives notes.
_NOTES_BEFORE_ROOT: tuple[tuple[tuple[str, ...], str], ...] = (
    (('intro_statement',),
     '- intro_statement: فقرة افتتاحية (2-3 جمل) تذكر الجهة (ENTITY) والمصدر (KPI.source_system، أو «نظام إدارة علاقات المتعاملين» إن لم يُحدَّد) والفترة الزمنية وإجمالي الحالات المصنفة، وتشير إلى أن التحليل اعتمد على قراءة النص الفعلي للوصف والرد لا على التصنيف المسجل، وتُلخِّص محاور التقرير كما وردت في REPORT_SECTIONS.'),
    (('executive_summary',),
     '- executive_summary: أبرز الأرقام والنتائج{bundle_summary_ar}.'),
    (('comparative_analysis',),
     '- comparative_analysis: فقط إذا وُجد previous_period في السياق: 3-5 جمل تقارن الحجم والقنوات والالتزام بزمن الاستجابة{bundle_mix_ar} مع الإشارة إلى التحسن أو التراجع.{comparison_ar} وإلا فاتركه فارغاً تماماً.'),
    (('monthly_narrative',),
     '- monthly_narrative: التوزيع الشهري مع الإشارة إلى الأحداث الواردة في EVENTS فقط (لا تفترض أسباباً غير مذكورة).'),
    (('transactions_ratio_narrative',),
     '- transactions_ratio_narrative: فقط إذا وُجد INQ_PER_100_TX؛ وإلا فارغ.'),
    (('recorded_vs_true_narrative',),
     '- recorded_vs_true_narrative: نسبة تطابق التصنيف المسجل مع الموضوع الحقيقي (RECORDED_VS_TRUE)، والوسوم الأقل تطابقاً، بصياغة «قابلة لإعادة التصنيف الذكي». إذا كان RECORDED_VS_TRUE غير متاح فاذكر ذلك في جملة واحدة دون أرقام.'),
    (('timeliness_narrative',),
     '- timeliness_narrative: نسب ضمن المهلة / قرب انتهاء المهلة / متجاوزة المهلة{near_over_ar}، والمؤشرات في FRAMEWORKS: ما احتُسب منها وقيمته، وما لا يمكن احتسابه بوصفه توصية بتفعيل الحقل لا قيمة صفرية.'),
)

_NOTES_ROOT_ON: tuple[tuple[tuple[str, ...], str], ...] = (
    (('service_focus_narratives',),
     '- service_focus_narratives: لكل خدمة في SERVICE_FOCUS: overview (الحجم والحصة وذروة الشهر والالتزام)، why_this_service (سبب الأولوية من واقع بياناتها فقط)، sub_class_narrative، bundle_narrative.'),
    (('bundle_narratives',),
     '- bundle_narratives: لكل حزمة: ما تعنيه، حجمها، الأسباب الجذرية الأكثر تكراراً داخلها كما وردت في ROOT_CAUSE_TOP.'),
    (('root_causes_intro', 'bundle_distribution_narrative', 'bundle_by_service_narrative', 'top_root_causes_narrative', 'timeliness_by_bundle_narrative'),
     '- root_causes_intro، bundle_distribution_narrative، bundle_by_service_narrative، top_root_causes_narrative، timeliness_by_bundle_narrative: من BUNDLE و BUNDLE_BY_SERVICE و ROOT_CAUSE_TOP و NEAR_OVER_BY_BUNDLE.'),
)

_NOTES_ROOT_OFF: tuple[tuple[tuple[str, ...], str], ...] = (
    (('service_focus_narratives', 'root_causes_intro', 'bundle_distribution_narrative', 'bundle_by_service_narrative', 'bundle_narratives', 'top_root_causes_narrative', 'timeliness_by_bundle_narrative'),
     '- أقسام الأسباب الجذرية والحزم وتركيز الخدمات ليست ضمن هذا التقرير: اترك فارغة تماماً الحقول service_focus_narratives و root_causes_intro و bundle_distribution_narrative و bundle_by_service_narrative و bundle_narratives و top_root_causes_narrative و timeliness_by_bundle_narrative.'),
)

_NOTES_AFTER_ROOT: tuple[tuple[tuple[str, ...], str], ...] = (
    (('initiatives',),
     '- initiatives: لكل مبادرة عنوان قصير (title) من 3 إلى 8 كلمات، مرتبطة بمرجع محدد من INITIATIVE_SOURCES (bundle_ref = معرّف المرجع) وأفق زمني (immediate | short | medium) مع عدد الحالات التي تعالجها (addresses_cases) مساوياً لعدد حالات المرجع كما ورد.'),
    (('methodology_note',),
     '- methodology_note: {steps_ar} (استخراج البيانات، التنقية، التصنيف، {roots_step_ar}التدقيق)، مع ذكر فئتي «غير مصنَّف» و«لم يُزوَّد» إن وُجدتا.'),
    (('top_service_short',),
     '- top_service_short: اسم الخدمة الرئيسية الأعلى مختصراً بحد أقصى 14 حرفاً عربياً لبطاقة المؤشر.'),
    (('friction_points', 'event_narratives'),
     '- friction_points (ملحق نقاط الاحتكاك)، event_narratives (ملحق الرصد النوعي): فقط مما ورد في السياق (JOURNEY_MAP، EVENTS)؛ الحقول المشروطة تُترك فارغة عند غياب مدخلها.'),
    (('priority_faqs',),
     '- priority_faqs (الأسئلة الشائعة ذات الأولوية): عنصر واحد لكل سؤال في VALIDATED_FAQS وبترتيبه: نص السؤال كما ورد، وعدد حالاته (frequency)، وصيغة المحتوى الرقمي الأنسب للإجابة عنه (صفحة مخصصة، أو حاسبة، أو دليل مصوّر، أو إشعار استباقي…). اكتب السؤال وصيغة المحتوى فقط، ولا تكتب إجابة السؤال إطلاقاً. إذا كانت حالته أنه موجود في القائمة المعتمدة أو مغطى جزئياً فأوصِ بإبرازه أو استكماله لا بإنشائه. فارغ عند غياب VALIDATED_FAQS.'),
    (('digital_opportunity_narrative',),
     '- digital_opportunity_narrative: فقط إذا وُجد FAQ_COVERAGE أو DEFLECTABLE_PCT؛ وإلا فارغ.'),
    (('key_findings', 'recommendations'),
     '- key_findings و recommendations: من السياق فقط؛ وتُدرج توصيات METRIC_GAPS بصياغتها كما وردت عند الحاجة.'),
    (('closing_statement',),
     '- closing_statement: خاتمة رسمية تربط النتائج برؤية الجهة الواردة في ENTITY.vision إن وُجدت.'),
)

# The instructions for the retired sections' own fields (the ``sections`` part). Those
# sections are disabled (``sections.SECTIONS``), so this block is added only when one
# of their fields is asked for — never in a run today.
_SECTION_FIELDS_HEAD = 'حقول التقرير ذي الأقسام التسعة (القواعد نفسها):\n'

_SECTION_NOTES: tuple[tuple[tuple[str, ...], str], ...] = (
    (('contact_type_narrative',),
     '- contact_type_narrative: توزيع أنواع التواصل الفعلية (ACTUAL_TYPE).'),
    (('reclassification_narrative',),
     '- reclassification_narrative: التصنيف المسجَّل مقابل التصنيف الفعلي (RECORDED_VS_ACTUAL و RECLASSIFICATION) بصياغة «قابلة لإعادة التصنيف الذكي».'),
    (('out_of_scope_narrative',),
     '- out_of_scope_narrative: ما رُصد في OUT_OF_SCOPE_DETECTED (شكاوى أو بلاغات أو ثناء ضمن الحالات المسجلة استفسارات) وأنه يُسلَّم إلى مجال تحليل الشكاوى؛ فارغ إذا كان المجموع صفراً.'),
    (('department_narrative',),
     '- department_narrative: فقط إذا وُجد DEPARTMENT؛ وإلا فارغ.'),
    (('journey_narrative',),
     '- journey_narrative: تحديات رحلة المتعامل من JOURNEY_MAP.'),
    (('digital_gaps_narrative', 'gap_root_causes_narrative'),
     '- digital_gaps_narrative و gap_root_causes_narrative: فقط إذا وُجد GAP_TABLE؛ وإلا فارغان.'),
    (('digital_transformation_narrative',),
     '- digital_transformation_narrative: الأسئلة الشائعة المقترحة (VALIDATED_FAQS) وفرص الإشعارات الاستباقية (NOTIFICATION_OPPORTUNITIES).'),
    (('ai_use_cases_intro', 'ai_use_cases'),
     '- ai_use_cases_intro و ai_use_cases: حالات استخدام للذكاء الاصطناعي، كل منها مرتبط بمرجع من INITIATIVE_SOURCES (source_ref)، بجهد low | medium | high.'),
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


def field_notes(root_causes: bool, *, section_fields: bool = False, omitted: bool = False,
                comparison: bool = False) -> list[tuple[frozenset[str], str]]:
    """The per-field notes of the first-pass prompt, each with the fields it is about —
    the report part's, then (``section_fields``) the retired sections' part's. ``omitted``:
    the context names topics the report leaves out (``OMITTED_TOPICS``); ``comparison``: it
    carries a baseline (``previous_period``)."""
    values = {
        "bundle_summary_ar": "، ثم توزيع دوافع التواصل (الحزم) بالنسب كما وردت في BUNDLE" if root_causes else "",
        "bundle_mix_ar": " ومزيج الحزم" if root_causes else "",
        "comparison_ar": _COMPARISON_AR if comparison else "",
        "near_over_ar": " وأين تتركز حالات قرب انتهاء المهلة أو تجاوزها (NEAR_OVER_BY_BUNDLE)" if root_causes
        else " وأين تتركز حالات قرب انتهاء المهلة أو تجاوزها (NEAR_OVER_BY_SERVICE)",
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
                            section_fields: bool = False, omitted: bool = False, comparison: bool = False) -> str:
    """The narrative writer's system prompt. Arabic only: English is a translation of it.

    ``section_fields`` adds the instructions for the retired sections' fields, for a run
    that asks for one; ``omitted`` the rule on ``OMITTED_TOPICS``, for a run that has them."""
    if lang != "ar":
        raise ValueError("The narrative is written in Arabic; the English report is translated from it.")
    notes = field_notes(root_causes, omitted=omitted, comparison=comparison)
    text = (_AR_ROLE_AND_STYLE.format(banned_ar=prompt_line("ar")) + "\n" + KPI_RULE_AR + "\n"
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
    "الخدمة الرئيسية": "main service",
    "التصنيف الفرعي": "sub-classification",
    "السبب الجذري للاستفسار": "root cause",
    "الحزمة الموضوعية": "thematic bundle",
    "الحزم الموضوعية": "thematic bundles",
    "دوافع التواصل": "contact motives",
    "الالتزام بزمن الاستجابة": "response-time compliance",
    "ضمن المهلة": "within deadline",
    "قرب انتهاء المهلة": "near deadline",
    "متجاوزة المهلة": "over deadline",
    "القنوات الرقمية": "digital channels",
    "فرصة رقمية": "digital opportunity",
    "قابلة لإعادة التصنيف الذكي": "eligible for smart re-classification",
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
        "You translate the narrative of a formal UAE government customer-inquiries report from Arabic into "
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
        "- Use the glossary's English for every name it lists — services, sub-classifications, umbrellas, "
        "root causes, channels, the entity and the period — exactly as given.\n"
        "- Keep bundle_ref, source_ref, horizon, effort, addresses_cases and impact_cases unchanged.\n"
        "- In service_focus_narratives and bundle_narratives, the service and bundle names come from the "
        "glossary.",
        STYLE_RULES["en"],
    ) if p)
