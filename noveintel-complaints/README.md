# NoveIntelligence — Complaints Analytics (Domain 02)

A headless FastAPI service that turns a period's recorded complaints into an analysed
report. It is the Inquiries service's structure with the Business Owner's complaints
delta — *Complaints Analytics — Differences from the Inquiries Implementation* v1.1
(2026-11-11) — and everything that document does not list is the Inquiries behaviour.

It runs in three layers (Prerequisites §0):

1. **Parser + engine** (`engine/`) — cleans the cases, applies the rules D9–D12 (SLA
   class and timeliness against the tenant's registry, handling outcome, rejection
   reason, duplicate indicator) and computes **every** number on frozen labels. Pure code.
2. **Classifier** (`classification/`) — labels each case with its actual contact type
   (which says whether it is mis-routed) and its complaint category, with a confidence
   and a provenance; sends the uncertain ones through a deep AI review (a second,
   higher-effort pass — not a person). With root-cause extraction on (X8), writes a root
   cause per case and groups them into umbrellas.
3. **Narrative writer** (`narratives/`) — receives the engine's numbers and writes prose
   only, in Arabic, checked against those numbers. The English report is a translation
   of the finished Arabic, made in the background while the Arabic documents are built.

> *The classifier may create labels; the engine alone creates numbers; the narrative
> writer creates neither.*

Self-contained: nothing here imports from the Inquiries service or the ingestion library.

---

## What differs from Inquiries

- **The scope is inverted.** Recorded complaints are analysed (X4 is fixed). The
  classifier's contact type decides what is analysed: complaints, incidents and service
  requests are; inquiries, suggestions and praise that arrived in the complaints queue
  are **mis-routed** — counted, listed by redacted case id, never analysed (C-5). The
  hand-over to Domain 03 is not built yet (the BO will settle it in person).
- **Timeliness is an SLA registry** (`reference_lists.deadline_registry`): one class per severity group, each with its
  target, unit (calendar hours · working hours · working days) and KPI target, set by the
  tenant — there is no default; without it timeliness reads "not available". On-time is always computed from the timestamps over closed cases; the
  CRM's own flag (U11) is shown beside it as "as recorded by the CRM", over the same
  closed cases (C-2, re-ruled). Overdue is measured at the end of the period, so a re-run
  reproduces it. A single-target tenant is a one-class registry.
- **Section 01 carries the classification map**: categories with their description and
  digital-transformation potential (O13), channels, the handling outcome — four
  exclusive outcomes summing to the total (O27) — the formal rejection rate read from the
  status (O28), the rejection reasons (O29), the duplicate indicator (O30), SLA compliance
  by class (O32), departments (O14) and the mis-routed contacts (O3).
- **Section 04 is the digital-transformation plan**: six priority FAQs ranked by volume,
  questions only (O17, C-18), and the proactive-notification pathway, titled by the
  number of complaints it would have prevented (O31 — the distinct cases the model
  assigned to an opportunity, counted by the engine, C-10).
- **The conclusion** gains the three transformation axes and a KPI summary.
- **Optional sections** (C-12): the customer journey, the guidebook digital gaps and the
  AI use cases — the reference tenant has them on. Sections 02–03 need X8, off by
  default for complaints (C-8). Since Lena's ruling of 2026-12-18 any core section may
  be hidden too, but the cover and the methodology.
- **No client is named** in a prompt, a label, a template or the code (BO v1.1 §0): the
  reference tenant's values are defaults and fixtures only.

---

## The one thing to know

**Runs are asynchronous.** `POST /v1/complaints` answers `202` with a `job_id`; poll
`GET /v1/jobs/{job_id}` until `status` is terminal and read `result`. A run is dozens of
model calls — minutes on a real export, far past the 230-second ceiling Azure puts on an
HTTP response (porting guide §5.6).

**Revising one section is not a run.** `POST /v1/complaints/sections/revise` answers on
the POST: send the finished run's bundle back with an `instruction` to get a proposed
before/after diff (one Arabic call and its translation), then send the narratives you
accepted without one to rebuild the Word reports (no call). Nothing is re-analysed: the
revision is held to the figures the report printed. [`docs/api.md`](docs/api.md).

