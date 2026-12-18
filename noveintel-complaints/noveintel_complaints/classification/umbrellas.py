"""
Umbrella discovery — the run-level Layer 2 step (Full Report Prompt §0b, BO ruling
2026-09-22).

Umbrellas are not a platform taxonomy. After every in-scope case has a root cause,
this step groups the run's distinct root causes into umbrellas — contact motives,
named in Arabic and English — reusing the tenant's carried-forward set first and
proposing new ones only for what fits none. The platform stores the run's set and sends
it back next period as ``reference_lists.umbrellas``; there is nothing for an admin to
enter (BO, 2026-12-18). A carried umbrella with no cases this period is kept
at zero, never dropped, so comparisons hold.

A quarter can have thousands of distinct root causes (the Inquiries Q2 master: 5,766), so they
are sent in chunks, most frequent first, each chunk seeing every umbrella defined so
far. If the run ends above the target range, one merge call folds the *new* umbrellas
together; carried ones are never merged away.

Counts are the engine's: the model assigns root causes by id and never returns a
number about the population (hard rule 10).
"""
from __future__ import annotations

import json
import logging
from collections import Counter
from typing import Callable

from ..core42 import CHAT_MODEL, LIGHT_MODEL, Core42Client, tool_input
from ..engine.compute import Umbrella
from ..engine.parse import Case
from ..engine.text import clean_label, fold_text
from .labels import UmbrellaRegistry
from .prompts import umbrella_system_prompt, umbrella_tool, umbrella_user_message

__all__ = ["discover_umbrellas", "UmbrellaDiscovery", "pending_counts", "UNASSIGNED_ID"]

logger = logging.getLogger(__name__)

# Root causes per call. 700 was measured and rejected (2026-10-29, the BO's Q2 causes):
# half the calls, ≈ 0.5 min saved, but Rand with 350-chunk runs 0.63 against their 0.74
# with each other, and up to 71% of cases in one umbrella.
CHUNK = 350
UNASSIGNED_ID = "unassigned"

_MERGE_TOOL = {
    "name": "merge_umbrellas",
    "description": "Fold the new umbrellas into fewer, keeping every carried one.",
    "input_schema": {
        "type": "object",
        "properties": {
            "mapping": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"from_id": {"type": "string"}, "to_id": {"type": "string"}},
                    "required": ["from_id", "to_id"],
                },
            }
        },
        "required": ["mapping"],
    },
}


def _call(client: Core42Client, model: str, user: str) -> dict:
    message = client.messages.create(
        model=model,
        max_tokens=12000,
        system=umbrella_system_prompt(),
        tools=[umbrella_tool()],
        tool_choice={"type": "any"},
        stage="umbrella_discovery",
        messages=[{"role": "user", "content": user}],
    )
    return tool_input(message) or {}


def pending_counts(cases: list[Case], copies: Counter | None = None) -> Counter:
    """Root cause → cases, for the cases still to bundle; causes a frozen case already bundled are left out.

    ``copies``: case id → duplicates that will copy its labels but carry no root cause yet.
    """
    known = _known(cases)
    counts: Counter = Counter()
    for c in cases:
        if c.root_cause and not c.bundle and fold_text(c.root_cause) not in known:
            counts[clean_label(c.root_cause)] += 1 + (copies or {}).get(c.case_id, 0)
    return counts


def _known(cases: list[Case]) -> dict[str, str]:
    """A root cause already bundled on a frozen case keeps that umbrella."""
    known: dict[str, str] = {}
    for c in cases:
        if c.root_cause and c.bundle:
            known.setdefault(fold_text(c.root_cause), c.bundle)
    return known


