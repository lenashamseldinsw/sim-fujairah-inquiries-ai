"""
The rule chain — classification tier 1 (provenance «آلي - موثوق»).

The codebook's golden rule: read **two fields only**, the description (H) and the
resolution (I). The resolution outranks the description when they disagree — classify
by what was actually handled. The CRM's service tag and recorded type are never truth.

Contact type, by the four-level decision tree the complaints methodology uses:

1. dissatisfaction, a reported failure, a formal report or an objection → a
   **complaint** — even when the text also asks for an action; a reported technical
   fault or data error with no dissatisfaction in it is an **incident**;
2. an action asked for (deliver a service, follow up a request, amend data) and no
   problem reported → a **service request**;
3. a question about information → an **inquiry**;
4. satisfaction and thanks → a **compliment**; an idea to improve with no problem
   behind it → a **suggestion**.

Everything here arrived as a recorded complaint, so a text the rules cannot read
stays a complaint at low confidence and goes to the model. The category, in the
order the reference list allows: a recorded status the list names (a formal rejection
→ the duplicate category); a marker word in the resolution («مكرر»); the recorded
service, when the list maps it — the category map keys on the service (BO v1.1 §3);
a sub-classification hint (``sub_classification_hint``) naming a category; then the categories' signals,
counted in H and I with the resolution weighted higher. A tenant whose list maps no
status, marker or service gets the signals and the model alone.

Each tier returns a confidence. The run sends anything below the model threshold to the model; the
thresholds live in the settings, never here (thresholds are settings).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..engine.parse import Case
from ..engine.taxonomy import CategoryIndex
from ..engine.text import count_hits, fold_text

__all__ = ["RuleResult", "classify_by_rules"]

_F = lambda words: [fold_text(w) for w in words]  # noqa: E731

_COMPLAINT = _F([
    "شكوى", "اشتكي", "أشتكي", "استياء", "غير راض", "غير راضي", "سوء", "تأخر", "تاخر", "تأخير",
    "لم يتم الرد", "لا يوجد رد", "لم يتم حل", "لم يتم التواصل", "اعتراض", "أعترض", "اعترض", "معترض",
    "تظلم", "مماطلة", "إهمال", "اهمال", "تقصير", "بدون وجه حق", "ظلم", "complaint", "dissatisfied",
])
_FORMAL_REPORT = _F([
    "بلاغ", "أبلغ", "ابلغ", "سرقة", "اعتداء", "تهديد", "احتيال", "ابتزاز", "تحرش", "مشاجرة",
])
# The reference contact-type criteria's incident indicators: a fault reported, not a grievance.
_FAULT = _F([
    "خطأ في النظام", "لا يعمل", "مشكلة في الموقع", "لم أستلم", "لم استلم", "صفحة لا تفتح",
    "رسالة خطأ", "عطل", "خلل فني", "error",
])
_ACTION_ASKED = _F([
    "أرجو", "ارجو", "أطلب", "اطلب", "يرجى", "الرجاء", "نأمل", "أريد", "اريد", "تحويل", "إصدار",
    "اصدار", "تعديل", "تجديد", "إلغاء", "الغاء",
])
_QUESTION = _F(["استفسار", "أستفسر", "استفسر", "كيف", "هل يمكن", "ما هي", "ما هو", "متى", "أين", "؟"])
_THANKS = _F(["شكرا", "شكراً", "اشكر", "أشكر", "ثناء", "أثني", "اثني", "ممتاز", "تقدير", "خدمة رائعة", "thank"])
_SUGGEST = _F(["أقترح", "اقترح", "اقتراح", "مقترح", "يحبذ", "من الأفضل", "من الافضل", "لو كان هناك", "يمكن تحسين"])


@dataclass
class RuleResult:
    contact_type: str | None
    category: str | None
    confidence: float
    reason: str
    type_confidence: float = 0.0


def _contact_type(desc: str, res: str) -> tuple[str, float, str]:
    """(contact-type key, confidence, reason) from H and I, by the decision tree."""
    complaint = count_hits(desc, _COMPLAINT)
    report = count_hits(desc, _FORMAL_REPORT)
    fault = count_hits(desc, _FAULT)
    thanks = count_hits(desc, _THANKS)
    suggest = count_hits(desc, _SUGGEST)
    question = count_hits(desc, _QUESTION)
    action = count_hits(desc, _ACTION_ASKED)

    if complaint >= 2 or (complaint and report):
        return "complaint", 0.86, "الوصف يعبّر عن استياء أو اعتراض على المعالجة."
    if complaint:
        return "complaint", 0.8, "الوصف يعبّر عن استياء أو إبلاغ عن إخفاق."
    if report:
        return "complaint", 0.76, "الوصف بلاغ رسمي عن واقعة تستوجب تدخلاً."
    if fault:
        return "incident", 0.7, "الوصف يُبلّغ عن عطل أو خطأ في النظام دون استياء."
    # Thanks closing a complaint is courtesy, not praise: the rules only suggest a
    # compliment or a suggestion, below the model threshold, and the model confirms it.
    if thanks and not (question or action) and len(desc) < 200:
        return "compliment", 0.6, "الوصف يعبّر عن الشكر والتقدير دون شكوى."
    if suggest:
        return "suggestion", 0.6, "الوصف يقترح تحسيناً دون مشكلة قائمة."
    if question and not action:
        return "inquiry", 0.62, "الوصف سؤال عن معلومة دون شكوى."
    if action:
        return "service_request", 0.6, "الوصف يطلب تنفيذ إجراء دون الإبلاغ عن مشكلة."
    return "complaint", 0.5, "سُجّلت شكوى ولا يتضح من النص غير ذلك."


def _score(text_desc: str, text_res: str, signals: list[str]) -> float:
    return count_hits(text_res, signals) * 1.5 + count_hits(text_desc, signals)


def classify_by_rules(case: Case, tax: CategoryIndex) -> RuleResult:
    """Tier-1 labels and the confidence the rule chain has in them."""
    desc = fold_text(case.description)
    res = fold_text(case.resolution_text)
    contact, type_conf, type_reason = _contact_type(desc, res)

    by_status = tax.from_status(case.status)
    if by_status:
        return RuleResult(contact, by_status, max(type_conf, 0.9),
                          f"الحالة المسجلة «{case.status}» تضع الشكوى في «{by_status}».", max(type_conf, 0.9))
    by_marker = tax.from_markers(res)
    if by_marker:
        return RuleResult(contact, by_marker, max(type_conf, 0.88),
                          f"رد المعالجة يذكر ما يضع الشكوى في «{by_marker}».", max(type_conf, 0.88))
    by_service = tax.from_service(case.crm_service)
    if by_service:
        return RuleResult(contact, by_service, min(max(type_conf, 0.76), 0.9),
                          f"{type_reason} الخدمة المسجلة «{case.crm_service}» تقابل «{by_service}».", type_conf)

    hint = tax.category(case.sub_hint) if case.sub_hint else None
    if hint:
        return RuleResult(contact, hint, min(type_conf, 0.9),
                          f"{type_reason} التصنيف مسجَّل في النظام ويطابق فئة معتمدة.", type_conf)

    scores = sorted(
        ((_score(desc, res, signals), name) for name, signals in tax.signals.items() if signals),
        reverse=True,
    )
    if not scores or scores[0][0] == 0:
        return RuleResult(contact, tax.other, 0.35, f"{type_reason} لم تُطابِق أي مؤشرات فئة.", type_conf)
    best_score, best = scores[0]
    second = scores[1][0] if len(scores) > 1 else 0.0
    if best_score >= 2.5 and second == 0:
        category_conf = 0.88
    elif best_score >= 2 and second <= best_score / 3:
        category_conf = 0.78
    elif best_score > second:
        category_conf = 0.6
    else:
        category_conf = 0.5
    confidence = round(min(type_conf, category_conf), 3)
    return RuleResult(contact, best, confidence, f"{type_reason} مؤشرات الوصف والرد تشير إلى «{best}».", type_conf)