---

## Quick start

```bash
cd noveintel-complaints
cp .env.example .env          # put your CORE42_API_KEY in it
uv sync --extra api --extra serve
uv run uvicorn noveintel_complaints.api.app:app --reload    # http://localhost:8000/docs

uv run python scripts/make_fixtures.py path/to/export.xlsx --out fixtures/ --optional   # an export → request bodies
curl -s -X POST localhost:8000/v1/complaints/validate -H 'content-type: application/json' -d @fixtures/happy.json | jq
uv run python scripts/smoke.py fixtures/happy.json           # a real run: spends money, takes minutes
uv run pytest                                                # 414 tests, no network
```

---

## The request

```json
{
  "records":   [ { "رقم الطلب": "228344", "تفاصيل الطلب": "…", "الحل": "…", "الخدمة": "أخرى",
                   "شدة الطلب": "طلب روتينى", "الحالة": "تم الموافقة على الحل", "نوع المكالمة": "شكاوى",
                   "تاريخ الإنشاء": "2025-04-21 10:22:23", "تاريخ إغلاق الطلب": "2025-04-25 08:10:35",
                   "إغلاق الطلب خلال الوقت المحدد": "نعم", "قناه تقديم الخدمة": "تطبيق الهاتف" } ],
  "reference_lists": { "working_calendar": { "weekend_days": ["sat", "sun"],
                                             "holidays": [{ "name": "National Day", "from": "2025-12-02", "to": "2025-12-03" }] },
                       "taxonomy": { "categories": [ "…" ] },
                       "deadline_registry": [ { "key": "urgent", "name_ar": "عاجلة", "severity_values": ["طلب حرج"],
                                                "target": 24, "unit": "calendar_hours", "kpi_target_pct": 100 } ],
                       "status_values": { "تم الموافقة على الحل": "approved", "طلب مرفوض": "rejected" },
                       "rejection_keywords": { "مكرر": "duplicate" }, "guidebook": { "…": "…" } },
  "comparison": { "label_ar": "عام 2024", "total_cases": 230, "on_time_pct": 88.1 },
  "entity":    { "name_ar": "…", "name_en": "…" },
  "options":   { "include_english": true, "comparison_basis": "previous_period",
                 "sections": { "customer_journey": { "show": true }, "digital_gaps": { "show": true },
                               "ai_use_cases": { "show": true } } }
}
```

- **`records`** — one object per case, keyed by the universal columns U1–U25 or a
  recognised export header (matched by folded spelling — R4). Records may carry **frozen
  labels** (`label_category`, `label_contact_type`, …); the classifier never overwrites
  them. Identity columns — and *resolved by*, which names staff — redact their own row's
  text and are dropped (R3).
- **`reference_lists`** — the tenant's whole configuration, in one object (there is no
  separate `settings` object): the context fields X1–X16, every one with its default
  (see `docs/schema.md`), the tenant's complaint categories (none sent: the platform's
  neutral set — there are no client presets), the deadline registry, the status values
  and the rejection keywords, and optionally the published FAQ catalogue, the service guidebook and the confirmed umbrellas. Without the registry
  timeliness reads "not available"; without the status values so do the handling outcome
  and the formal rejection rate.
- **`comparison`** — the baseline the comparison reads (R9): the previous run's
  `snapshot`, sent back as it came, with `options.comparison_basis` (`previous_period` or
  `same_period_last_year`) saying what it is. The engine works out each change. A basis
  without a baseline prints a note and warns (`comparison_baseline_missing`); `history`
  is refused.
- **`entity`** — identity and branding.
- **`options.sections`** — what each section shows: `show`, `show_table`, `show_chart`
  per section, by key or title. An optional section is off unless an entry shows it; a
  core section is shown unless hidden; the cover and the methodology always print.

