# API reference — Customer Inquiries Analytics

Base URL is the service root. On Azure Functions that is the site root, **not**
`/api` — `host.json` sets `routePrefix: ""` precisely so the paths here are the paths
everywhere.

All request and response bodies are JSON. All field names are `snake_case`. A record's
keys are the universal column names (`case_id`, `description`, …); a recognised export
header (`Case Number`, «رقم الطلب») or a legacy field name (`case_number`) is renamed on
the way in, matched by folded spelling. [`schema.md`](schema.md) lists every column.

---

## The shape of a run

```
POST /v1/inquiries/validate    →  200   free, milliseconds, no model call
POST /v1/inquiries             →  202   { job_id, poll_url, estimated_seconds }
GET  /v1/jobs/{job_id}          →  200   { status, progress, result?, error? }
                                          poll until status is terminal
```

`queued` and `running` mean poll again. `succeeded`, `failed` and `cancelled` are
terminal; a further poll tells you nothing new.

A run takes minutes. Poll every 10–15 seconds; polling every second only adds load.

Revising one section of a finished report is two calls to one route, answered on the
POST (tens of seconds, not a job):

```
POST /v1/inquiries/sections/revise  + instruction  →  200   { proposal }    one Arabic call + its translation
POST /v1/inquiries/sections/revise  − instruction  →  200   { documents }   no model call
```

---

## `GET /health`

Liveness. Dependency-free by design: a probe that failed when the model gateway was
down would have the host restart a service whose only problem is elsewhere.

```bash
curl -s localhost:8000/health
```
```json
{ "status": "ok" }
```

Never gated by `NOVEINQ_API_KEY`.

---

## `GET /ready`

Whether the service can actually accept a run. Configuration resolves and a job store
exists. It does **not** check that the gateway is reachable — that would cost a model
call per probe.

```bash
curl -s localhost:8000/ready
```
```json
{
  "status": "ready",
  "model": "gpt-5.1",
  "model_fast": "gpt-5.1",
  "auth_required": false,
  "max_records": 100000,
  "storage": { "backend": "local", "container": "inquiries-reports", "available": true },
  "jobs": { "available": true },
  "pricing_configured": false
}
```

Storage and pricing are **reported but do not decide the answer**: neither stops a run
producing an analysis. A broken store costs the artefacts and says so in the result's
warnings; missing rates cost the cost figure and likewise say so.

The job store **does** decide it. Without one, an accepted run could never be reported
on, and accepting work we cannot answer for is worse than refusing it.

`503 not_configured` when `CORE42_API_KEY` is unset or the job store could not be
built. The process stays up — a 503 that names the problem beats a crash loop.

---

## `POST /v1/inquiries/validate`

Parses the payload alone — header recognition, artefact rows, duplicates, the
case-type scope, redaction — checks every required input and resolves the period.
**No model call, no cost, milliseconds.**

```bash
curl -s -X POST localhost:8000/v1/inquiries/validate \
     -H 'content-type: application/json' -d @fixtures/happy.json
```
```json
{
  "total_cases": 10630,
  "period": { "granularity": "quarterly", "index": 2, "year": 2026, "start": "2026-04-01",
              "end": "2026-06-30", "label_ar": "الربع الثاني 2026", "label_en": "Q2 2026" },
  "parse_log": {
    "records_received": 11713, "artefact_rows_dropped": 1083, "duplicates_removed": 0,
    "scope_excluded": {"complaint": 0}, "in_scope_total": 10630,
    "columns_mapped": ["case_id", "description", "resolution_text", "case_type", "..."],
    "columns_unmapped": [], "columns_present_but_empty": [],
    "label_columns_supplied": [], "system_columns_dropped": ["(Do Not Modify) Case"],
    "sensitive_columns_excluded": ["customer_name"], "scope": "inquiries_and_service_requests"
  },
  "taxonomy": "adpf_codebook_v1 (v1)",
  "root_cause_extraction": true
}
```

A `200` means the run will be **accepted**: every required input arrived and the period
resolves. It is not a promise the run succeeds — classification and the narrative
depend on the gateway.

Refusals are the ones a run would hit: `422 missing_required_columns` naming every
missing input, and `400 unprocessable_records` when no `opened_datetime` is readable.

---

## `POST /v1/inquiries`

Accepts a run. Returns `202` immediately — **not a report**. Required inputs and the
period are checked first, so a request that cannot run is refused here rather than
failing as a job minutes later.

```bash
curl -s -X POST localhost:8000/v1/inquiries \
     -H 'content-type: application/json' -H 'X-API-Key: ...' -d @fixtures/happy.json
```

### Request

```json
{
  "records": [
    {
      "case_id": "260630-7987523",
      "opened_datetime": "2026-06-30T23:37:48",
      "case_type": "Information - معلومات",
      "channel": "Phone",
      "description": "كيف يمكنني ضم مدة خدمة سابقة؟",
      "resolution_text": "من خلال هذه الخدمة يمكن للمؤمن عليه تقديم طلب ضم مدة خدمته السابقة …",
      "sla_status": "🟢 Green",
      "status": "Closed",
      "crm_service": "Add Previous Service Period-ضم مدة خدمة سابقة"
    }
  ],
  "reference_lists": {
    "deadline_registry": [
      { "key": "all", "name_ar": "جميع الحالات", "name_en": "All cases", "target": 2, "unit": "working_days" }
    ],
    "timeliness_framework": "entity_process_kpi",
    "case_type_scope": "inquiries_and_service_requests",
    "root_cause_extraction": true,
    "frameworks": [{ "id": "entity_process_kpi" }, { "id": "tamm_contact_centre" }],
    "working_calendar": {
      "weekend_days": ["sat", "sun"],
      "holidays": [
        { "name": "New Year's Day", "from": "2026-01-01", "to": "2026-01-01" },
        { "name": "Commemoration Day and National Day", "from": "2026-12-01", "to": "2026-12-03" }
      ]
    },
    "taxonomy": { "id": "adpf_codebook_v1", "version": "v1", "main_services": [ "…the tenant's codebook…" ] },
    "transactions": [{ "main_service": "إنهاء خدمة المؤمن عليه", "sub_service": "صرف المعاشات التقاعدية", "total_requests": 231 }],
    "faq_catalogue": [{ "question_ar": "كيف يمكنني ضم مدة خدمة سابقة؟", "main_service": "ضم الخدمة السابقة" }],
    "guidebook": { "title": "دليل الخدمات", "pages": 160, "year": "2025", "entries": [{ "title": "…", "text": "…" }] },
    "umbrellas": { "version": "2026-Q1", "umbrellas": [{ "id": "u1", "name_ar": "طلب إجراءات ومتطلبات الخدمة", "name_en": "Procedures & requirements" }] }
  },
  "comparison": { "label_ar": "الربع الأول 2026", "label_en": "Q1 2026", "total_cases": 11799,
                  "within_deadline_pct": 98.8, "digital_share_pct": 16.3 },
  "options": { "language": "ar", "include_english": true, "comparison_basis": "previous_period",
               "granularity": null, "sections": {}, "chart_kinds": {} },
  "entity": {
    "name_ar": "صندوق أبوظبي للتقاعد", "name_en": "Abu Dhabi Pension Fund",
    "logo_base64": "data:image/png;base64,...",
    "brand": { "primary": "#201853", "secondary": "#7E2362" },
    "closing_statement": "رؤية الجهة …"
  }
}
```

