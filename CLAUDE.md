# Development Guide — NoveIntelligence services (`noveintel` branch)

This branch holds the two NoveIntelligence analytics services and one supporting
library, and nothing else:

```
noveintel-inquiries/    Domain 03 — Customer Inquiries Analytics   (prefix NOVEINQ_)
noveintel-complaints/   Domain 02 — Complaints Analytics           (prefix NOVECOMP_)  — a fork of the inquiries service
noveintel-ingest/       Document ingestion: Excel → pgvector        (prefix NOVEINGEST_)
```

The two services are self-contained, independently deployable FastAPI services (Azure
Functions or on-prem); `noveintel-ingest` is a library and CLI. The Streamlit application they were ported from (`demo/`, `real/`) lives on
the `main` and `real` branches and is **not** on this branch; this branch is not merged
back. Do not reintroduce it, and do not make either service import from outside its
own folder.

## 📋 Documentation Policy

**⚠️ DO NOT CREATE NEW .MD FILES.** The complete allowance is:

- **CLAUDE.md** (this file) — how the repository works and how to edit it;
- **README.md** (root) — what is here and where to start;
- **MEMORY.md** — the auto-memory index;
- per service, exactly four: `README.md`, `docs/api.md`, `docs/schema.md`,
  `docs/deployment.md`. A caller integrating the API needs them next to the code;
- `noveintel-ingest/README.md` — the library has no API, so one document.

Anything else belongs in one of those.

---

## Inquiries service (`noveintel-inquiries/`) — the BO handoff, implemented

Built from the Business Owner's *Inquiries Analytics — AI-Team Handoff* (spec v1.2):
Prerequisites v1.2, the Domain Definition Sheet, the Data Mapping (Inquiries Tool) v2,
the Full Report Prompt, the classification and root-cause codebooks, the TAMM process
and KPI document, and the Platformisation Requirements R1–R12 from the Fujairah Pulse
Field Atlas. Fujairah Pulse is the reference build; ADPF is the second configuration.

### Three layers (Prerequisites §0)

| Layer | Package | Rule |
|---|---|---|
| 1 Parser + engine | `engine/` (`parse`, `compute`, `frameworks`, `taxonomy`, `redact`, `wording`, `localize`) | Computes **every** number, on frozen labels. Pure; builds on `models/`, never on `api/`. |
| 2 Classifier | `classification/` (`rules`, `model`, `rootcause`, `umbrellas`, `classify`) | Creates labels — never a number about the population. |
| 3 Narrative writer | `narratives/` (`prompts`, `rules`, `context`, `writer`) | Writes prose only, from the engine's numbers. |

`analysis/` names the qualitative items S4–S6 table (frictions, notification
opportunities, guidebook gaps); the model assigns whole **case groups** to each
item and the engine sums them, so no count comes from a model (R6). `analysis/faqs.py`
is Section 04's FAQ detection — see the invariant below. `report/` places
everything into the report's sections (`assemble`), renders Word (`word`) and the companion workbook
(`workbook`). `pipeline.py` wires it and owns failure classification.

### Invariants worth knowing before editing

- **One denominator (R2).** `S` is the in-scope set after artefact rows, duplicates and
  the X4 scope; the parse log accounts for everything outside it. Cover total = Σ S3.2
  table = Σ per-type workbook sheets — `tests/test_pipeline.py` pins it.
- **Frozen labels are never overwritten.** A record's `label_*` fields come from an
  earlier run, stored by the platform; the classifier fills only what is missing.
- **Provenance is set by the pipeline**, never by the model: `auto` «آلي - موثوق»
  (keyword rules, or copied from an identical or near-identical case —
  `near_duplicate_similarity`, 0.95, embeddings on description + resolution; reviewers had
  labelled such Q2 pairs alike 95% of the time), `llm` «نموذج», `auto_corrected`
  «آلي - مُصحّح», `deep_review` «آلي - مراجعة معمّقة» (a labelled master's «يدوي - مُراجع» is still read as the
  deep review, never printed). **There is no human review queue** —
  «آلي - مراجعة معمّقة» is the deep AI review (`DEEP_MODEL` tier with `reasoning_effort` —
  gpt-5.1 does not reason unless asked; effort `low` by default — batches of 10, more examples)
  that cases below X6 or still breaking a codebook rule get. Whatever is still below
  X6 after it is flagged `low_confidence` and counted with its best labels.
  Thresholds are settings (X5/X6), never constants (R11).
