#!/usr/bin/env python
"""
Build the bodies for the two halves of a section revision.

A revise body carries the run back — the bundle's ``period``, ``metrics``,
``narratives`` and ``revision_basis`` and the run's ``settings``, ``reference_lists``,
``options`` and ``entity`` — which is too much to assemble by hand. This does it.

**Step 1, propose.** From the request that started the run and the finished job (or
its bundle):

    uv run python scripts/revise_body.py propose \\
        --request fixtures/happy.json --bundle job.json \\
        --section statistics --instruction "ابدأ بنسبة القنوات الرقمية" -o revise.json

    curl -sS -X POST http://localhost:8000/v1/inquiries/sections/revise \\
        -H "Content-Type: application/json" --data-binary @revise.json > proposal.json

**Step 2, read it**, as a diff:

    uv run python scripts/revise_body.py show --proposal proposal.json

**Step 3, accept and rebuild.** Merge the fields you accept and drop the instruction,
so the service draws the documents and makes no model call:

    uv run python scripts/revise_body.py accept --request revise.json --proposal proposal.json \\
        --accept statistics_intro -o rebuild.json

``--accept`` names fields; ``--accept-all`` takes everything proposed. Nothing is
accepted by default — the flow is split in two because the decision is the caller's.
A field is accepted in every language that proposed it: the English is the
translation of the Arabic change, so the two go together.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from noveintel_inquiries.models import ReportSection, ReviseSectionRequest  # noqa: E402

for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

_BUNDLE_PARTS = ("period", "metrics", "narratives", "revision_basis")
_RUN_INPUTS = ("settings", "reference_lists", "options", "entity")


def _load(path: str) -> dict:
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def _write(body: dict, out: str | None) -> None:
    text = json.dumps(body, ensure_ascii=False, indent=1)
    if out:
        Path(out).write_text(text, encoding="utf-8")
        print(f"Wrote {out}", file=sys.stderr)
    else:
        print(text)


def propose(args: argparse.Namespace) -> None:
    run, bundle = _load(args.request), _load(args.bundle)
    bundle = bundle.get("result") or bundle   # a job record carries the bundle as ``result``
    missing = [k for k in _BUNDLE_PARTS if not bundle.get(k)]
    if missing:
        raise SystemExit(f"The bundle has no {', '.join(missing)} — was it produced by a run of this version?")
    body = {k: bundle[k] for k in _BUNDLE_PARTS} | {k: run[k] for k in _RUN_INPUTS if k in run}
    body.update(section=args.section, instruction=args.instruction)
    ReviseSectionRequest.model_validate(body)   # refused here rather than by the service
    _write(body, args.output)


def show(args: argparse.Namespace) -> None:
    proposal = _load(args.proposal)
    for warning in proposal.get("warnings", []):
        print(f"! {warning['code']}: {warning['message']}")
    for lang, revision in (proposal.get("proposal") or {}).items():
        print(f"\n=== {lang} — {revision['change_rationale']}")
        for name, diff in revision["changes"].items():
            print(f"\n--- {name} ({diff['kind']})\n- {json.dumps(diff['before'], ensure_ascii=False)}\n"
                  f"+ {json.dumps(diff['after'], ensure_ascii=False)}")


def accept(args: argparse.Namespace) -> None:
    body, proposal = _load(args.request), _load(args.proposal)
    wanted = None if args.accept_all else set(args.accept or [])
    if wanted is not None and not wanted:
        raise SystemExit("Name the fields to accept with --accept, or pass --accept-all.")
    taken: list[str] = []
    for lang, revision in (proposal.get("proposal") or {}).items():
        narratives = body["narratives"].get(lang)
        if narratives is None:
            continue
        for name, diff in revision["changes"].items():
            if wanted is not None and name not in wanted:
                continue
            part = "report" if name in narratives["report"] else "sections"
            narratives[part][name] = diff["after"]
            taken.append(f"{lang}:{name}")
    body.pop("instruction", None)
    print(f"Accepted {', '.join(taken) or 'nothing'}.", file=sys.stderr)
    _write(body, args.output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("propose", help="a proposal body from the run's request and its bundle")
    p.add_argument("--request", required=True, help="the body that started the run")
    p.add_argument("--bundle", required=True, help="the finished job (GET /v1/jobs/{id}) or its result")
    p.add_argument("--section", required=True, choices=[s.value for s in ReportSection if s is not ReportSection.COVER])
    p.add_argument("--instruction", required=True)
    p.add_argument("-o", "--output")
    p.set_defaults(func=propose)

    s = sub.add_parser("show", help="a proposal as a diff")
    s.add_argument("--proposal", required=True)
    s.set_defaults(func=show)

    a = sub.add_parser("accept", help="a rebuild body with the accepted fields merged in")
    a.add_argument("--request", required=True, help="the propose body")
    a.add_argument("--proposal", required=True, help="the propose call's answer")
    a.add_argument("--accept", action="append", help="a field to accept (repeatable)")
    a.add_argument("--accept-all", action="store_true")
    a.add_argument("-o", "--output")
    a.set_defaults(func=accept)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
