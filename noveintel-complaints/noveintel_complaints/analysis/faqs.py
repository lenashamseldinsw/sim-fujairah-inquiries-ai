"""
FAQ detection for the transformation plan (O17, S6.1) — the questions customers' complaints
raise, never their answers.

The BO ruling (C-18): six FAQs ranked by volume, questions only; a tenant FAQ catalogue
is an optional upload — with it each FAQ is marked published / not published, without
it that column is omitted. One pass over the in-scope complaints, in three steps:

1. **Group** (embeddings). Each complaint's question is its root cause (X8), else its
   redacted description. Identical texts are one unit; units are embedded and grouped
   greedily — largest first, each unit joining the group whose leader it is most
   similar to, if at least ``faq_group_similarity``, else leading a new one.
2. **Judge and phrase** (model). For the largest groups the model writes the
   customer's question; with a catalogue it also reads each group beside its nearest
   published entries (shortlisted by embedding) and says published / not published.
3. **Merge** (model). One call over the largest groups marks those asking the same
   question in different words, which a single threshold cannot always tell apart.

The model never states a count. The cases behind each priority FAQ carry its id
(``faq_id``, R5) and, with a catalogue, its verdict (``faq_status``), so a FAQ's
frequency is the number of cases carrying its id.
"""
from __future__ import annotations

import json
import logging
from collections import Counter
from concurrent.futures import as_completed
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from ..core42 import CHAT_MODEL, Core42Client, embeddings, tool_input
from ..core42.tokens import ScopedThreadPoolExecutor
from ..engine.compute import in_scope
from ..engine.parse import Case
from ..engine.text import clean_label, fold_text
from ..models.reference import FaqEntry, Guidebook
from ..models.settings import TenantSettings
from .prompts import FAQ_JUDGE_TOOL, FAQ_MERGE_TOOL, analysis_system_prompt

__all__ = ["FaqResult", "detect_faqs", "faq_entries", "group_units", "unit_text"]

logger = logging.getLogger(__name__)

_DESCRIPTION_CHARS = 240  # of a redacted description, when there is no root cause
_PHRASINGS = 3            # a group's most frequent phrasings shown to the model
_CANDIDATES = 4           # catalogue entries shortlisted per group
_ANSWER_CHARS = 220       # of each entry's answer: enough to judge by, too little to copy
# Groups per judging call. 60 was measured and rejected (2026-10-29, run C's Q2 cases):
# ≈ 0.6 min saved, but it called more groups covered (9.8–10.4% against 5.8–8.2% at 30) —
# the headline FAQ_COVERAGE moves with it.
_BATCH = 30
_MERGE_POOL = 3           # × priority_faqs: the largest groups the merge pass compares


@dataclass
class FaqResult:
    """What FAQ detection hands the pipeline. The labels are on the cases."""

    priority: list[dict[str, Any]] = field(default_factory=list)  # VALIDATED_FAQS
    population: int = 0
    entries: list[dict[str, Any]] = field(default_factory=list)   # indexed by Case.faq_match
    groups: int = 0
    judged: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass
class _Group:
    id: str
    units: list[int]
    cases: list[Case]
    vector: np.ndarray
    status: str | None = None
    faq_ids: list[int] = field(default_factory=list)
    question_ar: str = ""
    question_en: str = ""

    @property
    def size(self) -> int:
        return len(self.cases)


# ── Inputs ────────────────────────────────────────────────────────────────────


def unit_text(case: Case) -> str:
    """The text a case's question is grouped on: its root cause (X8), else its subject,
    else its redacted description."""
    text = case.root_cause or case.subject or (case.description or "")[:_DESCRIPTION_CHARS]
    return " ".join(text.replace("ـ", "").split())


