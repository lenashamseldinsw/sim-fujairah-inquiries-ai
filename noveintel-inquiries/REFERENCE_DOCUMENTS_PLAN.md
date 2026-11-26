# Tenant reference documents in the analysis sections: potential plan

> **Status: potential plan, still being revised.** This is not an agreed design and
> nothing in it is implemented. It depends on the BO's answers to the questions below
> and on the back-end team agreeing how the services reach the context library (open
> item 10 in doc-extraction-poc's back-end handoff). Expect it to change.

Covers both services: `noveintel-inquiries` and `noveintel-complaints`.
Source: the BO's *Tenant Reference Documents & Section Mapping — All Domains* v2.0
(2026-11-24), Inquiries and Complaints rows only. This plan does not cover the
hand-over to Domain 02.

## Scope

- **Implemented sections only.** Documents are mapped only to the sections already
  built from the sample output. Where the BO document names sections we have not
  built (the classification map, the digital-transformation plan in Inquiries, etc.),
  those rows are ignored and not implemented.
- **No citations for now.** Documents inform the prose; the report does not quote or
  name them, except in the methodology listing.
- **Same input, same text.** Every run with the same document version and the same
  taxonomy gets exactly the same excerpts for a given section.
- **Use doc-extraction-poc's features** (chunks cut at headings, `get_text`,
  `get_table`, `get_facts`, `search` with rerank, document versions, review screens)
  instead of building parallel ones here.
- **No prompt caching assumed.**

## What we proposed to the BO

The email to the BO (2026-11-25), in summary:

| Doc | Proposal |
|---|---|
| TD01 Guidebook | Change: not a source of FAQ answers; not used for Complaints category focus |
| TD02 FAQ catalogue | Keep |
| TD03 Classification handbook | Change: versioned rule text built once per document version, not the whole document in every classifier batch |
| TD04 Complaints handbook | Change: source of the TA02 / TA03 values only; no S3.3 quotes, no S9 targets |
| TD05 Root-cause codebook | Change: a reference list that feeds the umbrellas |
| TD07 Notification templates | Keep |
| TD08 Channels inventory | Change: removed from S3.2 (channels) |
| TD09 Previous reports | Change: external studies only; our own earlier runs come from run history; removed from the executive summary |
| TD10 Strategy | Change: roadmap only, as a list of objectives |
| TD11 Org structure | Change: folded into TA05 |
| TD12 Terminology | Change: folded into the vocabulary list, checked by code |
| TD06 Customer charter | Drop for now |
| TD14 Policies | Drop for now |
| TD15 SOPs | Defer |
| Executive summaries | No context documents |

**Open questions to the BO:**

1. TD05: when a tenant supplies a root-cause codebook, does it replace umbrella
   discovery or only seed it?
2. Status lookups: match + threshold with "status unknown" for TD07 and the Complaints
   FAQ published / not published status. For Inquiries Section 04 we proposed keeping
   the model judge, because similarity measures topic, not whether an entry answers the
   question.
3. TD09: where does "in progress" come from? A report shows what was recommended, not
   its status.
4. Agreement with the changes above.

## Example documents we have

Local copies only. They are not in this repository and must not be committed.

| Doc | Example |
|---|---|
| TD01 Guidebook | Fujairah customer services guidebook (PDF); an extracted JSON is in `fixtures/fujairah_guidebook.json` |
| TD02 FAQ catalogue | ADPF FAQ workbook (`FAQs` sheet, 142 entries) |
| TD03 Classification handbook | ADPF Contact Type Classification Criteria Q4 2025 (.docx); the classification codebook, already built into the `adpf_codebook_v1` preset |
| TD04 Complaints handbook | Fujairah Police Complaints Management Methodology v4.0 (2026) |
| TD04, Inquiries equivalent | TAMM process & KPIs (.docx), already built into the TAMM registry |
| TD05 Root-cause codebook | ADPF root-cause codebook (handoff `ROOT_CAUSE_CODEBOOK.md`) |
| TD09 Previous reports | ADPF Inquiries Q2 2026 delivered report; Fujairah Complaints 2025 and Q1 2026 delivered reports |

No examples: TD07, TD08, TD10, TD11, TD12.

The delivered reports were produced outside this platform, so they are not in run
history. For a tenant's first period, the document is the only source of earlier
recommendations.

## How it works

- **Nothing is searched during a run.** Two things arrive on the request:
  - **Reference lists built from documents:** produced once per document version in
    doc-extraction-poc and checked by a reviewer.
  - **Pinned excerpts:** chosen once per (document version, key) and stored.
- **Re-selection happens only when the document version or the taxonomy changes.** The
  rerank is a model step, but its result is stored, so it never varies between runs.
