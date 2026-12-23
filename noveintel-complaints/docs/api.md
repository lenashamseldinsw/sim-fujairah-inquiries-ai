# API reference — Complaints Analytics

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
POST /v1/complaints/validate    →  200   free, milliseconds, no model call
POST /v1/complaints             →  202   { job_id, poll_url, estimated_seconds }
GET  /v1/jobs/{job_id}          →  200   { status, progress, result?, error? }
                                          poll until status is terminal
```

`queued` and `running` mean poll again. `succeeded`, `failed` and `cancelled` are
terminal; a further poll tells you nothing new.

A run takes minutes. Poll every 10–15 seconds; polling every second only adds load.

Revising one section of a finished report is two calls to one route, answered on the
POST (tens of seconds, not a job):

```
POST /v1/complaints/sections/revise  + instruction  →  200   { proposal }    one Arabic call + its translation
POST /v1/complaints/sections/revise  − instruction  →  200   { documents }   no model call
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

Never gated by `NOVECOMP_API_KEY`.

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
  "storage": { "backend": "local", "container": "complaints-reports", "available": true },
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

## `POST /v1/complaints/validate`

Parses the payload alone — header recognition, artefact rows, duplicates, the
complaints scope, redaction — checks every required column and resolves the period.
**No model call, no cost, milliseconds.**

```bash
curl -s -X POST localhost:8000/v1/complaints/validate \
     -H 'content-type: application/json' -d @fixtures/happy.json
```
```json
{
  "total_cases": 241,
  "period": { "granularity": "annual", "index": 1, "year": 2025, "start": "2025-01-01",
              "end": "2025-12-30", "label_ar": "عام 2025", "label_en": "FY 2025" },
  "parse_log": {
    "records_received": 241, "artefact_rows_dropped": 0, "duplicates_removed": 0,
    "scope_excluded": {}, "in_scope_total": 241,
    "columns_mapped": ["case_id", "description", "resolution_text", "case_type", "crm_service", "..."],
    "columns_unmapped": [], "columns_present_but_empty": [],
    "label_columns_supplied": [], "system_columns_dropped": [],
    "sensitive_columns_excluded": ["resolved_by"], "scope": "complaints"
  },
  "taxonomy": "complaint_categories",
  "root_cause_extraction": false
}
```

A `200` means the run will be **accepted**: every required input arrived and the period
resolves. It is not a promise the run succeeds — classification and the narrative
depend on the gateway.

Refusals are the ones a run would hit: `422 missing_required_columns` naming every
missing input, and `400 unprocessable_records` when no `opened_datetime` is readable.

---

## `POST /v1/complaints`

Accepts a run. Returns `202` immediately — **not a report**. Required inputs and the
period are checked first, so a request that cannot run is refused here rather than
failing as a job minutes later.

```bash
curl -s -X POST localhost:8000/v1/complaints \
     -H 'content-type: application/json' -H 'X-API-Key: ...' -d @fixtures/happy.json
```

### Request