def faq_entries(catalogue: list[FaqEntry] | None, guidebook: Guidebook | None = None) -> list[dict[str, Any]]:
    """The published FAQs a group is judged against: the tenant's catalogue (C-18). The
    guidebook is the gap analysis's reference, not the catalogue."""
    return [
        {"question_ar": e.question_ar, "question_en": e.question_en or "", "answer": e.answer_ar or e.answer_en or "",
         "category": e.category, "source": "catalogue"}
        for e in catalogue or [] if e.question_ar
    ]


# ── 1 · Grouping ──────────────────────────────────────────────────────────────


def group_units(vectors: np.ndarray, threshold: float) -> list[list[int]]:
    """Leader grouping, in the order given (largest unit first): a unit joins its most
    similar leader when that is at least ``threshold``, else leads a new group.
    Deterministic for a given order."""
    leaders = np.zeros_like(vectors)
    groups: list[list[int]] = []
    for i, vector in enumerate(vectors):
        if groups:
            sims = leaders[:len(groups)] @ vector
            best = int(np.argmax(sims))
            if sims[best] >= threshold:
                groups[best].append(i)
                continue
        leaders[len(groups)] = vector
        groups.append([i])
    return groups


def _groups(cases: list[Case], threshold: float) -> tuple[list[_Group], list[str]]:
    by_text: dict[str, list[Case]] = {}
    for case in cases:
        text = unit_text(case)
        if text:
            by_text.setdefault(text, []).append(case)
    texts = sorted(by_text, key=lambda t: (-len(by_text[t]), fold_text(t), t))
    if not texts:
        return [], []
    vectors = embeddings.embed_texts(texts, query=True)
    sizes = np.array([len(by_text[t]) for t in texts], dtype=np.float32)
    groups = []
    for n, members in enumerate(group_units(vectors, threshold), 1):
        centroid = (vectors[members] * sizes[members, None]).sum(axis=0)
        groups.append(_Group(
            id=f"g{n}", units=members, cases=[c for i in members for c in by_text[texts[i]]],
            vector=centroid / (np.linalg.norm(centroid) or 1.0),
        ))
    return groups, texts


# ── 3 · Judging ───────────────────────────────────────────────────────────────


def _phrasings(group: _Group, texts: list[str]) -> list[str]:
    return [texts[i] for i in group.units[:_PHRASINGS]]


def _dominant(values: list[Any]) -> Any:
    counted = Counter(v for v in values if v)
    return counted.most_common(1)[0][0] if counted else None


def _tool_call(client: Core42Client, system: str, payload: dict, tool: dict, max_tokens: int) -> dict:
    message = client.messages.create(
        model=CHAT_MODEL, max_tokens=max_tokens, system=system, tools=[tool], tool_choice={"type": "any"},
        stage="faqs", messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
    )
    return tool_input(message) or {}


def _judge_batch(client, system: str, batch: list[_Group], write: set[str], shortlist: dict[str, list[int]],
                 entries: list[dict], texts: list[str]) -> None:
    shown = sorted({i for g in batch for i in shortlist.get(g.id, [])})
    payload = {
        "catalogue": [
            {"faq_id": f"F{i}", "question": entries[i]["question_ar"],
             "answer": " ".join(entries[i]["answer"].split())[:_ANSWER_CHARS], "source": entries[i]["source"]}
            for i in shown
        ],
        "groups": [
            {"group_id": g.id, "phrasings": _phrasings(g, texts),
             "category": _dominant([c.category for c in g.cases]),
             "candidates": [f"F{i}" for i in shortlist.get(g.id, [])], "write_question": g.id in write}
            for g in batch
        ],
    }
    result = _tool_call(client, system, payload, FAQ_JUDGE_TOOL, 6000)
    by_id = {g.id: g for g in batch}
    for item in result.get("groups") or []:
        group = by_id.get(str(item.get("group_id", "")).strip())
        if group is None:
            continue
        allowed = shortlist.get(group.id, [])
        cited = []
        for ref in item.get("faq_ids") or []:
            ref = str(ref).strip().lstrip("Ff")
            if ref.isdigit() and int(ref) in allowed and int(ref) not in cited:
                cited.append(int(ref))
        status = item.get("status") if item.get("status") in ("published", "not_published") else "not_published"
        if status == "published" and not cited:
            status = "not_published"  # a verdict must name the entry behind it
        group.status, group.faq_ids = status, cited if status == "published" else []
        if group.id in write:
            group.question_ar = _question(item.get("question_ar"))
            group.question_en = _question(item.get("question_en"))


