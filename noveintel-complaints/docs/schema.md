# Schema reference — Complaints Analytics

Every field of the request and the result. The OpenAPI document at `/docs` has the
same models; this adds what it cannot say — which inputs are required, what each
engine key is computed from, and what the model writes versus what the engine counts.
The ids (U, X, D, O, S) are the BO's, from *Differences from the Inquiries
Implementation* v1.1.

---

## Request

### `GenerateComplaintsReportRequest`

| Field | Type | Required | Notes |
|---|---|---|---|
| `records` | `ComplaintRecord[]` | yes, ≥ 1 | One per case. |
| `reference_lists` | `ReferenceLists` | no | The tenant's configuration in one object: the context fields X1–X16 (`TenantSettings`, below), each with its default, and the lists. Without categories the run uses the platform's neutral set. A `settings` object is refused (422) naming `reference_lists` (2026-12-23). |
| `comparison` | `ComparisonBaseline \| null` | no | The baseline the comparison reads (R9): a previous run's `snapshot`, sent back as it came. Needs `options.comparison_basis` — below. |
| `options` | `AnalysisOptions` | no | `language`, `include_english`, `comparison_basis` (X12 — below), `granularity`, `sections` (`SectionDisplay` per section — below), `chart_kinds` (the kind per chart key). |
| `entity` | `EntityInfo` | yes | Identity and branding. |

#### `SectionDisplay` — one entry of `options.sections`

CDA's model, `extra` forbidden: `show`, `show_table`, `show_chart`, each a boolean,
default `true`. The map is keyed by `ReportSection` (or a section's printed title, read
as its key). A core section left out shows in full; an optional one left out is off.
`cover` and `methodology` may be named only with every flag `true` — they always print
in full. [`api.md`](api.md) has the rules and refusals.

A request missing a required column is refused with `422 missing_required_columns`
and the message *"The following input field(s) were missing or unmapped: …"*, naming
each by its field name and label ([`api.md`](api.md)).

### `ComplaintRecord` — the universal columns

Records are keyed by the canonical names below. A key spelled like any listed alias, or
the Arabic or English label, is renamed on the way in; matching folds ه/ة, the hamza
forms of alef, ى/ي, diacritics, tatweel, spaces/underscores/hyphens and case (R4).
`(Do Not Modify) …` system columns are dropped and listed in the parse log. Unknown keys
are kept as unmapped pass-throughs and never read by a section.

**Four columns are required** — U1 `case_id`, U2 `description`, U3 `resolution_text`
and U9 `opened_datetime`, which classification cannot run without (Lena, 2026-12-23;
U5 `crm_service` was required until then, per BO v1.1 §3). **Required means the column,
not the value.** A required column is present when any record carries it. A blank
`case_id` marks an export artefact row — dropped and counted. A blank description or
resolution is kept and degrades to «لم يُزوَّد».

#### Columns and absence (the CDA domain's method)

Every other column is optional, and **the key is the column, the value is the cell**:

| Sent as | Means | The report |
|---|---|---|
| Key in no record | **not supplied** — the export does not have the column | Each table standing on it is replaced by a fixed note under its heading, with its paragraph and chart; the paragraph is never asked of the writer; its outputs are `absent` / `not_supplied`; `metrics.DATA_GAPS` carries `table_not_supplied` |
| Key sent, blank in every record | **empty** | The same, with the "holds no values" note, `no_data` and `table_empty`; the methodology also lists the column as «لم يُزوَّد — » |
| Key blank in some records | blank cells | Counted under «لم يُزوَّد» / "—" in the splits, left out of rates |