- **Identity never leaves ingest (R3).** Sensitive columns redact their own row's text
  and are dropped; free text is redacted before any model call and in every artefact.
  `tests/test_pipeline.py::test_no_identity_in_any_artefact` plants an identity and
  searches every artefact.
- **Every prompt that writes report text carries `narratives/rules.py`**, the Full
  Report Prompt's style and hard rules. Change wording there, once — a prompt that
  restates a rule differently is how two prompts start contradicting each other.
- **The narrative pre-flight checklist is code** (`narratives/writer.py`): figures
  checked against the context with one corrective retry (a retry never replaces a more
  complete draft; banned words go to the same retry and are never replaced —
  `narratives/terms.py`, the 24 Nov 2026 list, matched by stem; a survivor is
  `narrative_banned_term`, a publish gate), fixed terms applied, lists cleaned,
  conditional fields emptied, initiative counts taken from their reference.
- **Required inputs are decided in one place**, `models/requests.py::
  missing_required_fields`: columns U1–U3 + U9 (what classification cannot run
  without — Lena, 2026-12-23; U4 was required before), and in `reference_lists` X2 (the
  deadline registry), X3, X4 and the taxonomy. The route and the library path both refuse
  with "The following input field(s) were missing or unmapped: …".
- **One `reference_lists` object, no `settings`** (Lena, 2026-12-23, both services):
  `ReferenceLists` extends `TenantSettings`, so the context fields (X1–X11 here) sit beside
  the taxonomy and the lists; `_Run.settings` and `_Run.refs` are that one object, and the
  engine still takes it as `TenantSettings`. A `settings` key is refused with a 422 naming
  `reference_lists` (`requests.settings_moved`, on a run and on a revision).
- **The deadline registry is complaints' shape** (`SlaClass`, required here, 2026-12-23):
  a case's class is the one listing its severity, else the one class listing none (every
  other case). It replaced the single `timeliness_target_working_days`; the printed target
  and the framework indicators measured from timestamps read it, a working day being the
  calendar's working hours as before. `kpi_target_pct` is carried, not printed yet.
