# Schema reference — Customer Inquiries Analytics

Every field of the request and the result. The OpenAPI document at `/docs` has the
same models; this adds what it cannot say — which inputs are required, what each
engine key is computed from, and what the model writes versus what the engine counts.

---

## Request

### `GenerateInquiriesReportRequest`

| Field | Type | Required | Notes |
|---|---|---|---|
| `records` | `InquiryRecord[]` | yes, ≥ 1 | One per case. |
| `reference_lists` | `ReferenceLists` | X2, X3, X4, `taxonomy` | The tenant's configuration in one object: the Definition Sheet's context fields (`TenantSettings`, below) and its tables. A `settings` object is refused (422) naming `reference_lists` (2026-12-23). |
| `comparison` | `ComparisonBaseline \| null` | no | The baseline the comparison reads (R9): a previous run's `snapshot`, sent back as it came. Needs `options.comparison_basis` — below. |
| `options` | `AnalysisOptions` | no | `language`, `include_english`, `comparison_basis` (X12 — below), `granularity`, `sections` (`SectionDisplay` per section — below), `chart_kinds` (the kind per chart key). |
| `entity` | `EntityInfo` | yes | Identity and branding. |

#### `SectionDisplay` — one entry of `options.sections`

CDA's model, `extra` forbidden: `show`, `show_table`, `show_chart`, each a boolean,
default `true`. The map is keyed by `ReportSection` (or a section's printed title, read
as its key); a section left out shows in full. `cover` and `methodology` may be named
only with every flag `true` — they always print in full. [`api.md`](api.md) has the
rules and refusals.

A request missing any required input is refused with `422 missing_required_columns`
and the message *"The following input field(s) were missing or unmapped: …"*, naming
each with its U-/X-id ([`api.md`](api.md)).

### `InquiryRecord` — the universal columns

Records are keyed by the canonical names below. A key spelled like any listed alias, or
the Arabic or English label, is renamed on the way in; matching folds ه/ة, the hamza
forms of alef, ى/ي, diacritics, tatweel, spaces/underscores/hyphens and case (R4).
`(Do Not Modify) …` system columns are dropped and listed in the parse log. Unknown keys
are kept as unmapped pass-throughs and never read by a section.

**Four columns are required** — U1 `case_id`, U2 `description`, U3 `resolution_text`
and U9 `opened_datetime`, which classification cannot run without (Lena, 2026-12-23;
U4 `case_type` was required until then). **Required means the column, not the value.**
A required column is present when any record carries it. A blank `case_id` marks an
export artefact row — dropped and counted. A blank description or resolution is kept
and degrades to «لم يُزوَّد».

#### Columns and absence (the CDA domain's method)

Every other column is optional, and **the key is the column, the value is the cell**:

| Sent as | Means | The report |
|---|---|---|
| Key in no record | **not supplied** — the export does not have the column | Each table standing on it is replaced by a fixed note under its heading, with its paragraph and chart; the paragraph is never asked of the writer; its outputs are `absent` / `not_supplied`; `metrics.DATA_GAPS` carries `table_not_supplied` |
| Key sent, blank in every record | **empty** | The same, with the "holds no values" note, `no_data` and `table_empty`; the methodology also lists the column as «لم يُزوَّد — » |
| Key blank in some records | blank cells | Counted under «لم يُزوَّد» / "—" in the splits, left out of rates |

A table has a gap only when **every** column it can draw on is missing:

| Table id | Section | Columns | Note in place of | Paragraph not written |
|---|---|---|---|---|
| `channels` | 01 | U8 `channel` | the channels subsection (table, mix and comparison charts) | `channel_narrative` |
| `recorded_vs_true` | 01 | U5 `crm_service` | the recorded-vs-true subsection (its table and chart; the service-tag chart goes too) | `recorded_vs_true_narrative` |
| `timeliness`, `near_over_by_service` | 01 | U11 `sla_status` and U12 `status` | the timeliness subsection; the framework table still prints | `timeliness_narrative` |
| `near_over_by_bundle` | 03 | U11 and U12 | the timeliness-by-bundle subsection | `timeliness_by_bundle_narrative` |