**Required inputs** are the columns U1 `case_id`, U2 `description`, U3 `resolution_text`
and U9 `opened_datetime` — what classification cannot run without (2026-12-23; U5
`crm_service` was required until then). A request missing one is refused before a job
starts with `missing_required_columns`, naming each. Every other column is optional, the
CDA domain's way: a column **not supplied** (its key in no record) or **sent empty**
(blank everywhere) leaves each table standing on it — channels, the handling outcome
(status), SLA compliance (severity and the closure date), departments, owners — replaced
by a fixed note, its paragraph unwritten, its outputs absent with the reason, and
`metrics.DATA_GAPS` naming it. The run goes on.

[`docs/api.md`](docs/api.md) is the route reference; [`docs/schema.md`](docs/schema.md)
lists every column, setting, reference list, engine key and bundle field.

---

## What a run produces

| Bundle field | Holds |
|---|---|
| `metrics` | The engine output: `KPI`, `MONTHLY`, `CATEGORY`, `ACTUAL_TYPE`, `MISROUTED`, `SERVICE`, `CHANNEL`, `SEVERITY`, `CLOSED`, `OUTCOME`, `REJECTION`, `REJECTION_REASONS`, `DUPLICATES`, `TIMELINESS`, `SLA_BY_CLASS`, `SLA_BANDS`, `ACKNOWLEDGEMENT`, `SATISFACTION`, `DEPARTMENT`, `SLA_REGISTRY`, `CLASSIFICATION_QUALITY`, `EVENTS`, `COMPARISON`; the analysis: `JOURNEY_MAP`, `NOTIFICATION_OPPORTUNITIES`, `PREVENTABLE`, `VALIDATED_FAQS`, `GAP_TABLE`; with X8 `BUNDLE`, `ROOT_CAUSE_TOP`, `BUNDLE_BY_CATEGORY`, `CATEGORY_FOCUS`, `LATE_BY_BUNDLE`; `PARSE_LOG`, `METRIC_GAPS`, `DATA_NOTES` |
| `narratives` | Per language: `ComplaintsReportNarratives` (the core) and `SectionNarratives` (the optional sections) |
| `classification` | Categories used, thresholds, provenance split, mean confidence, `deep_review`, the umbrellas |
| `report` | The report's sections as data, per language — what the Word documents are drawn from; without the sections, tables or charts `options.sections` turned off |
| `sections` | Every section, printed or not: `status` and `absence_reason` (`hidden`, `root_cause_extraction_off`, `no_data`), its narrative fields, its output keys, the tables, charts and data notes it printed, its `options.sections` entry; the executive summary's comparison `changes` |
| `outputs` | Every figure and chart by stable key, always every key (CDA's outputs layer): status, absence reason, figure or split with denominator, data notes, and the chart in CDA's `ChartSpec` shape (`outputs[key].chart`) — the kind per chart is `options.chart_kinds`' pick or the default. Replaces the `charts` list |
| `documents` | Word AR/EN, report JSON AR/EN, the companion workbook, per-case `labels` JSON |
| `snapshot` | This run's comparable figures — the next run's `comparison` |
| `revision_basis` | What a section revision needs from the run besides `metrics` and `narratives` — sent back unchanged to `POST /v1/complaints/sections/revise` |
| `warnings` | `section_not_available` (a missing reference list), `comparison_baseline_missing`, `low_confidence_after_review`, `narrative_unverified_figures`, `narrative_banned_term`, `section_omitted`, `english_tables_withheld`, `english_export_unavailable` (translation failed), … |

The report: the cover (total complaints · digital share · formal rejection rate · on-time
closure · top category) · the executive summary · **01** general statistics and the
complaint classification map · **02–03** with X8 · the optional customer journey and
digital gaps · **04** the digital-transformation plan · the optional AI use cases · **05**
the improvement roadmap (horizon · recommendation · source · cases · impact · effort) ·
the conclusion (findings, recommendations, the three axes, the KPI summary) · the
appendices (the methodology generated from run data with the SLA registry used — R1 —
qualitative observations, the friction points). A numbered section keeps the number it
has in the full report — the core and the optional sections switched on — so a hidden
one leaves a gap.

The companion workbook keeps the layout the client accepted (C-9): a summary, every
case, one sheet per category, then the mis-routed contacts, the unclassified and the
deep-reviewed cases.

---

## Layout

```
noveintel_complaints/
├── pipeline.py            entry points: validate_records, generate_report, revise_section; the run's stages
├── sections.py            the section registry: core and optional sections, what each needs and prints
├── models/                the contract: columns, records, reference lists (context fields,
│                          the categories and the SLA registry), narratives, bundle
├── api/                   app, routes, deps, errors — the HTTP layer
├── engine/                LAYER 1 — parse, handling (D9–D12, the working calendar), compute,
│                          taxonomy (categories), wording, localize, redact
├── classification/        LAYER 2 — rules (the decision tree), model (batched tool calls),
│                          rootcause (rules 1–7), umbrellas, classify (routing)
├── analysis/              groups (topic groups by embeddings), analyse (journey, notifications,
│                          gaps), faqs (the six priority questions)
├── narratives/            LAYER 3 — prompts, rules, context, writer, translate;
│                          edit_prompts and revision — one section revised, from the same blocks
├── report/                assemble, labels, word (sword-word-builder, the wheel in vendor/), workbook
├── core42/                the Core42 gateway integration
├── jobs/  storage/        the async job layer and document stores
fixtures/                  the guidebook; request bodies made locally (git-ignored)
scripts/                   make_fixtures, make_reference_fixtures, smoke, update_swb (the Word builder's wheel);
│                          revise_body (a revision's two bodies), eval_revisions (live: the data rules' effect)
vendor/                    sword-word-builder's release wheel, installed by requirements.txt
tests/                     414 tests; tests/fakes.py answers every model call locally;
                           tests/fixtures/ the two reference periods with frozen categories
```

---

## How the delta was applied

**Classification.** The four-level decision tree (dissatisfaction, a failure, a formal
report or objection → complaint; an action asked for → service request; a question →
inquiry; praise → compliment; an idea with no problem → suggestion; a fault reported
without a grievance → incident) is the rule chain's and the prompt's, with the reference
contact-type criteria as the indicator lexicon. The model answers in the short schema
(batch-local ids, category codes `C1`…, a five-word reason). Provenance, the deep review,
duplicates and near-duplicates work as in Inquiries.

**The rules D9–D12** (`engine/handling.py`) run after classification, because D11 reads
the category: the category's implied reason first (a duplicate or out-of-jurisdiction
category), then the resolution keywords (`reference_lists.rejection_keywords`), else "other" — no model (C-15). Working
days start the day after the opening, skip the tenant's weekend and holidays, and end at
the close of the n-th working day.