Most tables have a gap only when **every** column they can draw on is missing; the
timeliness tables need **both** severity (the deadline's class) and the closure date
(what is measured), so either one missing is a gap, and the note names the missing one:

| Table id | Section | Columns | Note in place of | Paragraphs not written |
|---|---|---|---|---|
| `channels` | 01 | U8 `channel` | the channels subsection (table, mix and comparison charts) | `channel_narrative` |
| `outcomes` | 01 | U12 `status` | the handling subsection (outcomes, indicators, rejection reasons, chart) | `handling_outcome_narrative`, `rejection_reasons_narrative` |
| `sla_by_class` | 01 | U7 `severity` **and** U10 `closed_datetime` | the SLA-compliance subsection (with the severity table) | `timeliness_narrative` |
| `departments` | 01 | U13 `department` | the departments subsection | `departments_narrative` |
| `owners` | 01 | U14 `owner`, with X9 on | the owner-level subsection | — |
| `late_by_bundle` | 03 | U7 **and** U10 | the timeliness-by-bundle subsection | `timeliness_by_bundle_narrative` |

The note reads «لم يُزوَّد حقل «…»؛ وعليه لا يحتوي هذا الجدول على بيانات.» / "The '…' column
was not supplied, so the table has no rows." (empty: «أُرسل حقل «…» دون أي قيمة مسجّلة…» /
"…was supplied but holds no values…"; several columns: «لم تُزوَّد الحقول: …» / "The … columns
were …"). When every table of a section has a gap of one kind, the section prints as that
one note («…؛ وعليه هذا القسم فارغ.» / "…so this section is empty.") and none of its
paragraphs is written; a section holding a table that stands on no optional column
(Section 01's monthly and category tables) never does. The writer is given
`OMITTED_TOPICS` — per section title, the headings of what is left out — and told not to
write about them anywhere.

The columns present but a reference list missing is a different note: without the
deadline registry the SLA subsection prints «غير متاح: لم يُزوَّد سجل مهل المعالجة…»;
without the status values the handling subsection prints «غير متاح: لم تُزوَّد قيم الحالة
المعتمدة…»; each with a `section_not_available` warning naming the list. A column gap
alone raises no warning — its note, `DATA_GAPS` and `outputs` say it.

Without U5 `crm_service` the service distribution is not drawn (`outputs.service_distribution`
absent, `not_supplied`) and the category rules that key on a category's
`crm_service_aliases` lean on the text instead; the categories subsection still prints.
U6 `crm_service_group` likewise only draws `crm_main_service_bar`. An indicator the export
lacks (satisfaction, acknowledgement, escalation) stays a recommendation in
`METRIC_GAPS`.

| Id | Field | Arabic / English | Kind | Required | Also recognised as | Role |
|---|---|---|---|---|---|---|
| U1 | `case_id` | رقم الطلب / Case ID | text | **yes** | `Case Number`, `case_number`, رقم الحالة | Dedup key; evidence ids. A row without one is an export artefact: dropped and counted. |
| U2 | `description` | تفاصيل الطلب / Description | long_text | **yes** | `case_details`, وصف الحالة | What the customer complained about. Classification input H; redacted before any model sees it. |
| U3 | `resolution_text` | الحل / Resolution | long_text | **yes** | `Resolution Response`, `resolution`, رد المعالجة | What the entity did. Classification input I — outranks the description. Also the source of the duplicate marker (X14) and the rejection-reason keywords (D11). |
| U4 | `case_type` | نوع المكالمة / Recorded type | text |  | `Case Type`, `contact_type`, نوع الحالة | The CRM's own type label. Read only to confirm the scope: recorded complaints (X4 is fixed). |
| U5 | `crm_service` | الخدمة / Recorded service | text |  | `Service Name`, `service` | The CRM's service tag. The service distribution and the gap table key on it. Optional since 2026-12-23. |
| U6 | `crm_service_group` | الخدمة الرئيسية / Recorded main service | text |  | `Service Category`, `main_service` | The CRM's service grouping. Classifier context and the main-service chart. |
| U7 | `severity` | شدة الطلب / Severity | text |  | `Priority`, شدة الشكوى | Severity distribution, and the SLA class (D9) through the deadline registry (`reference_lists.deadline_registry`). |
| U8 | `channel` | قناة تقديم الخدمة / Channel | text |  | `Case Channel`, `service_channel`, قناه تقديم الخدمة, القناة | Channel mix and the digital-channel share. |
| U9 | `opened_datetime` | تاريخ الإنشاء / Opened date-time | datetime | **yes** | `Date Opened`, `date_opened`, `Created On` | Period anchor and the monthly distribution. |
| U10 | `closed_datetime` | تاريخ إغلاق الطلب / Closed date-time | datetime |  | `date_closed`, تاريخ الإغلاق, `Date Closed` | Closed-cases count and the on-time computation. Blank means open. |
| U11 | `sla_status` | إغلاق الطلب خلال الوقت المحدد / SLA status | text |  | `SLA Color`, `sla_compliance`, سلا امتثال, `SLA Status` | The CRM's own on-time flag. Shown beside the computed on-time rate, never instead of it (BO ruling C-2, re-ruled 2026-11-11). |
| U12 | `status` | الحالة / Status | text |  | `Status`, الحالة SLA, `Case Status` | The handling outcome (D10) through `reference_lists.status_values` and the formal rejection rate. |
| U13 | `department` | الإدارة العامة / Department | text |  | `general_administration`, إدارة عامة, `Department` | Department distribution (§3.4), with each department's dominant category. |
| U14 | `owner` | المالك / Owner | text |  | `Owner` | A queue or a person; read only for agent-level reporting (X9). |
| U16 | `sub_classification_hint` | التصنيف الفرعي / Sub-classification hint | text |  | `sub_classification` | A hint for the rule chain when it names a complaint category. |
| U17 | `escalation_datetime` | موعد التصعيد / Escalation date-time | datetime |  | `Next Escalation Date` | Carried. Escalation tracking needs a column the CRM does not export (C-11). |
| U18 | `entity` | الإمارة / Entity / emirate | text |  | `Entity`, الجهة | Scoping a multi-entity export. |
| U19 | `accepted_datetime` | تاريخ القبول / Accepted date-time | datetime |  | — | Acknowledgement time (X16): accepted − opened. |
| U20 | `classified_datetime` | تاريخ التصنيف / Classified date-time | datetime |  | — | Carried. |
| U21 | `first_response_datetime` | تاريخ أول رد / First-response date-time | datetime |  | — | Carried. |
| U22 | `resolved_datetime` | تاريخ الحل / Resolved date-time | datetime |  | `Resolved On` | Carried. |
| U23 | `customer_verdict` | رأي المتعامل / Customer verdict | text |  | — | Carried. |
| U24 | `reopen_flag` | إعادة فتح / Reopen flag | flag |  | — | Carried. |
| U25 | `fcr_flag` | الحل من أول اتصال / First-contact resolution flag | flag |  | `FCR` | Carried. |
| U25b | `closure_reason` | سبب الإغلاق / Closure reason | text |  | — | Carried. |
| U25c | `satisfaction_score` | درجة الرضا / Satisfaction score | number |  | — | Carried. Satisfaction (O33) is reported from the survey figure (X15). |
| U-title | `crm_title` | عنوان الحالة / Case title | text |  | `Case Title` | The CRM's auto-title. Never used as truth (codebook golden rule). |
| U-updated | `updated_datetime` | تاريخ التحديث / Updated date-time | datetime |  | `Updated Date` | Last touch. Not a closure proxy unless the tenant says so. |

#### Frozen labels (D1–D8)

Labels an earlier run settled and the platform stored — or, for the reference fixtures,
the delivered classification workbook's category («نوع الشكوى»). The classifier fills
only what is missing and never overwrites one. `label_provenance` accepts the Arabic or
English provenance names; labels supplied without one are treated as reviewed
(`deep_review`). D9–D12 are rules over the columns, recomputed every run, never frozen.

`label_contact_type` takes the keys `complaint` · `incident` · `service_request` ·
`suggestion` · `compliment` · `inquiry`, or the Arabic «شكوى · بلاغ · طلب خدمة · اقتراح ·
ثناء · استفسار».

| Id | Field | Recognised as |
|---|---|---|
| D1 | `label_contact_type` | التصنيف الفعلي, `actual_contact_type`, نوع التواصل الفعلي |
| D2 | `label_category` | نوع الشكوى, `complaint_category`, `category`, فئة الشكوى, تصنيف الشكوى |
| D3 | `label_reason` | سبب التصنيف, `classification_reason` |
| D5 | `label_confidence` | ثقة النموذج, ثقة التصنيف, `confidence` |
| D6 | `label_provenance` | مصدر التصنيف, مصدر السبب الجذري, `provenance` |
| D7 | `label_root_cause` | السبب الجذري للشكوى, `root_cause`, السبب الجذري |
| D8 | `label_bundle` | حزمة السبب الجذري, الحزمة الموضوعية, `bundle`, `umbrella` |

#### Sensitive columns — excluded at ingest (R3)

Accepted only so their values can redact the same row's free text; then dropped. They
are never stored, sent to a model, logged or written to an artefact. *Resolved by*
names a member of staff, so it is excluded here too (X9).

| Field | Recognised as |
|---|---|
| `customer_name` | اسم مقدم الطلب, Customer, `applicant_name`, اسم المتعامل, `Customer Name` |
| `nationality` | الجنسية, Nationality |
| `national_id` | رقم الهوية, ID number, `emirates_id`, `id_number`, `Emirates ID` |
| `mobile` | الهاتف الجوال, Mobile, `mobile_number`, `phone`, رقم الهاتف, `Phone` |
| `employee_number` | الرقم الوظيفي, Employee number, الرقم الوظيفى |
| `created_by` | انشاء بواسطة, Created by, إنشاء بواسطة |
| `email` | البريد الإلكتروني, Email, `e-mail` |
| `resolved_by` | تم الحل بواسطة, Resolved by, `resolved_by_name` |

#### How values are read

`""`, `"-"`, `"--"`, `"nan"`, `"none"`, `"null"`, `"n/a"`, `"na"`, `"#n/a"`, `"#null!"` and a
float `NaN` are blank. Whitespace inside a value is collapsed. A number, date or
boolean in a text column is stringified; a dict or list is rejected.

- **Dates** — ISO 8601 first, then day-first (`03/04/2026` is 3 April). The same rule
  reads the period and every per-case date.
- **The CRM's on-time flag** — `sla_status` is read as yes / no: `نعم`/`لا`, yes/no,
  booleans, SLA colours (green = on time). Anything else is "not flagged".
- **Recorded type** — `case_type` is read to `complaint` · `incident` · `inquiry` ·
  `service_request` · `suggestion` · `compliment`; only recorded complaints — and rows
  whose type is blank or unknown — are in scope (X4 is fixed). `reference_lists.case_type_map`
  covers a tenant's own values.
- **Invisible marks** — direction and zero-width marks a CRM leaves in a value
  («\u200fتم الموافقة على الحل») are removed before any comparison.
- **Bilingual labels** — "English - عربي" values are split; either half matches.
- **Free text** is redacted before anything reads it: names → `[الاسم]`, Emirates ID →
  `[الهوية الإماراتية]`, case and tracking references → `[رقم التتبع]`, dates →
  `[تاريخ]`, amounts → `[مبلغ]`, employer names → `[جهة العمل]`, phone / e-mail →
  `[بيانات اتصال]`. Links are kept.

### `TenantSettings` — X1–X16, inside `reference_lists`

The context fields are sent in `reference_lists`, beside the lists (`ReferenceLists`
extends `TenantSettings`); there is no `settings` object (2026-12-23).

| Id | Field | Default | Notes |
|---|---|---|---|
| X1 | `source_system` | — | Printed in the introduction and the sources table. |
| X3 | `timeliness_framework` | `entity_methodology` | Or `tamm` · `gsr` · `other`: names where the registry comes from, in the methodology. |
| X4 | — | recorded complaints | Fixed; not a setting. |
| X5 | `llm_threshold` | 0.75 | Rule-chain confidence below this → the model. |
| X6 | `review_threshold` | 0.65 | Below this, or still breaking a root-cause rule → the deep AI review. Still below after it → `low_confidence`, counted with its best labels. ≤ X5. |
| X7 | `digital_channel_definition` | `all_non_phone` | Or `live_chat_and_self_service`. `digital_channels` overrides with an explicit list. NCRM is digital by default (C-6). |
| X8 | `root_cause_extraction` | `false` | Root causes, umbrellas, Sections 02–03 (C-8). |
| X8a | `umbrella_count_range` | `"6–10"` | The discovery step's target. |
| X9 | `agent_level_reporting` | `false` | Per-owner figures, queues excluded, never ranked. Owner names reach the workbook only when on. |
| X10 | `focus_categories_count` | 2 | Section 02 (1–5). |
| X11 | `working_calendar` — `weekend_days`, `working_hours` `{from, to}`, `holidays` `[{name, from, to}]` | weekend `["sat", "sun"]` (Monday to Friday), 07:30–15:30, no holidays | The client profile's entity calendar: the working week and hours the working-day and working-hour classes are counted in, and the holidays the Client Admin maintains. A holiday's `from` and `to` are both included; a one-day holiday has the same date in each. Without holidays the methodology says so. The string form and `public_holidays` are refused with a 422 naming this field. |
| X12 | — | — | Now `options.comparison_basis` (2026-12-23): `comparison_basis` in the reference lists is refused with a 422 naming where it went. |
| X14 | `duplicate_keywords` | `["مكرر"]` | The duplicate marker in the resolution (D12). |
| X15 | `satisfaction_target_pct`, `satisfaction_result_pct` | — | O33: reported only with the survey result; otherwise "not measured this period". |
| X16 | `acknowledgement_target_hours` | 24 | Computed only when the export carries `accepted_datetime` (U19). |
| — | `frictions_count` / `priority_faqs` / `initiatives_count` | 6 / 6 / 6 | Design constants (BO §9), not model output. |
| — | `topic_similarity` | 0.80 | Journey analysis: complaints of one category whose texts embed at least this similar form one topic group. |
| — | `faq_group_similarity` / `faq_min_cases` | 0.85 / 3 | FAQ detection: texts at least this similar are one question; the smallest group that can be a priority FAQ. |
| — | `near_duplicate_similarity` | 0.95 | A case whose description + resolution embed at least this close to an earlier case's copies its labels. 1.0 turns it off. |
| — | `event_threshold_pct` / `event_min_cases` | 50 / 10 | EVENTS. |
| — | `top_root_causes` / `root_causes_per_bundle` | 12 / 5 | ROOT_CAUSE_TOP. |
| — | `queue_owner_pattern` | `SM-ND\|queue\|قائمة\|فريق\|إدارة` | Regex telling queues from people. |
| — | `case_type_map` | — | Recorded value → canonical type. |

### `ReferenceLists`

Every `TenantSettings` field above, and:

| Field | Required | Shape |
|---|---|---|
| `taxonomy` | no | The tenant's own `{ id?, version?, categories: [{ name_ar, name_en?, code?, signals[], guidance?, rejection_reason?, description_ar/en?, transformability_ar/en?, crm_service_aliases[] }], edge_cases[], other_category?, examples[] }`. `rejection_reason` is `duplicate` or `out_of_jurisdiction` — D11's first step. Omitted: the platform's neutral set — service quality «جودة الخدمة» · delay in completion «التأخر في الإنجاز» · staff conduct «سلوك الموظفين» · digital channels and systems «القنوات والأنظمة الرقمية» · policies and fees «السياسات والرسوم» · other «أخرى». A preset name is refused (422): there are no client presets (BO, 2026-12-18). |
| `deadline_registry` | no | `[{ key, name_ar, name_en?, severity_values[], target, unit, kpi_target_pct }]`, one class per severity group. `unit` is `calendar_hours` · `working_hours` · `working_days`; keys unique. A severity no class lists is «unspecified», reported, never dropped. One class is the single-target case. Omitted: no deadline is computed — timeliness and SLA compliance read "not available" (`section_not_available`). |
| `status_values` | no | `{ recorded status: "approved" \| "rejected" \| "completed" }`. Matched after folding: direction marks, the Arabic letter mark and spacing are ignored. Omitted: the handling outcome and the formal rejection rate read "not available" (`section_not_available`). |
| `rejection_keywords` | no | `{ keyword: "duplicate" \| "out_of_jurisdiction" }` — words in the resolution that imply a rejection reason, read after the category's own (D11's second step); a rejected case matching neither is "other". |
| `faq_catalogue` | no | `[{ question_ar, answer_ar?, question_en?, answer_en?, category?, keywords[] }]` — the published FAQs; with it each priority FAQ is marked published / not published (C-18). |
| `guidebook` | no | The uploaded document's details — `{ file?, document_type?, edition?, document_date?, language? }` (BO, 2026-12-18) — with its text as `{ title, pages, year, topics[], entries: [{title, text}] }` or the extracted-guidebook shape unchanged — the gap analysis's reference (O16). The methodology lists title (else the file name), edition and date. Details without text: the gap table is omitted with a note and `section_omitted`; how the text reaches the service is open with the back-end team. |
| `umbrellas` | no | `{ version, umbrellas: [{ id, name_ar, name_en?, meaning_ar?, meaning_en? }] }` — the set the last run returned, carried forward (X8); nothing for an admin to enter. |

There is no `vocabulary` list (BO, 2026-12-18): banned words come from the platform's list and every name is the tenant's own value name. A `vocabulary` key is ignored.

**The reference tenant's lists** are test fixtures, never defaults:
`tests/fixtures/complaint_categories_fujairah.json` (six categories, each with its
signals, guidance, description and digital-transformation potential) and
`tests/fixtures/reference_lists_fujairah.json` (registry, status values, rejection
keywords). The BO's *Reference lists — test sample* is
`tests/fixtures/reference_lists_sample_fujairah.json`; `tests/sample_lists.py` maps it
onto this contract, and on both reference periods it gives the same handling figures.

### `ComparisonBaseline` and `options.comparison_basis` (R9, X12)

The CDA domain's shape (2026-12-23, replacing `history`). `comparison` is the period this
run is measured against, **pre-aggregated**: a previous run's `snapshot` (a
`PeriodSnapshot`: `label_ar`, `label_en`, `total_cases`, `closed_cases`, `on_time_pct`,
`digital_share_pct`, `formal_rejection_rate`, `misrouted_rate`, `preventable_cases`,
`channel_pct`, `category_counts`, `outcome_counts`, `bundle_counts`), sent back as it
came. `label_ar` and `total_cases` are required; unknown keys are accepted and ignored.
The service keeps no history and never recomputes a baseline.

