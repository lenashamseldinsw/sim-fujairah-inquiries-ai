"""
The Layer 2 prompts — the classifier and the umbrella-discovery step.

Both follow the Inquiries Full Report Prompt (§0 and §0b) with the complaints delta
(BO, *Differences from the Inquiries Implementation* v1.1 §8):

* **the actual contact type** over the complaints vocabulary — complaint · incident · service request ·
  suggestion · compliment · inquiry — decided by the four-level decision tree, with the
  contact-type indicator lexicon (the reference criteria's words, no client named);
* **the complaint category** from the tenant's categories, one flat list, each with a code (``C3``);
* **mis-routing** is not asked: a case is mis-routed when its contact type is an inquiry,
  a suggestion or praise — the engine reads it from the contact type;
* **the rejection reason** is not asked either: it is a rule over the category and the
  resolution (the BO's rejection-reason ruling), never a model's.

**Tenant-neutral (BO v1.1 §0).** No client is named in a prompt: the entity's
name comes from the request's identity pack, the categories and their guidance from
its reference list.

**Short output, same labels.** Output is billed at eight times the input rate, so the
answer is kept small: each case is referred to by a batch-local id (``c1``…), the
category by its code, and the keys are short. ``model.ModelClassifier`` maps the answer
back to the full names before anyone reads it.

The classifier never sees a number about the population and never sees an
unredacted text.
"""
from __future__ import annotations

import json

from ..engine.taxonomy import CategoryIndex
from ..engine.wording import CONTACT_TYPES

__all__ = [
    "DEEP_REVIEW_INSTRUCTIONS",
    "ROOT_CAUSE_RULES",
    "classifier_system_prompt",
    "classifier_tool",
    "examples_lines",
    "umbrella_system_prompt",
    "umbrella_tool",
    "root_cause_fix_prompt",
]

# The root-cause rules, numbered 1–7, worded for complaints and for no tenant in particular.
ROOT_CAUSE_RULES = """\
Root-cause rules — how to write the root cause (the cause field):
The bar: a root cause states WHY the customer complained — the underlying failure or grievance, not the story of the case and not the name of the service.
1 — A cause is not a case summary. Never copy or truncate the description. No case or reference numbers, no names, no places of a single case, no dates, no amounts. Target 6–14 Arabic words; longer only for the " + " form in rule 5.
2 — Follow-ups name the underlying subject: «متابعة شكوى سابقة بخصوص <the actual issue>» — never restate the prior case.
3 — The cause must agree with the category: it must not describe a matter that belongs to another category.
4 — Purpose beats channel. When the customer complains that they could not reach the entity in order to do something, the cause is the something.
5 — Multiple grievances are joined with " + ".
6 — Out of jurisdiction is stated with its reason: the cause says why the matter is outside the entity's remit.
7 — Follow the complaint, not the service tag: the CRM service name is context, not the answer.
"""

# The four-level decision tree (the actual contact type), and the reference criteria's indicator words.
_DECISION_TREE = """\
Contact type (type) — the four-level decision tree; the nature of the request decides, not its wording:
1. Does the text express dissatisfaction, report a failure, or show the wish to lodge a formal complaint, report or objection? Yes → complaint, even if it also asks for an action. A reported technical fault or data error with no dissatisfaction in it → incident.
2. Otherwise, does it ask for a specific action — deliver a service, follow up a request, amend data — rather than information? Yes → service_request.
3. Otherwise, is it a question about information → inquiry.
4. Satisfaction and praise → compliment. An idea to improve a service with no problem behind it → suggestion.
Indicator words (Arabic):
- service_request: تم · قدّمنا · صرفنا · أصدرنا · تحديث · تم إصدار · تم فتح المعاملة · تم تغيير الحالة — an action executed, with no conditional framing («في حال»، «إذا»).
- inquiry: شرح · تأكيد · رد على · إجابة · توضيح · أُفيد بأن · يرجى العلم · تم إخباره · تم تزويده — an explanation only, no action.
- incident: خطأ في النظام · لا يعمل · مشكلة في الموقع · لم أستلم · صفحة لا تفتح · رسالة خطأ · عطل.
- suggestion: أقترح · يُحبّذ لو · من الأفضل · لو كان هناك · يمكن تحسين · فكرة · مقترح.
- compliment: شكراً · ممتاز · أثني على · خدمة رائعة · موظف متميز · أقدّر · تجربة ممتازة.
A complaint received in the complaints queue that is really an inquiry, a suggestion or praise is mis-routed: label it as what it is."""


