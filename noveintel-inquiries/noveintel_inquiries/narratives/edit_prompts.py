"""
The prompt for revising one section of a finished report.

A revision is a sparse patch over the Arabic narrative — null means "unchanged" — so it
does not reuse the first-pass prompt whole: that one orders every field written from
scratch ("return an empty string", "write each one"), which would clash with a patch.
It is composed of blocks instead:

* the role, and what a patch is;
* the report rules every text-writing prompt carries (``rules.style_block``), which no
  instruction can lift;
* the facts the data decides — the period, every figure — which an instruction cannot
  change;
* **how to read the data**, the first pass's own rules rather than a restatement: the
  KPI rule (``prompts.KPI_RULE_AR``) and the field notes (``prompts.field_notes``) of
  the fields this revision may change, so an instruction like "expand this section" is
  answered by the same brief the field was written to;
* the fields left empty because their data is absent, which may not be filled;
* the scope — the section's fields and the summary fields a knock-on edit may touch.

Code enforces the rest (``narratives.revision``): the tool carries the fields in scope
and nothing else, the first pass's checklist cleans what comes back, and figures and
banned words get one corrective retry.
"""
from __future__ import annotations

import json
from typing import Any

from .. import sections
from .prompts import KPI_RULE_AR, field_notes
from .rules import style_block

__all__ = ["build_edit_context", "build_edit_system_prompt", "EDIT_NOTES_HEAD"]

_ROLE = """\
أنت تراجع تقريراً حكومياً أُعدَّ مسبقاً عن {subject} — أنت لا تكتبه من جديد. تُعيد تعديلاً جزئياً: الحقول التي غيَّرتها فعلاً فقط، وكل حقل آخر يُعاد null بمعنى «دون تغيير».
- كل ما تُعيده من حقول التقرير، وكذلك change_rationale، باللغة العربية الفصحى حصراً أياً كانت لغة طلب المستخدم؛ النسخة الإنجليزية تُترجَم من نصك العربي لاحقاً. الحقل change_rationale_en وحده بالإنجليزية: الشرح نفسه لمراجع يقرأ الإنجليزية.
- الحقل الذي تُعدِّله يُعاد كاملاً بصيغته الجديدة، لا الجزء المعدَّل منه فقط.
- حافظ على طول الفقرة وبنيتها كما في النص الحالي، وعلى عدد عناصر حقول القوائم، ما لم يطلب المستخدم غير ذلك صراحةً."""

_RULES_HOLD = """\
القواعد السابقة سارية في كل تعديل ولو طلب المستخدم خلافها صراحةً، ومنها طلبات تغيير النبرة: إذا تعارض جزء من الطلب مع إحداها فلا تُنفِّذ ذلك الجزء، واذكر ذلك في change_rationale، ونفِّذ بقية الطلب."""

_DATA_INTEGRITY = """\
بعض الحقائق مشتقة مباشرة من البيانات ولا تتغير بطلب المستخدم إذا تعارض معها، ولو طلب ذلك صراحةً:
- فترة التقرير: مسمّاها ونطاق تواريخها (KPI.report_period و KPI.period_date_range).
- أي رقم أو نسبة في KPI أو في أي كتلة أخرى من البيانات، وأسماء {names} كما وردت فيها.
إذا تطلَّب تنفيذ الطلب تغيير حقيقة من هذا النوع بما يخالف البيانات (مثال: تسمية الفترة «الربع الثالث» بينما تقع تواريخها في الربع الثاني، أو ذكر رقم لا يرد في البيانات)، فلا تُنفِّذ ذلك الجزء — اترك الحقل المعني null — واشرح في change_rationale أنك رفضته مع ذكر الحقيقة الصحيحة من البيانات، ونفِّذ ما لا يتعارض مع البيانات من بقية الطلب."""

_DATA_RULES_INTRO = "تُقرأ البيانات المقدَّمة بالقواعد نفسها التي كُتب بها التقرير أول مرة، وهي سارية في هذا التعديل أيضاً:"