`options.comparison_basis` — `previous_period` or `same_period_last_year`, default `null`
— says what the baseline is. It names it («العام السابق» / "the previous year", by the
report's granularity) and tells the writer what it means; it changes no figure.

| Sent | Result |
|---|---|
| `comparison` + `comparison_basis` | `metrics.COMPARISON`; the executive summary's comparison subsection, its table and `comparative_analysis`; `sections.executive_summary.changes`; `channel_comparison_bar`; with `ai_use_cases` on, its period comparison |
| `comparison` alone | `422 invalid_request` — "A comparison baseline needs options.comparison_basis" |
| `comparison_basis` alone | The executive summary prints the comparison heading with «لا تتوفر بيانات الفترة السابقة للمقارنة.» / "No prior-period data was available for comparison."; `comparative_analysis` is `""`; warning `comparison_baseline_missing` `{comparison_basis}` |
| neither | No comparison, no note, no warning |

`history` (the old field) is refused with a 422 naming its replacement.

**The changes are the engine's.** For each of `total_cases`, `on_time_pct`,
`digital_share_pct`, `formal_rejection_rate`, `misrouted_rate` that **both** periods
measured: `{current, baseline, change, change_pct}` — `change` the difference
(complaints, or percentage points), `change_pct` the change relative to the baseline,
one decimal, half-up, `null` on a zero baseline. A figure either period did not measure
is left out. The writer is given them in `previous_period.changes` (with `basis`,
`name`, `label`, the baseline values and its categories) and told to quote them as
given, unsigned, the direction in words; the figure check grounds them like any other
value.

### `EntityInfo`

`name_ar`, `name_en` (required); `name_short`, `center_name_ar`, `center_name_en`,
`logo_base64` (or `logo_path`, server-side), `brand: { primary, secondary }`,
`closing_statement` (the vision statement the closing ties to), `catalogue`.

`catalogue` (optional) — `TenantCatalogue`, CDA's shape: per family, recorded value →
its names — the platform's value-names screen. An entry is CDA's string, the English name,
or `{ "en"?, "ar"? }` with either or both (2026-12-23; other keys → 422). Matching ignores
spacing, case and Unicode form; a blank name is ignored. `en` is the only source of an
Arabic value's English name. `ar` names a value recorded in English (TAMM's channels) in
the Arabic report and the Arabic narrative, ahead of the value's own Arabic half and the
platform's channel names — `{"Live Chat": {"ar": "الدردشة المباشرة"}}` prints the tenant's
name where the platform's is «الدردشة الحية». An acronym the tenant keeps as it is takes
itself as its Arabic name (`{"NCRM": {"ar": "NCRM"}}`).

