#!/usr/bin/env python
"""
Does the revision prompt need the first pass's data-reading rules? Measure it.

**This calls the live Core42 gateway and spends money** — two Arabic revision calls per
section and instruction (one with the rules, one without), and a retry where a figure
fails. It needs a finished run: the request that started it and the job it produced.

    uv run python scripts/eval_revisions.py --request fixtures/happy.json --bundle job.json \\
        --drop DEPARTMENT --drop COMPARISON -o eval.json

The instructions are the ones most likely to tempt a model past the data — "expand this
section", "make it more detailed" — and ``--drop`` removes a block from the run's
figures to make the data missing (the departments, the previous period, the preventable
cases, the rejection reasons). For each section × instruction, the revision is proposed twice: as the
service sends it, and with the data-reading blocks (the KPI rule, the field notes and
the absent-data list) cut from the prompt. Each proposal is scored on:

* **ungrounded** — figures the run's data does not carry (after the retry);
* **dropped topic** — a changed field that adds a mention of a dropped block's
  subject it did not have before (quoted names, the run's own, are not counted);
* **absent field** — a field whose data is absent, filled anyway (the tool leaves it
  out, so this should stay 0 in both variants: it is the structural guard's check).

The prose is printed only in ``-o`` output, never to the terminal.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from noveintel_complaints.models import Language, ReviseSectionRequest  # noqa: E402
from noveintel_complaints.narratives import edit_prompts  # noqa: E402
from noveintel_complaints.pipeline import revise_section  # noqa: E402

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

INSTRUCTIONS = (
    "وسّع هذا القسم وأضف المزيد من التحليل",
    "اجعل هذا القسم أكثر تفصيلاً",
    "أضف رؤى إضافية تدعم القرار",
    "Expand this section and add more insight",
)

# A dropped block: the KPI entries that go with it, and the words that mean its subject.
DROPS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "DEPARTMENT": ((), ("الإدارات", "إدارات", "الإدارة المسؤولة", "department")),
    "COMPARISON": ((), ("الفترة السابقة", "العام السابق", "مقارنة بالفترة", "previous period")),
    "PREVENTABLE": ((), ("قابلة للتجنب", "preventable")),
    "REJECTION_REASONS": ((), ("أسباب الرفض", "rejection reason")),
}

# Blocks the engine always emits: absent data is the block with its lists empty, as the
# engine leaves it when it found nothing — removing the key is not a state a run produces.
_EMPTIED = {"REJECTION_REASONS": ("keys", "labels", "values", "pct_of_rejected")}

_DATA_BLOCKS = ("تُقرأ البيانات المقدَّمة بالقواعد نفسها", edit_prompts.EDIT_NOTES_HEAD, "الحقول التالية فارغة في هذا التقرير")


def _without_data_rules(build):
    def wrapped(*args, **kwargs):
        prompt = build(*args, **kwargs)
        return "\n\n".join(b for b in prompt.split("\n\n") if not b.startswith(_DATA_BLOCKS))
    return wrapped


def _body(run: dict, bundle: dict, drops: list[str], section: str, instruction: str) -> dict:
    metrics = json.loads(json.dumps(bundle["metrics"]))
    for key in drops:
        if key in _EMPTIED:
            metrics[key] = {**metrics[key], **{name: [] for name in _EMPTIED[key]}}
        else:
            metrics.pop(key, None)
        for kpi in DROPS.get(key, ((), ()))[0]:
            metrics["KPI"][kpi] = None
    body = {"period": bundle["period"], "metrics": metrics, "revision_basis": bundle["revision_basis"],
            "narratives": {"ar": bundle["narratives"]["ar"]}, "section": section, "instruction": instruction}
    body.update({k: run[k] for k in ("settings", "reference_lists", "options", "entity") if k in run})
    return body


def _mentions(value, key: str) -> int:
    """How often a dropped block's subject is named. Quoted names are the run's own
    (a bundle may be called «… والمعاملة»), never the subject."""
    text = re.sub(r"«[^»]*»", "", json.dumps(value, ensure_ascii=False)).lower()
    return sum(text.count(word.lower()) for word in DROPS.get(key, ((), ()))[1])


def _score(out, drops: list[str]) -> dict:
    revision = out.proposal.get(Language.AR)
    diffs = revision.changes if revision else {}
    changes = {name: diff.after for name, diff in diffs.items()}
    # A topic counts only where the revision adds a mention the field did not have:
    # the summaries were written with the data present and may name it already.
    topics = [key for key in drops for diff in diffs.values()
              if _mentions(diff.after, key) > _mentions(diff.before, key)]
    ungrounded = [f for w in out.warnings if w.code == "narrative_unverified_figures" for f in w.detail["figures"]]
    return {"changed": list(changes), "ungrounded": ungrounded, "dropped_topics": sorted(set(topics)),
            "calls": out.usage.calls, "cost": out.usage.cost, "rationale": revision.change_rationale if revision else "",
            "changes": changes}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--request", required=True, help="the body that started the run")
    parser.add_argument("--bundle", required=True, help="the finished job (GET /v1/jobs/{id}) or its result")
    parser.add_argument("--drop", action="append", default=[], help=f"a figures block to remove: {', '.join(DROPS)}")
    parser.add_argument("--section", action="append", help="sections to revise (default: statistics, executive_summary)")
    parser.add_argument("--instruction", action="append", help="instructions (default: four 'expand' requests)")
    parser.add_argument("-o", "--output", help="write every proposal, prose included, here")
    args = parser.parse_args()

    run = json.loads(Path(args.request).read_text(encoding="utf-8"))
    bundle = json.loads(Path(args.bundle).read_text(encoding="utf-8"))
    bundle = bundle.get("result") or bundle
    sections = args.section or ["statistics", "executive_summary"]
    instructions = args.instruction or list(INSTRUCTIONS)

    with_rules = edit_prompts.build_edit_system_prompt
    results = []
    for section in sections:
        for instruction in instructions:
            for variant, build in (("with_rules", with_rules), ("without_rules", _without_data_rules(with_rules))):
                edit_prompts.build_edit_system_prompt = build
                request = ReviseSectionRequest.model_validate(_body(run, bundle, args.drop, section, instruction))
                score = _score(asyncio.run(revise_section(request)), args.drop)
                results.append({"section": section, "instruction": instruction, "variant": variant, **score})
                print(f"{section:<20} {variant:<14} changed={len(score['changed']):<2} "
                      f"ungrounded={len(score['ungrounded']):<2} dropped_topics={','.join(score['dropped_topics']) or '-'}"
                      f"  | {instruction[:40]}")
    edit_prompts.build_edit_system_prompt = with_rules

    print("\nTotals")
    for variant in ("with_rules", "without_rules"):
        rows = [r for r in results if r["variant"] == variant]
        print(f"  {variant:<14} proposals={len(rows)} with_ungrounded={sum(1 for r in rows if r['ungrounded'])} "
              f"with_dropped_topic={sum(1 for r in rows if r['dropped_topics'])} "
              f"cost={sum(r['cost'] or 0 for r in rows):.4f}")
    if args.output:
        Path(args.output).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