class UmbrellaDiscovery:
    """One run's umbrella grouping, in two calls so it can start before the deep review.

    ``file`` sends root causes to the model in chunks, one after another so each sees
    every umbrella defined before it: the first on the reasoning tier, which defines and
    names the umbrellas, the rest on the light tier. ``finish`` files whatever root
    causes the cases carry that were never sent (the deep review rewrites some), puts
    what is still unplaced in the unassigned bucket, merges if over the target and
    writes each case's bundle. The pipeline calls ``file`` on the first pass's root
    causes while the deep review runs; ``discover_umbrellas`` calls both back to back.

    Chunks side by side were measured and rejected (2026-10-28, the BO's 5,766 Q2 root
    causes, 13 runs): about 3 minutes faster, but they cannot see each other's new
    umbrellas, so they force-fit into the first chunk's set — Rand with serial runs
    0.732 against serial's 0.778 with itself, and up to 69% of cases in one umbrella.
    Filing the deep-reviewed causes late held (0.771).
    """

    def __init__(self, registry: UmbrellaRegistry, target: tuple[int, int], *,
                 client: Core42Client | None = None, progress: Callable[[int, int], None] | None = None,
                 service_names: list[str] | None = None) -> None:
        self.registry, self.target, self.service_names = registry, target, service_names
        self.client = client or Core42Client()
        self.progress = progress
        self.assignment: dict[str, str] = {}
        self.counts: Counter = Counter()
        self.warnings: list[str] = []

    def file(self, counts: Counter) -> None:
        """Assign these root causes (most frequent first) to umbrellas."""
        for rc, n in counts.items():
            self.counts[rc] = max(self.counts[rc], n)
        distinct = [rc for rc, _ in counts.most_common() if rc not in self.assignment]
        chunks = [distinct[i:i + CHUNK] for i in range(0, len(distinct), CHUNK)]
        # The reasoning tier names the umbrellas once, on the most frequent causes; a
        # later top-up only files causes under the umbrellas that exist by then.
        defining = not any(u.new for u in self.registry.umbrellas)
        for index, chunk in enumerate(chunks):
            self._file_chunk(chunk, defines=defining and index == 0)
            if self.progress:
                self.progress(index + 1, len(chunks))

    def _file_chunk(self, chunk: list[str], defines: bool) -> None:
        remaining = chunk
        # Up to three passes: listing member ids is cheap but a model can leave some out,
        # so what is missing is sent again (only the missing ids) before anything falls
        # into the unassigned bucket.
        for attempt in range(3):
            if not remaining:
                break
            ids = {f"rc{n + 1}": rc for n, rc in enumerate(remaining)}
            carried = [
                {"id": u.id, "ar": u.name_ar, "en": u.name_en, "meaning": u.meaning_ar or u.meaning_en}
                for u in self.registry.umbrellas if u.id != UNASSIGNED_ID
            ]
            user = umbrella_user_message(
                [(rid, rc, self.counts[rc]) for rid, rc in ids.items()], carried, self.target, self.service_names
            )
            try:
                # The first chunk defines and names the umbrellas (reasoning tier); later chunks
                # mostly file root causes under them (light tier — measured to hold).
                result = _call(self.client, CHAT_MODEL if defines and attempt == 0 else LIGHT_MODEL, user)
            except Exception as exc:
                logger.warning("Umbrella discovery chunk of %d failed: %s", len(chunk), exc)
                result = {}
            id_map = _absorb_umbrellas(result.get("umbrellas") or [], self.registry)
            rows = [(rid, item.get("id")) for item in result.get("umbrellas") or [] for rid in item.get("root_causes") or []]
            rows += [(r.get("root_cause"), r.get("umbrella_id")) for r in result.get("assignment") or []]  # older shape
            for rid, given in rows:
                rc = ids.get(str(rid or "").strip())
                uid = id_map.get(str(given or "").strip())
                if rc and uid and rc not in self.assignment:
                    self.assignment[rc] = uid
            remaining = [rc for rc in remaining if rc not in self.assignment]

    def finish(self, cases: list[Case]) -> list[str]:
        """File the root causes not sent yet, then bundle every case. Returns warnings."""
        pending = [c for c in cases if c.root_cause and not c.bundle]
        if not pending:
            return self.warnings
        known = _known(cases)
        counts = pending_counts(cases)
        self.counts = counts
        self.file(Counter({rc: n for rc, n in counts.items() if rc not in self.assignment}))

        leftover = [rc for rc in counts if rc not in self.assignment]
        if leftover:
            fallback = self.registry.get(UNASSIGNED_ID)
            if fallback is None:
                fallback = Umbrella(
                    id=UNASSIGNED_ID, name_ar="أسباب غير مسندة إلى حزمة", name_en="Root causes not assigned to an umbrella",
                    meaning_ar="أسباب لم يتمكن خطوة التجميع من إسنادها؛ تحتاج إلى مراجعة مسؤول المجال.",
                    meaning_en="Causes the clustering step could not place; they need the Domain Admin's review.",
                    new=True,
                )
                self.registry.umbrellas.append(fallback)
            for rc in leftover:
                self.assignment[rc] = UNASSIGNED_ID
            self.warnings.append(f"{len(leftover)} root cause(s) could not be assigned to an umbrella.")

        _merge_if_over(self.registry, self.assignment, counts, self.target, self.client, self.warnings)

        for c in pending:
            key = fold_text(c.root_cause)
            c.bundle = known.get(key) or self.assignment.get(clean_label(c.root_cause))
        return self.warnings