| Family | Values it names |
|---|---|
| `services` | The recorded CRM service (U5) and the CRM's main service (U6) |
| `departments` | Departments as recorded |
| `channels` | Channels the platform does not recognise (phone, live chat, e-mail, … have fixed names) |
| `statuses` | Accepted for CDA's shape; no recorded status prints |
| `severities` | Severity values as recorded (the severity table, the SLA registry's severity values) |
| `staff` | Owner names — printed only with agent-level reporting (X9); the spelling is the tenant's |

A table printing a recorded value the catalogue does not cover (and that carries no English
of its own) is withheld from the English report; one printing a value recorded in English
with no Arabic name, from the Arabic report — see `docs/api.md`, *English names per table*
and *Arabic names for values recorded in English*.

**Colours (Prerequisites §5).** Without `brand`: NoveAI Navy `#201853` and Magenta
`#7E2362`. The on time / open / late colours `#2E8B6B` / `#C68A2E` / `#B5393F` are
platform-locked.

---

## Result

### `ComplaintsBundle`

| Field | Notes |
|---|---|
| `run_id` | Job id, log correlation id, part of every artefact key. |
| `period` | The reporting window, from the opening dates. |
| `total_cases` | `\|S\|` — recorded complaints after artefact rows and duplicates. The one denominator (R2); mis-routed contacts are inside it. |
| `metrics` | The engine output — below. |
| `narratives` | `{ ar, en? }` — `ReportNarratives`: `report` and `sections`. |
| `classification` | `ClassificationSummary` — below. |
| `outputs` | `{ OutputKey: ReportOutput }` — every figure and chart, always every key — below. Replaces `charts` (2026-12-23). |
| `report` | `{ ar, en? }` — the report's sections as data. |
| `sections` | `{ ReportSection: ReportSectionItems }` — every section, printed or not — below. |
| `revision_basis` | `RevisionBasis` — what a section revision needs from this run besides `metrics` and `narratives`; send it back unchanged — *Section revision*, below. |
| `documents` | `RunDocuments`. |
| `snapshot` | `PeriodSnapshot` — store it; send it back as `comparison` next period, with `options.comparison_basis`. |
| `usage` | `RunUsage`. |
| `warnings` | `BundleWarning[]` — [`api.md`](api.md) lists the codes. |
| `primary_language` | As requested. |

### `metrics` — the engine output

Every number the report prints is here; the prose is checked against it. `S` is the
case set; the *in-scope* cases are those whose contact type is not mis-routed
(complaints, incidents, service requests, and cases without a type).

| Key | Output | Computed as |
|---|---|---|
| `KPI` | O1–O6, O28 | `total_cases` = \|S\|; `in_scope_cases`; `classified` (in scope with a category); `misrouted`, `misrouted_rate`; `closed_cases`, `open_cases`, `closure_rate`; `on_time_pct`, `crm_on_time_pct`; `formal_rejection_rate`, `rejected`, `not_rejected_pct`; `digital_share_pct`; `top_category` {name, count, pct of in scope}; period label and range; `deep_reviewed`; `low_confidence_after_review` |
| `MONTHLY` | O19 | counts of S by opening month, % of S, month-over-month change |
| `CATEGORY` | O13 | D2 over the in-scope cases, % of them, a «غير مصنَّف» row; each category's description and transformation potential from the reference list |
| `ACTUAL_TYPE` | O8 | D1 over S |
| `MISROUTED` | O3 | inquiries, suggestions and praise: count, % of S, by type, every case id |
| `SERVICE`, `CRM_MAIN_SERVICE` | O9 | U5 and U6 over S |
| `CHANNEL` | O12, O5 | counts and % of S by channel as recorded, with the digital flag |
| `SEVERITY` | O11 | U7 over S |
| `CLOSED` | O2 | closed (a closure date) and open |
| `OUTCOME` | O27 | D10 over S — approved · rejected · completed · open, exclusive and summing to \|S\|; an open case counts only as open (C-13); «unspecified» only when a closed case's status matches no list |
| `REJECTION` | O28 | the rejected *status* ÷ \|S\|, open ones included (C-1); `rejected_open`; the duplicate category beside it |
| `REJECTION_REASONS` | O29 | D11 over the rejected-status cases: reason, count, % of rejected |
| `DUPLICATES` | O30 | the duplicate-category count beside the D12 keyword count |
| `TIMELINESS` | O4 | on time from the timestamps against the registry, over closed cases; `open`, `overdue` (open and past the deadline at the period end); `crm_flag` — the CRM's figure over the same closed cases, and how many it flags on time that the timestamps show late |
| `SLA_BY_CLASS` | O32 | per class: cases, closed, on time, late, open, overdue, compliance %, KPI target, met |
| `SLA_BANDS` | O10 | on time · late · open per class, for the stacked chart |
| `ACKNOWLEDGEMENT` | X16 | accepted − opened within the target, when U19 is sent |
| `SATISFACTION` | O33 | the supplied result against X15, or not measured |
| `DEPARTMENT` | O14 | U13 over S, with each department's dominant category |
| `LATE_BY_CATEGORY` | — | late share per category (≥ 5 measured cases) |
| `JOURNEY_MAP` | O15 | frictions: name, root-cause category, remedy, `case_count` = the cases of the topic groups assigned to it |
| `NOTIFICATION_OPPORTUNITIES` | O18 | type, trigger, message, channel, impact, `cases_eliminated` |
| `PREVENTABLE` | O31 | the distinct cases carrying a notification id, % of S (C-10) |
| `VALIDATED_FAQS` | O17 | up to six: question (AR/EN), `frequency` = cases carrying its id, `published` (with a catalogue), category |
| `GAP_TABLE` | O16 | per friction against the guidebook: topic, cases, status, excerpt, gap type, recommendation |
| `BUNDLE`, `ROOT_CAUSE_TOP`, `BUNDLE_BY_CATEGORY`, `LATE_BY_BUNDLE`, `CATEGORY_FOCUS` | O22–O26 | X8 only |
| `EVENTS` | — | a category's (or umbrella's) month-over-month rise ≥ `event_threshold_pct` and ≥ `event_min_cases` |
| `CLASSIFICATION_QUALITY` | O21 | provenance split, mean confidence, share ≥ X5, deep-reviewed, duplicates reused, low-confidence, unclassified |
| `SLA_REGISTRY` | S2 | the classes, targets, units, calendar and status values this run used — stamped in the methodology |
| `COMPARISON` | O20 | with a `comparison` baseline: `basis`, `label`, `label_en`, `changes` (per figure `{current, baseline, change, change_pct}` — above), `channels` (`{label, baseline_pct, current_pct}`), `categories` (`{label, baseline, current}`) |
| `PARSE_LOG`, `METRIC_GAPS`, `DATA_NOTES` | R2 | what was dropped and why; fixed-wording recommendations for missing fields; data-quality notes (no holiday list, CRM flag disagreeing with the timestamps) |
| `DATA_GAPS` | R2 | the tables (or whole sections) an optional column left empty: `{code, scope, columns}` — `code` `table_not_supplied` · `table_empty` · `section_not_supplied` · `section_empty`; `scope` a table id or a section key (*Columns and absence*, above) |