**Journey and notifications.** A category is too coarse to hold one friction, and the
recorded service is «أخرى» for 43% of the reference cases, so inside each category the
complaints are grouped by embedding similarity of their text (`topic_similarity`); the
model assigns whole groups to at most six frictions (a design constant) and to
notification opportunities, and each case carries the item's id. The preventable count
is the number of distinct cases with a notification id.

**FAQs.** Embedding groups of the complaints' texts, the six largest phrased as
questions by the model, merged when two groups ask the same; with a catalogue each is
judged published / not published. No tool schema asks for an answer.

**Narratives.** The Inquiries writer and checklist, with the complaints field set and two
added hard rules: no rejection or SLA figure except from the engine's outcome, rejection
and SLA outputs; mis-routed contacts by count and redacted id only.

---

## Reproducing the reference periods

`tests/test_engine.py` reproduces the BO's §9 figures on the frozen label set (the
delivered workbooks' categories) exactly: totals, closed/open, digital share, channels,
categories, departments, the formal rejection rate (37.3% / 0%), the rejection reasons,
the duplicate indicator (92 · 36 / 6 · 5) and the raw severity. The v1.1 rules give:

| | 2025 | Q1 2026 |
|---|---|---|
| O27 — approved · rejected · completed · open | 133 · 85 · 16 · 7 (= 241) | 151 · 0 · 16 · 7 (= 174) |
| O4 — on time from the timestamps, over closed | 89.3% (209 / 234) | 94.0% (157 / 167) |
| The CRM's flag, over the same closed cases | 98.7% | 100% |
| O32 — urgent · normal · complex compliance | 0% · 96.3% · 100% | 0% · 96.3% · — |