def discover_umbrellas(
    cases: list[Case],
    registry: UmbrellaRegistry,
    target: tuple[int, int],
    *,
    client: Core42Client | None = None,
    progress: Callable[[int, int], None] | None = None,
    service_names: list[str] | None = None,
) -> list[str]:
    """Assign every unbundled case with a root cause to an umbrella. Returns warnings."""
    discovery = UmbrellaDiscovery(registry, target, client=client, progress=progress, service_names=service_names)
    discovery.file(pending_counts(cases))
    return discovery.finish(cases)


def _absorb_umbrellas(proposed: list[dict], registry: UmbrellaRegistry) -> dict[str, str]:
    """Register the model's umbrellas; map the ids it used to registry ids."""
    id_map: dict[str, str] = {u.id: u.id for u in registry.umbrellas}
    for item in proposed:
        given = str(item.get("id", "")).strip()
        if given in id_map:
            existing = registry.get(id_map[given])
            if existing and not existing.name_en and item.get("en"):
                existing.name_en = clean_label(item["en"])
            continue
        name = clean_label(item.get("ar"))
        if not name:
            continue
        uid = registry.id_for(name, new=True)
        umbrella = registry.get(uid)
        if umbrella and umbrella.new:
            umbrella.name_en = umbrella.name_en or clean_label(item.get("en"))
            umbrella.meaning_ar = umbrella.meaning_ar or clean_label(item.get("meaning_ar") or item.get("meaning"))
            umbrella.meaning_en = umbrella.meaning_en or clean_label(item.get("meaning_en"))
        id_map[given] = uid
    return id_map


def _merge_if_over(registry, assignment, counts, target, client, warnings) -> None:
    live = [u for u in registry.umbrellas if u.id != UNASSIGNED_ID]
    if len(live) <= target[1]:
        return
    sizes = Counter()
    for rc, uid in assignment.items():
        sizes[uid] += counts.get(rc, 0)
    payload = {
        "target_range": f"{target[0]}-{target[1]}",
        "instruction": "Fold umbrellas with new=true into others so the total is within the target range. "
                       "Carried umbrellas (new=false) must map to themselves.",
        "umbrellas": [
            {"id": u.id, "ar": u.name_ar, "en": u.name_en, "meaning": u.meaning_ar, "new": u.new, "size_rank": rank + 1}
            for rank, u in enumerate(sorted(live, key=lambda u: -sizes.get(u.id, 0)))
        ],
    }
    try:
        message = client.messages.create(
            model=CHAT_MODEL, max_tokens=4000, system=umbrella_system_prompt(),
            tools=[_MERGE_TOOL], tool_choice={"type": "any"}, stage="umbrella_discovery",
            messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        )
        mapping = (tool_input(message) or {}).get("mapping") or []
    except Exception as exc:
        warnings.append(f"Umbrella merge failed ({exc}); {len(live)} umbrellas kept.")
        return
    valid = {u.id for u in registry.umbrellas}
    remap = {}
    for row in mapping:
        src, dst = str(row.get("from_id", "")), str(row.get("to_id", ""))
        source = registry.get(src)
        if source and source.new and dst in valid and dst != src:
            remap[src] = dst
    for rc, uid in list(assignment.items()):
        while uid in remap:
            uid = remap[uid]
        assignment[rc] = uid
    registry.umbrellas[:] = [u for u in registry.umbrellas if u.id not in remap]