**What the model decides, and what it never does.** It writes labels (contact type,
category, root cause, a published verdict per FAQ group), names umbrellas, frictions,
priority FAQ questions, notification opportunities and gap assessments, and writes
prose. It never writes a count — nor an FAQ answer: every figure above is computed from
labels and group assignments, and D9–D12 are rules.

### `ClassificationSummary`

`taxonomy`, `llm_threshold`, `review_threshold`, `provenance` (D6 split), `mean_confidence`,
`deep_review` (`reviewed`, `low_confidence`, `duplicates_reused`, up to 500
`low_confidence_case_ids`, `truncated`), `umbrella_set_version`, `umbrellas` (X8).

### `narratives` — `ReportNarratives`

`report` is `ComplaintsReportNarratives`: `intro_statement`, `executive_summary`,
`comparative_analysis`, `statistics_intro`, `monthly_narrative`, `category_narrative`,
`channel_narrative`, `handling_outcome_narrative`, `rejection_reasons_narrative`,
`timeliness_narrative`, `departments_narrative`, `misrouted_narrative`,
`category_focus_narratives[]`, `root_causes_intro`, `bundle_distribution_narrative`,
`bundle_by_category_narrative`, `bundle_narratives[]`, `top_root_causes_narrative`,
`timeliness_by_bundle_narrative`, `digital_transformation_narrative`,
`notifications_narrative`, `roadmap_intro`, `initiatives[]` (`title`, `horizon`,
`bundle_ref`, `addresses_cases`, `description`, `expected_impact`, `effort`),
`key_findings[]`, `recommendations[]`, `closing_statement`, `transformation_axes[]`
(`axis`: accuracy · availability · intelligence, `items[]`), `kpi_summary[]` (volume
reduction · handling quality · preventable), `methodology_note`, `event_narratives[]`,
`friction_points[]`, `top_category_short`. Conditional fields are empty when their
input is absent. `addresses_cases` is the referenced item's engine count.