The 85 rejected in O27 against 90 in O28 are the five rejected complaints still open.

The model-dependent figures come from a real run. Measured against Core42 on
2026-11-16 (`gpt-5.1`):

| | 2025 | Q1 2026 | Delivered (2025) |
|---|---|---|---|
| Category agreement with the delivered workbook (in-scope cases) | 89.7% | 87.0% | — |
| Largest category share gap | 3.7 points | 4.5 points | — |
| Frictions | 6 — 26 · 13 · 11 · 8 · 8 · 5 | — | 6 — 46 · 45 · 12 · 8 · 5 · 4 |
| Priority FAQs | 6 — 16 · 15 · 7 · 6 · 5 · 5 | — | 6 — 7 · 6 · 6 · 6 · 5 · 5 |
| Preventable cases (O31) | 46 (19.1%) | — | 71 (29.5%) |
| Initiatives · AI use cases | 6 · 4 | — | 6 · 4 |

The proposed tolerance for a fresh classification run is **±5 percentage points of
share per category**; both periods are inside it. The 6 / 6 / 6 counts are design
constants. Frictions and the preventable count are model judgements over topic groups
and vary run to run (an earlier configuration, which pooled the small topics, put 81% of
the cases behind notifications).

`scripts/make_reference_fixtures.py <3-References>` rebuilds the fixtures: structured
columns and the delivered category only — no free text.

---

## Known limitations

- **No public holidays by default.** The default calendar is Monday to Friday with no
  holidays; a tenant sends its own in `reference_lists.working_calendar.holidays`, and the
  methodology notes when none were supplied. The BO is adding the reference tenant's
  2025–2026 list.
- **The hand-over to Domain 03 is not built**: mis-routed contacts are counted and listed.
- **Satisfaction and acknowledgement** read "not measured" until a tenant sends the survey
  figure (X15) or an accepted date-time (U19).
- **Escalation is not tracked**: the export has no escalation column (C-11); overdue
  counts are reported instead.
- **English names per table** (platform ruling of 2026-11-24; Lena, 2026-12-18, replacing
  Domain 01's whole-report rule). The engine never translates or transliterates a tenant
  name — recorded services, departments and severities are no longer machine-translated.
  English comes from the categories' `name_en`, the SLA registry's `name_en` (else its key),
  `entity.catalogue`, the platform vocabulary or the value's own English half. A table
  printing a name with none is withheld from the English report with a note, and the
  response carries `english_tables_withheld`. The reference tenant records departments,
  services and severities in Arabic only, so without a catalogue their tables are
  Arabic-report-only.

---

## Deployment

[`docs/deployment.md`](docs/deployment.md) is the guide. Three settings choose where
things live — `NOVECOMP_STORAGE_BACKEND` (`local` | `blob`), `NOVECOMP_JOB_BACKEND`
(`local` | `table`), `NOVECOMP_JOB_DISPATCH` (`inprocess` | `queue`). On-prem installs no
Azure package. `host.json`'s `functionTimeout` must stay above
`NOVECOMP_JOB_MAX_RUNTIME_SEC`.

### The Word builder

The reports are drawn with sword-word-builder (SWB). Its repository is private, so
Azure's remote build cannot fetch it: the release wheel is committed under `vendor/`
and `requirements.txt` installs it by path, with its hash. `vendor/` must stay next to
`requirements.txt` — pip resolves `./vendor/...` from there. To move to another release
(needs the GitHub CLI, logged in with access to the repository, and uv):

```bash
scripts/update_swb.sh <version>        # e.g. 0.2.5; or: scripts\update_swb.ps1 <version>
uv run pytest
git add vendor pyproject.toml uv.lock requirements.txt
```

The script downloads the release's wheel, swaps it into `vendor/`, records it with
`uv add` and re-exports `requirements.txt`. The other service carries the same wheel and
the same `report/word.py`: upgrade both together, and compare the documents before and
after — SWB keeps old output only for options it is told to keep (see `word.py`).