#: Heads the field notes in the revision prompt (the first pass's own notes, for the fields in scope).
EDIT_NOTES_HEAD = "الغرض الذي كُتب له كل حقل يمكنك تعديله، كما ورد في تعليمات كتابة التقرير:"

_ABSENT = """\
الحقول التالية فارغة في هذا التقرير لأن البيانات التي تستند إليها غير موجودة فيه، وليست ضمن ما يمكنك إعادته: {fields}.
لا تكتب عن مضمونها في حقل آخر ولا تعدَّها نقصاً يجب استكماله، ولو طلب المستخدم توسيع القسم أو إضافة المزيد؛ واذكر ذلك في change_rationale إن تعلَّق الطلب بها."""

_SCOPE = """\
القسم المستهدف بالتعديل: «{title}» ({key}).
الحقول التي يمكنك تعديلها مباشرة تلبيةً للطلب: {direct}.{pool}
لا تُعدِّل أي حقل آخر لأي سبب.
اترك كل حقل لم تحتج إلى تعديله null، واذكر في changed_fields كل حقل عدَّلته فعلاً، واشرح في change_rationale سبب تعديل أي حقل من خارج القسم المستهدف."""

_POOL = """
ويمكنك أيضاً تعديل أيٍّ من الحقول التالية، ولكن فقط إذا أصبحت غير متسقة بسبب هذا التعديل: {pool}."""

_CLOSING = "أعد التعديل عبر الأداة فقط."

# Per service: what the report is about, and the names a revision quotes as given.
_SUBJECT = "استفسارات المتعاملين"
_NAMES = "الخدمات والتصنيفات الفرعية والحزم والمراجع"


def build_edit_system_prompt(
    section: Any,
    *,
    direct: list[str],
    pool: list[str],
    absent: list[str],
    root_causes: bool,
    **note_options: Any,
) -> str:
    """The system prompt for one revision, in Arabic.

    ``direct`` and ``pool`` are the fields the revision may change (its tool carries
    exactly these); ``absent`` the section's fields left empty for want of data. The
    field notes are the first pass's, for the fields in scope only, filled as the run
    filled them (``note_options`` are the first pass's own).
    """
    spec = sections.section(section)
    editable = set(direct) | set(pool)
    notes = [line for fields, line in field_notes(root_causes, section_fields=True, **note_options)
             if fields & editable]
    blocks = [
        _ROLE.format(subject=_SUBJECT),
        style_block("ar"),
        _RULES_HOLD,
        _DATA_INTEGRITY.format(names=_NAMES),
        _DATA_RULES_INTRO + "\n" + KPI_RULE_AR.rstrip("\n"),
    ]
    if notes:
        blocks.append(EDIT_NOTES_HEAD + "\n" + "\n".join(notes))
    if absent:
        blocks.append(_ABSENT.format(fields="، ".join(absent)))
    blocks.append(_SCOPE.format(
        title=spec.title["ar"], key=spec.key, direct="، ".join(direct),
        pool=_POOL.format(pool="، ".join(pool)) if pool else "",
    ))
    blocks.append(_CLOSING)
    return "\n\n".join(blocks)


def build_edit_context(context: dict[str, Any], current: dict[str, Any], section: Any, instruction: str) -> str:
    """The user turn: the data, the report as it stands, the target and the request.

    The whole printed report goes in, not just the section: the summary fields exist in
    the scope because an edit can invalidate them, and a model that cannot see them
    cannot tell whether it did. The data is the context the first pass wrote from.
    """
    spec = sections.section(section)
    return (
        "# البيانات الإحصائية (المرجع الوحيد لكل رقم)\n"
        f"{json.dumps(context, ensure_ascii=False, default=str)}\n\n"
        "# نص التقرير الحالي (كل الحقول المطبوعة، كما هي الآن)\n"
        f"{json.dumps(current, ensure_ascii=False, default=str)}\n\n"
        f"# القسم المطلوب تعديله\n{spec.key} — {spec.title['ar']}\n\n"
        f"# التعديل الذي طلبه المستخدم\n{instruction}"
    )