def _question(value: Any) -> str:
    """A model-written question, trimmed: no trailing full stop after its question mark."""
    text = clean_label(value)
    while text[-2:] in ("?.", "؟.", "?؟"):
        text = text[:-1]
    return text


def _judge(client, groups: list[_Group], write: set[str], entries: list[dict], texts: list[str],
           entity: str, vocabulary, warnings: list[str]) -> None:
    has_catalogue = bool(entries)
    shortlist: dict[str, list[int]] = {}
    if has_catalogue:
        entry_vectors = embeddings.embed_texts(
            [f"{e['question_ar']} {' '.join(e['answer'].split())[:300]}" for e in entries])
        for g in groups:
            sims = entry_vectors @ g.vector
            shortlist[g.id] = [int(i) for i in np.argsort(-sims)[:_CANDIDATES]]
    task = (
        "Task: each group gathers customer complaints that raise one question, in the customers' own words "
        "(redacted). For each group, judge from its candidate catalogue entries only whether the entity has "
        "already published an FAQ that answers it: published or not_published, citing the entries by faq_id. "
        "Read the answers. Judge the question, not the topic: an entry about the same service that answers a "
        "different question, or one written for another customer type or condition, does not answer it — "
        "not_published; when in doubt, not_published. Where write_question is true, write the general question "
        "every customer in this situation needs answered — no names, places, dates, amounts or personal "
        "circumstances — one line, a question only, never its answer."
        if has_catalogue else
        "Task: each group gathers customer complaints that raise one question, in the customers' own words "
        "(redacted). There is no FAQ catalogue: mark every group not_published with no faq_ids. Where "
        "write_question is true, write the general question every customer in this situation needs answered "
        "— about the procedure, the channel, the status or the next step, not about one customer's case: no "
        "names, places, dates, amounts or personal circumstances — e.g. «كيف أتابع بلاغاً قدمته سابقاً في مركز "
        "الشرطة؟». One line, a question only, never its answer."
    )
    system = analysis_system_prompt(entity, task, vocabulary)
    order = sorted(groups, key=lambda g: (str(_dominant([c.category for c in g.cases]) or ""), -g.size, g.id))
    batches = [order[i:i + _BATCH] for i in range(0, len(order), _BATCH)]
    with ScopedThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(_judge_batch, client, system, b, write, shortlist, entries, texts): b for b in batches}
        failed = 0
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                failed += len(futures[future])
                logger.warning("FAQ judging failed for a batch: %s", exc)
    if failed:
        warnings.append(f"FAQ judging failed for {failed} question group(s); they are listed as not published.")


# ── 4 · Merging ───────────────────────────────────────────────────────────────


