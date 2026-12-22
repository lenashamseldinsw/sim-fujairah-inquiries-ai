"""
A fake Core42 gateway: every model call answered locally, by tool name.

Installed by patching ``Core42Client`` so the whole pipeline runs end to end with no
network — the wiring, the counting, the documents and the post-processing are what is
under test, not the model's prose. Answers are deterministic and deliberately simple:
a label set per case (a complaint, or an inquiry when the text says ``misrouted``), one
umbrella, one friction over the first two groups, one notification on the third, every
FAQ group published as its first candidate entry. Embeddings are character-trigram hashes: offline,
deterministic, and similar for similar wording.

Markers in a case description steer the classifier: ``review-me`` gives a first-pass
confidence below the review threshold (so the deep review runs); ``still-low`` keeps it low through the
deep review too. A narrative payload carrying ``arabic`` is the translation call; it is
answered with English that keeps every figure of the Arabic.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from noveintel_complaints.models.narratives import ComplaintsReportNarratives, SectionNarratives


@dataclass
class _Block:
    input: dict
    type: str = "tool_use"
    name: str = ""
    id: str = "t1"


@dataclass
class _Message:
    content: list
    stop_reason: str = "tool_use"
    model: str = "fake"


@dataclass
class FakeGateway:
    """Records calls; answers each tool deterministically."""

    calls: list[str] = field(default_factory=list)
    fail_tools: set[str] = field(default_factory=set)
    narrative_figure: str | None = None  # a figure to plant in the prose, for the fidelity check
    banned_word: str | None = None  # a banned word to plant in the Arabic prose, for the publish gate
    banned_stays: bool = False      # whether it survives the corrective retry
    faq_payloads: list[dict] = field(default_factory=list)  # what FAQ judging was shown
    revision_answer: Any = None   # (fields, data, system, user) -> the revision tool's answer
    revision_prompts: list[tuple[str, str]] = field(default_factory=list)  # (system, user) per revision call

    def create(self, *, model=None, messages=None, max_tokens=None, system=None, tools=None,
               tool_choice=None, stage=None, **_: Any) -> _Message:
        from noveintel_complaints.core42 import tokens

        tool = tools[0]
        name = tool["name"]
        self.calls.append(name)
        tokens.track("fake-model", 100, 50, stage or "test")
        if name in self.fail_tools:
            raise RuntimeError(f"fake failure in {name}")
        user = messages[-1]["content"]
        answer = getattr(self, f"_{name}")(user, tool, system or "")
        return _Message(content=[_Block(input=answer, name=name)])

    # ── classification ──
    def _classify_cases(self, user: str, tool: dict, system: str) -> dict:
        schema = tool["input_schema"]["properties"]["cases"]["items"]["properties"]
        codes = schema["cat"]["enum"]
        blocks = user.split("\n\n---\n\n")
        out = []
        for block in blocks:
            match = re.search(r"^id: (\S+)", block, re.M)
            if not match:
                continue
            fixed = dict(re.findall(r"(\w+)=([^;\n]+)", block.split("fixed labels (keep unchanged):")[1].split("\n")[0])) \
                if "fixed labels" in block else {}
            kind = "inquiry" if "misrouted" in block else ("suggestion" if "أقترح" in block else "complaint")
            item = {
                "id": match.group(1),
                "type": fixed.get("type", kind),
                "cat": fixed.get("cat") if fixed.get("cat") in codes else (codes[1] if "مخالفة" in block else codes[0]),
                "reason": "رُفضت لسبق تقديمها" if "مكرر" in block else "أُحيلت للمختص",
                "conf": self._confidence(block, system),
            }
            if "subject" in schema:
                item["subject"] = ("اعتراض على مخالفة مرورية مسجلة بالخطأ" if "مخالفة" in block
                                   else "تأخر الرد على بلاغ سابق دون إشعار" if "بلاغ" in block
                                   else "تأخر إصدار شهادة دون توضيح السبب")
            if "cause" in schema:
                item["cause"] = (
                    "متابعة" if "short-cause" in block and "FIX:" not in block
                    else "تأخر الرد على بلاغ سابق دون إشعار المتعامل بحالته"
                )
            out.append(item)
        return {"cases": out}

    @staticmethod
    def _confidence(block: str, system: str) -> float:
        if "Deep review" in system:
            return 0.6 if "still-low" in block else 0.92
        return 0.62 if ("review-me" in block or "still-low" in block) else 0.88

    def _cluster_root_causes(self, user: str, tool: dict, system: str) -> dict:
        data = json.loads(user)
        carried = data.get("carried_umbrellas") or []
        if carried:
            target = carried[0]["id"]
            umbrellas = []
        else:
            target = "n1"
            umbrellas = [{"id": "n1", "ar": "غياب المتابعة بعد البلاغ", "en": "No follow-up after a report",
                          "meaning_ar": "لم يُبلَّغ المتعامل بما جرى", "meaning_en": "The customer was not told what happened", "new": True}]
        members = [rc["id"] for rc in data["root_causes"]]
        if umbrellas:
            umbrellas[0]["root_causes"] = members
        else:
            umbrellas = [{"id": target, "new": False, "root_causes": members}]
        return {"umbrellas": umbrellas}

    def _merge_umbrellas(self, user: str, tool: dict, system: str) -> dict:
        return {"mapping": []}

    # ── analysis ──
    def _map_journey(self, user: str, tool: dict, system: str) -> dict:
        groups = [g["group_id"] for g in json.loads(user)["groups"]]
        return {
            "frictions": [{"name_ar": "غياب المتابعة الاستباقية بعد تقديم بلاغ سابق",
                           "name_en": "No proactive follow-up after a prior report",
                           "root_cause_category": "no_proactive_notification",
                           "remedy_ar": "تفعيل إشعار آلي بحالة البلاغ", "remedy_en": "Send an automatic report-status notice",
                           "group_ids": groups[:2]}],
            "notification_opportunities": [{"type_ar": "إشعار تحديث حالة البلاغ", "type_en": "Report status update notice",
                                            "trigger_ar": "تغير حالة البلاغ", "trigger_en": "The report status changes",
                                            "message_ar": "تم تحديث حالة بلاغكم", "message_en": "Your report status was updated",
                                            "channel_ar": "رسالة نصية", "channel_en": "SMS",
                                            "impact_ar": "خفض الشكاوى المتكررة", "impact_en": "Fewer repeated complaints",
                                            "group_ids": groups[2:3] or groups[:1]}],
        }

    def _judge_faq_groups(self, user: str, tool: dict, system: str) -> dict:
        self.faq_payloads.append(json.loads(user))
        return {"groups": [
            {"group_id": g["group_id"], "status": "published" if g["candidates"] else "not_published",
             "faq_ids": g["candidates"][:1],
             "question_ar": "كيف أتابع بلاغاً قدمته سابقاً؟" if g["write_question"] else "",
             "question_en": "How do I follow up a report I filed earlier?" if g["write_question"] else ""}
            for g in json.loads(user)["groups"]
        ]}

    def _merge_faq_questions(self, user: str, tool: dict, system: str) -> dict:
        return {"same_question": []}

    def _assess_guidebook(self, user: str, tool: dict, system: str) -> dict:
        frictions = json.loads(user)["frictions"]
        return {"gaps": [{"friction_id": f["friction_id"], "topic_ar": "متابعة البلاغات", "topic_en": "Following up reports",
                          "guidebook_status": "Missing", "guidebook_excerpt": "", "gap_type": "true_gap",
                          "recommendation_ar": "إضافة قسم متابعة الحالة إلى الدليل",
                          "recommendation_en": "Add a case-tracking section to the guide"}
                         for f in frictions]}

    def _banned(self, user: str) -> str | None:
        """The planted banned word, unless this is the retry that asked to reword it."""
        if not self.banned_word:
            return None
        if "كلمات ممنوعة" in user and not self.banned_stays:
            return None
        return self.banned_word

    # ── narratives ──
    def _translate_labels(self, user: str, tool: dict, system: str) -> dict:
        # No digit the Arabic lacks: the service rejects such a translation, as it should.
        return {"labels": [{"id": x["id"], "en": "EN " + "".join(chr(97 + int(d)) if d.isdigit() else d for d in x["id"])}
                           for x in json.loads(user)]}

    def _write_report_narratives(self, user: str, tool: dict, system: str) -> dict:
        ctx = _payload(user)
        if "arabic" in ctx:
            return _translate(ctx["arabic"], ctx.get("glossary") or {})
        total = ctx["KPI"]["total_cases"]
        figure = self.narrative_figure or str(total)
        verb = self._banned(user)
        para = f"جرى تحليل {figure} شكوى و{verb or 'شكّلت'} القنوات الرقمية النسبة الأكبر من التقديم."
        sources = ctx.get("INITIATIVE_SOURCES") or [{"id": "none", "cases": 0}]
        data = {name: para for name in ComplaintsReportNarratives.model_fields}
        data.update({
            "category_focus_narratives": [], "bundle_narratives": [],
            "key_findings": ["- نتيجة أولى", "• نتيجة ثانية"],
            "recommendations": ["توصية"], "event_narratives": [], "friction_points": ["نقطة"],
            "initiatives": [{"title": "مبادرة", "horizon": "immediate", "bundle_ref": sources[0]["id"],
                             "addresses_cases": 999999, "description": para, "expected_impact": "خفض الشكاوى",
                             "effort": "low"},
                            {"title": "بلا مرجع", "horizon": "short", "bundle_ref": "nope", "addresses_cases": 1,
                             "description": para, "expected_impact": "—", "effort": "medium"}],
            "transformation_axes": [{"axis": "accuracy", "items": ["1. تصحيح البيانات"]},
                                    {"axis": "intelligence", "items": ["مصنّف نصي"]},
                                    {"axis": "accuracy", "items": ["مكرر"]},
                                    {"axis": "bogus", "items": ["x"]}],
            "kpi_summary": ["خفض الحجم", "جودة المعالجة", "القابل للتجنب", "زائد"],
            "top_category_short": "فئة شكاوى طويلة الاسم جداً للتجربة",
        })
        if ctx.get("BUNDLE"):
            data["bundle_narratives"] = [{"bundle": ctx["BUNDLE"]["labels"][0], "narrative": para}]
            data["category_focus_narratives"] = [
                {"category": f["category"], "overview": para, "why_this_category": para, "bundle_narrative": para}
                for f in ctx.get("CATEGORY_FOCUS", [])
            ]
        return data

    # ── section revision ──
    def _revise_report_section(self, user: str, tool: dict, system: str) -> dict:
        """Revise the first text field in scope, quoting the KPI total — or answer with
        ``revision_answer(fields, data, system, user)`` when a test sets one."""
        self.revision_prompts.append((system, user))
        fields = [k for k in tool["input_schema"]["properties"]
                  if k not in ("changed_fields", "change_rationale", "change_rationale_en")]
        data = json.loads(user[user.index("# البيانات الإحصائية"):].split("\n", 2)[1])   # one line of JSON
        if self.revision_answer is not None:
            answer = self.revision_answer(fields, data, system, user)
        else:
            target = next(f for f in fields if tool["input_schema"]["properties"][f]["anyOf"][0].get("type") == "string")
            answer = {target: f"فقرة معدَّلة تذكر {data['KPI']['total_cases']} حالة.", "changed_fields": [target],
                      "change_rationale": "عُدِّل الحقل المطلوب.", "change_rationale_en": "The requested field was revised."}
        return {**{f: None for f in fields}, "changed_fields": [], "change_rationale": "", **answer}

    def _write_section_narratives(self, user: str, tool: dict, system: str) -> dict:
        ctx = _payload(user)
        if "arabic" in ctx:
            return _translate(ctx["arabic"], ctx.get("glossary") or {})
        sources = ctx.get("INITIATIVE_SOURCES") or [{"id": "none"}]
        data = {name: "نص" for name in SectionNarratives.model_fields}
        data["ai_use_cases"] = [{"title": "مصنّف نصي", "function": "يعيد تصنيف «أخرى»", "source_ref": sources[0]["id"],
                                 "effort": "low", "impact_cases": 5}]
        return data


# Keys whose values are references or enums, never prose: a translation keeps them.
_KEEP = {"horizon", "bundle_ref", "source_ref", "effort", "axis", "addresses_cases", "impact_cases", "bundle", "category"}


def _payload(user: str) -> dict:
    """The JSON a narrative call carries — after any retry note."""
    return json.loads(user.rsplit("\n\n", 1)[-1])


def _translate(node: Any, glossary: dict[str, str], key: str = "") -> Any:
    """A stand-in English rendering that keeps every figure of the Arabic."""
    if isinstance(node, dict):
        return {k: (v if k in _KEEP else _translate(v, glossary, k)) for k, v in node.items()}
    if isinstance(node, list):
        return [_translate(x, glossary, key) for x in node]
    if isinstance(node, str) and node:
        if node in glossary:
            return glossary[node]
        figures = re.findall(r"\d+(?:\.\d+)?%?", node)
        return ("English text " + " ".join(figures)).strip()
    return node


def fake_embed(texts, *, query: bool = False, stage: str = "faqs"):
    """Character-trigram feature hashing — a stand-in for the embeddings endpoint."""
    import hashlib

    import numpy as np

    from noveintel_complaints.core42 import tokens

    out = np.zeros((len(texts), 256), dtype=np.float32)
    for row, text in enumerate(texts):
        folded = " ".join(str(text).split())
        for i in range(max(1, len(folded) - 2)):
            h = int.from_bytes(hashlib.blake2b(folded[i:i + 3].encode(), digest_size=8).digest(), "little")
            out[row, h % 256] += 1.0
    if len(texts):
        tokens.track("fake-embedding", sum(len(t) for t in texts) // 4, 0, stage)
    norms = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.where(norms == 0, 1, norms)


def install(monkeypatch, gateway: FakeGateway | None = None) -> FakeGateway:
    """Route every Core42 call in the package to ``gateway``; embeddings to ``fake_embed``."""
    from noveintel_complaints.core42 import embeddings as embeddings_module
    from noveintel_complaints.core42 import messages as messages_module

    monkeypatch.setattr(embeddings_module, "embed_texts", fake_embed)

    gateway = gateway or FakeGateway()

    class _FakeMessages:
        def create(self, **kwargs):
            return gateway.create(**kwargs)

    def _init(self, api_key=None, model=None):
        self.api_key = "fake"
        self.model = "fake"
        self.messages = _FakeMessages()

    monkeypatch.setattr(messages_module.Core42Client, "__init__", _init)
    return gateway