```json
{
  "records": [
    {
      "رقم الطلب": "228344",
      "تاريخ الإنشاء": "2025-04-21 10:22:23",
      "تاريخ إغلاق الطلب": "2025-04-25 08:10:35",
      "نوع المكالمة": "شكاوى",
      "تفاصيل الطلب": "…",
      "الحل": "…",
      "الخدمة": "أخرى",
      "الخدمة الرئيسيه": "خدمات التطبيق الذكي",
      "شدة الطلب": "طلب حرج",
      "الحالة": "تم الموافقة على الحل",
      "إغلاق الطلب خلال الوقت المحدد": "نعم",
      "قناه تقديم الخدمة": "تطبيق الهاتف",
      "الإداره العامة": "الإدارة العامة للعمليات"
    }
  ],
  "reference_lists": {
    "source_system": "CRM",
    "working_calendar": {
      "weekend_days": ["sat", "sun"],
      "holidays": [
        { "name": "New Year's Day", "from": "2026-01-01", "to": "2026-01-01" },
        { "name": "Commemoration Day and National Day", "from": "2026-12-01", "to": "2026-12-03" }
      ]
    },
    "duplicate_keywords": ["مكرر"],
    "root_cause_extraction": false,
    "taxonomy": { "id": "complaint_categories", "categories": [{ "name_ar": "شكاوى أمنية وجنائية", "name_en": "Security and criminal complaints" }, "…"] },
    "deadline_registry": [
      { "key": "urgent",  "name_ar": "عاجلة",  "name_en": "Urgent",  "severity_values": ["طلب حرج"],    "target": 24, "unit": "calendar_hours", "kpi_target_pct": 100 },
      { "key": "normal",  "name_ar": "عادية",  "name_en": "Normal",  "severity_values": ["طلب روتيني"], "target": 5,  "unit": "working_days",   "kpi_target_pct": 100 },
      { "key": "complex", "name_ar": "معقدة",  "name_en": "Complex", "severity_values": ["طلب معقد"],   "target": 15, "unit": "working_days",   "kpi_target_pct": 100 }
    ],
    "status_values": { "تم الموافقة على الحل": "approved", "طلب مرفوض": "rejected", "طلب منجز": "completed" },
    "rejection_keywords": { "مكرر": "duplicate", "خارج الاختصاص": "out_of_jurisdiction" },
    "faq_catalogue": [{ "question_ar": "كيف أتابع بلاغاً قدمته سابقاً؟" }],
    "guidebook": { "title": "دليل الخدمات", "pages": 160, "year": "2025", "entries": [{ "title": "…", "text": "…" }] }
  },
  "comparison": { "label_ar": "عام 2024", "label_en": "FY 2024", "total_cases": 230,
                  "on_time_pct": 88.1, "digital_share_pct": 93.5, "formal_rejection_rate": 31.0 },
  "options": { "language": "ar", "include_english": true, "comparison_basis": "previous_period", "granularity": null,
               "sections": { "customer_journey": { "show": true }, "digital_gaps": { "show": true },
                             "ai_use_cases": { "show": true } }, "chart_kinds": {} },
  "entity": {
    "name_ar": "…", "name_en": "…",
    "logo_base64": "data:image/png;base64,...",
    "brand": { "primary": "#201853", "secondary": "#7E2362" },
    "closing_statement": "رؤية الجهة …"
  }
}
```

Every setting and the categories have their documented default, so the smallest valid
body is `records` and `entity`.

**Required inputs** — the columns `case_id` (U1), `description` (U2), `resolution_text`
(U3) and `opened_datetime` (U9), which classification cannot run without. A column is
present when any record carries it. A blank cell in a present column is not a refusal: a
blank `case_id` marks an export artefact row (dropped and counted in the parse log); a
blank description or resolution degrades that case to «لم يُزوَّد». `crm_service` (U5) was
required until 2026-12-23 (BO v1.1 §3); without it the service distribution is not drawn
and the category rules lean on the text.