def _taxonomy_block(tax: CategoryIndex) -> str:
    lines = ["Complaint categories (cat) — return the code:"]
    for code, name in tax.codes().items():
        category = tax.by_name[name]
        guidance = f" — {category.guidance}" if category.guidance else ""
        lines.append(f"• {code} {name}{guidance}")
        if category.signals:
            lines.append("    signals: " + "، ".join(category.signals[:14]))
    if tax.taxonomy.edge_cases:
        lines.append("Edge cases:")
        lines.extend(f"• {rule}" for rule in tax.taxonomy.edge_cases)
    return "\n".join(lines)


def examples_lines(examples: list, root_causes: bool, code_of: dict[str, str] | None = None) -> str:
    """Reviewed complaints most similar to this batch — the reviewers' practice, shown not told."""
    if not examples:
        return ""
    lines = ["Reviewed complaints similar to this batch — follow the reviewers' practice where the signals are ambiguous:"]
    for ex in examples:
        label = (code_of or {}).get(ex.category) or ex.category
        line = f"• H: {ex.description} | I: {ex.resolution} → {label}"
        if ex.contact_type:
            line += f" ({ex.contact_type})"
        if root_causes and ex.root_cause:
            line += f" | cause: {ex.root_cause}"
        lines.append(line)
    return "\n".join(lines)


def classifier_system_prompt(tax: CategoryIndex, *, root_causes: bool, entity: str) -> str:
    """The Layer 2 classifier system prompt (Full Report Prompt §0, complaints delta)."""
    other = tax.other or "أخرى"
    other_code = next((c for c, n in tax.codes().items() if n == tax.other), None)
    rc_field = (
        "- cause (the root cause): an Arabic sentence of 6–14 words stating why the customer complained — the "
        "reason, not the story, not the service name — written to the root-cause rules below."
        if root_causes else
        "- subject: 3–8 Arabic words naming what the complaint is about in general terms — the situation, never the "
        "person: no names, places, dates, numbers or case details — so that complaints about the same thing read "
        "alike, e.g. «عدم التواصل بعد تقديم بلاغ جنائي» or «خطأ في منصة طلب زيارة نزيل» or «مخالفة رادار مسجلة بالخطأ»."
    )
    parts = [
        f"You are a case classifier for the customer complaints received by {entity or 'a UAE government entity'}. "
        "Read each case's redacted description (H) and resolution (I) and return the labels below through the "
        "classify_cases tool, one entry per case, under the case's id (c1, c2, …).",
        "",
        "Governing rules (the golden rule):",
        "- Read only the description and the resolution. When they disagree, the resolution decides — classify by what was actually handled.",
        "- Never treat the recorded service tag or the recorded type as truth; they are context only. The recorded "
        "status is a fact about the handling: a complaint rejected because it repeats an earlier one belongs to the "
        "duplicate category whatever its subject.",
        "- type: exactly one of " + " | ".join(CONTACT_TYPES) + ".",
        f"- cat: the code of exactly one complaint category (e.g. C2). «{other}»"
        + (f" ({other_code})" if other_code else "") + " only when the complaint names no service and fits no category; "
        "when torn between two, choose the closer one and lower conf instead.",
        "- reason: at most 5 Arabic words naming the decisive fact in I (or H) — what the entity did or found that settles the labels, "
        "e.g. «رُفضت لسبق تقديم الشكوى» or «أُحيلت إلى جهة الاختصاص». Not the topic: never start with «شكوى عن».",
        rc_field,
        "- conf: 0–1, your certainty in type and cat together.",
        "- Fixed labels given for a case are already settled by a reviewer: repeat them unchanged and fill only the rest.",
        "- A rule-chain suggestion may be wrong; the rules above take precedence over it.",
        "- Return nothing outside the tool call. Never return a number about the population of cases.",
        "",
        _DECISION_TREE,
        "",
        _taxonomy_block(tax),
    ]
    if root_causes:
        parts += ["", ROOT_CAUSE_RULES]
    return "\n".join(p for p in parts if p is not None)