`sections` is `SectionNarratives`, the optional sections' prose: `journey_narrative`,
`digital_gaps_narrative`, `gap_root_causes_narrative`, `ai_use_cases_intro`,
`ai_use_cases[]` (`title`, `function`, `source_ref`, `effort`, `impact_cases`).

### `report` — the sections as data

`{ document_name, language, rtl, entity, period, cover, metadata, sections[] }`. `cover`
has `tiles` — O1, O5, O28, O4, O6 — and `extra_tiles` (O2, O31, the CRM figure, O3), each
`{ label, value }`: a tile carries no requirement code (it had an `output_id` until 2026-12-20).
Each section has `id`, `key` (`ReportSection`), `title`, and any of `content`, `bullets`,
`tables` (`columns`, `rows`), `charts`, `notes`, `subsections`. In the English report, a
table printing a name with no English is `{ "withheld": true, "note" }` and its chart
`{ "key", "withheld": true, "render_in_document": false }` (`docs/api.md`, *English names
per table*). The cover's top-category tile is left out of the English cover when that
category has no English name.

| `key` | Title (AR · EN) | Present |
|---|---|---|
| `executive_summary` | الملخص التنفيذي · Executive summary | always; the comparison as a subsection with a `comparison` baseline, or its note with `options.comparison_basis` alone |
| `statistics` | الإحصاءات العامة وخريطة تصنيف الشكاوى · General statistics and complaint classification map | always — monthly · categories (3.1) · channels (3.2) · handling outcome with the rejection reasons (3.3) · SLA compliance by class with severity · departments (3.4) · mis-routed contacts (3.5) |
| `category_focus` | تركيز فئات الشكاوى ذات الأولوية · Priority category focus | X8 |
| `root_causes` | الأسباب الجذرية وارتباطها بفئات الشكاوى · Root causes and their link to complaint categories | X8 |
| `customer_journey` | التحديات في رحلة المتعامل · Challenges in the customer journey | optional |
| `digital_gaps` | تحليل الفجوات الرقمية · Digital gap analysis | optional; the gap table needs a guidebook |
| `digital_transformation` | خطة التحويل الرقمي · Digital transformation plan | always — the priority FAQs; the notification pathway titled by the preventable count |
| `ai_use_cases` | حالات الاستخدام المدعومة بالذكاء الاصطناعي · AI-powered use cases | optional; the period comparison with a `comparison` baseline |
| `improvement_roadmap` | خارطة الطريق التحسينية المقترحة · Proposed improvement roadmap | always — one table: horizon · # · recommendation · source · cases · impact · effort |
| `conclusion` | الخلاصة — من البيانات إلى القرار · Conclusion — from data to decision | always — findings, recommendations, the three axes, the KPI summary |
| `appendices` | الملاحق · Appendices | always — methodology (sources, parse log, method, the SLA registry used, fields with the duplicate-indicator line, quality — R1), qualitative observations, friction points |