- **A document never creates a number** (BO rule 2), and nothing is cited for now, so
  the figure checker needs no change: a number that appears only in an excerpt fails
  it, which is correct.

## Steps

### 1. Contract and methodology listing (both services; no BO dependency)

- `reference_documents` on the request: document type (TD id), doc id, version, title,
  date, language and `applies_to_sections` (an admin may narrow the sections, never
  widen them; BO rule 9.4).
- `reference_excerpts` on the request:
  `{doc_type, key, chunks: [{chunk_id, heading_path, page, text}]}`; the key is a
  taxonomy item such as a main service.
- Each reference list built from a document (`faq_catalogue`, `umbrellas`, rule text,
  vocabulary, the new lists below) records the document it came from.
- The methodology appendix lists every document supplied with name, version and date;
  "supplied, not used" for type "Other"; "no tenant documents supplied" when there are
  none.
- `sections.py` gets a `documents` field (TD types) on each implemented section.
  Excerpts follow `prune_context`, so a hidden section sends none.
- Every excerpt goes through `engine.redact`; chunks flagged `instruction_like` are
  dropped; the rest enters the prompt as quoted data.
- One rule in `narratives/rules.py`: documents are background only, never a source of
  figures, and never named in the prose.
- `docs/schema.md` and `docs/api.md` updated in both services, in the same commit.

### 2. Selection and reference-list building in doc-extraction-poc (alongside steps 1 and 3)

- A stored link table: (tenant, doc, version, key type, key) → ordered chunk ids, with
  score and the version of the selection logic. Built with `search` using a fixed query
  template per key and a threshold; shown in its admin view for review. This answers
  the BO's §10 question 3 (section tags per chunk).
- Exports that produce the services' reference lists:
  - TD02 workbook → `faq_catalogue`, via `get_table`;
  - TD01 → per-service guidebook entries (replacing the hand-built guidebook JSON shape);
  - TD09 → a `prior_recommendations` list (title, date, source).
- Check its accepted file types (.docx, .xlsx) and size ceiling first: TD01 can run to
  200 pages.
- Until the BE agreement on how the platform passes these, each service gets a
  `scripts/` helper that calls the extraction API and writes request bodies
  (git-ignored), like `make_fixtures.py`.

### 3. TD01 excerpts in the narrative

- Inquiries Section 02 (service focus): one excerpt per focus main service, capped at
  about 800 tokens each, sent to narrative call B.
- Digital gaps (optional, Complaints): the gap reference comes from TD01 entries in
  doc-extraction-poc.
- Test with the Fujairah guidebook. The prose is reviewed by hand; no figures change.

### 4. TD03 rule text in the classifier (both services, measured)

- A versioned rule-text block, built once and reviewed: contact-type definitions,
  indicator words, and sub-class definitions in taxonomy `guidance`.
- It replaces the ADPF decision tree written into `classification/prompts.py`, which
  stays as the platform default when TD03 is missing.
- Test with the ADPF criteria .docx. Measure on the 500 reviewed Q2 cases (accuracy,
  cost, deep-review share) before adopting.
- Optional, only if that measurement shows a gain: the relevant TD03 section in the
  deep review.

### 5. Status lookups (match + threshold, "status unknown" below)

- One shared helper: embeds both sides in the run with `core42/embeddings.py`, fixed
  threshold, ties broken by id.
- Used for:
  - the Complaints FAQ status (published / not published);
  - TD07 notifications (exists / partial / new; synthetic fixture, since we have no
    example);
  - TD09 prior recommendations (roadmap initiatives marked previously recommended or
    new).
- Inquiries Section 04 keeps its model judge (pending BO question 2).
- Calibrate the threshold on `noveintel-ingest/scripts/adpf_faq_queries.json` (customer
  phrasings and unanswerable queries).
- The history snapshot gains the run's initiatives, so from a tenant's second period
  on, continuity comes from history, not a document.

### Waiting on the BO or on example documents

- TD05 (BO question 1): "seed" works today through `reference_lists.umbrellas` and only
  needs building from the codebook; "replace" is a new assignment-only mode.
- TD09 "in progress" (BO question 3): needs a tenant input.
- TD10 objectives list and TD11 additions to TA05: small, but nothing to test against
  until a tenant supplies them.

## Order

1. Steps 1 and 3: a visible result on the Fujairah guidebook with no BO dependency.
2. Step 4: the only change with a measurable effect on accuracy and cost, so it goes
   behind its measurement.
3. Step 5: reusable matching for three lookups.

Step 2 runs alongside steps 1 and 3, since they need its exports.