**Required inputs** — the columns `case_id` (U1), `description` (U2), `resolution_text`
(U3) and `opened_datetime` (U9), which classification cannot run without; and in
`reference_lists`, `deadline_registry` (X2), `timeliness_framework` (X3), `case_type_scope`
(X4) and `taxonomy`. A column is present when any record carries it.
A blank cell in a present column is not a refusal: a blank `case_id` marks an export
artefact row (dropped and counted in the parse log); a blank description or resolution
degrades that case to «لم يُزوَّد». `case_type` (U4) was required until 2026-12-23;
without it every case is in scope and the reclassification rate is not measured.

**Send what the export has; leave out what it does not** (the CDA domain's method). The
key is the column, the value is the cell:

- **Leave a key out of every record** when the export does not have the column. Each
  table standing on it — channels (U8), recorded vs true (U5), timeliness (U11 and U12
  both), timeliness by bundle — prints a fixed note in its place: «لم يُزوَّد حقل «…»؛
  وعليه لا يحتوي هذا الجدول على بيانات.» / "The '…' column was not supplied, so the table
  has no rows." Its paragraph is not written (nor paid for), its chart goes, its outputs
  are `absent` / `not_supplied`, and `metrics.DATA_GAPS` names it.
- **Send `null`** for a blank cell. A column blank in every record gets the "holds no
  values" note, `no_data`, and the methodology's «لم يُزوَّد —» field row.
- A section all of whose tables have a gap of one kind prints as one note. The writer is
  told what the report leaves out (`OMITTED_TOPICS`) so no other paragraph mentions it.

[`schema.md`](schema.md#columns-and-absence-the-cda-domains-method) has every table and
its columns. Optional inputs that are not a column stay graceful as before: without the
transactions list the inquiries-per-100 ratio is left out; an indicator the export lacks
becomes a fixed-wording recommendation, never a zero.

**The comparison** (the CDA domain's shape). Send `comparison` — the previous run's
`snapshot`, as it came — with `options.comparison_basis` (`previous_period` or
`same_period_last_year`). The engine works out each change, `{current, baseline, change,
change_pct}`, returned on `sections.executive_summary.changes` and quoted by the
comparison paragraph. A baseline without a basis is a `422`; a basis without a baseline
prints a note in the comparison's place («لا تتوفر بيانات الفترة السابقة للمقارنة.») with a
`comparison_baseline_missing` warning; neither leaves the comparison out silently.
`history` and a `comparison_basis` in the reference lists are refused with a `422` saying
where each went.

**`entity` is required and has no tenant defaults.** Without `brand` the report uses the
documented NoveAI palette. Send the logo as `logo_base64`.

**`include_english=false`** skips the English translation and document. The narrative
is written once, in Arabic, in three groups side by side; each group's English
translation starts the moment that group is final, while the others are still being
written, and the Arabic documents are built while the translations finish. The translation uses the English
names the taxonomy and the run already hold.

**English names per table** (platform ruling of 2026-11-24; Lena, 2026-12-18 — it replaces
Domain 01's whole-report rule). The engine never translates or transliterates a tenant
name. A name's English comes from the taxonomy's `name_en` (main services, sub-classifications), the platform's fixed vocabulary (contact
types, provenance, timeliness labels, recognised channels, months), `entity.catalogue` (folded
match: spacing, case and Unicode form do not matter), a recorded value's own English (the
English half of "Information - معلومات", or a value with no Arabic letter), or the run's
translation of an AI-generated label (root causes, umbrella names — not tenant names).
Nothing else: where a name has none,

- the English report prints the table's heading and, in place of the table, the note
  "This table appears in the Arabic report only, because English names have not been
  provided for its entries." Its chart is not drawn; in the response's English `report`
  the table is `{ "withheld": true, "note": … }` and the chart `{ "key", "withheld": true,
  "render_in_document": false }`; the bundle's `outputs[key].chart` carries
  `categories_en: null` for each unnamed category. The Arabic report is unchanged;
- a narrative field that describes a block carrying such a name (Section 01's paragraph
  on departments, the per-bundle narratives, …) is not written in English — decided from
  the inputs, never from `options.sections`; inside free prose (the executive summary, the
  conclusion) the translator is given a stand-in for the entry's type ("a department",
  "a recorded service") instead of the Arabic, which still prints in the Arabic report;
- template text (the methodology, the cover) names the entry by its type;
- an English field that still carries Arabic letters after translation is sent back
  once; one that survives is emptied and listed in `narrative_incomplete`'s
  `detail.language_check`;
- the response carries one `english_tables_withheld` warning, `detail` = `{family:
  [names]}`.

The English report is always produced when `include_english` is true.

**Arabic names for values recorded in English** (Lena, 2026-12-23 — the value-names
screen's other direction). A recorded value in English prints in Arabic under, in order,
the tenant's `entity.catalogue` `{"ar": …}`, its own Arabic half ("Information -
معلومات"), or the platform's name for a channel it recognises. Nothing else — the engine
never translates a tenant name. Where a value has none:

- the Arabic report prints the table's heading and, in place of the table, the note
  «يظهر هذا الجدول في التقرير الإنجليزي فقط، لعدم توفر أسماء باللغة العربية لبنوده.»; its
  chart is not drawn. Only the recorded-value columns count (services, departments,
  channels, statuses, severities, staff); the English report and the bundle's `outputs`
  (which keep the recorded value in `categories_ar`) are unchanged;
- a narrative field that describes a block carrying such a value (the channel paragraph,
  …) is not written — so it is empty in English too; elsewhere the Arabic writer is given
  a stand-in for the entry's type («قناة», «إدارة», «خدمة مسجلة», numbered when there are
  several) instead of the English;
- the response carries one `arabic_tables_withheld` warning, `detail` = `{family:
  [values]}`. A section revision applies the same rule.

**`sections`** says what each report section shows (Module 06's "which sections show";
CDA's `SectionDisplay`), keyed by section — the key or its printed title in Arabic or
English; case, spacing, hyphens and Arabic diacritics do not matter, and ids such as
`S1` are not accepted. Each entry is `{ "show", "show_table", "show_chart" }`, every flag
`true` by default; omit a section, or the whole map, to show it in full.

```json
"sections": {
  "service_focus": { "show": false },
  "Root causes and their link to services": { "show_chart": false },
  "الخلاصة والتوصيات": { "show_table": false }
}
```

| Key | Title |
|---|---|
| `executive_summary` | الملخص التنفيذي · Executive summary |
| `statistics` | الإحصاءات العامة ولوحة المؤشرات · General statistics and indicator dashboard |
| `service_focus` | تركيز الخدمات ذات الأولوية · Priority service focus |
| `root_causes` | الأسباب الجذرية وارتباطها بالخدمات · Root causes and their link to services |
| `digital_content_opportunities` | فرص المحتوى الرقمي الموجَّه · Targeted digital-content opportunities |
| `improvement_roadmap` | خارطة الطريق التحسينية المقترحة · Proposed improvement roadmap |
| `conclusion` | الخلاصة والتوصيات · Conclusion and recommendations |
| `appendices` | الملاحق · Appendices |
| `cover`, `methodology` | الغلاف والمؤشرات · منهجية التحليل — always printed in full |

- **`show: false`** leaves the section out of both Word reports and the report data,
  and returns its narrative fields empty. Its figures are still computed and stay in
  `metrics`, because the sections that remain draw on them.
- **`show_table: false`** leaves out the section's tables with the notes printed under
  them; **`show_chart: false`** its charts (titles included). Display only, as in CDA:
  `outputs` is not changed — `outputs[key].chart` is still returned for the dashboard.
  Paragraphs and data notes stay; a sub-heading left with nothing under it goes. Neither
  flag changes the prompts.
- **Any section may be hidden but the cover and the methodology**, which always print
  in full: `{"cover": {"show": false}}`, or any flag `false` on the cover or the
  methodology (by `methodology` or its title), is a `422`. With `appendices` hidden the
  methodology prints alone, after the last section (`key: "methodology"`); the
  appendices' flags never touch it. Every section hidden is a `422`: at least one
  besides the cover and the methodology must stay shown.
- **Numbers stay fixed.** Sections 01–05 keep the number they have in the full report
  when one is hidden or has no data, so the gap shows («القسم 01», «القسم 03» with
  Section 02 hidden). Without root-cause extraction the full report has no Sections
  02–03, and the others close up (01–03).
- `service_focus` and `root_causes` also need `reference_lists.root_cause_extraction`; named
  without it they are left out with a `section_omitted` warning.
- **Refusals never echo what was sent.** An unknown section — including a retired one
  such as `customer_journey`, `digital_gaps` or `ai_use_cases` — or an unknown flag, a
  flag that is not true or false, a section named twice (by key and title), or a list
  instead of the map is a `422 invalid_request` with a fixed message.

The bundle's `sections` says, per section, what the run printed — see
[`schema.md`](schema.md#sections).

A hidden section costs nothing in the narrative: its fields are left out of the writing
and translation tools (as is any field whose input is absent), the data only it reads is
left out of the prompt, its AI-generated labels are not translated, and the root-cause
instructions are given only when `service_focus` or `root_causes` is shown. Each section
depends on no other; only three draw on the qualitative analysis, which runs only when
one of them is shown:

| Section | Analysis it needs |
|---|---|
| `digital_content_opportunities` | FAQ detection — embeddings to group the cases' questions and shortlist catalogue entries, then about one judging call per 30 question groups and one merge call (questions only, never answers) |
| `improvement_roadmap` | journey frictions and notifications, FAQs — its initiatives cite them |
| `appendices` | journey frictions — the friction-point appendix |
| every other section | none — engine figures only |

FAQ detection starts after umbrella discovery (its population is defined by umbrella)
and runs beside the figures and the first narrative groups. With a catalogue it judges
every question group in the procedures umbrella, small ones included, so its call
count grows with the number of distinct questions: on the ADPF Q2 master (10,628
cases) see `deployment.md`. Without a catalogue it judges only the largest groups, for
their question.

The guidebook gap analysis is retired with the digital-gap section; a guidebook, when
sent, adds its FAQs to the entries FAQ detection judges against and is listed in the
methodology.

**`chart_kinds`** picks the kind each chart is drawn as, keyed by chart key (the chart
outputs' keys): `{ "monthly_bar": "line", "channel_donut": "donut" }`. The kinds
are CDA's — `bar` (vertical columns), `horizontal_bar`, `donut`, `gauge`, `line` — and
this module's `pie`, `stacked_bar`, `heatmap`. A kind the chart's data can take is drawn
in both Word documents and echoed in `outputs[key].chart.kind`; any other kind returns the chart's
default kind with a `chart_kind_not_supported` warning whose `detail` is `{ output,
requested, returned, allowed }` (`output` is the chart key). A chart the run does not
draw is not warned about. An unknown key or kind is a `422` that does not echo it.
Omit a chart, or the whole map, for today's drawing.

| Charts | Default | Allowed |
|---|---|---|
| `monthly_bar`, `focus_{1–5}_monthly_bar` | `bar` | `bar`, `line` |
| `main_service_bar`, `bundle_bar` | `horizontal_bar` | `bar`, `horizontal_bar`, `pie`, `donut` |
| `channel_donut`, `timeliness_donut`, `focus_{1–5}_subclass_donut` | `pie` | `bar`, `horizontal_bar`, `pie`, `donut` |
| ranked or truncated lists and rates: `sub_service_bar`, `service_distribution`, `inq_per_100_bar`, `near_over_by_bundle_bar`, `top_root_causes_bar`, `faq_coverage_bar`, `howto_by_service_bar`, `focus_{1–5}_bundle_bar` | `horizontal_bar` | `bar`, `horizontal_bar` |
| several series: `recorded_vs_true_stacked` | `bar` | `bar`, `horizontal_bar`, `stacked_bar` |
| two periods side by side: `channel_comparison_bar`, `period_comparison` | `bar` | `bar`, `horizontal_bar` |
| `bundle_service_heatmap` (data only, never drawn in Word) | `heatmap` | `heatmap` |

A pie or donut drawn from a bar chart takes the categorical palette, one colour per
slice; a pie or donut drawn as bars keeps its slice colours per bar, so a locked status
colour stays on its status.

### Response — `202`

```json
{ "job_id": "a35ca2b3339a", "status": "queued", "poll_url": "/v1/jobs/a35ca2b3339a",
  "created_at": "2026-09-28T13:20:28.889833Z", "estimated_seconds": 4900 }
```

`job_id` is also the run id: it is in every log line and every stored artefact's key.
`estimated_seconds` paces a poll loop; root-cause extraction roughly doubles it.

---

## `GET /v1/jobs/{job_id}`

```bash
curl -s localhost:8000/v1/jobs/a35ca2b3339a
```

While running:
```json
{
  "job_id": "a35ca2b3339a",
  "status": "running",
  "created_at": "2026-09-28T13:20:28Z",
  "started_at": "2026-09-28T13:20:28Z",
  "finished_at": null,
  "stage": "stage2",
  "progress": 0.31,
  "message": "Stage 2: Model classification 18/40",
  "result": null,
  "error": null
}
```

While running, `stage` is the step number the progress message names — six steps:
parse, classify, analyse, compute, narrate, build the documents. Once succeeded,
`result` holds the full bundle — see [`schema.md`](schema.md).

On failure:
```json
{
  "status": "failed",
  "error": {
    "code": "upstream_error",
    "message": "The model gateway failed during classification, so the run could not finish. …",
    "stage": "classification"
  },
  "result": null
}
```

**A poll that finds a failed job is a successful poll** — `200`, not `5xx`. The
failure belongs to the run, not to the request asking about it.

`404 job_not_found` means either no such job or one past its TTL. The two are
deliberately not distinguished; telling them apart would mean keeping expired ids
forever.

**A poll finds a job only where the job store can see it.** With
`NOVEINQ_JOB_BACKEND=local` that is the single instance that accepted it, so a
load-balanced deployment 404s its own jobs; with `table` any instance can serve any
poll. See the README's durability table.

Every code a failed job can carry:

| `code` | Meaning |
|---|---|
| `unprocessable_records` | The pipeline refused the data — no case left after the scope, say. The message says why |
| `missing_required_columns` | A required input was missing. Normally refused at the route instead |
| `stage_failed` | A step could not complete. `stage` names it: `parsing`, `classification`, `analysis`, `computing`, `narratives` or `documents` |
| `upstream_error` | The model gateway failed during the run — an outage, rate limiting, a refused call. `stage` names where. Usually worth retrying later |
| `internal_error` | Unhandled. The message names the exception type only |
| `runtime_exceeded` | The run passed `NOVEINQ_JOB_MAX_RUNTIME_SEC` and was abandoned. Applies on both the in-process and the queue path |
| `worker_restarted` | The worker died mid-run (local backend only). Abandoned, not resumed — retrying is safe |
| `request_unavailable` | A queued run could not read its stored request. Retry the run |
| `delivery_failed` | The queued message exhausted every delivery attempt. Check the worker logs for this job id |
| `cancelled` | The worker was shutting down |

**A failed job's `message` never carries exception text.** Where a stage failed on an
exception, the message says so and gives the run id; the exception itself is in the
service log under that id. Exception text can carry a fragment of a record or of a
model reply, and anyone who can poll the job can read the message. Messages the
pipeline writes itself — "no case remained after the case-type scope" — come through
as they are.

---

## `POST /v1/inquiries/sections/revise`

Change one section of a report you already have. `ReviseSectionRequest` in,
`RevisionBundle` out, on the POST — bounded by `NOVEINQ_REVISE_BUDGET_SEC` (200 s by
default, under Azure's 230 s ceiling), past which it is a `504 budget_exceeded`.

Two calls, because the decision between them is yours. **With `instruction`** the
service proposes: a per-field before/after diff, and no document. **Without it** the
service rebuilds the Word reports from the narratives you send, with no model call. A
revision nobody approved cannot reach a document.

### What to send

Nothing is re-analysed — a second run would re-classify the cases and re-detect the
FAQs, minutes of model calls and figures that could differ from the report. You send
the run back instead:

| Field | Required | Notes |
|---|---|---|
| `period`, `metrics`, `revision_basis` | yes | The bundle's (`GET /v1/jobs/{id}` → `result`), **unchanged**. `metrics` are the figures the revision is held to; `revision_basis` is what else the report printed from (`schema.md`) |
| `narratives` | yes | The report as it stands, `{ ar, en? }` — the bundle's, or that with an earlier revision merged in. A proposal needs `ar`: the Arabic is revised and the changes translated for `en` when sent. A rebuild draws one document per language sent |
| `section` | yes | `executive_summary`, `statistics`, `service_focus`, `root_causes`, `digital_content_opportunities`, `improvement_roadmap`, `conclusion` or `appendices`. Not `cover` (no prose), not a section hidden by `options.sections`, not one the run did not print — each a 422 `section_not_revisable` |
| `instruction` | propose only | Plain Arabic or English, up to 4,000 characters — «ابدأ بنسبة القنوات الرقمية», "shorten the timeliness paragraph". Blank counts as absent (a rebuild) |
| `reference_lists`, `options`, `entity` | yes | The run's, as sent (no `records`, no `comparison` — the comparison is in `metrics`; `options.comparison_basis` alone still prints its note). The required reference lists are required, as for a run (`missing_required_columns`); `settings` is refused, as for a run |

`scripts/revise_body.py` builds both bodies from the run's request and its job:

```bash
uv run python scripts/revise_body.py propose --request fixtures/happy.json --bundle job.json \
    --section statistics --instruction "ابدأ بنسبة القنوات الرقمية" -o revise.json
curl -sS -X POST localhost:8000/v1/inquiries/sections/revise \
     -H "Content-Type: application/json" --data-binary @revise.json > proposal.json
uv run python scripts/revise_body.py show --proposal proposal.json
uv run python scripts/revise_body.py accept --request revise.json --proposal proposal.json \
    --accept statistics_intro -o rebuild.json
curl -sS -X POST localhost:8000/v1/inquiries/sections/revise \
     -H "Content-Type: application/json" --data-binary @rebuild.json
```

### A proposal

```json
{
  "run_id": "5c1e0f9a2b7d",
  "section": "statistics",
  "period": { "label_ar": "الربع الثاني 2026", "label_en": "Q2 2026", "...": "..." },
  "proposal": {
    "ar": {
      "changed_fields": ["statistics_intro", "executive_summary"],
      "change_rationale": "عُدِّل الملخص التنفيذي لأنه كان يقتبس الافتتاحية السابقة.",
      "changes": {
        "statistics_intro": { "before": "…", "after": "…", "kind": "direct" },
        "executive_summary": { "before": "…", "after": "…", "kind": "coherence" }
      }
    },
    "en": { "changed_fields": ["statistics_intro", "executive_summary"], "change_rationale": "…", "changes": { "…": "…" } }
  },
  "documents": { "report": {}, "report_data": {}, "workbook": null, "labels": null },
  "usage": { "calls": 2, "by_stage": { "revision": { "…": "…" }, "translation": { "…": "…" } }, "…": "…" },
  "warnings": []
}
```

`kind` is `direct` for a field of the section named, `coherence` for a report-wide
summary field the edit left inconsistent. Accepting the direct changes without the
coherence ones is allowed, but read `change_rationale` first — that is where the model
says which summary now contradicts the section.

**The English is the translation of the Arabic change**, field for field, with the
run's glossary — the two never disagree on a finding. A field the English report does
not write for want of English names stays empty (and `english_tables_withheld` names
them). If the translation fails, the Arabic proposal stands alone with
`english_export_unavailable`.

**A part of the instruction that contradicts the data or a report rule is declined**,
and the rest carried out: relabelling the period, a figure the data does not carry, a
banned word, a staff member named negatively. `change_rationale` says what was declined
and cites the right fact. When nothing changed, `changes` is empty and
`no_changes_proposed` carries each language's rationale — a valid answer, not a failure.

### What a revision may change

The tool the model answers through carries the section's own fields and the summary
fields — `executive_summary`, `comparative_analysis`, `key_findings`,
`recommendations`, `closing_statement` — less those of a hidden section, and nothing
else: revising Section 01 cannot return Section 03 prose. Never `top_service_short`
(the cover's tile). A field whose data is absent (no transactions list → no
`transactions_ratio_narrative`; no previous period → no `comparative_analysis`) is
not in the tool either, and the prompt names it as empty for want of data.

`changed_fields` is trusted for inclusion only: a field named but returned null, or
returned unchanged, is dropped; one returned without being named is not applied.

### What a revision is held to

- **The first pass's rules for reading the data**, from the same blocks as the first
  pass's prompt: the KPI rule, and the brief each field in scope was written to
  (`narratives/prompts.py` `KPI_RULE_AR`, `field_notes`). "Expand this section" is
  answered by that brief, not by guessing what a key means.
- **The report rules no instruction lifts** (`narratives/rules.py`): style, the banned
  words, the hard rules.
- **The first pass's checklist** on what comes back: lists cleaned, fixed terms,
  conditional fields emptied, an initiative's count set from the reference it names and
  an unknown reference dropped.
- **The figures and the banned words**, checked as a run's are, with **one corrective
  retry**; what survives is `narrative_unverified_figures` / `narrative_banned_term`
  — the publish gates, as for a run. A value that does not fit its field
  (`revision_field_unusable`) is left out.

### A rebuild

Post the narratives you accepted with no `instruction`. The Word reports and their
report JSON are drawn exactly as a run draws them — an unchanged report rebuilds to the
same report JSON — and stored under a fresh `run_id`, beside the original run's, never
over them. The workbook and the labels are the run's and are not rebuilt. The prose is
printed as sent, and checked: `narrative_unverified_figures` and `narrative_banned_term`
warn before you publish. A rebuilt English report withholds tables as the run's did.
`usage` is zeros and `cost` is `0.0` (no call, not unpriced).

---

## Errors

Every failure has the same envelope:

```json
{ "error": { "code": "...", "message": "One sentence.", "detail": null } }
```

Branch on `code`, never on `message`.

| Status | `code` | Meaning |
|---|---|---|
| 400 | `unprocessable_records` | Validated, but cannot be analysed — no readable opening date, say |
| 401 | `unauthorized` | Missing or wrong `X-API-Key` |
| 404 | `job_not_found` | No such job, or it has expired |
| 422 | `missing_required_columns` | A required column, setting or the taxonomy did not arrive. `detail.fields` names each |
| 422 | `too_many_records` | The export exceeds `NOVEINQ_MAX_RECORDS` |
| 422 | `invalid_request` | The body failed schema validation |
| 422 | `section_not_revisable` | Revise: the cover, a hidden section, one the run did not print, or one none of whose fields the data can carry. `detail.section` |
| 422 | `revision_basis_unusable` | Revise: the bundle parts sent back do not fit together, or not with the reference lists. Send them unchanged |
| 404, 405 | `http_error` | No such route, or the wrong method for it. `message` is the framework's own — `Not Found`, `Method Not Allowed` |
| 500 | `internal_error` | Unhandled. The message is deliberately generic — exception text can echo customer data |
| 500 | `stage_failed` | Revise: the revision failed on our side; the log has the detail under `run_id` |
| 502 | `upstream_error` | Revise: the model gateway failed, or gave no usable revision. Retrying is safe |
| 503 | `not_configured` | Settings are missing, or there is no job store. A proposal also needs `CORE42_API_KEY` |
| 504 | `budget_exceeded` | Revise: the call ran past `NOVEINQ_REVISE_BUDGET_SEC`. Retrying is safe |

Only the revise route calls the model gateway on the request. A gateway failure in a
run happens inside the job and is reported on it, as `upstream_error`.

### `missing_required_columns`

Every missing required input, in one answer — columns first, then the reference lists' context fields, then the
taxonomy:

```json
{
  "error": {
    "code": "missing_required_columns",
    "message": "The following input field(s) were missing or unmapped: resolution_text (الحل / Resolution), reference_lists.case_type_scope (Case-type scope / نطاق أنواع الحالات).",
    "detail": {
      "fields": [
        { "field": "resolution_text", "label": "الحل / Resolution" },
        { "field": "reference_lists.case_type_scope", "label": "Case-type scope / نطاق أنواع الحالات" }
      ]
    }
  }
}
```

"Unmapped" covers a column the platform did not map onto its universal name and that
no recognised header spelling matched.

Each `detail.fields[]` entry is `{ field, label }`: the contract name and the bilingual
label. It carries no requirement code (it had an `id` — `U3`, `X4`, `OCL` — until
2026-12-20); [`schema.md`](schema.md) maps names to the Definition Sheet's codes.

### Records are never echoed

Pydantic attaches the offending record to each error as `input`. That is customer
data — for the complaints module, a named person with an identity-document number — so
`input` and `ctx` are stripped before the response is rendered. The field is still
named, so you can find what to fix.

---

## Warnings

A warning arrives **inside a successful result**, in `result.warnings`. It is
something that went wrong without costing the run.

| `code` | Meaning |
|---|---|
| `document_storage_failed` | An artefact was built but could not be stored, and is absent from `documents`. The analysis is unaffected |
| `english_export_unavailable` | No English report: the English translation did not complete. The Arabic report is unaffected; retrying is safe. Names without English never cause it (they withhold tables — next row). Not emitted when `include_english` was `false` |
| `english_tables_withheld` | The English report was produced with the tables (their charts, and the narrative blocks describing them) that print a name with no English withheld, each replaced by a note. `detail` is `{family: [names]}`: a catalogue family (`services`, `departments`, `channels`, `statuses`, `severities`, `staff` — supply `entity.catalogue.<family>`), `main_services` / `sub_classifications` (supply the taxonomy's `name_en`), `umbrellas` / `root_causes` (the run's translation of AI labels failed — retry), `frictions`, `notifications`, `faqs`, `gaps` (an analysis item without its English), or `names` (a value no family covers). Once per run |
| `arabic_tables_withheld` | The Arabic report was produced with the tables (their charts, and the narrative blocks describing them) that print a value recorded in English with no Arabic name withheld, each replaced by a note. `detail` = `{family: [values]}`; supply them as `entity.catalogue` entries `{"ar": …}` |
| `pricing_not_configured` | Tokens counted but not priced. `usage.cost` is `null` |
| `low_confidence_after_review` | Cases stayed below the review threshold (X6) even after the deep AI review. They are counted with their best labels; the methodology states how many; `classification.deep_review` and the labels document list them |
| `umbrellas_pending_confirmation` | Umbrellas were proposed this run. Store the run's umbrella set and send it back as `reference_lists.umbrellas` next period; nothing needs an admin's entry (BO, 2026-12-18). The code keeps its name |
| `narrative_unverified_figures` | After one corrective retry the prose still holds a figure not in the engine output (`detail.figures`) or a sentence that adds figures into a sum the engine did not return (`detail.combined`). **Blocking** — see *Publish gates* |
| `narrative_banned_term` | A banned word survived the corrective retry. `detail.fields` names each field and the word as written. **Blocking** — see *Publish gates* |
| `narrative_incomplete` | The model left out narrative fields even after a retry; they are empty in the report. `detail.fields` names them; in English, `detail.language_check` names those emptied because Arabic text survived the corrective retry |
| `section_omitted` | An optional input was absent, so a section or table was left out with a data note. `detail` names the section by its key (`{ section: "digital_gaps", input }`), or lists the root-cause sections asked for while `reference_lists.root_cause_extraction` is off (`{ sections, input }`) |
| `metric_gap` | Framework indicators cannot be computed from this export; the report recommends enabling the field |
| `comparison_baseline_missing` | `options.comparison_basis` was set but no `comparison` baseline was sent: the executive summary prints a note in the comparison's place. `detail: { comparison_basis }`. Also on a revision whose `metrics` carry no comparison |
| `chart_kind_not_supported` | A kind asked for in `options.chart_kinds` that the chart's data cannot take; the chart is drawn as its default. `detail: { output, requested, returned, allowed }` — `output` is the chart key. Once per chart, never for a chart the run does not draw |
| `partial_analysis` | A qualitative step (journey, FAQs, gaps, umbrellas) produced less than usual; the affected tables are thinner |
| `no_changes_proposed` | Revise: the model changed nothing. `detail` is `{language: change_rationale}` — why |
| `revision_field_unusable` | Revise: a revised field did not fit its field's shape and is left out of the proposal. `detail.fields` |

**Check `warnings` before assuming every artefact is present.**

## Publish gates

The service never publishes; the platform does. Two warnings mean the narrative must not
be published as it stands — both arrive inside a successful result, with the documents
built:

| Gate | Warning | What the service did |
|---|---|---|
| Banned words (ruling of 24 Nov 2026) | `narrative_banned_term` — `detail: { language, fields: { field: [word as written] } }` | Every form of «هيمن», «طغى / طغيان», «استأثر / استئثار»; dominate, predominant, overwhelm, surge, skyrocket, plummet — matched by stem after folding, so «وتهيمن» and "surged" are caught and "surgery", «ضغط», «تأثير» are not. «سيطر», «سيطرة», «تفوّق» are allowed. A hit goes to the narrative's one corrective retry with its field and the approved replacements; nothing is replaced in code. A word that survives is reported as written |
| Content integrity | `narrative_unverified_figures` — `detail: { language, figures, combined }` | Every figure in the prose is checked against the engine output, and every sentence that adds figures into a sum the engine did not return is held (`combined`) — joining words (together, combined, «معاً», «مجتمعة») pass only when the total's parts are written out and sum to it exactly; totalling words (in total, altogether, «إجمالاً», «بمجموع») also pass on one registered count beside percentages; "combined with" and "taken together" are not read. One corrective retry for both. It does not catch misattribution or a wrong direction |

The retry is per language: a fault in the English re-translates the English and keeps the
Arabic. The prompts' word list is built from the same constants as the check
(`narratives/terms.py`).

---

## Changes for the platform

December 2026: the service now reads the way Customer Data Analytics does — the same
chart shape, section display flags, publish gates and Word document rules — and takes
the BO's reference-list answer of 2026-12-18. A request using none of the new options
gives the same prompts and documents as before, except where a row below says otherwise.

### Request

| Input | Before | After |
|---|---|---|
| `settings` | the context fields X1–X11, beside `reference_lists` | **one object (2026-12-23)**: every context field moves into `reference_lists`, beside the taxonomy, as the platform's configuration lists them together (`ReferenceLists` extends `TenantSettings`). A `settings` object → 422 naming `reference_lists`, on a run and on a revision. Missing-field names read `reference_lists.<field>`. Complaints the same |
| `settings.timeliness_target_working_days` | one number of working days, required | **`reference_lists.deadline_registry` (2026-12-23)**, complaints' deadline registry: `[{ key, name_ar, name_en?, severity_values[], target, unit, kpi_target_pct? }]`, required. A case's class is the one listing its severity, else the class listing none (every other case). The printed target and the indicators measured from timestamps read it; a framework's `timeliness_working_days` / `resolution_working_days` still sets one target for all. The old field → 422 naming the replacement. A one-row, 2-working-day registry gives byte-identical prompts and documents (stub run, before and after) |
| `reference_lists.taxonomy` | the catalogue, or the preset `adpf_codebook_v1` | the tenant's own catalogue only (no client presets); a preset name → 422. ADPF sends its codebook as its taxonomy |
| `reference_lists.taxonomy.recurring_situations` | — (taken from code for ADPF) | the codebook's recurring-situation wording |
| `reference_lists.transaction_crosswalk` | — | volume service name → taxonomy main service |
| `reference_lists.vocabulary` | wording overrides; a default list when omitted | gone (ignored). Banned words are the platform's; names are the tenant's own value names |
| `reference_lists.guidebook` | its text | also `file`, `document_type`, `edition`, `document_date`, `language`; details without text → the gap table is omitted with a note |
| `options.sections` | a list of section names | `{section: {show, show_table, show_chart}}` (CDA's `SectionDisplay`). The cover and the methodology cannot be hidden; at least one other section stays shown; unknown section or flag → 422. The list shape is refused |
| `options.chart_kinds` | — | `{chart key: kind}`; unknown key or kind → 422; a kind the chart cannot take → its default + `chart_kind_not_supported` |
| required columns | U1–U4, U9 | U1–U3, U9 (2026-12-23): `case_type` is optional. Every optional column is CDA's *not supplied* (key in no record) or *empty* (blank everywhere): a fixed note replaces each table standing on it, its paragraph is not written, its outputs are absent with the reason, `metrics.DATA_GAPS` names it. Before, a missing channel or service-tag column dropped its subsection silently |
| `history`, `comparison_basis` (in `settings`) | stored snapshots, the basis a setting defaulting to `previous_period` | **refused (2026-12-23)** with a 422 naming the replacement: `comparison` (the previous `snapshot`, sent back as it came) and `options.comparison_basis` (no default). A baseline without a basis → 422; a basis without a baseline → a note and `comparison_baseline_missing`. The changes are computed by the engine (`{current, baseline, change, change_pct}`) and quoted, not worked out by the writer; the comparison table prints whenever there is a baseline (before: only when the paragraph was written) |
| `entity.catalogue` | — | English names for recorded values, per family (CDA's `TenantCatalogue`); since 2026-12-23 an entry may also be `{en?, ar?}`: `ar` names a value recorded in English in the Arabic report, before the platform's channel names. A value recorded in English with no Arabic name now withholds its table, chart and narrative block from the Arabic report (`arabic_tables_withheld`); before, it printed in English inside the Arabic report |
| `working_calendar`, `public_holidays` (in `settings`) | a string, `"Sun–Thu 07:30–15:30"` by default, and a list of dates | **one object (2026-12-23)**, the client profile's entity calendar: `weekend_days` (default `["sat", "sun"]`: Monday to Friday, where it was Sunday to Thursday), `working_hours` `{from, to}` (optional, default 07:30–15:30 — the profile screen has no hours, but the TAMM classification indicator counts working hours) and `holidays` `[{name, from, to}]`, both dates included. The string form and `public_holidays` → 422 naming the replacement. It is used only for the framework indicators measured from timestamps (the headline timeliness reads `sla_status`), so a default request's prompts and documents are unchanged |
| `POST /v1/inquiries/sections/revise` | — | CDA's section revision, adapted: propose with `instruction`, rebuild without. The body carries the run back (the bundle's `period`, `metrics`, `narratives`, `revision_basis` and the run's `reference_lists`, `options`, `entity`) instead of the records, because this service cannot re-analyse cheaply or reproducibly. Answered on the POST, not as a job. The Arabic is revised and the English translated from it, where CDA revises each language |

### Response

| Output | Before | After |
|---|---|---|
| `charts[]` | own kind names, `output_id`, spec-level `colors` | **gone (2026-12-23)** — each chart is `outputs[key].chart`, CDA's `ChartSpec`: kinds `bar` (columns), `horizontal_bar`, `pie`, `donut`, `line`, `stacked_bar`, `heatmap`, echoing what is drawn; colours per series; `values` hold null for a gap (they were 0); `categories_en` may hold null (a name with no English) |
| `outputs` | — | **new (2026-12-23)**, CDA's outputs layer: every figure and chart by key, always every key, `status`, `absence_reason`, `value` / `breakdown` with denominators, `data_notes`, `source`, `chart`. Not changed by `options.sections` |
| `sections` | — | every section: `status`, `absence_reason`, `display` echo, `narrative_fields`, `outputs` (its output keys), `tables`, `charts`, `data_notes`, `title_ar` / `title_en`; `executive_summary` also `changes` with a baseline |
| English report | withheld whole when a taxonomy name lacked English (`english_export_unavailable`) | always produced; a table or chart printing a name with no English is replaced by a note (`english_tables_withheld`, `detail: {family: [names]}`); `english_export_unavailable` now means only that the translation did not complete |
| new warnings | — | `narrative_banned_term` (blocking), `chart_kind_not_supported`, `english_tables_withheld`; `narrative_unverified_figures` gains `detail.combined` (blocking) and `narrative_incomplete` `detail.language_check` |
| warning details | requirement codes (`outputs: ["O4", …]`, `section: "S5.1"`) | metric keys, section keys and field names |
| `umbrellas_pending_confirmation` | asked a Domain Admin to confirm | asks the platform to store the set and send it back; same code |
| 422 `missing_required_columns` | `detail.fields[]: {field, id, label}` | `{field, label}` |
| errors | the unknown-section and job-not-found messages echoed the value sent | no error echoes a request value |
| report data | cover tiles' `output_id`; charts' `output_id` | gone |
| Arabic Word document | — | signed numbers and ranges isolated (they printed reversed in Word); a slash-date range printed with «إلى»; bold Arabic (table headers) prints bold; sizes as before. Section numbers stay fixed when a section is hidden |
| narratives | banned words silently replaced; tenant vocabulary applied | nothing replaced: a banned word goes to the one corrective retry, a survivor is `narrative_banned_term`; no vocabulary |
| workbook | headers prefixed with requirement codes | labels only |
| methodology: classification quality | a «جودة التصنيف» sub-heading with a provenance table and donut (`classification_quality`) | one line after the methodology note, as in the sample output; the table and the chart are gone, so `options.chart_kinds` naming `classification_quality` → 422. The methodology note no longer restates it |
| `revision_basis` | — | on the bundle: what a section revision needs from the run besides `metrics` and `narratives`. Send it back unchanged |
| revise warnings and errors | — | `no_changes_proposed`, `revision_field_unusable`; 422 `section_not_revisable` and `revision_basis_unusable`, 502, 504 on the revise route |

### Open with the business owner

Rulings this migration superseded (Lena, 2026-12-18):
1. English names: the platform's 24 Nov 2026 per-table rule replaces the Domain 01 whole-report rule.
2. Banned words: the 24 Nov 2026 list now applies here; «سيطرة» is allowed (the old list banned it), and a survivor blocks publication instead of being replaced.
3. Arabic documents: bold Arabic text (table headers) now prints bold; sizes are pinned to what Word drew before.

Open questions:
0. Required columns (2026-12-23): the Prerequisites list U4 `case_type` as required; it is now optional (every case in scope, the reclassification rate not measured), so that only what classification cannot run without is required. Confirm.
1. ADPF's measured accuracy (main service 76.6%) comes from its full codebook — signals, 111 examples, the crosswalk. The BO's sample taxonomy is names only, which has not been measured.
2. ADPF transactions: the rows sum to 55,492 and the file's total says 141,506, so inquiries per 100 transactions is 19.2 from the rows (the BO is checking with ADPF).
3. The guidebook's text: the sample carries only the document's details; how does the text reach the service?
4. The classifier's root-cause rules still give ADPF-flavoured examples («الصندوق», «(جهة عمل)»). Keep them, or make them tenant data?
5. The entity's closing statement is Arabic only and prints in the English conclusion.
6. The service-name crosswalk: the Domain Configuration Journey has one table (TA-08, a name in the CRM *or* the transactions file → taxonomy main service). The service needs it configured as two fields, because the two names are matched at different steps: `reference_lists.taxonomy.crm_service_map` (CRM service tag → main service, read by the recorded-vs-true comparison) and `reference_lists.transaction_crosswalk` (transactions-file name → main service, read only by inquiries per 100 transactions).

---

## Authentication

When `NOVEINQ_API_KEY` is set, every `/v1` route requires it in `X-API-Key`. Unset
means unenforced, which is right behind something that already authenticates: on Azure
Functions the platform checks `x-functions-key` first, so `NOVEINQ_API_KEY` is
normally left unset there.

`NOVEINQ_API_KEY` never gates `/health` or `/ready`. **On Azure the function key does**: the platform checks `x-functions-key` on every route before a request reaches the app, so probes must send it too.

---

## Fetching the artefacts

The result carries **references, not bytes**. There is no download route: this service
does not serve file content.

```json
"documents": {
  "report":      { "ar": { "url": "...", "container": "inquiries-reports", "key": "..." } },
  "workbook":    { "url": "...", "key": "..." },
  "report_data": { "ar": { "url": "...", "key": "..." } }
}
```

A hosted caller fetches `url`. An on-prem caller that holds its own storage
credentials — and has no reason to trust a URL we minted — resolves `container` +
`key` itself. Both describe the same object.

What `url` is depends on the storage backend:

| Backend | `url` | `expires_at` |
|---|---|---|
| `blob` (Azure) | An https link with a read-only SAS token. Anyone holding it can download the file, with no Azure access of their own | When the token expires — `NOVEINQ_STORAGE_SAS_TTL_SEC`, a week by default |
| `blob`, connection string without `AccountKey` | The plain blob URL. Only someone with their own access to the account can open it | `null` |
| `local` (on-prem) | A `file:` URI on the service's own disk | `null` |
| `local` with `NOVEINQ_STORAGE_PUBLIC_BASE_URL` | `<base>/<container>/<key>`, fetchable from whatever serves the folder | `null` |

Fetch before `expires_at`. A link that has expired cannot be renewed through this API;
the object is still in storage under its `key`.

For local testing, serving the folder is enough:

```bash
python -m http.server 10000 -d .data/storage
```

Keys are laid out widest-first, so prefix listings are the useful ones:

```
<entity-slug>/<period-start>/<run-id>/report_ar.docx
```