def _merge(client, pool: list[_Group], texts: list[str], entity: str, vocabulary) -> list[list[_Group]]:
    """The pool's groups, those asking the same question merged (union-find on the ids)."""
    parent = {g.id: g.id for g in pool}

    def root(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    if len(pool) > 1:
        system = analysis_system_prompt(
            entity,
            "Task: these question groups were formed by wording similarity. List the groups that raise the same "
            "customer question in different words, so they are counted once. Different services, steps, customer "
            "types or conditions are different questions; when in doubt, leave groups apart.",
            vocabulary,
        )
        payload = {"groups": [{"group_id": g.id, "question": g.question_ar, "phrasings": _phrasings(g, texts)} for g in pool]}
        result = _tool_call(client, system, payload, FAQ_MERGE_TOOL, 3000)
        for item in result.get("same_question") or []:
            ids = [str(x).strip() for x in (item.get("group_ids") if isinstance(item, dict) else item) or []]
            ids = [x for x in ids if x in parent]
            for other in ids[1:]:
                parent[root(other)] = root(ids[0])
    merged: dict[str, list[_Group]] = {}
    for g in pool:
        merged.setdefault(root(g.id), []).append(g)
    return list(merged.values())


# ── The priority list and the labels ──────────────────────────────────────────


def _status(group: _Group, entries: list[dict]) -> str | None:
    """published · not_published with a catalogue; None (column omitted) without one."""
    if not entries:
        return None
    return "published" if group.status == "published" else "not_published"


def _priority(merged: list[list[_Group]], entries: list[dict], settings: TenantSettings) -> list[dict]:
    items = []
    for members in merged:
        members = sorted(members, key=lambda g: (-g.size, g.id))
        lead = members[0]
        cases = [c for g in members for c in g.cases]
        if len(cases) < settings.faq_min_cases:
            continue
        rc = Counter(unit_text(c) for c in cases)
        published = next((g for g in members if g.status == "published"), None)
        items.append({
            "members": members,
            "question_ar": lead.question_ar or next((g.question_ar for g in members if g.question_ar), "") or rc.most_common(1)[0][0],
            "question_en": lead.question_en or next((g.question_en for g in members if g.question_en), ""),
            "frequency": len(cases),
            "published": _status(published or lead, entries),
            "matched_faqs": [entries[i]["question_ar"] for i in (published or lead).faq_ids[:3]],
            "category": _dominant([c.category for c in cases]),
            "bundle": _dominant([c.bundle for c in cases]),
            "evidence_case_ids": sorted(c.case_id for c in cases),
        })
    items.sort(key=lambda q: (-q["frequency"], q["evidence_case_ids"][0]))
    items = items[:settings.priority_faqs]
    for n, item in enumerate(items, 1):
        item["id"] = f"Q{n}"
        for g in item.pop("members"):
            for case in g.cases:
                case.faq_id = item["id"]
                if entries:
                    case.faq_status = item["published"]
                    case.faq_match = g.faq_ids[0] if g.faq_ids else None
    return items


def detect_faqs(
    cases: list[Case],
    *,
    settings: TenantSettings,
    catalogue: list[FaqEntry] | None,
    entity: str,
    vocabulary: dict[str, dict[str, str]],
    client: Core42Client | None = None,
    progress: Callable[[float, str, str], None] | None = None,
) -> FaqResult:
    result = FaqResult()
    for case in cases:
        case.faq_id = case.faq_status = case.faq_match = None
    population = [c for c in cases if in_scope(c) and c.category]
    result.population = len(population)
    result.entries = entries = faq_entries(catalogue)
    if not population:
        return result
    if progress:
        progress(0.6, "اكتشاف الأسئلة الشائعة", "Stage 3: FAQ detection")
    client = client or Core42Client()

    groups, texts = _groups(population, settings.faq_group_similarity)
    result.groups = len(groups)
    ranked = sorted(groups, key=lambda g: (-g.size, g.id))
    pool = [g for g in ranked if g.size >= settings.faq_min_cases][:_MERGE_POOL * settings.priority_faqs]
    write = {g.id for g in pool}
    result.judged = len(pool)
    _judge(client, pool, write, entries, texts, entity, vocabulary, result.warnings)

    try:
        merged = _merge(client, pool, texts, entity, vocabulary)
    except Exception as exc:
        result.warnings.append(f"FAQ question merging failed: {type(exc).__name__}; groups are listed unmerged.")
        logger.warning("FAQ merging failed: %s", exc)
        merged = [[g] for g in pool]
    result.priority = _priority(merged, entries, settings)
    return result
