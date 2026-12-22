"""
Layer 3, the other direction — revising narrative that already exists.

One Arabic call, handed a tool built for the section being edited. That tool is the
enforcement: it carries the section's own fields and the summary fields a knock-on
edit may touch (``sections.revision_scope``), less the fields whose data is absent, and
nothing else — so a revision of Section 01 cannot return Section 03 prose, not because
the prompt forbids it but because there is nowhere to put it.

Every field is nullable and required: an untouched field comes back as an explicit
``null``, meaning "unchanged", and a revision is expected to be mostly nulls. What
comes back is held to the first pass's checklist (``writer.postprocess_part``) —
conditional fields emptied, lists cleaned, fixed terms, initiative counts from their
reference — and its figures and banned words to the same one corrective retry.

Nothing here applies a revision: the caller reviews the diff and decides, so this
module can only propose a change, never make one. The English is a translation of the
revised Arabic (``writer.translate_part``), done by the pipeline.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from pydantic import TypeAdapter, ValidationError

from .. import sections
from ..core42 import CHAT_MODEL, Core42Client, tool_input
from .terms import banned_in
from .writer import _EMPTY, _inline_refs, _retry_note, _words, check_combined, check_figures, postprocess_part

__all__ = ["REVISE_TOOL", "Revision", "revise_arabic", "revision_tool", "scope_fields"]

logger = logging.getLogger(__name__)

REVISE_TOOL = "revise_report_section"


@dataclass
class Revision:
    """One Arabic revision, checked: the fields changed (cleaned), and what is left."""

    changes: dict[str, Any] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    rationale: str = ""
    rationale_en: str = ""
    unverified: list[str] = field(default_factory=list)
    combined: list[str] = field(default_factory=list)
    banned: dict[str, list[str]] = field(default_factory=dict)
    unusable: dict[str, str] = field(default_factory=dict)

    def issues(self) -> tuple[int, int]:
        return len(self.unverified) + len(self.combined), _words(self.banned)


def revision_tool(fields: dict[str, list[str]]) -> dict:
    """The structured-output tool for one revision: each field in scope, nullable."""
    properties: dict[str, Any] = {}
    for part, names in fields.items():
        schema = _inline_refs(_EMPTY[part].model_json_schema())
        for name in names:
            properties[name] = {"anyOf": [schema["properties"][name], {"type": "null"}]}
    every = [name for names in fields.values() for name in names]
    properties["changed_fields"] = {
        "type": "array", "items": {"type": "string", "enum": every},
        "description": "Exactly the fields revised. Empty when nothing was changed.",
    }
    properties["change_rationale"] = {
        "type": "string",
        "description": "In Arabic: one or two sentences on any field changed beyond the target section and why, "
                       "and any part of the request declined, with the correct fact from the data.",
    }
    properties["change_rationale_en"] = {"type": "string", "description": "The same explanation, in English."}
    return {
        "name": REVISE_TOOL,
        "description": "Return the revision: each field you changed in full, null for every field left unchanged.",
        "input_schema": {"type": "object", "properties": properties, "required": list(properties)},
    }


def revise_arabic(
    *,
    system: str,
    content: str,
    fields: dict[str, list[str]],
    current: dict[str, dict[str, Any]],
    context: dict[str, Any],
    sources: list[dict[str, Any]],
    hidden: dict[str, set[str]],
    client: Core42Client | None = None,
) -> Revision:
    """Ask for the revision, check it, and send it back once if a figure or a word fails.

    ``current`` is the Arabic narrative as sent, per part. A retry replaces the first
    answer only when it has fewer problems (figures first, then banned words) and still
    changes something when the first did. Raises when the model gives no answer at all.
    """
    client = client or Core42Client()
    tool = revision_tool(fields)
    source_map = {s["id"]: s for s in sources}

    def ask(note: str | None) -> Revision:
        message = client.messages.create(
            model=CHAT_MODEL, max_tokens=14000, system=system, tools=[tool], tool_choice={"type": "any"},
            stage="revision", messages=[{"role": "user", "content": f"{note}\n\n{content}" if note else content}],
        )
        answer = tool_input(message)
        if answer is None:
            raise ValueError("The revision model returned no structured output.")
        return _settle(answer, fields, current, context, source_map, hidden)

    first = ask(None)
    logger.info("Revision: %d field(s) changed%s.", len(first.changes),
                f"; unusable {sorted(first.unusable)}" if first.unusable else "")
    if not any(first.issues()):
        return first
    logger.info("Revision: figures not in the context: %s; combined: %s; banned words: %s",
                first.unverified, first.combined, first.banned)
    draft = {**first.changes, "changed_fields": first.order, "change_rationale": first.rationale}
    try:
        retry = ask(_retry_note("ar", first.unverified, draft, first.banned, first.combined))
    except Exception as exc:   # the first answer stands, with its warnings
        logger.warning("Revision retry failed: %s", exc)
        return first
    if first.changes and not retry.changes:
        return first
    return retry if retry.issues() < first.issues() else first


def _settle(answer: dict, fields: dict[str, list[str]], current: dict[str, dict[str, Any]], context: dict,
            sources: dict[str, dict], hidden: dict[str, set[str]]) -> Revision:
    """The model's answer as a checked patch.

    ``changed_fields`` is trusted for inclusion only: a field named but returned null
    is dropped, and a field returned without being named is not applied — both fail
    towards leaving the report alone. Each value is checked against its field's shape
    and cleaned by the first pass's checklist, on the part as it would read with the
    change applied; a value that comes out as it went in is no change.
    """
    part_of = {name: part for part, names in fields.items() for name in names}
    revision = Revision(rationale=str(answer.get("change_rationale") or "").strip(),
                        rationale_en=str(answer.get("change_rationale_en") or "").strip())
    named = [str(x) for x in answer.get("changed_fields") or [] if str(x) in part_of]
    for name in dict.fromkeys(named):
        value = answer.get(name)
        if value is None:
            continue
        part = part_of[name]
        shape = TypeAdapter(_EMPTY[part].model_fields[name].annotation)
        try:
            value = shape.dump_python(shape.validate_python(value), mode="json")
        except ValidationError:
            revision.unusable[name] = "The revised value does not have the field's shape."
            continue
        merged = json.loads(json.dumps(current[part], ensure_ascii=False, default=str))
        merged[name] = value
        cleaned, _, _ = postprocess_part(part, merged, context, "ar", sources, hidden.get(part))
        after = cleaned[name]
        if after == current[part].get(name):
            continue
        revision.changes[name] = after
        revision.order.append(name)
    revision.unverified = check_figures(revision.changes, context)
    revision.combined = check_combined(revision.changes, context)
    revision.banned = banned_in(revision.changes)
    return revision


def scope_fields(direct: list[str], pool: list[str], absent: dict[str, set[str]]) -> dict[str, list[str]]:
    """Per part, the fields the revision's tool carries: in scope, with their data present."""
    out: dict[str, list[str]] = {}
    for name in dict.fromkeys(direct + pool):
        part = sections.part_of(name)
        if name not in absent.get(part, set()):
            out.setdefault(part, []).append(name)
    return out
