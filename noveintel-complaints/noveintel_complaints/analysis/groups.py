"""
Topic groups — the unit the qualitative analysis reasons over and the engine counts.

A complaint category is too coarse for the journey (one category holds several
frictions: a report closed without notice, a platform error, a delay), and the
recorded service tag is too often «أخرى» to split it. So inside each category the
complaints are grouped by what they say: each case's text — its root cause with root-cause
extraction, else its redacted description — is embedded, and a case joins the most similar group
leader of its category when at least ``topic_similarity`` alike, else leads a new
group. The analysis model sees each group's size, its contact-type mix, a few redacted
samples and, with root-cause extraction, its most frequent root causes; it assigns whole groups to the
items it names (a friction, a notification opportunity) and the engine sums the group
sizes — so every count in the journey and the transformation plan is a sum of labels,
and the model never emits a number (counts come from their source).

Only recurring topics are sent: groups of two or more alike complaints, the largest
first, at most ``MAX_GROUPS``. A complaint that resembles no other belongs to no group,
so it is never counted into a friction or a notification — pooling the leftovers into
"other topics" groups was tried and rejected: the model assigned a pooled group whole,
and one friction swallowed unrelated complaints (156 of 241 on the reference 2025
export, against the delivered 46). On a small export with too few recurring topics the
single complaints are sent too.

If the embedding call fails, the groups fall back to category × recorded service.
"""
from __future__ import annotations

import logging
import random
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from ..core42 import embeddings
from ..engine.parse import Case

__all__ = ["CaseGroup", "build_groups", "group_payload", "unit_text"]

logger = logging.getLogger(__name__)

SAMPLES_PER_GROUP = 4
SUBJECTS_PER_GROUP = 6
MAX_GROUPS = 60
MIN_RECURRING_GROUPS = 12
_CLIP = 240
_UNIT_CHARS = 300


@dataclass
class CaseGroup:
    id: str
    category: str
    cases: list[Case] = field(default_factory=list)
    service: str | None = None

    @property
    def size(self) -> int:
        return len(self.cases)

    def case_ids(self, limit: int | None = None) -> list[str]:
        ids = [c.case_id for c in self.cases]
        return ids[:limit] if limit else ids


def unit_text(case: Case) -> str:
    """What a complaint is grouped on: its root cause (with root-cause extraction), else the subject the classifier
    wrote in general words, else its redacted description."""
    text = (case.root_cause or case.subject or (case.description or "")[:_UNIT_CHARS]
            or (case.resolution_text or "")[:_UNIT_CHARS])
    return " ".join(text.replace("ـ", "").split())


def _leaders(vectors: np.ndarray, order: list[int], threshold: float) -> list[list[int]]:
    """Leader grouping in the given order: join the most similar leader, else lead."""
    groups: list[list[int]] = []
    leaders: list[np.ndarray] = []
    for i in order:
        if leaders:
            sims = np.stack(leaders) @ vectors[i]
            best = int(np.argmax(sims))
            if sims[best] >= threshold:
                groups[best].append(i)
                continue
        leaders.append(vectors[i])
        groups.append([i])
    return groups


def _by_service(cases: list[Case]) -> list[tuple[str, str | None, list[Case]]]:
    buckets: dict[tuple[str, str], list[Case]] = {}
    for case in cases:
        buckets.setdefault((case.category, case.crm_service or "—"), []).append(case)
    return [(k[0], k[1], v) for k, v in buckets.items()]


def _by_topic(cases: list[Case], threshold: float) -> list[tuple[str, str | None, list[Case]]]:
    texts = [unit_text(c) or c.category for c in cases]
    vectors = embeddings.embed_texts(texts, stage="topics")
    out: list[tuple[str, str | None, list[Case]]] = []
    by_category: dict[str, list[int]] = {}
    for i, case in enumerate(cases):
        by_category.setdefault(case.category, []).append(i)
    for category, members in by_category.items():
        # Longer texts lead: they carry more of the topic than a one-line complaint.
        order = sorted(members, key=lambda i: (-len(texts[i]), cases[i].case_id))
        for group in _leaders(vectors, order, threshold):
            out.append((category, None, [cases[i] for i in group]))
    return out


def build_groups(cases: list[Case], *, threshold: float = 0.70, embed: bool = True) -> list[CaseGroup]:
    """Topic groups over the in-scope categorised cases, largest first: the recurring
    ones (two or more cases), at most ``MAX_GROUPS``. Each grouped case's ``topic`` is
    set to its group id."""
    labelled = [c for c in cases if c.category]
    raw: list[tuple[str, str | None, list[Case]]] = []
    if embed and labelled:
        try:
            raw = _by_topic(labelled, threshold)
        except Exception as exc:  # the grouping is never a reason to fail the analysis
            logger.warning("Topic grouping by embeddings failed (%s); grouping by service.", exc)
    if not raw:
        raw = _by_service(labelled)
    raw.sort(key=lambda g: (-len(g[2]), g[0], g[2][0].case_id))
    recurring = [g for g in raw if len(g[2]) >= 2]
    chosen = (recurring if len(recurring) >= MIN_RECURRING_GROUPS else raw)[:MAX_GROUPS]
    groups = [CaseGroup(id=f"g{n}", category=cat, service=svc, cases=members)
              for n, (cat, svc, members) in enumerate(chosen, 1)]
    for group in groups:
        for case in group.cases:
            case.topic = group.id
    return groups


def _clip(text: str) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= _CLIP else text[:_CLIP] + "…"


def group_payload(group: CaseGroup, *, seed: int = 7, samples: int = SAMPLES_PER_GROUP) -> dict:
    """What the analysis model sees of one group. Redacted text only."""
    rng = random.Random(f"{seed}:{group.id}")
    with_text = [c for c in group.cases if c.description or c.resolution_text]
    picked = sorted(rng.sample(with_text, min(samples, len(with_text))), key=lambda c: c.case_id)
    payload = {
        "group_id": group.id,
        "category": group.category,
        "cases": group.size,
        "contact_types": dict(Counter(c.contact_type for c in group.cases if c.contact_type).most_common()),
        "recorded_services": [s for s, _ in Counter(c.crm_service for c in group.cases if c.crm_service).most_common(3)],
        "samples": [
            {"case_id": c.case_id, "description": _clip(c.description), "resolution": _clip(c.resolution_text)}
            for c in picked
        ],
    }
    subjects = Counter(c.subject for c in group.cases if c.subject)
    if subjects:
        payload["subjects"] = [text for text, _ in subjects.most_common(SUBJECTS_PER_GROUP)]
    roots = Counter(c.root_cause for c in group.cases if c.root_cause)
    if roots:
        payload["top_root_causes"] = [rc for rc, _ in roots.most_common(5)]
    return payload