The note reads «لم يُزوَّد حقل «…»؛ وعليه لا يحتوي هذا الجدول على بيانات.» / "The '…' column
was not supplied, so the table has no rows." (empty: «أُرسل حقل «…» دون أي قيمة مسجّلة…» /
"…was supplied but holds no values…"; several columns: «لم تُزوَّد الحقول: …» / "The … columns
were …"). When every table of a section has a gap of one kind, the section prints as that
one note («…؛ وعليه هذا القسم فارغ.» / "…so this section is empty.") and none of its
paragraphs is written; a section holding a table that stands on no optional column
(Section 01's monthly and service tables) never does. The writer is given
`OMITTED_TOPICS` — per section title, the headings of what is left out — and told not to
write about them anywhere. The SLA columns sent with values none of which reads as
within / near / over is not a gap: the timeliness subsection prints «لم يُحتسب الالتزام
بزمن الاستجابة: لا تحمل الحالات حالة مستوى خدمة قابلة للقراءة.»

Without U4 `case_type` every case is in scope (counted as an unspecified type kept) and
the reclassification rate is not measured (`outputs.reclassification_rate` absent).
An optional input that is not a column — the transactions list, U25c satisfaction — is a
recommendation in `METRIC_GAPS`, not a note; its subsection is left out.

| Id | Field | Arabic / English | Kind | Required | Also recognised as | Role |
|---|---|---|---|---|---|---|
| U1 | `case_id` | رقم الطلب / Case ID | text | **yes** | `Case Number`, `case_number`, `رقم الحالة` | Dedup key; evidence ids. A row without one is an export artefact: dropped and counted. |
| U2 | `description` | تفاصيل الطلب / Description | long_text | **yes** | `case_details`, `وصف الحالة` | What the customer asked. Classification input H; redacted before any model sees it. |
| U3 | `resolution_text` | الحل / Resolution | long_text | **yes** | `Resolution Response`, `resolution`, `رد المعالجة` | What the agent did. Classification input I — outranks the description. |
| U4 | `case_type` | نوع المكالمة / Recorded type | text |  | `Case Type`, `contact_type`, `نوع الحالة` | The CRM's own type label. Scope filter and the recorded side of recorded-vs-actual. |
| U5 | `crm_service` | الخدمة / Recorded service | text |  | `Service Name`, `service` | The CRM's service tag. Context only — the recorded side of RECORDED_VS_TRUE. |
| U6 | `crm_service_group` | الخدمة الرئيسية / Recorded main service | text |  | `Service Category`, `main_service` | The CRM's service grouping. Classifier context only. |
| U7 | `severity` | شدة الطلب / Severity | text |  | `Priority`, `شدة الشكوى` | Severity distribution; labels as recorded. |
| U8 | `channel` | قناة تقديم الخدمة / Channel | text |  | `Case Channel`, `service_channel`, `قناه تقديم الخدمة`, `القناة` | Channel mix and the digital-channel share. |
| U9 | `opened_datetime` | تاريخ الإنشاء / Opened date-time | datetime | **yes** | `Date Opened`, `date_opened`, `Created On` | Period anchor and the monthly distribution. |
| U10 | `closed_datetime` | تاريخ إغلاق الطلب / Closed date-time | datetime |  | `date_closed`, `تاريخ الإغلاق`, `Date Closed` | Closed-cases count. Blank means open. |
| U11 | `sla_status` | إغلاق الطلب خلال الوقت المحدد / SLA status | text |  | `SLA Color`, `sla_compliance`, `سلا امتثال`, `SLA Status` | Normalised to within / near / over / unspecified. |
| U12 | `status` | الحالة / Status | text |  | `Status`, `الحالة SLA`, `Case Status` | Open/closed split, pending detection, and the SLA fallback when U11 is blank. |
| U13 | `department` | الإدارة العامة / Department | text |  | `general_administration`, `إدارة عامة`, `Department` | Department distribution. |
| U14 | `owner` | المالك / Owner | text |  | `Owner` | Agent-level reporting (X9) when enabled; queue owners are told from people. |
| U15 | `resolved_by` | تم الحل بواسطة / Resolved by | text |  | — | Carried to the companion workbook only. |
| U16 | `sub_classification_hint` | التصنيف الفرعي / Sub-classification hint | text |  | `sub_classification` | A hint for the rule chain when it names a taxonomy entry. |
| U17 | `escalation_datetime` | موعد التصعيد / Escalation date-time | datetime |  | `Next Escalation Date` | SLA window; pending-case detection. |
| U18 | `entity` | الإمارة / Entity / emirate | text |  | `Entity`, `الجهة` | Scoping a multi-entity export. |
| U19 | `accepted_datetime` | تاريخ القبول / Accepted date-time | datetime |  | — | TAMM acceptance indicator. |
| U20 | `classified_datetime` | تاريخ التصنيف / Classified date-time | datetime |  | — | TAMM classification indicator. |
| U21 | `first_response_datetime` | تاريخ أول رد / First-response date-time | datetime |  | — | Timestamp-based timeliness. |
| U22 | `resolved_datetime` | تاريخ الحل / Resolved date-time | datetime |  | `Resolved On` | TAMM resolution indicator and timestamp-based timeliness. |
| U23 | `customer_verdict` | رأي المتعامل / Customer verdict | text |  | — | TAMM accuracy indicator (accepted / dissatisfied). |
| U24 | `reopen_flag` | إعادة فتح / Reopen flag | flag |  | — | TAMM accuracy indicator. |
| U25 | `fcr_flag` | الحل من أول اتصال / First-contact resolution flag | flag |  | `FCR` | TAMM first-contact-resolution indicator. |
| U25b | `closure_reason` | سبب الإغلاق / Closure reason | text |  | — | FCR exclusions (auto-closed, closed on customer request, …). |
| U25c | `satisfaction_score` | درجة الرضا / Satisfaction score | number |  | — | Carried; a metric gap recommendation when absent. |
| U-title | `crm_title` | عنوان الحالة / Case title | text |  | `Case Title` | The CRM's auto-title. Never used as truth (codebook golden rule). |
| U-updated | `updated_datetime` | تاريخ التحديث / Updated date-time | datetime |  | `Updated Date` | Last touch. Not a closure proxy unless the tenant says so. |

#### Frozen labels (D1–D8)

Labels an earlier run settled and the platform stored. The classifier fills only what
is missing and never overwrites one. `label_provenance` accepts the Arabic or English
provenance names; labels supplied without one are treated as reviewed (`deep_review`).

Provenance values (D6), as printed: «آلي - موثوق» (`auto` — keyword rules, or labels
copied from an identical case) · «نموذج» (`llm` — the model's first pass) · «آلي - مُصحّح»
(`auto_corrected` — corrected by a codebook rule) · «آلي - مراجعة معمّقة» (`deep_review` — the
deep AI review, a second higher-effort pass; not a person).

| Id | Field | Recognised as |
|---|---|---|
| D1 | `label_contact_type` | التصنيف الفعلي, `actual_contact_type` |
| D2a | `label_main_service` | الخدمة الرئيسية المصنفة, `classified_main_service` |
| D2 | `label_sub_classification` | تصنيف إدارة التميز, `classified_sub_classification` |
| D3 | `label_reason` | سبب التصنيف, `classification_reason` |
| D5 | `label_confidence` | ثقة النموذج, `ثقة التصنيف`, `confidence` |
| D6 | `label_provenance` | مصدر السبب الجذري, `مصدر التصنيف`, `provenance` |
| D7 | `label_root_cause` | السبب الجذري للاستفسار, `root_cause` |
| D8 | `label_bundle` | حزمة السبب الجذري, `الحزمة الموضوعية`, `bundle`, `umbrella` |
| D1b | `label_true_type` | النوع الحقيقي, `true_type` |

#### Sensitive columns — excluded at ingest (R3, BR-34/35)

Accepted only so their values can redact the same row's free text; then dropped. They
are never stored, sent to a model, logged or written to an artefact.

| Field | Recognised as |
|---|---|
| `customer_name` | اسم مقدم الطلب, Customer, `applicant_name`, `اسم المتعامل`, `Customer Name` |
| `nationality` | الجنسية, Nationality |
| `national_id` | رقم الهوية, ID number, `emirates_id`, `id_number`, `Emirates ID` |
| `mobile` | الهاتف الجوال, Mobile, `mobile_number`, `phone`, `رقم الهاتف`, `Phone` |
| `employee_number` | الرقم الوظيفي, Employee number, `الرقم الوظيفى` |
| `created_by` | انشاء بواسطة, Created by, `إنشاء بواسطة` |
| `email` | البريد الإلكتروني, Email, `e-mail` |

#### How values are read

`""`, `"-"`, `"--"`, `"nan"`, `"none"`, `"null"`, `"n/a"`, `"na"`, `"#n/a"`, `"#null!"` and a
float `NaN` are blank. Whitespace inside a value is collapsed. A number, date or
boolean in a text column is stringified; a dict or list is rejected.

- **Dates** — ISO 8601 first, then day-first (`03/04/2026` is 3 April). The same rule
  reads the period and every per-case date.
- **SLA** — `sla_status` is normalised to `within` · `near` · `over` · `unspecified`:
  SLA colours (🟢 Green / 🟡 Amber / 🔴 Red), `نعم`/`لا`, yes/no, booleans. When blank,
  `status` is read for an unmistakable timeliness word only; "Closed" is not "on time".
- **Recorded type** — `case_type` is read to `inquiry` · `service_request` · `complaint`
  · `incident` · `suggestion` · `compliment` (bilingual "Information - معلومات" works);
  `reference_lists.case_type_map` covers a tenant's own values.
- **Bilingual labels** — "English - عربي" values are split; either half matches.
- **Free text** is redacted before anything reads it: names → `[الاسم]`, Emirates ID →
  `[الهوية الإماراتية]`, case and tracking references → `[رقم التتبع]`, dates →
  `[تاريخ]`, amounts → `[مبلغ]`, employer names → `[جهة العمل]`, phone / e-mail →
  `[بيانات اتصال]`. Links are kept.

### `TenantSettings` — X1–X12, inside `reference_lists`

The context fields are sent in `reference_lists`, beside the lists (`ReferenceLists`
extends `TenantSettings`); there is no `settings` object (2026-12-23).

| Id | Field | Default | Notes |
|---|---|---|---|
| X1 | `source_system` | — | Printed in the introduction and the sources table. |
| X2 | `deadline_registry` | **required** | The deadline classes, complaints' shape: `[{ key, name_ar, name_en?, severity_values[], target, unit, kpi_target_pct? }]`, `unit` one of `calendar_hours` · `working_hours` · `working_days`, `kpi_target_pct` default 100 (carried; not printed yet). A case's class is the one listing its `severity` (folded), else the one class with no `severity_values` (at most one — every other case), else none: no deadline. ADPF: `[{ "key": "all", "name_ar": "جميع الحالات", "target": 2, "unit": "working_days" }]`. The printed target, and the framework indicators measured from timestamps — a working day is the calendar's working hours. Replaced `timeliness_target_working_days` (2026-12-23), which is refused with a 422 naming it. |
| X3 | `timeliness_framework` | **required** | `entity_process_kpi` · `tamm` · `gsr` · `other`. |
| X4 | `case_type_scope` | **required** | `inquiries_and_service_requests` · `inquiries_only` · `all_recorded_types`. Applied after dedup; excluded types counted. |
| X5 | `llm_threshold` | 0.75 | Rule-chain confidence below this → the model. |
| X6 | `review_threshold` | 0.65 | Below this, or still breaking a codebook rule → the deep AI review. Still below after it → flagged `low_confidence`, counted with its best labels. ≤ X5; ADPF ran X5 = X6 = 0.90. |
| X7 | `digital_channel_definition` | `all_non_phone` | Or `live_chat_and_self_service`. `digital_channels` overrides with an explicit list. |
| X8 | `root_cause_extraction` | `false` | Root causes, umbrellas, Sections 02–03. |
| X8a | `umbrella_count_range` | `"6–10"` | The discovery step's target. |
| X9 | `agent_level_reporting` | `false` | Per-owner figures, queues excluded, never ranked. Owner names reach the workbook only when on. |
| X10 | `focus_services_count` | 2 | Section 02 (1–5). |
| X11 | `working_calendar` — `weekend_days`, `working_hours` `{from, to}`, `holidays` `[{name, from, to}]` | weekend `["sat", "sun"]` (Monday to Friday), 07:30–15:30, no holidays | The client profile's entity calendar. Working-time maths for the framework indicators measured from timestamps; the headline timeliness reads `sla_status`. A holiday's `from` and `to` are both included; a one-day holiday has the same date in each. The string form and `public_holidays` are refused with a 422 naming this field. |
| X12 | — | — | Now `options.comparison_basis` (2026-12-23): `comparison_basis` in the reference lists is refused with a 422 naming where it went. |
| — | `frameworks` | the X3 framework | Registry selections with targets — see below. |
| — | `deflectable_bundles` | procedures, eligibility, values, payment dates, locations | Umbrella names that count as self-serviceable. |
| — | `event_threshold_pct` / `event_min_cases` | 50 / 30 | EVENTS. |
| — | `top_root_causes` / `root_causes_per_bundle` | 12 / 5 | ROOT_CAUSE_TOP. |
| — | `near_duplicate_similarity` | 0.95 | Classification: a case whose description + resolution embed at least this close to an earlier case copies its labels («آلي - موثوق»). On the ADPF Q2 file: 10.6% of cases, reviewed labels of such pairs agreed 95.3%. 1.0 turns it off; exact duplicates are always reused. |
| — | `faq_group_similarity` | 0.88 | FAQ detection: root causes at least this similar (cosine, embeddings) are one question. Calibrated on the ADPF Q2 master — 0.85 merges a request's follow-up into how to apply for it, 0.90 splits paraphrases. |
| — | `priority_faqs` / `faq_min_cases` | 8 / 3 | Section 04: how many priority FAQs are listed, and the smallest question group that can be one. |
| — | `queue_owner_pattern` | `SM-ND\|queue\|قائمة\|فريق` | Regex telling queues from people. |
| — | `case_type_map` | — | Recorded value → canonical type. |

#### The framework registry (`frameworks`)

`[{ "id": "...", "targets": { ... } }]`. Each indicator is computed when the export
supports it, otherwise reported as a fixed-wording recommendation to enable the field —
never as zero.

| Framework `id` | Indicator | Needs | Default target |
|---|---|---|---|
| `entity_process_kpi` | Response-time compliance | `sla_status`, or resolved/closed timestamps | each case's X2 class (`timeliness_working_days` sets one target for all) |
| `tamm_contact_centre` | Acceptance | `accepted_datetime` | 120 working minutes (`acceptance_minutes`) |
| | Classification | `classified_datetime` | 16 working hours (`classification_working_hours`) |
| | Resolution | `sla_status`, or `resolved_datetime` | the agreed SLA; from timestamps, each case's X2 class (`resolution_working_days`) |
| | Accuracy | `customer_verdict` or `reopen_flag` | — |
| | Pending cases | open cases + `escalation_datetime` | — |
| | First-contact resolution | `fcr_flag` (+ `closure_reason` for the exclusions) | — |
| `ad_gov_customer_service_guide` | Guide compliance | — | reference only, cited in the closing |
| `gsr` | GSR pillars | — | reference only |

### `ReferenceLists`

Every `TenantSettings` field above, and:

| Field | Required | Shape |
|---|---|---|
| `taxonomy` | **yes** | `{ id?, version?, main_services: [{ name_ar, name_en?, signals[], guidance?, crm_service_aliases[], sub_classifications: [{ name_ar, name_en?, signals[] }] }], crm_service_map: {tag: main}, edge_cases[], other_service?, examples[], recurring_situations: [{ situation, root_cause }] }` — the tenant's own; there are no built-in presets (BO, 2026-12-18). A preset name is refused (422) |
| `faq_catalogue` | no | `[{ question_ar, answer_ar?, question_en?, answer_en?, main_service?, keywords[] }]` — what FAQ detection judges coverage against (the answers are read, never written); enables `FAQ_COVERAGE` and `FAQ_CATALOGUE_VOLUME`. `keywords` is accepted and no longer used. `noveintel-ingest faq-catalogue` builds it from the tenant's FAQ workbook |
| `transactions` | no | `[{ main_service, sub_service?, service_code?, total_requests, taxonomy_main_service?, taxonomy_sub_classification?, counts_in_denominator }]` |
| `transaction_crosswalk` | no | `{ transaction service name: taxonomy main service }`, matched on the folded spelling, for volume names that differ from the taxonomy's (BO, 2026-12-18). Order: the row's `taxonomy_main_service`, then this, then a name match. A row that joins nothing is listed in `INQ_PER_100_TX.unjoined_rows` and still counts in the denominator |
| `guidebook` | no | The uploaded document's details — `{ file?, document_type?, edition?, document_date?, language? }` (BO, 2026-12-18) — with its text as `{ title, pages, year, topics[], entries: [{title, text}] }` or the extracted-guidebook shape unchanged. The methodology lists title (else the file name), edition and date. Its FAQs join FAQ detection; the gap table it feeds is disabled |
| `umbrellas` | no | `{ version, umbrellas: [{ id, name_ar, name_en?, meaning_ar?, meaning_en? }] }` — the set the last run returned, carried forward (nothing for an admin to enter; the BO's ADPF sample has a starting set for tests) |

There is no `vocabulary` list (BO, 2026-12-18): banned words come from the platform's list and every name is the tenant's own value name. A `vocabulary` key is ignored.

**ADPF's codebook** (`tests/fixtures/taxonomy_adpf_codebook_v1.json`) is a full example:
13 main services and their sub-classifications with the codebook's assignment signals,
English names, the edge cases, a crosswalk learned from the Q2 master, the root-cause
codebook's recurring situations and 111 reviewed, redacted examples. The classifier shows
each batch the examples most similar to it. A taxonomy with names only classifies on the
names alone; its accuracy has not been measured.

`taxonomy.examples` is how a tenant teaches the classifier its reviewers' practice:
`[{ description, resolution, main_service, sub_classification, root_cause? }]`, redacted.

### `ComparisonBaseline` and `options.comparison_basis` (R9, X12)

The CDA domain's shape (2026-12-23, replacing `history`). `comparison` is the period this
run is measured against, **pre-aggregated**: a previous run's `snapshot` (a
`PeriodSnapshot`: `label_ar`, `label_en`, `total_cases`, `classified`,
`within_deadline_pct`, `digital_share_pct`, `reclassification_rate`, `channel_pct`,
`bundle_counts`, `contact_type_counts`, `main_service_counts`), sent back as it came.
`label_ar` and `total_cases` are required; unknown keys are accepted and ignored. The
service keeps no history and never recomputes a baseline.

`options.comparison_basis` — `previous_period` or `same_period_last_year`, default `null`
— says what the baseline is. It names it («الربع السابق» / "the previous quarter", by the
report's granularity) and tells the writer what it means; it changes no figure.

| Sent | Result |
|---|---|
| `comparison` + `comparison_basis` | `metrics.COMPARISON`; the executive summary's comparison subsection, its table and `comparative_analysis`; `sections.executive_summary.changes`; `channel_comparison_bar` |
| `comparison` alone | `422 invalid_request` — "A comparison baseline needs options.comparison_basis" |
| `comparison_basis` alone | The executive summary prints the comparison heading with «لا تتوفر بيانات الفترة السابقة للمقارنة.» / "No prior-period data was available for comparison."; `comparative_analysis` is `""`; warning `comparison_baseline_missing` `{comparison_basis}` |
| neither | No comparison, no note, no warning |

`history` (the old field) is refused with a 422 naming its replacement.

**The changes are the engine's.** For each of `total_cases`, `within_deadline_pct`,
`digital_share_pct`, `reclassification_rate` that **both** periods measured:
`{current, baseline, change, change_pct}` — `change` the difference (cases, or
percentage points), `change_pct` the change relative to the baseline, one decimal,
half-up, `null` on a zero baseline. A figure either period did not measure is left out.
The writer is given them in `previous_period.changes` (with `basis`, `name`, `label`
and the baseline values) and told to quote them as given, unsigned, the direction in
words; the figure check grounds them like any other value.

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
| `severities` | Severity values as recorded |
| `staff` | Owner names — printed only with agent-level reporting (X9); the spelling is the tenant's |

A table printing a recorded value the catalogue does not cover (and that carries no English
of its own) is withheld from the English report; one printing a value recorded in English
with no Arabic name, from the Arabic report — see `docs/api.md`, *English names per table*
and *Arabic names for values recorded in English*.

**Colours (Prerequisites §5).** Without `brand`: NoveAI Navy `#201853` and Magenta
`#7E2362`. With it: the tenant's colours on headings, banners, table headers, the cover,
the contents and chart accents. The within / near / over colours `#2E8B6B` / `#C68A2E`
/ `#B5393F` are platform-locked.

---

## Result

### `InquiriesBundle`

| Field | Notes |
|---|---|
| `run_id` | Job id, log correlation id, part of every artefact key. |
| `period` | The reporting window, from the opening dates. |
| `total_cases` | `|S|` — in-scope cases after artefact rows, duplicates and the scope. The one denominator (R2). |
| `metrics` | The engine output — below. |
| `narratives` | `{ ar, en? }` — `ReportNarratives`: `report` (29 fields) and `sections`. |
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

### `metrics` — the engine output (Data Mapping §4)

Every number the report prints is here; the prose is checked against it. `S` is the
in-scope case set, `L` its labelled subset whose true type is an inquiry or service
request.

| Key | Computed as |
|---|---|
| `KPI` | `total_cases` = \|S\|; `classified` = \|L\| and `classified_pct`; `closed_cases`; `reclassification_rate`; `main_services`, `sub_classes` (distinct in L); `bundles`; `within_deadline_pct` = (within + near) / \|S\|; `digital_share_pct`; `top_service` {name, pct of L, count}; `inq_per_100_tx`; period label and date range; `source_system`; `deep_reviewed`; `low_confidence_after_review` |
| `MONTHLY` | counts of S by opening month, % of S, month-over-month change |
| `CHANNEL` | counts and % of S by channel as recorded, with the digital flag |
| `CASE_TYPE_RECORDED` | counts and % of S by recorded type |
| `MAIN_SERVICE`, `SUB_CLASS` | counts and % of L; a «غير مصنَّف» row = \|S\| − \|L\| − out-of-scope, % of S |
| `ACTUAL_TYPE` | D1 over S (sums to \|S\| — the S3.2 table) |
| `RECORDED_VS_ACTUAL` | recorded type vs D1, per contact type, and the crosstab |
| `RECLASSIFICATION` | D4 count, rate over S, redacted evidence sample |
| `SUB_CLASS_BY_TYPE` | D2 within each D1 |
| `SERVICE` | the recorded service tag (O9) |
| `RECORDED_VS_TRUE` | catalogue crosswalk(recorded tag) = main service: match / mismatch %, least- and most-matching tags |
| `TIMELINESS`, `SLA` | within · near · over · unspecified, counts and % of S; within-deadline and breached % |
| `NEAR_OVER_BY_SERVICE` | share of near + over within each main service (≥ 10 cases) |
| `SEVERITY` | after relabelling (عادي → روتيني، عاجل → حرج) |
| `CLOSED` | closed = closed date present; closure rate |
| `DEPARTMENT` | counts, with each department's dominant type and sub-classification |
| `OUT_OF_SCOPE_DETECTED` | true type complaint / incident / compliment — the Domain 02 handoff |
| `CLASSIFICATION_QUALITY` | provenance split and %, mean confidence, % ≥ X5, deep-reviewed, duplicates reused, low-confidence after review (`queue_size_at_compute`), cleared, taxonomy, umbrella set version, routed to model |
| `EVENTS` | clusters (umbrellas with X8, else sub-classifications) whose month count ≥ (1 + θ) × the previous month and ≥ the minimum |
| `BUNDLE` (X8) | counts and % of L per umbrella; carried umbrellas at zero included; `new` flags |
| `ROOT_CAUSE_TOP` (X8) | top-k causes; per umbrella top-n |
| `BUNDLE_BY_SERVICE` (X8) | main service × umbrella counts and row % |
| `NEAR_OVER_BY_BUNDLE` (X8) | share of near + over within each umbrella |
| `SERVICE_FOCUS` (X8) | per top-N service: count, share, months, peak, within-deadline (1 − over / count), sub-classes, umbrellas, phone and live-chat % |
| `DEFLECTABLE_PCT` (X8) | cases in deflectable umbrellas / \|L\| |
| `INQ_PER_100_TX` | \|L\| / Σ transactions (rows with `counts_in_denominator`) × 100; per main and sub service by join. With the BO's ADPF sample the rows sum to 55,492, so the Q2 ratio is 19.2 (the file's own total says 141,506; open with ADPF) |
| `FAQ_COVERAGE` (catalogue) | per main service: the coverage cases (the procedures umbrella with X8, else inquiry-type cases), those `covered` and `partial`, and their % — a sum of each case's `faq_status`; a case whose question group was not judged counts as not covered |
| `FAQ_CATALOGUE_VOLUME` (catalogue) | every catalogue (and guidebook) FAQ: `cases` it covers, and `partial_cases` it touches without fully answering, listed beside and never added in — sums of `faq_match`; entries nobody asked about are listed at zero. Partial is the less certain verdict: on the Q2 master, partial and not covered swapped for about one group in eight between two judging configurations, while covered held |
| `AGENT` (X9) | per non-queue owner: count, %, within-deadline %; alphabetical, never ranked |
| `COMPARISON` | with a `comparison` baseline: `basis`, `label`, `label_en`, `changes` (per figure `{current, baseline, change, change_pct}` — above), `channels` (`{label, baseline_pct, current_pct}`), `bundles` (`{label, baseline, current}`) |
| `JOURNEY_MAP` | frictions: name AR/EN, root-cause category, remedy, case count = Σ of the case groups assigned to it |
| `NOTIFICATION_OPPORTUNITIES` | type, trigger, sample message, eliminable cases = Σ of their groups |
| `VALIDATED_FAQS` | the priority FAQs: the largest question groups, as customer questions (AR/EN) — **no answer**; `frequency` = cases carrying its `faq_id`; `validation_status` (`new` · `partial` · `in_catalogue` · `in_guidebook` · `not_checked`); `matched_faqs`, the catalogue questions that answer it; dominant `main_service` and `bundle`; `root_causes`, its three commonest phrasings with counts; `evidence_case_ids` (first 20) |
| `GAP_TABLE` | per friction: guidebook status, excerpt, gap type, deterministic priority, recommendation, case count |
| `PATTERNS` | the largest case groups |
| `FRAMEWORKS` | every registry indicator: status, value, numerator / denominator, target, recommendation |
| `PARSE_LOG` | records received, artefact rows, duplicates, entity rows, scope exclusions, mapped / unmapped / present-but-empty / label / system / sensitive columns, unreadable dates |
| `METRIC_GAPS`, `DATA_NOTES` | fixed-wording recommendations for missing optional inputs; notes for present-but-empty columns |
| `DATA_GAPS` | the tables (or whole sections) an optional column left empty: `{code, scope, columns}` — `code` `table_not_supplied` · `table_empty` · `section_not_supplied` · `section_empty`; `scope` a table id or a section key (*Columns and absence*, above) |

**What the model decides, and what it never does.** It writes labels (contact type,
main service, sub-classification, root cause, an FAQ verdict per question group),
names umbrellas, frictions, priority FAQ questions, notification opportunities and gap
assessments, and writes prose. It never writes a count — nor an FAQ answer: every
figure above is computed from labels and group assignments.

**How FAQs are found** (`analysis/faqs.py`). Each case's question is its root cause
(else its redacted description). The distinct texts are embedded (Core42,
`CORE42_MODEL_EMBED`, an approved model) and grouped by similarity
(`faq_group_similarity`); each group is shortlisted against the catalogue by embedding,
and the model judges it covered / partial / not covered from the shortlisted entries,
answers included. The largest groups also get a customer question, and one more call
merges groups that ask the same question. Every group behind the coverage figure is
judged. The verdicts are per-case labels; the engine sums them.

### `ClassificationSummary`

`taxonomy`, `llm_threshold`, `review_threshold`, `provenance` (D6 split), `mean_confidence`,
`deep_review` (`reviewed`, `low_confidence`, `duplicates_reused`, up to 500
`low_confidence_case_ids`, `truncated`), `umbrella_set_version`,
`umbrellas` — each `{ id, name_ar, name_en, meaning_ar, meaning_en, cases, new,
member_root_causes }` — the set the platform stores and sends back next period.

### `narratives` — `ReportNarratives`

`report` is the Full Report Prompt §4 `InquiriesReportNarratives`, 29 fields:
`intro_statement`, `executive_summary`, `comparative_analysis`, `statistics_intro`,
`monthly_narrative`, `main_service_narrative`, `sub_service_narrative`,
`transactions_ratio_narrative`, `channel_narrative`, `recorded_vs_true_narrative`,
`timeliness_narrative`, `service_focus_narratives[]`, `root_causes_intro`,
`bundle_distribution_narrative`, `bundle_by_service_narrative`, `bundle_narratives[]`,
`top_root_causes_narrative`, `timeliness_by_bundle_narrative`,
`digital_opportunity_narrative`, `priority_faqs[]`, `roadmap_intro`, `initiatives[]`
(`title`, `horizon`, `bundle_ref`, `addresses_cases`, `description`), `key_findings[]`,
`recommendations[]`, `closing_statement`, `methodology_note`, `event_narratives[]`,
`friction_points[]`, `top_service_short`. Conditional fields are empty when their input
is absent. `addresses_cases` is the referenced item's engine count.

`sections` is `SectionNarratives`, the retired sections' prose — kept in the contract,
always empty now: `contact_type_narrative`,
`reclassification_narrative`, `out_of_scope_narrative`, `department_narrative`,
`journey_narrative`, `digital_gaps_narrative`, `gap_root_causes_narrative`,
`digital_transformation_narrative`, `ai_use_cases_intro`, `ai_use_cases[]` (`title`,
`function`, `source_ref`, `effort`, `impact_cases`).

### `report` — the sample output's sections as data

The report follows the structure of the ADPF Q2 2026 sample output, which the BO
confirmed as the report's sections (2026-10-14). The Definition Sheet's other sections
— the customer-journey section, the guidebook digital-gap analysis, the
digital-transformation plan and the AI use cases, and the Fujairah subsections of its
classification map — are retired: disabled in the service's section registry, so no
run produces them, and absent from `ReportSection`, so no request can ask for them.

`{ document_name, language, rtl, entity, period, cover, metadata, sections[] }`. `cover`
has `id` `cover` (`tiles` O1–O6 and `extra_tiles`, each `{ label, value }`, both totals
labelled — R7; a tile carries no requirement code — it had an `output_id` until 2026-12-20). Each section has `id`, `key`
(`ReportSection`), `title`, and any of `content`, `bullets`, `tables` (`columns`, `rows`),
`charts`, `notes`, `subsections`. In the English report, a table printing a name with no
English is `{ "withheld": true, "note" }` and its chart `{ "key", "withheld": true,
"render_in_document": false }` (`docs/api.md`, *English names per table*). The cover's
top-service tile is left out of the English cover when that service has no English name.

| Id | `key` | Title (AR · EN) | Present |
|---|---|---|---|
| `executive_summary` | `executive_summary` | الملخص التنفيذي · Executive summary | always; the comparison as a subsection with a `comparison` baseline, or its note with `options.comparison_basis` alone |
| `01` | `statistics` | الإحصاءات العامة ولوحة المؤشرات · General statistics and indicator dashboard | always — monthly, main services, inquiries vs transactions, channels, recorded vs true, timeliness with the framework table |
| `02` | `service_focus` | تركيز الخدمات ذات الأولوية · Priority service focus | X8 on |
| `03` | `root_causes` | الأسباب الجذرية وارتباطها بالخدمات · Root causes and their link to services | X8 on |
| `04` | `digital_content_opportunities` | فرص المحتوى الرقمي الموجَّه · Targeted digital-content opportunities | always; the priority FAQs need no catalogue, FAQ coverage needs one, the self-service share needs X8 |
| `05` | `improvement_roadmap` | خارطة الطريق التحسينية المقترحة · Proposed improvement roadmap | always; one subsection per horizon |
| `conclusion` | `conclusion` | الخلاصة والتوصيات · Conclusion and recommendations | always |
| `appendices` | `appendices` | الملاحق · Appendices | always — methodology (sources, parse log, method, fields, quality — R1), qualitative observations (events), journey friction points |

A section hidden in `options.sections` is not in `sections[]`; with `appendices` hidden,
the methodology is its own last entry (`id` and `key` `methodology`, its title
«منهجية التحليل» · "Analysis methodology"). Sections 01–05 keep the number they have in
the full report («القسم 01 — …», "Section 01 — …"), so a section hidden or without data
leaves a gap; with X8 off the full report has no 02–03 and the rest are 01–03.
Subsection ids follow their section (`01.2`, `appendices.1`) and are renumbered when one
is dropped.

### `sections` — `ReportSectionItems` per section

Always every `ReportSection` key (the cover included), whatever the run printed — CDA's
fields, plus the titles:

| Field | Notes |
|---|---|
| `section` | The key. |
| `title_ar`, `title_en` | The printed title, without its number. |
| `status` | `available` (printed) or `absent`. |
| `absence_reason` | `null` when available; else `hidden` (`options.sections` hid it), `root_cause_extraction_off` (`service_focus`, `root_causes` with X8 off) or `no_data` (the run had nothing for it, e.g. no bundles). |
| `narrative_fields` | The `narratives.*.report` / `.sections` fields it prints, in order — empty in `narratives` when hidden. The appendices list `methodology_note`, which is written even when they are hidden. |
| `outputs` | The `OutputKey`s it displays, in order, whatever it printed (`SECTION_OUTPUTS`): the cover's are the headline figures. |
| `tables` | The table ids it printed, in order (below). `[]` when absent or `show_table` is off. |
| `charts` | The `ChartKey`s it drew, in order — each is `outputs[key].chart`. `[]` when absent or `show_chart` is off. |
| `display` | The `SectionDisplay` the request gave it, or the default. |
| `data_notes` | `{ ar, en? }` — the data notes it printed, in order: under a table, a subsection or the section — the absent-column notes among them. |
| `changes` | `executive_summary` only, with a baseline: `metrics.COMPARISON.changes`. `null` otherwise. |

With `appendices` hidden, what the methodology printed alone is listed on `appendices`
(absent, `hidden`).

Table ids: `cover_indicators` (cover); `comparison` (executive summary); `monthly`,
`main_services`, `sub_classifications`, `inq_per_100_by_main_service`,
`inq_per_100_by_sub_service`, `channels`, `recorded_vs_true`, `timeliness`, `frameworks`,
`near_over_by_service` (01); `focus_{1–5}_facts` (02); `bundles`, `bundle_by_service`,
`bundle_{n}_root_causes`, `top_root_causes`, `near_over_by_bundle` (03); `faq_coverage`,
`self_service_share` (04); `roadmap_immediate`, `roadmap_short`, `roadmap_medium` (05);
`sources`, `parse_log`, `fields`, `friction_points`
(appendices).

### `outputs` — `{ OutputKey: ReportOutput }` (the CDA domain's outputs layer)

Every key is always present, in key order. An output the data cannot support is
`"status": "absent"` with an `absence_reason` and its `data_notes`, never a missing key;
its `value`, `breakdown` and `chart` are null. There is **no separate chart list**: a
chart is `outputs[key].chart`, and a chart output's key is the chart's own `ChartKey`.
Outputs do not follow `options.sections`: a hidden section's figures and charts are
returned for the dashboard (its charts drawn as they would print), except those only the
qualitative analysis produces, which does not run for a hidden section.

| Field | Notes |
|---|---|
| `key` | The `OutputKey`. |
| `status` | `available` or `absent`. |
| `absence_reason` | `null`, or `not_supplied` (a column it needs is in no record, or the reference list was not sent), `no_data` (the column was sent empty, or the data holds nothing — e.g. a third focus service when there are two), `not_configured` (X8 off), `not_computed` (its section was hidden, so the analysis behind it did not run), `no_baseline` (`channel_comparison_bar` with no `comparison`). |
| `value` | A headline figure: `{value, unit, denominator}` — `unit` `count` · `pct` · `label` · `per_100`; `denominator` `{value, basis: cases \| classified}` on every percentage. `null` for a chart output. |
| `figures` | Supporting figures, e.g. `classified` beside `classified_pct`, `pct` and `count` beside `top_service`. |
| `breakdown` | The split a chart draws, in full (the chart may draw only the first entries): `items[]` `{label_ar, label_en (null where no English is known), value, pct}` and `denominator`. On the month, main-service, sub-classification, service-tag, channel, timeliness, umbrella and top-root-cause outputs; `null` on multi-series charts, whose series are in the chart. |
| `data_notes` | `table_not_supplied` / `table_empty` (or the section-wide form) when a column it stands on is missing. |
| `source` | Where in `metrics` it is read from, e.g. `KPI.within_deadline_pct`, `CHANNEL`. |
| `chart` | `ChartSpec` or `null`. |

Headline figures (the cover): `total_cases`, `classified_pct`, `main_services`,
`sub_classes`, `closed_cases` (U10), `reclassification_rate` (U4), `within_deadline_pct`
(U11/U12), `digital_share_pct` (U8), `top_service`, `inq_per_100_tx` (the transactions
list), `bundles` (X8). Chart outputs: Section 01 `monthly_bar`, `main_service_bar`,
`sub_service_bar`, `service_distribution`, `inq_per_100_bar`, `channel_donut`,
`channel_comparison_bar`, `recorded_vs_true_stacked`, `timeliness_donut`; Section 02
`focus_{1–5}_monthly_bar`, `focus_{1–5}_subclass_donut`, `focus_{1–5}_bundle_bar`;
Section 03 `bundle_bar`, `bundle_service_heatmap`, `top_root_causes_bar`,
`near_over_by_bundle_bar`; Section 04 `faq_coverage_bar`, `howto_by_service_bar`. The
retired sections' charts are not outputs.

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

Chart keys (`options.chart_kinds` accepts all of them; the retired sections' are never drawn): `classification_mix` (O7), `actual_type_mix` (O8), `service_distribution` (O9),
`timeliness_donut` (O10, locked colours), `severity_mix` (O11), `channel_donut` (O12),
`sub_class_by_type` (O13), `department_distribution` (O14), `monthly_bar` (O19),
`period_comparison` / `channel_comparison_bar` (O20),
`bundle_bar` (O22), `bundle_service_heatmap` (O23, data only — not drawn in Word),
`top_root_causes_bar` (O24), `near_over_by_bundle_bar` (O25), `inq_per_100_bar` (O26),
`main_service_bar`, `sub_service_bar`, `recorded_vs_true_stacked`, `faq_coverage_bar`,
`howto_by_service_bar`, `focus_{1–5}_monthly_bar`, `focus_{1–5}_subclass_donut`,
`focus_{1–5}_bundle_bar`.

### `documents` — `RunDocuments`

| Field | Notes |
|---|---|
| `report` | `{ ar, en? }` Word documents. |
| `report_data` | `{ ar, en? }` the report JSON they were drawn from. |
| `workbook` | The companion workbook (R10): summary · all cases · one sheet per actual contact type · reclassification · deep review · out of scope (Domain 02) · with a catalogue, «حجم الأسئلة المعتمدة» — every approved FAQ with its case volume. Columns: the universal columns sent (in U-id order), then D1, D1b, D2a, D2, D3, D4, D5, D6, D7, D8, deep-reviewed, low-confidence, copied-from-duplicate, priority FAQ, catalogue coverage, the catalogue question that answers it, corrections. Each header is the column's Arabic label alone, without its code; D2a and D2 read «الخدمة الرئيسية المصنفة» and «التصنيف الفرعي المصنف», so they differ from U6 and U16. No identity column; redacted text. |
| `labels` | Per-case labels JSON: `label_*` fields, `misclassified`, `deep_reviewed`, `low_confidence`, `duplicate_of`, `faq_id`, `faq_status`, `faq_catalogue_question`, `corrections` — what the platform stores and sends back next period as frozen labels. |

`DocumentRef`: `container`, `key`, `filename`, `content_type`, `size_bytes`, `url`,
`expires_at`.

### `usage` — `RunUsage`

`tokens`, `cost` (`null` when unpriced; `0.0` only for a revision's rebuild, which makes
no call), `input_tokens`, `output_tokens`, `calls`, `model`, `by_stage` — `near_duplicates`
(embeddings), `classification`, `deep_review`, `umbrella_discovery`, `journey`, `faqs`,
`gaps`, `narratives`, `translation`; a revision's: `revision`, `translation`. Cost applies
`CORE42_INPUT_COST_PER_1M` to every input token, embeddings included, so it overstates
them (≈ 10× their real rate); the per-stage tokens let a caller price them apart.

---

## Section revision

`POST /v1/inquiries/sections/revise` — [`api.md`](api.md) describes the two calls.

### `ReviseSectionRequest`

| Field | Notes |
|---|---|
| `period` | The bundle's `Period`, unchanged. |
| `metrics` | The bundle's `metrics`, unchanged — the figures the revision may quote. |
| `revision_basis` | The bundle's `RevisionBasis`, unchanged — below. |
| `narratives` | `{ ar, en? }` — `ReportNarratives` as they stand. `ar` is required to propose. |
| `section` | `ReportSection`; not `cover`, not hidden, and one of `revision_basis.sections`. |
| `instruction` | `str` ≤ 4,000, or absent / blank for a rebuild. |
| `reference_lists`, `options`, `entity` | The run's, as sent. The required reference lists are required; `settings` is refused, as for a run. |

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