A section hidden in `options.sections` (or optional and not switched on) is not in
`sections[]`; with `appendices` hidden, the methodology is its own last entry (`id` and
`key` `methodology`, its title «منهجية التحليل وطبيعة المصادر» · "Methodology and nature
of sources"). Numbered sections keep the number they have in the full report — the core
and the optional sections switched on, less 02–03 without X8 («القسم 01 — …»,
"Section 01 — …") — so a section hidden or without data leaves a gap. Subsection ids
follow their section and are renumbered when one is dropped.

### `sections` — `ReportSectionItems` per section

Always every `ReportSection` key (the cover included), whatever the run printed — CDA's
fields, plus the titles:

| Field | Notes |
|---|---|
| `section` | The key. |
| `title_ar`, `title_en` | The printed title, without its number. |
| `status` | `available` (printed) or `absent`. |
| `absence_reason` | `null` when available; else `hidden` (`options.sections` hid it, or an optional section was not switched on), `root_cause_extraction_off` (`category_focus`, `root_causes` with X8 off) or `no_data` (the run had nothing for it, e.g. no bundles). |
| `narrative_fields` | The `narratives.*.report` / `.sections` fields it prints, in order — empty in `narratives` when hidden. The appendices list `methodology_note`, which is written even when they are hidden. |
| `outputs` | The `OutputKey`s it displays, in order, whatever it printed (`SECTION_OUTPUTS`): the cover's are the headline figures. |
| `tables` | The table ids it printed, in order (below). `[]` when absent or `show_table` is off. |
| `charts` | The `ChartKey`s it drew, in order — each is `outputs[key].chart`. `[]` when absent or `show_chart` is off. |
| `display` | The `SectionDisplay` the request gave it, or the default (`show` false for an optional section left out). |
| `data_notes` | `{ ar, en? }` — the data notes it printed, in order: under a table, a subsection or the section — the absent-column notes among them. |
| `changes` | `executive_summary` only, with a baseline: `metrics.COMPARISON.changes`. `null` otherwise. |

With `appendices` hidden, what the methodology printed alone is listed on `appendices`
(absent, `hidden`).

Table ids: `cover_indicators` (cover); `comparison` (executive summary); `monthly`,
`categories`, `channels`, `outcomes`, `handling_indicators`, `rejection_reasons`,
`sla_by_class`, `sla_summary`, `severity`, `departments`, `owners`, `contact_types`,
`misrouted_cases` (01); `focus_{1–5}_facts` (02); `bundles`, `bundle_by_category`,
`bundle_{n}_root_causes`, `top_root_causes`, `late_by_bundle` (03); `friction_points`
(customer journey, appendices); `digital_gaps`, `gap_root_causes`; `faqs`,
`notifications` (digital transformation); `ai_use_cases`, `period_comparison`;
`roadmap`; `transformation_axes`, `kpi_summary` (conclusion); `sources`, `parse_log`,
`sla_registry`, `fields` (appendices).

### `outputs` — `{ OutputKey: ReportOutput }` (the CDA domain's outputs layer)

Every key is always present, in key order. An output the data cannot support is
`"status": "absent"` with an `absence_reason` and its `data_notes`, never a missing key;
its `value`, `breakdown` and `chart` are null. There is **no separate chart list**: a
chart is `outputs[key].chart`, and a chart output's key is the chart's own `ChartKey`
(every `ChartKey` is an output). Outputs do not follow `options.sections`: a hidden
section's figures and charts — and an optional section's that is not switched on — are
returned for the dashboard, drawn as they would print, except those only the qualitative
analysis produces when no shown section needed it.

| Field | Notes |
|---|---|
| `key` | The `OutputKey`. |
| `status` | `available` or `absent`. |
| `absence_reason` | `null`, or `not_supplied` (a column it needs is in no record, or a reference list it needs — the deadline registry, the status values — was not sent), `no_data` (the column was sent empty, or the data holds nothing — e.g. a third focus category when there are two), `not_configured` (X8 off), `not_computed` (the journey analysis did not run: no shown section needed it), `no_baseline` (`channel_comparison_bar`, `period_comparison` with no `comparison`). |
| `value` | A headline figure: `{value, unit, denominator}` — `unit` `count` · `pct` · `label`; `denominator` `{value, basis: cases \| in_scope \| classified \| closed \| measured}` on every percentage. `null` for a chart output. |
| `figures` | Supporting figures, e.g. `rejected` beside `formal_rejection_rate`, `pct` and `count` beside `top_category`. |
| `breakdown` | The split a chart draws, in full (the chart may draw only the first entries): `items[]` `{label_ar, label_en (null where no English is known), value, pct}` and `denominator`. On the month, category, recorded-service, main-service, channel, outcome, severity, department, contact-type, umbrella and top-root-cause outputs; `null` on multi-series charts, whose series are in the chart. |
| `data_notes` | `table_not_supplied` / `table_empty` (or the section-wide form) when a column it stands on is missing. |
| `source` | Where in `metrics` it is read from, e.g. `KPI.on_time_pct`, `CHANNEL`. |
| `chart` | `ChartSpec` or `null`. |

Headline figures (the cover): `total_cases`, `digital_share_pct` (U8),
`formal_rejection_rate` (U12 + the status values), `on_time_pct` (U7 + U10 + the
registry), `top_category`, `closed_cases` (U10), `preventable_cases` (the journey
analysis), `crm_on_time_pct` (U11), `misrouted`, `bundles` (X8). Chart outputs: Section
01 `monthly_bar`, `category_bar`, `service_distribution`, `crm_main_service_bar`,
`channel_donut`, `channel_comparison_bar`, `outcome_donut`, `sla_by_class_stacked`,
`severity_mix`, `department_distribution`, `actual_type_mix`; Section 02
`focus_{1–5}_monthly_bar`, `focus_{1–5}_bundle_bar`; Section 03 `bundle_bar`,
`bundle_category_heatmap`, `top_root_causes_bar`, `late_by_bundle_bar`; customer journey
`frictions_bar`; Section 04 `preventable_bar`; AI use cases `period_comparison`.

#### `ChartSpec`

CDA's shape, field for field: `key`, `kind`, `title_ar/en`, `categories_ar/en`,
`series[]` (`name_ar`, `name_en`, `values` — a `null` is a gap, not a zero, and stays
null here though Word draws it as 0 — and `colors`: empty, one for the whole series, or
one per value), `value_suffix` (`%` on the share charts), `highlight_index`,
`center_value` (both `null` from this module). `kind` is the kind drawn in both Word
documents — `options.chart_kinds`' pick when the chart's data can take it, else the
chart's default (`docs/api.md` lists both per chart): `bar` (vertical columns),
`horizontal_bar`, `pie`, `donut`, `line`, `stacked_bar`, `heatmap` (data only); `gauge`
is in the shared enum and never drawn here. A pie's or donut's one series carries a
colour per slice; a bar or line series its one colour. No requirement code (O1–O33)
travels on a chart. `categories_en` is `null` for a category with no English name (never
the Arabic): the English report does not draw that chart. The report JSON's chart dicts
carry the same `type`, titles, categories and series (`data` for `values`, a gap as 0).

Keys: `monthly_bar` (O19), `category_bar` (O13), `actual_type_mix` (O8),
`service_distribution` (O9), `crm_main_service_bar`, `channel_donut` (O12),
`channel_comparison_bar` / `period_comparison` (O20), `outcome_donut` (O27),
`sla_by_class_stacked` (O10, locked colours), `severity_mix` (O11),
`department_distribution` (O14), `frictions_bar` (O15), `preventable_bar` (O18),
`bundle_bar` (O22), `bundle_category_heatmap` (O23, data
only), `top_root_causes_bar` (O24), `late_by_bundle_bar` (O25),
`focus_{1–5}_monthly_bar`, `focus_{1–5}_bundle_bar`.

### `documents` — `RunDocuments`

| Field | Notes |
|---|---|
| `report` | `{ ar, en? }` Word documents. |
| `report_data` | `{ ar, en? }` the report JSON they were drawn from. |
| `workbook` | The companion workbook (R10) in the layout the client accepted (C-9): «ملخص التصنيف» (totals, categories, outcomes, channels, the notification count) · «جميع الحالات» · one sheet per complaint category · unclassified · «تواصل وارد في غير مساره» · «المراجعة المعمّقة». Columns: the universal columns sent (in U-id order), then D1–D12, the computed on-time and overdue, the friction and notification ids, the priority FAQ and its published mark, deep-reviewed, low-confidence, copied-from-duplicate, corrections. Each header is the column's Arabic label alone, without its code. No identity column; redacted text. |
| `labels` | Per-case labels JSON: `label_contact_type`, `label_category`, `label_reason`, `label_confidence`, `label_provenance`, `label_root_cause`, `label_bundle` (D1–D8, what the platform stores and sends back as frozen labels), `misrouted`, and — recomputed every run — `sla_class`, `deadline`, `on_time`, `overdue`, `outcome`, `status_rejected`, `rejection_reason`, `duplicate_flag`, `friction_id`, `notification_id`, `faq_id`, `faq_status`, plus `deep_reviewed`, `low_confidence`, `duplicate_of`, `corrections`. |

`DocumentRef`: `container`, `key`, `filename`, `content_type`, `size_bytes`, `url`,
`expires_at`.

### `usage` — `RunUsage`

`tokens`, `cost` (`null` when unpriced; `0.0` only for a revision's rebuild, which makes
no call), `input_tokens`, `output_tokens`, `calls`, `model`, `by_stage` — `near_duplicates`
and `topics` (embeddings), `classification`, `deep_review`, `umbrella_discovery`, `journey`,
`faqs`, `gaps`, `narratives`, `translation`; a revision's: `revision`, `translation`. Cost applies
`CORE42_INPUT_COST_PER_1M` to every input token, embeddings included, so it overstates
them (≈ 10× their real rate); the per-stage tokens let a caller price them apart.

---

## Section revision

`POST /v1/complaints/sections/revise` — [`api.md`](api.md) describes the two calls.

### `ReviseSectionRequest`

| Field | Notes |
|---|---|
| `period` | The bundle's `Period`, unchanged. |
| `metrics` | The bundle's `metrics`, unchanged — the figures the revision may quote. |
| `revision_basis` | The bundle's `RevisionBasis`, unchanged — below. |
| `narratives` | `{ ar, en? }` — `ReportNarratives` as they stand. `ar` is required to propose. |
| `section` | `ReportSection`; not `cover`, not hidden (an optional section left off is hidden), and one of `revision_basis.sections`. |
| `instruction` | `str` ≤ 4,000, or absent / blank for a rebuild. |
| `reference_lists`, `options`, `entity` | The run's, as sent. The categories are optional, as for a run; `settings` is refused, as for a run. |

### `RevisionBasis`

Produced by the run, plain data, no case and no identity.

| Field | Notes |
|---|---|
| `sections` | The sections the report printed, in report order. |
| `umbrellas` | `RevisionUmbrella[]` — `id`, `name_ar`, `name_en`, `meaning_ar`, `meaning_en`, `new`, `carried`. |
| `label_translations` | The run's English for its AI-generated labels (root causes, umbrella names, event clusters). |
| `ai_labels` | The AI-generated labels the English report prints. |
| `recorded_english` | The English halves recorded beside Arabic service values. |
| `initiative_sources` | What an initiative may cite, with its count. |
| `method`, `sources_meta`, `umbrella_meta` | What the methodology and Section 03 print. |

### `RevisionBundle`

| Field | Notes |
|---|---|
| `run_id` | This call's; a rebuild's documents are filed under it. |
| `section`, `period` | Echoed. |
| `proposal` | `{ ar, en? }` → `SectionRevision`; empty in rebuild mode. |
| `documents` | `RunDocuments` with `report` and `report_data` only; empty in propose mode. |
| `usage` | `RunUsage`. |
| `warnings` | A run's codes, plus `no_changes_proposed` and `revision_field_unusable`. |

`SectionRevision`: `changed_fields` (the keys of `changes`, in order), `change_rationale`
(Arabic for `ar`, English for `en`), `changes` → `FieldDiff`: `before`, `after`, `kind`
(`direct` · `coherence`).

---

## Job models

### `JobAccepted`

`job_id`, `status` (always `queued`), `poll_url`, `created_at`, `estimated_seconds`.

### `JobState`

`job_id`, `status`, `created_at`, `started_at`, `finished_at`, `stage`, `progress`
(0.0–1.0), `message` (display only), `result`, `error`.

### `JobError`

`code` — `missing_required_columns`, `unprocessable_records`, `upstream_error`,
`stage_failed`, `runtime_exceeded`, `worker_restarted`, `request_unavailable`,
`delivery_failed`, `cancelled`, `internal_error` — plus `message` and `stage`.

A run whose worker died is **abandoned, not resumed**: the steps are not checkpointed,
and a report whose figures came from two half-runs would be wrong. Retrying is safe.