def classifier_tool(tax: CategoryIndex, *, root_causes: bool) -> dict:
    item = {
        "type": "object",
        "properties": {
            "id": {"type": "string", "description": "The case's id in this batch (c1, c2, …)."},
            "type": {"type": "string", "enum": list(CONTACT_TYPES)},
            "cat": {"type": "string", "enum": list(tax.codes())},
            "reason": {"type": "string"},
            "conf": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["id", "type", "cat", "reason", "conf"],
    }
    key = "cause" if root_causes else "subject"
    item["properties"][key] = {"type": "string"}
    item["required"].append(key)
    return {
        "name": "classify_cases",
        "description": "Return one label set per case, in input order.",
        "input_schema": {
            "type": "object",
            "properties": {"cases": {"type": "array", "items": item}},
            "required": ["cases"],
        },
    }


DEEP_REVIEW_INSTRUCTIONS = """\
Deep review — you are the second reviewer («آلي - مراجعة معمّقة»).
These cases were labelled by a first pass that was not confident, or whose labels broke a rule. For each case:
- Re-read H and I in full. The resolution decides when the two disagree.
- Walk the decision tree again for the contact type. Name to yourself the two most likely categories; compare them against the signals, the edge cases and the reviewed examples; then decide.
- Keep a first-pass label only if it is still the best fit after that comparison; otherwise replace it.
- If the case has a root cause, check it against the root-cause rules and rewrite it if it breaks a rule.
- Set confidence honestly for your final labels: below 0.65 only when the text genuinely supports more than one reading.
"""


def root_cause_fix_prompt() -> str:
    return (
        "Some root causes broke the root-cause rules. For each case below, rewrite cause so it obeys "
        "the named rule, keeping every other label exactly as given. Return them through classify_cases."
    )


# ── Umbrella discovery (§0b) ─────────────────────────────────────────────────

UMBRELLA_SYSTEM = """\
You cluster the root causes of a UAE government entity's customer complaints into "umbrellas" — thematic bundles that state the actual motive for complaining.

Inputs: this period's distinct root causes with counts; the tenant's confirmed umbrellas from previous periods (may be empty); the target count range.

Rules:
- Assign each root cause to an existing confirmed umbrella when one fits; propose a new umbrella only for a cluster that fits none.
- An umbrella is a complaint motive (why the customer complained), never a category name or a case type: "No follow-up after a report", "Processing delay", "Platform errors" — not "Traffic services", not "Complaint".
- So an umbrella's name never contains a category name from service_names: a motive cuts across categories.
- Total umbrellas within the target range; previously confirmed umbrellas remain even with zero cases.
- Per umbrella: a concise formal Arabic name (3–6 words), the English equivalent, a one-sentence meaning in Arabic and in English, and new = true when proposed this period.
- Every root cause goes to exactly one umbrella; none left unassigned; never invent a root cause not in the input.
- Root causes are given as ids (rc1, rc2, …): list each umbrella's root-cause ids in its root_causes. An existing umbrella that gets root causes is returned with its id and root_causes only.
- Return the result through the cluster_root_causes tool only. Do not return case counts — the engine computes them from your assignment.
"""


def umbrella_system_prompt() -> str:
    return UMBRELLA_SYSTEM


def umbrella_tool() -> dict:
    return {
        "name": "cluster_root_causes",
        "description": "Umbrellas (existing reused, new flagged), each with the ids of its root causes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "umbrellas": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "ar": {"type": "string", "description": "New umbrellas only."},
                            "en": {"type": "string", "description": "New umbrellas only."},
                            "meaning_ar": {"type": "string", "description": "New umbrellas only."},
                            "meaning_en": {"type": "string", "description": "New umbrellas only."},
                            "new": {"type": "boolean"},
                            # Member ids under each umbrella (≈ 3 tokens a root cause) rather than one
                            # {"root_cause", "umbrella_id"} object per root cause (≈ 15): output is billed
                            # at eight times the input rate, and a quarter has thousands of root causes.
                            "root_causes": {"type": "array", "items": {"type": "string"},
                                            "description": "The ids of the root causes assigned to this umbrella."},
                        },
                        "required": ["id", "new", "root_causes"],
                    },
                },
            },
            "required": ["umbrellas"],
        },
    }


def umbrella_user_message(root_causes: list[tuple[str, str, int]], carried: list[dict],
                          target: tuple[int, int], service_names: list[str] | None = None) -> str:
    payload = {
        "target_range": f"{target[0]}-{target[1]}",
        "service_names": service_names or [],
        "carried_umbrellas": carried,
        "root_causes": [{"id": rid, "text": text, "count": count} for rid, text, count in root_causes],
    }
    return json.dumps(payload, ensure_ascii=False)