- **Every other column is optional — CDA's method** (`engine/gaps.py`). The key is the
  column: in no record → *not supplied*, blank in every record → *empty*. A table whose
  every column (`TABLE_DEPENDENCIES`) is missing has a gap in `metrics.DATA_GAPS`; the
  assembler prints a fixed note (`labels.gap_note`) in place of its table, paragraph and
  chart; the field that describes it (`Section.gap_fields`) joins the hidden fields, so
  it is neither asked for nor revisable; the writer gets `OMITTED_TOPICS` and its rule
  only when something is missing (a full-column run's prompts are byte-identical). A
  section whose every table (`SECTION_TABLES`, core ones included) has one kind of gap
  prints as one note. Not a column (transactions, satisfaction) → `METRIC_GAPS` as before.
- **The comparison is CDA's shape**: `comparison` (a previous `snapshot`, pre-aggregated)
  + `options.comparison_basis` (no default; X12 left the context fields). `history` and
  a `comparison_basis` in the reference lists are refused with a 422 naming the replacement. The engine
  computes `COMPARISON.changes` (`compute.comparison_changes`: `{current, baseline,
  change, change_pct}`, only what both periods measured); they ride on
  `sections.executive_summary.changes` and in `previous_period.changes` to the writer,
  whose extra comparison rule is added only with a baseline. Basis without baseline →
  note + `comparison_baseline_missing`.
- **`outputs` replaces `charts`** (CDA's outputs layer, `models/outputs.py`,
  `report/outputs.py`): every `OutputKey` always present, absent ones with a reason;
  a chart is `outputs[key].chart`, its key the chart's. Charts come from a second Arabic
  assembly of every producible section (`_Run.outputs`, `keep_gaps=True` so a missing
  value is null), so `options.sections` never changes `outputs`; the stored report JSON
  and Word documents are untouched by it. A new chart in an enabled section needs an
  `OutputKey` and its `SECTION_OUTPUTS` entry.
- **The narrative is written once, in Arabic.** There is no English writing prompt:
  `writer.translate_narratives` translates the finished Arabic (two calls, one per
  part) in the background while the Arabic documents are built, with a glossary of the
  English names the report already prints. Fixed headings and taxonomy names are never
  sent for translation; AI-generated labels (root causes, umbrella names) go through
  `narratives/translate.py` — AI labels only, never a recorded value.
- **English names per table** (platform ruling of 2026-11-24; Lena, 2026-12-18, replacing
  Domain 01's whole-report rule — both services). The engine never translates or
  transliterates a tenant name: `engine/localize.Localizer.name` returns `None` in English
  unless the taxonomy's `name_en`, the platform vocabulary, the run's AI-label
  translations, `entity.catalogue` (`models/catalogue.TenantCatalogue`, CDA's shape) or the
  value's own English gives one. A table or chart printing such a name is withheld from
  the English report with a note (`report/assemble`: `table`/`chart` take `names` by
  family); the narrative fields that describe its block (`Section.blocks` in
  `sections.py`) are not translated; inside free prose the translator sees a stand-in
  (`localize.STAND_INS`), never the Arabic; an English field left with Arabic is retried
  once, then emptied. One `english_tables_withheld` warning, `{family: [names]}`;
  `english_export_unavailable` now means only that the translation failed.
  **The other direction** (Lena, 2026-12-23): a catalogue entry may be `{en?, ar?}`;
  `Localizer.arabic` names a value recorded in English from the tenant's `ar`, its own
  Arabic half, or a recognised channel's platform name, in that order. One with none
  withholds its table/chart from the Arabic report (recorded-value families only; the
  `outputs` assembly withholds nothing), its narrative fields join the absent ones
  (`_Run._absent`), the Arabic writer sees `STAND_INS_AR`, and `arabic_tables_withheld`
  names it. Both services.
- **Overlaps in `pipeline._run`**, which reads as the list of stages; each stage is a
  method of `pipeline._Run`, the run's state, and `_English` holds the translation
  side. The analysis runs in the background from stage 3, and FAQ detection beside it
  once the umbrellas exist (`start_faqs`); umbrella discovery, `compute` (which needs
  the umbrellas, never the analysis) and the narrative of the sections that do not use
  the analysis go ahead without them. `FAQ_COVERAGE` is therefore not a `compute` key:
  it is summed from the FAQ labels when the late figures are built. The narrative is
  three independent calls (`sections.EARLY_GROUPS` A and B, then `LATE_GROUP` C once
  the analysis and FAQs are in —
  Sections 04–05, the conclusion, the friction points), and
  `write_narratives(on_part=…)` hands each finished group to its English translation.
  The early groups read `metrics_early`, a dict nothing writes to afterwards; the full
  figures are a new dict. Progress is monotonic across the threads.
  Umbrella discovery starts earlier still, beside the deep review:
  `classify_cases(before_review=…)` hands the first pass's root causes (duplicates
  counted) to `_Run._start_umbrellas`, which files them in the background
  (`UmbrellaDiscovery.file`); `discover_umbrellas` then files the causes the deep
  review rewrote and bundles every case (`finish`).
- **The report is the sample output's structure** (BO, 2026-10-14): executive summary,
  Sections 01–05 (statistics, service focus, root causes, digital-content opportunities,
  roadmap), conclusion, appendices. `models/enums.ReportSection` is what a tenant may
  ask for; `SECTION_TITLES` the printed names, which a request may use.
- **`sections.py` is the section registry** — one `Section` per section: title,
  numbering, X8, the analysis items it needs, its narrative fields and which call
  writes them, the context keys only it reads. The pipeline, the writer's split and
  `report/assemble.BUILDERS` (one builder per section) all read it. Adding a section is
  an entry, a builder and its prompt lines; `tests/test_sections.py` fails when one is
  missing or when the enabled entries and `ReportSection` disagree. The Definition
  Sheet's other sections (the Fujairah classification-map subsections, customer
  journey, guidebook gaps, digital transformation, AI use cases) are entries with
  `enabled=False`: real code, never shown and not exercised by any test. Bringing one
  back is `enabled=True` plus its key in `ReportSection` — and a test for it first.
- **Tenants say what each section shows** (`options.sections`: CDA's `SectionDisplay`
  — `show`, `show_table`, `show_chart` — per section, keyed by key or printed title,
  refused with a fixed 422 that never echoes the value). Any section may be hidden but
  the cover and the methodology (`Section.always`: `methodology_note` is written and the
  methodology prints alone when the appendices are hidden). Numbered sections keep
  their number in the full report (`sections.numbers`), so a hidden one leaves a gap;
  `show_table`/`show_chart` off drop tables or charts (and `charts` entries) in
  `assemble._apply_display`, and a sub-heading they empty; a field tied to a chart
  (`Section.chart_text`, empty today) goes with it. The bundle's `sections`
  (`ReportSectionItems`, `sections.items`) lists every section with its status, absence
  reason, table ids, chart keys and notes. Sections do not depend on
  each other: a section's `analysis` lists what it needs from the qualitative analysis
  (Section 04 → FAQs, Section 05 → journey + FAQs, appendices → journey), and only
  those items run. The narrative tools carry only the fields asked for (shown section,
  input present); a section's `reads` lets `sections.prune_context` drop prompt data
  only hidden or disabled sections read.
  Umbrella discovery is not section-gated: with X8 on it always runs, because D8 is a
  label the platform stores.
- **Branding:** no `brand` → NoveAI Navy `#201853` / Magenta `#7E2362` (Prerequisites
  §5); the within / near / over colours are locked (`entity.TIMELINESS_COLORS`).
- **FAQs are questions, never answers** (handoff scope: "FAQ authoring … not part of
  the tool"). `analysis/faqs.py` embeds each case's root cause (else redacted
  description), groups by `faq_group_similarity` (0.88, calibrated on the Q2 master),
  shortlists catalogue entries by embedding, and has the model judge each group
  covered / partial / not covered — every group behind `FAQ_COVERAGE`, small ones too
  (inheriting a nearby group's verdict was wrong more often than right). The largest
  groups get a customer question; one call merges same-question groups. The verdicts
  are per-case labels (`faq_id`, `faq_status`, `faq_match`) that
  `engine.compute.faq_coverage` / `faq_catalogue_volume` sum. It starts after umbrella
  discovery (its population is defined by umbrella), on the analysis pool's second
  worker. No tool schema may ask for an answer; `tests/test_faqs.py` checks.
- **Embeddings sit outside the shared files** — `core42/embeddings.py` is not one of the
  eight shared Core42 files and reads its own settings (`CORE42_MODEL_EMBED`,
  `CORE42_EMBED_DIMENSIONS`), so the shared files stay identical across the services; the
  complaints service keeps its own copy with the same code. Approved models only: `text-embedding-3-large` (default), `qwen3-embedding`.
  Requests carry 512 texts for Embeddings 3 Large (the Q2 near-duplicate pass ≈ 60% faster,
  vectors as alike as two runs at one size), 128 for others until measured.
- **The classifier's answer is short on purpose** (output is billed at 8× input): batch-local
  ids (`c1`…), sub-classification codes (`M3.1` = third main service, first sub, in
  taxonomy order — `prompts.label_codes`), short keys, a ≤ 5-word reason naming the decisive fact in the reply (not the topic —
  77% of reasons cite what the agent did or said, against 38% when it was an 8-word "what
  decided it") and no
  `evidence` (the BO prompt defines it like the reason; its schema lists only the
  reason). `model.ModelClassifier._long` maps answers back to full labels, so nothing
  downstream reads codes. First pass in batches of 40 with ≤ 20 examples. Measured on
  500 human-reviewed Q2 cases: $1.19 → $0.66, main-service accuracy 76.0% → 76.6%,
  sub 68.2% → 68.0%, root causes as close to the reviewed ones. Re-measure before
  changing batch size, examples or the schema — batches of 60 with 12 examples were
  tried and sent 3× more cases to the deep review (dearer, sub accuracy −1.2).
- **Umbrella discovery answers compactly**: each umbrella lists its member root-cause ids
  (≈ 3 tokens each) instead of one assignment object per root cause (≈ 15); the first
  chunk runs on `CHAT_MODEL`, later chunks on `LIGHT_MODEL`; up to three passes send back
  only the ids a model left out. Grouping varies run to run even on gpt-5.1 (Rand 0.84
  between two runs); the mixed setup sat inside that band. Chunks go **one at a time**,
  each seeing every umbrella defined before it: side by side (measured 2026-10-28 on the
  BO's 5,766 Q2 causes, 13 runs) they were ≈ 3 min faster but force-fit into the first
  chunk's set — Rand with serial runs 0.73 against serial's 0.78 with itself, up to 69%
  of cases in one umbrella. Filing the deep-reviewed causes late held (0.77). Chunks of 700
  were rejected too (Rand 0.63 against 350's 0.74); the FAQ judge stays at 30 groups per
  call (60 called more groups covered, 9.8–10.4% against 5.8–8.2%).
- **Read every tool call, never only the first** — `core42.tool_input(message)` merges
  all `tool_use` blocks (lists concatenated, empty fields filled). A model asked for one
  call sometimes answers in several; reading the first silently dropped the rest (the
  deep review returned 1 answer for 7 cases). Every call site uses it; the classifier
  also asks once more for any case still missing an answer. Requests with tools also send
  `parallel_tool_calls: false` (gpt-4.1-mini split a 4-case answer in two without it);
  a model that rejects it is asked again without it, checked before the JSON-mode
  fallback because its name contains "tool".
- **Thread pools are `core42.tokens.ScopedThreadPoolExecutor`**, never a bare
  `ThreadPoolExecutor` — the run's token ledger is a context variable.
  `tests/test_runs.py` fails on a bare one.
- **Section revision** (`POST /v1/inquiries/sections/revise`, CDA's, adapted — Lena,
  2026-12-22): propose with `instruction` (a before/after patch, no document), rebuild
  without (Word + report JSON under a fresh run id, no call). **Grounded in the run, never
  re-analysed**: the caller sends back the bundle's `period`, `metrics`, `narratives` and
  `revision_basis` (`models/basis.py`, built by `_Run.basis`) with the run's reference
  lists, options and entity; `_Run.restore` rebuilds the finished run from them,
  and an unchanged report rebuilds to the identical report JSON (`tests/test_revision.py`
  pins it). **Answered on the POST** (`NOVEINQ_REVISE_BUDGET_SEC`, 200 s), not a job. The
  Arabic is revised (`narratives/revision.py`, one call + one corrective retry for figures
  and banned words, the first pass's `postprocess_part` on the patch) and the changed fields
  translated with the run's glossary (`translate_part`) — never a per-language rewrite. The
  tool carries the section's fields plus `sections.COHERENCE_FIELDS`, less hidden fields
  and fields whose data is absent (named in the prompt instead). **The revise prompt reads
  the data by the first pass's own blocks** — `prompts.KPI_RULE_AR` and `field_notes`
  (the notes of the fields in scope) — so change a data-reading rule there, once;
  `narrative_system_prompt` is those blocks joined, byte-identical to before.

### ADPF's codebook and its examples

There are no built-in taxonomy presets (BO, 2026-12-18): every tenant sends its own.
`tests/fixtures/taxonomy_adpf_codebook_v1.json` is ADPF's classification codebook, sent
as ADPF's taxonomy: 13 main services, sub-classifications, §4 signals, edge cases, a
crosswalk learned from the Q2 master, the recurring situations, and 111 reviewed,
redacted examples. The classifier shows each batch
the examples most similar to it. Signals and examples were calibrated against the Q2
reviewed labels — re-measure before changing them, and keep any new example redacted
(`engine.redact`).

### Testing

`cd noveintel-inquiries && uv run pytest` — 701 tests, no network. `tests/fakes.py`
answers every model call by tool name; `tests/fixtures/adpf_q2_2026_labels.json.gz` is
the labelled ADPF master (labels and structured columns only), against which
`tests/test_engine.py` reproduces the Full Report Prompt's worked example exactly.
`scripts/smoke.py fixtures/adpf_happy.json` makes a real run.

---

## Complaints service (`noveintel-complaints/`)

A fork of the inquiries service (2026-11-16) built to the BO's *Complaints Analytics —
Differences from the Inquiries Implementation* v1.1 (2026-11-11); everything that
document does not list is the inquiries behaviour, and the module layout is the
inquiries one. The six vendored Fujairah stages are gone. Lena's rulings of 2026-11-16
on the open points are in the code where they apply.

### What differs from inquiries — know before editing

- **Scope is inverted.** Recorded complaints only (X4 fixed). D1 decides what is
  analysed: complaints, incidents, service requests in scope; inquiries, suggestions and
  praise are **mis-routed** (`Case.misrouted`) — counted, listed by id, never analysed
  (`engine.compute.in_scope`). No hand-over to Domain 03 yet (the BO will settle it).
- **Taxonomy is a flat category list** (`ComplaintTaxonomy.categories`, codes `C1`…), the
  tenant's own; none sent → the platform's neutral set (`engine.taxonomy.NEUTRAL_CATEGORIES`).
  No client presets (BO, 2026-12-18): Fujairah's categories and its deadline registry,
  status values and rejection keywords are test fixtures (`tests/sample_lists.py`), sent
  as `reference_lists` like any tenant's. A category can carry
  `status_values`, resolution `markers` and `crm_service_aliases`, which the rule chain
  trusts in that order before the signals: the delivered gold labels were made that way
  (a rejected status → duplicate; the category map keys on U5). Measured on the two
  reference periods against the delivered workbooks: 89.7% / 87.0% agreement, every
  category's share within 5 points (the tolerance proposed to the BO).
- **Every case gets a `subject`** (3–8 general words, X8 off) — the unit the journey
  topic groups and FAQ groups embed; complaint descriptions are too dissimilar to group
  (median nearest-neighbour 0.66). Rule-settled and frozen cases go to the model once for
  it, labels fixed. With X8 the root cause plays that part.
- **D9–D12 are rules** (`engine/handling.py`), applied after classification (D11 reads
  the category): SLA class from the registry (X2), the deadline in the class's unit on the
  tenant calendar (X11), on time from the timestamps, overdue at the period end
  (`period_close`), the four exclusive outcomes (C-13), the rejection reason (category
  first, keywords second, else other — C-15), the duplicate marker (X14). O28 reads the
  rejected *status* (C-1), so it counts the rejected-but-open cases that O27 shows as open.
  The CRM's own flag (U11) is a separate figure over the same closed cases (C-2 re-ruled).
- **Sections** (C-12): the core is the inquiries core with complaints content — Section
  01 is the delivered §3 (categories, channels, handling + SLA by class, departments,
  mis-routed), Section 04 the transformation plan (six FAQs + the notification pathway
  titled by O31); `customer_journey`, `digital_gaps`, `ai_use_cases` are `optional=True`
  and off unless an `options.sections` entry shows them. Lena's ruling of 2026-12-18
  supersedes C-12's mandatory core: any core section may be hidden, as in inquiries,
  but the cover and the methodology. Numbers are fixed by the full report — the core
  and the optional sections switched on. The journey analysis runs whenever the plan,
  the roadmap, the conclusion or the appendices is shown — by default always.
- **Analysis.** Topic groups (`analysis/groups.py`): subjects embedded and leader-grouped
  inside each category at `topic_similarity` (0.70, measured); only recurring groups (≥ 2)
  are sent, at most 60 — pooling the leftovers made one friction swallow two thirds of
  the cases. The model assigns groups to at most six frictions and to notification
  opportunities; each case carries `friction_id` / `notification_id`; O31 is the distinct
  cases with a notification id (C-10). FAQs: six by volume, questions only, generic (no
  names or places); a catalogue only adds published / not published (C-18).
- **Tenant neutrality** (BO v1.1 §0, C-19): no client name in a prompt, a label, a
  template or the code; reference values are defaults and fixtures only. Tests check the
  prompts and the documents.
- **`core42/embeddings.py`** exists here too (near-duplicates, topics, FAQs); its code is
  the inquiries copy's. The eight shared Core42 files stay identical.
- **Absent columns, the comparison and `outputs` are the inquiries' (2026-12-23)**, with
  complaints content. Required: case id, description, resolution, opening date —
  `crm_service` is optional (without it only the service-distribution output goes,
  `not_supplied`, no note). `engine/gaps.py` adds `TABLE_REQUIRES` (all-of: the SLA
  tables need severity *and* the closure date; either missing is a gap naming it) beside
  the any-of `TABLE_DEPENDENCIES` (channels, outcomes, departments, owners — owners only
  with agent-level reporting). A column gap prints the gap note; a missing deadline
  registry or status values prints the list's own note and `section_not_available` —
  never both. Compared figures: total cases, on-time %, digital share, formal rejection
  rate, mis-routed rate. Outputs include the optional sections' charts; the outputs
  assembly numbers its own sections.
- **Section revision** is the inquiries one (`POST /v1/complaints/sections/revise`,
  `NOVECOMP_REVISE_BUDGET_SEC`): `narratives/revision.py` is the same file in both
  services, `edit_prompts.py` differs only in the subject and the names. An optional
  section switched on is revisable (its fields are the `sections` part); the field notes
  are filled as the run's writer filled them (initiative count, published FAQs); the
  categories are optional, as for a run.

### Testing

`cd noveintel-complaints && uv run pytest` — 653 tests, no network.
`tests/fixtures/reference_{2025,q1_2026}_labels.json.gz` are the BO's redacted exports
joined to the delivered workbooks' categories — structured columns only, resolution
reduced to its keywords (`scripts/make_reference_fixtures.py <3-References>` rebuilds
them); `tests/test_engine.py` reproduces the BO's §9 engine figures on them exactly.
`scripts/make_fixtures.py <export.xlsx> --optional --guidebook fixtures/fujairah_guidebook.json`
makes request bodies (git-ignored); `scripts/smoke.py` makes a real run.

---

## Ingestion library (`noveintel-ingest/`)

Excel workbook → one chunk per row, serialised `Document: … | Sheet: … | Column:
value | …` → Core42 embeddings → pgvector. Its README describes the reader and the
store; what to know before editing:

- **Imports nothing from either service, and neither service imports it.** The bridge
  is data: `faq-catalogue` writes `reference.faq_catalogue` JSON. The inquiries
  pipeline embeds what it needs per run (FAQ detection, `core42/embeddings.py`) and
  never queries the vector store — keep the store out of the stateless pipeline.
- **Approved embedding models only** — `settings.ALLOWED_EMBEDDING_MODELS`:
  `text-embedding-3-large` (Embeddings 3 Large, default — measured, README) and
  `qwen3-embedding` (Qwen3 Embedding 8B — selectable, but overloaded on Core42 when
  tried on 2026-10-16 and never measured). The gateway serves others (`embed-v-4-0`); never add one that is
  not on the client's approved list.
- **A collection is bound to one model and size** (`ingest_collections`); mismatches
  are refused, never mixed. Vectors are Matryoshka-truncated to
  `NOVEINGEST_EMBED_DIMENSIONS` (1024) client-side, which keeps HNSW available (≤ 2000).
- **Chunk ids are content-addressed**: a re-ingest embeds only changed rows and syncs
  in one transaction; a collection is created only after embedding succeeds.
- **Gateway errors are classified by HTTP status**, not exception class: 429 and every
  5xx retry (Core42 answers outages with an unmapped 5xx, "no healthy upstream"),
  401/403 is the key, other 4xx are refused at once.
- **Embedded text is normalised** (`serialize.normalize_text`: whitespace, tatweel);
  queries get the same. Stored `fields` stay exactly as read.
- **Re-measure before changing the model**: `scripts/compare_models.py <xlsx>
  scripts/adpf_faq_queries.json` scores both approved models on question→answer and
  on customer phrasing (with unanswerable queries).
- **Python 3.12**, because the embedded Postgres the tests use (`pgserver`) has no
  newer wheels. Real runs set `NOVEINGEST_PG_DSN` — locally the Homebrew
  `postgresql@17` + `pgvector` database `noveintel` (README).
- `uv run pytest` — 37 tests against an embedded Postgres, no network.

---

## Shared conventions (both services)

### Running one

```bash
cd noveintel-inquiries          # or noveintel-complaints
cp .env.example .env            # set CORE42_API_KEY
uv sync --extra api --extra serve
uv run uvicorn noveintel_inquiries.api.app:app --reload   # http://localhost:8000/docs
uv run pytest
```

### Asynchronous runs

`POST /v1/<flow>` answers `202` with a `job_id`; the caller polls `GET /v1/jobs/{id}`.
A run is minutes to hours of model calls — far past Azure's 230-second HTTP ceiling
(porting guide §5.6). The one exception is `POST /v1/<flow>/sections/revise`: one
section, one Arabic call and its translation, answered on the POST within
`<PREFIX>_REVISE_BUDGET_SEC` (504 past it).

### Deployment: Azure or on-prem

| Setting | On-prem (default) | Azure |
|---|---|---|
| `<PREFIX>_STORAGE_BACKEND` — report files | `local` | `blob` |
| `<PREFIX>_JOB_BACKEND` — job status | `local` | `table` |
| `<PREFIX>_JOB_DISPATCH` — where a run executes | `inprocess` | `queue` |

On-prem installs no Azure package: the SDKs come only with the `azure` extra and are
imported inside methods. Queue, table and container names are per service by default
so the two can share a storage account — do not reintroduce a shared default.
`host.json`'s `functionTimeout` must stay above `<PREFIX>_JOB_MAX_RUNTIME_SEC`; size
both for the tenant's volume (`docs/deployment.md`).

### Concurrent runs share one process

- **A token ledger per run** — `core42.tokens.run_scope()`, carried into thread pools by
  `ScopedThreadPoolExecutor`.
- **Gateway failures are counted on that ledger**, so a step that failed because the
  gateway did is reported `upstream_error`, not `stage_failed`.
- **Exception text stays out of the job record** — the caller gets the run id; the log
  gets the text.
- **A run past its ceiling is stopped**: the next progress report raises `RunAbandoned`,
  which passes through untouched, and queued model batches are cancelled.
- A redelivered queue run **starts over**; nothing is checkpointed.

### Core42

Both services call Core42, an OpenAI-compatible gateway, through `<package>/core42/`:
`settings` (env, base-URL normalisation, model tiers), `client` (lazy singleton,
`max_retries=0`), `messages` (`Core42Client`, a Messages-shaped facade: tools, forced
tool choice, no temperature for reasoning models, a JSON-mode fallback when a gateway
rejects tools), `json_repair` (think blocks, fences, prose, trailing commas,
truncation — logged), `retry` (the only retry layer; 10 s floor for 429s),
`concurrency` (one process-wide in-flight cap around the network call only, AIMD on 429s) and
`tokens` (per-stage, per-run accounting). Call sites name a **tier** (`CHAT_MODEL`,
`FAST_MODEL`), never a deployment. Settings are cached: restart after editing `.env`.

| Variable | What it does |
|---|---|
| `CORE42_API_KEY` | Required. |
| `CORE42_BASE_URL` | No `/chat/completions` suffix. |
| `CORE42_MODEL` / `CORE42_MODEL_FAST` | Reasoning tier (analysis, narratives) / bulk tier (classification). |
| `CORE42_MODEL_LIGHT` | The light tier (default `CORE42_MODEL`; set `gpt-4.1-mini`): umbrella discovery after its first chunk. Measured unfit for the classifier's first pass and the FAQ judge — keep it off them. |
| `CORE42_MODEL_EMBED` / `CORE42_EMBED_DIMENSIONS` | Inquiries only: FAQ detection's embedding model (approved: `text-embedding-3-large`, default; `qwen3-embedding`) and stored size (1024). |
| `CORE42_MODEL_DEEP` / `LLM_DEEP_REASONING_EFFORT` | The deep review's model (default `CORE42_MODEL`) and reasoning effort (default `low`). A model rejecting `reasoning_effort` is asked again without it. |
| `LLM_MAX_CONCURRENCY` | In-flight requests per process, default 5; the classifier's fan-out follows it. Measured 2026-10-28 on a full Q2 run: 10 gave −6% classification time, not −50% — Core42 meters throughput per key, so per-call latency doubled (≈ 47 → 88 s) — and 7× the 502s and timeouts. Raise it only with a larger quota. |
| `LLM_ADAPTIVE_CONCURRENCY` | Default `true`: a 429 halves that cap (once per 10 s) and clean calls grow it back, so instances sharing a key back off together. |
| `LLM_MAX_RETRIES` / `LLM_RETRY_DELAY` | Attempts = retries + 1. |
| `CORE42_TOOL_MODE` | `auto`, `native` or `json`. |
| `CORE42_INPUT_COST_PER_1M` / `_OUTPUT_` | Optional; unset means cost is `null`, never `0.0`. |

### Editing

- **No requirement codes in code** (platform handoff, ground rule 3): U, O, S, X, D, R
  codes and the BO's C-rulings live in the docs only — `docs/schema.md` is the code ↔
  field mapping. Code, prompts, outputs, tests, scripts and fixtures name the thing
  instead ("root-cause extraction", not its code). `tests/test_package_ids.py` (identical
  in both services) scans every line, with no allow-list.
- A contract change (records, reference lists, options, bundle) → update
  `docs/schema.md` and `docs/api.md` in the same change.
- A change shared by both services (the Core42 layer, the job layer, storage) → change
  both in the same commit; the copies must not diverge.
- **The Word report** is `report/word.py`, the same file in both services, drawn with
  sword-word-builder — the release wheel in each `vendor/`, never a vendored copy of its
  source. Upgrade with `scripts/update_swb.ps1 <version>` (or `.sh`) in both services;
  `word.py`'s non-default options keep the replaced copy's look, so re-compare the
  documents in Word before keeping a new release. The Arabic document isolates signed
  numbers and ranges (`isolate_numbers_in_rtl`, which needs `complex_script_formatting`
  on; Arabic sizes pinned to what Word drew before — 12 pt text, 16 pt cover title) and
  prints a slash-date range with «إلى» (SWB 0.2.7 marks it mid-date). Every chart part is
  validated against `dml-chart.xsd` (`tests/test_word_charts.py`), at the default kinds
  and at the kinds `options.chart_kinds` can ask for.
- **Charts** are CDA's `ChartSpec` (no requirement codes, colours on the series). Each
  chart's default kind — today's drawing — and the kinds its data can take are
  `models/charts.py`'s `DEFAULT_KINDS` / `ALLOWED_KINDS`; `report/assemble._Builder.chart`
  picks the kind, `word.py` draws it, and `charts` echoes the report, so the two agree. A
  new chart key needs an entry in both tables (`tests/test_chart_kinds.py`).
- **Platform patterns** (December 2026, from the platform's *Migrating a Domain to the
  Platform Patterns* handoff; CDA is the reference): each `docs/api.md` ends with
  "Changes for the platform" — every input and output that changed, and the points open
  with the BO. Prove a change keeps a default request's prompts and documents
  byte-identical before committing it (a stub run, compared part by part).
- Never commit a `.env`, a key, a tenant export or run output.