**Send what the export has; leave out what it does not** (the CDA domain's method). The
key is the column, the value is the cell:

- **Leave a key out of every record** when the export does not have the column. Each
  table standing on it — channels (U8), the handling outcome (U12), SLA compliance by
  class (U7 **and** U10: either one missing), departments (U13), owners (U14, with X9),
  timeliness by bundle — prints a fixed note in its place: «لم يُزوَّد حقل «…»؛ وعليه لا
  يحتوي هذا الجدول على بيانات.» / "The '…' column was not supplied, so the table has no
  rows." Its paragraph is not written (nor paid for), its chart goes, its outputs are
  `absent` / `not_supplied`, and `metrics.DATA_GAPS` names it.
- **Send `null`** for a blank cell. A column blank in every record gets the "holds no
  values" note, `no_data`, and the methodology's «لم يُزوَّد —» field row.
- A section all of whose tables have a gap of one kind prints as one note. The writer is
  told what the report leaves out (`OMITTED_TOPICS`) so no other paragraph mentions it.

A column gap raises no warning — its note, `DATA_GAPS` and `outputs` say it.
`section_not_available` now names a missing reference list: without the deadline registry
the SLA subsection reads "not available", without the status values the handling outcome
and the formal rejection rate do. [`schema.md`](schema.md#columns-and-absence-the-cda-domains-method)
has every table and its columns. Other optional inputs stay graceful: without the
guidebook the gap table is omitted with a data note; without the satisfaction figure
(X15) its line reads "not measured"; an indicator the export lacks becomes a
fixed-wording recommendation, never a zero. Without a public-holiday list working days
are counted on the working week alone, and the methodology says so.

**The comparison** (the CDA domain's shape). Send `comparison` — the previous run's
`snapshot`, as it came — with `options.comparison_basis` (`previous_period` or
`same_period_last_year`). The engine works out each change, `{current, baseline, change,
change_pct}`, returned on `sections.executive_summary.changes` and quoted by the
comparison paragraph. A baseline without a basis is a `422`; a basis without a baseline
prints a note in the comparison's place («لا تتوفر بيانات الفترة السابقة للمقارنة.») with a
`comparison_baseline_missing` warning; neither leaves the comparison out silently.
`history` and a `comparison_basis` in the reference lists are refused with a `422` saying where each
went.

**`entity` is required and has no tenant defaults.** Without `brand` the report uses the
documented NoveAI palette. Send the logo as `logo_base64`.

**`include_english=false`** skips the English translation and document. The narrative
is written once, in Arabic, in three groups side by side; each group's English
translation starts the moment that group is final.

**English names per table** (platform ruling of 2026-11-24; Lena, 2026-12-18 — it replaces
Domain 01's whole-report rule). The engine never translates or transliterates a tenant
name. A name's English comes from the categories' `name_en`, the SLA registry's `name_en` (a class without one prints its key), the platform's fixed vocabulary (contact
types, provenance, outcomes, rejection reasons, SLA bands, recognised channels, months), `entity.catalogue` (folded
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

The reference tenant records one channel by the system's English acronym, «NCRM»: without
`{"channels": {"NCRM": {"ar": "NCRM"}}}` (or the Arabic name it prefers) its Arabic channel
table, chart and paragraph are withheld.

Recorded services, departments and severities are no longer machine-translated (they
were before this rule): the reference tenant records them in Arabic only, so without a
catalogue the departments table, the severity table, the SLA registry table and the two
recorded-service charts are Arabic-report-only.

**`sections`** says what each report section shows (Module 06; CDA's `SectionDisplay`),
keyed by section — the key or its printed title in Arabic or English; case, spacing,
hyphens and Arabic diacritics do not matter. Each entry is `{ "show", "show_table",
"show_chart" }`, every flag `true` by default.

```json
"sections": {
  "التحديات في رحلة المتعامل": { "show": true },
  "statistics": { "show_chart": false },
  "conclusion": { "show": false }
}
```

| Key | Title | Left out of the map |
|---|---|---|
| `executive_summary` | الملخص التنفيذي · Executive summary | shown |
| `statistics` | الإحصاءات العامة وخريطة تصنيف الشكاوى · General statistics and complaint classification map | shown |
| `category_focus` | تركيز فئات الشكاوى ذات الأولوية · Priority category focus | shown with X8 |
| `root_causes` | الأسباب الجذرية وارتباطها بفئات الشكاوى · Root causes and their link to complaint categories | shown with X8 |
| `customer_journey` | التحديات في رحلة المتعامل · Challenges in the customer journey | **off** (optional) |
| `digital_gaps` | تحليل الفجوات الرقمية · Digital gap analysis | **off** (optional) |
| `digital_transformation` | خطة التحويل الرقمي · Digital transformation plan | shown |
| `ai_use_cases` | حالات الاستخدام المدعومة بالذكاء الاصطناعي · AI-powered use cases | **off** (optional) |
| `improvement_roadmap` | خارطة الطريق التحسينية المقترحة · Proposed improvement roadmap | shown |
| `conclusion` | الخلاصة — من البيانات إلى القرار · Conclusion — from data to decision | shown |
| `appendices` | الملاحق · Appendices | shown |
| `cover`, `methodology` | الغلاف والمؤشرات · منهجية التحليل وطبيعة المصادر | always printed in full |

- **An optional section is off unless an entry shows it**: `{"customer_journey": {"show":
  true}}` (or any entry without `show: false`) switches it on. A core section left out
  is shown in full.
- **Any section may be hidden but the cover and the methodology** (Lena's ruling of
  2026-12-18, superseding C-12's mandatory core). `show: false` leaves the section out
  of both Word reports and the report data and returns its narrative fields empty; its
  figures are still computed and stay in `metrics`, because the sections that remain
  draw on them. Any flag `false` on the cover or the methodology (by `methodology` or
  its title) is a `422`. With `appendices` hidden the methodology prints alone, after
  the last section (`key: "methodology"`); the appendices' flags never touch it. Every
  section hidden is a `422`: at least one besides the cover and the methodology must
  stay shown.
- **`show_table: false`** leaves out the section's tables with the notes printed under
  them; **`show_chart: false`** its charts (titles included). Display only, as in CDA:
  `outputs` is not changed — `outputs[key].chart` is still returned for the dashboard.
  Paragraphs and data notes stay; a sub-heading left with nothing under it goes. Neither
  flag changes the prompts.
- **Numbers stay fixed.** A numbered section keeps the number it has in the full report
  — the core and the optional sections switched on — when one is hidden or has no data,
  so the gap shows. Without root-cause extraction the full report has no 02–03 and the
  others close up; an optional section that is off leaves no gap.
- `category_focus` and `root_causes` need `reference_lists.root_cause_extraction`; named
  without it they are left out with a `section_omitted` warning.
- **Refusals never echo what was sent.** An unknown section or flag, a flag that is not
  true or false, a section named twice, or a list instead of the map is a
  `422 invalid_request` with a fixed message.

The bundle's `sections` says, per section, what the run printed — see
[`schema.md`](schema.md#sections).

A section that is off costs nothing in the narrative: its fields are left out of the
writing and translation tools, the data only it reads is left out of the prompt. The
qualitative analysis runs whenever a section that needs it is shown, and the default core
needs it: the journey analysis (the
frictions, the notification opportunities and so the preventable count) for Section 04,
the roadmap, the conclusion and the appendices; FAQ detection for Section 04 and the
roadmap; the guidebook gaps only when `digital_gaps` is on.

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
| `category_bar`, `bundle_bar` | `horizontal_bar` | `bar`, `horizontal_bar`, `pie`, `donut` |
| `channel_donut`, `outcome_donut`, `severity_mix`, `actual_type_mix` | `pie` | `bar`, `horizontal_bar`, `pie`, `donut` |
| ranked or truncated lists and rates: `service_distribution`, `crm_main_service_bar`, `department_distribution`, `frictions_bar`, `preventable_bar`, `top_root_causes_bar`, `late_by_bundle_bar`, `focus_{1–5}_bundle_bar` | `horizontal_bar` | `bar`, `horizontal_bar` |
| several series: `sla_by_class_stacked` | `bar` | `bar`, `horizontal_bar`, `stacked_bar` |
| two periods side by side: `channel_comparison_bar`, `period_comparison` | `bar` | `bar`, `horizontal_bar` |
| `bundle_category_heatmap` (data only, never drawn in Word) | `heatmap` | `heatmap` |

A pie or donut drawn from a bar chart takes the categorical palette, one colour per
slice; a pie or donut drawn as bars keeps its slice colours per bar, so a locked status
colour stays on its status.

### Response — `202`

```json
{ "job_id": "a35ca2b3339a", "status": "queued", "poll_url": "/v1/jobs/a35ca2b3339a",
  "created_at": "2026-11-16T13:20:28.889833Z", "estimated_seconds": 240 }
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
`NOVECOMP_JOB_BACKEND=local` that is the single instance that accepted it, so a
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
| `runtime_exceeded` | The run passed `NOVECOMP_JOB_MAX_RUNTIME_SEC` and was abandoned. Applies on both the in-process and the queue path |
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

## `POST /v1/complaints/sections/revise`

Change one section of a report you already have. `ReviseSectionRequest` in,
`RevisionBundle` out, on the POST — bounded by `NOVECOMP_REVISE_BUDGET_SEC` (200 s by
default, under Azure's 230 s ceiling), past which it is a `504 budget_exceeded`.

Two calls, because the decision between them is yours. **With `instruction`** the
service proposes: a per-field before/after diff, and no document. **Without it** the
service rebuilds the Word reports from the narratives you send, with no model call. A
revision nobody approved cannot reach a document.

### What to send

Nothing is re-analysed — a second run would re-classify the complaints, re-group the
topics and re-detect the FAQs, minutes of model calls and figures that could differ from the report. You send
the run back instead:

| Field | Required | Notes |
|---|---|---|
| `period`, `metrics`, `revision_basis` | yes | The bundle's (`GET /v1/jobs/{id}` → `result`), **unchanged**. `metrics` are the figures the revision is held to; `revision_basis` is what else the report printed from (`schema.md`) |
| `narratives` | yes | The report as it stands, `{ ar, en? }` — the bundle's, or that with an earlier revision merged in. A proposal needs `ar`: the Arabic is revised and the changes translated for `en` when sent. A rebuild draws one document per language sent |
| `section` | yes | `executive_summary`, `statistics`, `category_focus`, `root_causes`, `digital_transformation`, `improvement_roadmap`, `conclusion`, `appendices`, or an optional section switched on — `customer_journey`, `digital_gaps`, `ai_use_cases`. Not `cover` (no prose), not a section hidden by `options.sections` (an optional one left off among them), not one the run did not print — each a 422 `section_not_revisable` |
| `instruction` | propose only | Plain Arabic or English, up to 4,000 characters — «ابدأ بنسبة الرفض الرسمي», "shorten the on-time closure paragraph". Blank counts as absent (a rebuild) |
| `reference_lists`, `options`, `entity` | yes | The run's, as sent (no `records`, no `comparison` — the comparison is in `metrics`; `options.comparison_basis` alone still prints its note). The categories are optional, as for a run: without them the neutral set applies. `settings` is refused, as for a run |

`scripts/revise_body.py` builds both bodies from the run's request and its job:

```bash
uv run python scripts/revise_body.py propose --request fixtures/happy.json --bundle job.json \
    --section statistics --instruction "ابدأ بنسبة الرفض الرسمي" -o revise.json
curl -sS -X POST localhost:8000/v1/complaints/sections/revise \
     -H "Content-Type: application/json" --data-binary @revise.json > proposal.json
uv run python scripts/revise_body.py show --proposal proposal.json
uv run python scripts/revise_body.py accept --request revise.json --proposal proposal.json \
    --accept statistics_intro -o rebuild.json
curl -sS -X POST localhost:8000/v1/complaints/sections/revise \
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
else: revising Section 01 cannot return Section 03 prose. Never `top_category_short`
(the cover's tile). An optional section's fields are the narrative's second part
(`sections`) and are revised and translated the same way. A field whose data is absent
(no department column → no `departments_narrative`; no previous period → no
`comparative_analysis`; nothing formally rejected → no `rejection_reasons_narrative`)
is not in the tool either, and the prompt names it as empty for want of data.

`changed_fields` is trusted for inclusion only: a field named but returned null, or
returned unchanged, is dropped; one returned without being named is not applied.

### What a revision is held to

- **The first pass's rules for reading the data**, from the same blocks as the first
  pass's prompt: the KPI rule, and the brief each field in scope was written to
  (`narratives/prompts.py` `KPI_RULE_AR`, `field_notes`), filled as the run filled them
  (the initiative count, the published FAQs). "Expand this section" is answered by that
  brief, not by guessing what a key means.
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
| 422 | `missing_required_columns` | A required column (U1, U2, U3, U9) did not arrive. `detail.fields` names each |
| 422 | `too_many_records` | The export exceeds `NOVECOMP_MAX_RECORDS` |
| 422 | `invalid_request` | The body failed schema validation |
| 422 | `section_not_revisable` | Revise: the cover, a hidden section, one the run did not print, or one none of whose fields the data can carry. `detail.section` |
| 422 | `revision_basis_unusable` | Revise: the bundle parts sent back do not fit together, or not with the reference lists. Send them unchanged |
| 404, 405 | `http_error` | No such route, or the wrong method for it. `message` is the framework's own — `Not Found`, `Method Not Allowed` |
| 500 | `internal_error` | Unhandled. The message is deliberately generic — exception text can echo customer data |
| 500 | `stage_failed` | Revise: the revision failed on our side; the log has the detail under `run_id` |
| 502 | `upstream_error` | Revise: the model gateway failed, or gave no usable revision. Retrying is safe |
| 503 | `not_configured` | Settings are missing, or there is no job store. A proposal also needs `CORE42_API_KEY` |
| 504 | `budget_exceeded` | Revise: the call ran past `NOVECOMP_REVISE_BUDGET_SEC`. Retrying is safe |

Only the revise route calls the model gateway on the request. A gateway failure in a
run happens inside the job and is reported on it, as `upstream_error`.

### `missing_required_columns`

Every missing required column, in one answer:

```json
{
  "error": {
    "code": "missing_required_columns",
    "message": "The following input field(s) were missing or unmapped: case_id (رقم الطلب / Case ID), resolution_text (الحل / Resolution).",
    "detail": {
      "fields": [
        { "field": "case_id", "label": "رقم الطلب / Case ID" },
        { "field": "resolution_text", "label": "الحل / Resolution" }
      ]
    }
  }
}
```

"Unmapped" covers a column the platform did not map onto its universal name and that
no recognised header spelling matched.

Each `detail.fields[]` entry is `{ field, label }`: the contract name and the bilingual
label. It carries no requirement code (it had an `id` — `U1`, `U5` — until 2026-12-20);
[`schema.md`](schema.md) maps names to the Definition Sheet's codes.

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
| `english_tables_withheld` | The English report was produced with the tables (their charts, and the narrative blocks describing them) that print a name with no English withheld, each replaced by a note. `detail` is `{family: [names]}`: a catalogue family (`services`, `departments`, `channels`, `statuses`, `severities`, `staff` — supply `entity.catalogue.<family>`), `categories` (supply the categories' `name_en`), `umbrellas` / `root_causes` (the run's translation of AI labels failed — retry), `frictions`, `notifications`, `faqs`, `gaps` (an analysis item without its English), or `names` (a value no family covers). Once per run |
| `arabic_tables_withheld` | The Arabic report was produced with the tables (their charts, and the narrative blocks describing them) that print a value recorded in English with no Arabic name withheld, each replaced by a note. `detail` = `{family: [values]}`; supply them as `entity.catalogue` entries `{"ar": …}` |
| `pricing_not_configured` | Tokens counted but not priced. `usage.cost` is `null` |
| `low_confidence_after_review` | Cases stayed below the review threshold (X6) even after the deep AI review. They are counted with their best labels; the methodology states how many; `classification.deep_review` and the labels document list them |
| `umbrellas_pending_confirmation` | Umbrellas were proposed this run. Store the run's umbrella set and send it back as `reference_lists.umbrellas` next period; nothing needs an admin's entry (BO, 2026-12-18). The code keeps its name |
| `narrative_unverified_figures` | After one corrective retry the prose still holds a figure not in the engine output (`detail.figures`) or a sentence that adds figures into a sum the engine did not return (`detail.combined`). **Blocking** — see *Publish gates* |
| `narrative_banned_term` | A banned word survived the corrective retry. `detail.fields` names each field and the word as written. **Blocking** — see *Publish gates* |
| `narrative_incomplete` | The model left out narrative fields even after a retry; they are empty in the report. `detail.fields` names them; in English, `detail.language_check` names those emptied because Arabic text survived the corrective retry |
| `section_omitted` | An optional input was absent (the guidebook: `{ section: "digital_gaps", input }`), or a root-cause section was asked for while `reference_lists.root_cause_extraction` (X8) is off (`{ sections, input }`), so it was left out with a data note |
| `section_not_available` | A reference list is missing — the deadline registry, or the status values: timeliness, or the handling outcome and the rejection rate, read "not available". `detail.outputs` names the `metrics` keys affected — `TIMELINESS`, `SLA_BANDS`, `SLA_BY_CLASS` (O4, O10, O32), or `OUTCOME`, `REJECTION`, `REJECTION_REASONS` (O27–O29) — and `detail.inputs` the fields or reference lists missing (`severity`, `closed_datetime`, `reference_lists.deadline_registry`; `status`, `reference_lists.status_values`). A missing column alone no longer raises it (2026-12-23): its gap note, `metrics.DATA_GAPS` and `outputs` say it. Until 2026-12-20 `outputs` carried the codes |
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
| `settings` | the context fields X1–X16, beside `reference_lists` | **one object (2026-12-23)**: every context field moves into `reference_lists`, beside the categories and the deadline registry, as the platform's configuration lists them together (`ReferenceLists` extends `TenantSettings`). A `settings` object → 422 naming `reference_lists`, on a run and on a revision. Inquiries the same. A request using defaults gives byte-identical prompts and documents (stub run, before and after) |
| `reference_lists.taxonomy` | a list, or the preset `complaint_categories_v1` (the default) | the tenant's own list only; a preset name → 422; none sent → the platform's neutral categories |
| `reference_lists.deadline_registry` | `settings.sla_classes`, with one tenant's classes as default | a reference list with no default; missing → timeliness reads "not available" (`section_not_available`) |
| `reference_lists.status_values`, `rejection_keywords` | `settings.status_vocabulary`, with one tenant's values as default | `{status: approved\|rejected\|completed}` and `{keyword: duplicate\|out_of_jurisdiction}`, no defaults; missing status values → the outcome and rejection rate read "not available" |
| `reference_lists.vocabulary` | wording overrides; a default list when omitted | gone (ignored). Banned words are the platform's; names are the tenant's own value names |
| `reference_lists.guidebook` | its text | also `file`, `document_type`, `edition`, `document_date`, `language`; details without text → the gap table is omitted with a note |
| `options.sections` | a list of section names | `{section: {show, show_table, show_chart}}` (CDA's `SectionDisplay`). The cover and the methodology cannot be hidden; at least one other section stays shown; unknown section or flag → 422. The list shape is refused |
| `options.chart_kinds` | — | `{chart key: kind}`; unknown key or kind → 422; a kind the chart cannot take → its default + `chart_kind_not_supported` |
| `entity.catalogue` | — | English names for recorded values, per family (CDA's `TenantCatalogue`); since 2026-12-23 an entry may also be `{en?, ar?}`: `ar` names a value recorded in English in the Arabic report, before the platform's channel names. A value recorded in English with no Arabic name now withholds its table, chart and narrative block from the Arabic report (`arabic_tables_withheld`); before, it printed in English inside the Arabic report |
| required columns | U1–U3, U5, U9 | U1–U3, U9 (2026-12-23): `crm_service` is optional. Every optional column is CDA's *not supplied* (key in no record) or *empty* (blank everywhere): a fixed note replaces each table standing on it, its paragraph is not written, its outputs are absent with the reason, `metrics.DATA_GAPS` names it. Before, a missing channel or department column dropped its subsection silently, and severity / status printed the "not available" note with a `section_not_available` warning, which now names only a missing reference list |
| `history`, `comparison_basis` (in `settings`) | stored snapshots, the basis a setting defaulting to `previous_period` | **refused (2026-12-23)** with a 422 naming the replacement: `comparison` (the previous `snapshot`, sent back as it came) and `options.comparison_basis` (no default). A baseline without a basis → 422; a basis without a baseline → a note and `comparison_baseline_missing`. The changes are computed by the engine (`{current, baseline, change, change_pct}`) and quoted, not worked out by the writer; the comparison table prints whenever there is a baseline (before: only when the paragraph was written) |
| `working_calendar`, `public_holidays` (in `settings`) | a string, `"Mon–Fri 07:30–15:30"` by default, and a list of dates | **one object (2026-12-23)**, the client profile's entity calendar: `weekend_days` (default `["sat", "sun"]`: Monday to Friday, as before), `working_hours` `{from, to}` (optional, default 07:30–15:30 — the profile screen has no hours, but the working-hour SLA classes count in them) and `holidays` `[{name, from, to}]`, both dates included. The string form and `public_holidays` → 422 naming the replacement. The methodology still prints the week as text («Mon–Fri 07:30–15:30»), so a default request's prompts and documents are unchanged |
| `POST /v1/complaints/sections/revise` | — | CDA's section revision, adapted: propose with `instruction`, rebuild without. The body carries the run back (the bundle's `period`, `metrics`, `narratives`, `revision_basis` and the run's `reference_lists`, `options`, `entity`) instead of the records, because this service cannot re-analyse cheaply or reproducibly. Answered on the POST, not as a job. The Arabic is revised and the English translated from it, where CDA revises each language |

### Response

| Output | Before | After |
|---|---|---|
| `charts[]` | own kind names, `output_id`, spec-level `colors` | **gone (2026-12-23)** — each chart is `outputs[key].chart`, CDA's `ChartSpec`: kinds `bar` (columns), `horizontal_bar`, `pie`, `donut`, `line`, `stacked_bar`, `heatmap`, echoing what is drawn; colours per series; `values` hold null for a gap (they were 0); `categories_en` may hold null (a name with no English) |
| `outputs` | — | **new (2026-12-23)**, CDA's outputs layer: every figure and chart by key, always every key, `status`, `absence_reason`, `value` / `breakdown` with denominators, `data_notes`, `source`, `chart`. Not changed by `options.sections`: an optional section left off still has its chart outputs |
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
| methodology: classification quality | a «جودة التصنيف» sub-heading with a provenance table and donut (`classification_quality`) | one line after the methodology note, as in the inquiries sample output; the table and the chart are gone, so `options.chart_kinds` naming `classification_quality` → 422. The methodology note no longer restates it |
| `revision_basis` | — | on the bundle: what a section revision needs from the run besides `metrics` and `narratives`. Send it back unchanged |
| `metrics.SLA_REGISTRY.public_holidays` | the number of holiday dates sent | the number of holidays entered: a holiday of several days counts once (2026-12-23). `working_calendar` beside it is still the week as text |
| revise warnings and errors | — | `no_changes_proposed`, `revision_field_unusable`; 422 `section_not_revisable` and `revision_basis_unusable`, 502, 504 on the revise route |

### Open with the business owner

Rulings this migration superseded (Lena, 2026-12-18):
1. English names: the platform's 24 Nov 2026 per-table rule replaces the Domain 01 whole-report rule.
2. Banned words: the 24 Nov 2026 list now applies here; «سيطرة» is allowed (the old list banned it), and a survivor blocks publication instead of being replaced.
3. Arabic documents: bold Arabic text (table headers) now prints bold; sizes are pinned to what Word drew before.
4. Sections: any section may be hidden (cover and methodology excepted); the earlier core-section lock is superseded.

Open questions:
0. Required columns (2026-12-23): BO v1.1 §3 lists U5 `crm_service` as required; it is now optional (the service distribution is not drawn, the category rules lean on the text), so that only what classification cannot run without is required. Confirm.
1. A tenant with no deadline registry or no status values: those figures read "not available". Should either be required?
2. The neutral categories' Arabic names are ours: جودة الخدمة، التأخر في الإنجاز، سلوك الموظفين، القنوات والأنظمة الرقمية، السياسات والرسوم، أخرى — please confirm.
3. The guidebook's text: the sample carries only the document's details; how does the text reach the service?
4. Two service charts with no table are simply not drawn in English when their names lack English — no note marks the gap.
5. The entity's closing statement is Arabic only and prints in the English conclusion.

---

## Authentication

When `NOVECOMP_API_KEY` is set, every `/v1` route requires it in `X-API-Key`. Unset
means unenforced, which is right behind something that already authenticates: on Azure
Functions the platform checks `x-functions-key` first, so `NOVECOMP_API_KEY` is
normally left unset there.

`NOVECOMP_API_KEY` never gates `/health` or `/ready`. **On Azure the function key does**: the platform checks `x-functions-key` on every route before a request reaches the app, so probes must send it too.

---

## Fetching the artefacts

The result carries **references, not bytes**. There is no download route: this service
does not serve file content.

```json
"documents": {
  "report":      { "ar": { "url": "...", "container": "complaints-reports", "key": "..." } },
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
| `blob` (Azure) | An https link with a read-only SAS token. Anyone holding it can download the file, with no Azure access of their own | When the token expires — `NOVECOMP_STORAGE_SAS_TTL_SEC`, a week by default |
| `blob`, connection string without `AccountKey` | The plain blob URL. Only someone with their own access to the account can open it | `null` |
| `local` (on-prem) | A `file:` URI on the service's own disk | `null` |
| `local` with `NOVECOMP_STORAGE_PUBLIC_BASE_URL` | `<base>/<container>/<key>`, fetchable from whatever serves the folder | `null` |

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
