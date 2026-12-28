# traceledger — order-to-cash uat & audit engine

this is the full requirements reference. start with the [readme](README.md) for the simple overview or [the plan](docs/IMPLEMENTATION_PLAN.md) for the build order.

## a quick guide to the terms

- order-to-cash: the steps from a sale to recording the money received.
- uat: user acceptance testing; checking whether the app does what business users expect.
- reconciliation: comparing records and amounts to see whether they match.
- provenance and lineage: where a record came from and how it links to later steps.
- quarantine: keeping a problem row aside with a reason, instead of dropping it.
- idempotent: safe to repeat without creating extra records or financial effects.
- ar: accounts receivable; the amount customers still owe.
- gl: general ledger; the main set of accounting entries.
- synthetic or simulated: made-up practice data, clearly marked as such.
- manifest and hash: a saved summary and a fingerprint used to check for changes.

## product and technical specification | v0.1 | 27 december 2026

status: requirements reference. phase 2 adds the financial simulator to the phase 1 foundation and phase 1.5 source dashboard. see [what passed](docs/PROGRESS.md) for verified acceptance checks and [measured results](docs/BENCHMARKS.md) for actual benchmarks. later testing and governance phases remain separate.
audience: portfolio reviewers, systems assurance engineers, financial systems teams and business uat owners.

## 1. product intent

traceledger is a local, reproducible assurance workbench for an order-to-cash (o2c) migration. it turns business-user requirements and edge cases into executable browser and database tests, reconciles legacy and target financial records, captures evidence, manages defects and traces discrepancies through the integration pipeline.

the project reflects an internship workflow i recently dealt with: accounting end users proposed expected scenarios and edge cases; testers executed application interactions and verified the subledger and general ledger using sql; a uat tracker and issue tickets recorded results, with screenshots for failures; transaction tracing and root-cause investigation consumed the most time. this project uses no employer systems, data, screenshots, internal rules or proprietary tooling.

### problem and hypothesis

a new order-to-cash platform can appear to work at the ui while losing, duplicating, misclassifying or misdating financial records downstream. manual test evidence across a browser, sql client and tracker makes defects expensive to diagnose. the workbench should make each requirement, test, event, assertion and finding traceable from one dashboard.

hypothesis: deterministic testing, lineage-aware reconciliation and first-divergence attribution can reduce diagnosis effort compared with manually joining the source, target, ar subledger and gl. this hypothesis must be measured, not asserted as a production outcome.

### scope

- full migration and integration, from a simulated legacy sales system into a simulated target order, billing, accounts receivable (ar) and gl service.
- migration of historical invoice-line data; new target workflow testing after cutover.
- data reconciliation, business logic, financial controls, regression, access/authorization and exception handling.
- dashboard-only user experience: react frontend; python api and execution workers; postgresql.
- public invoice-line dataset plus explicitly labeled simulated missing workflow fields.
- one-million-source-row benchmark; separately report unique invoices and generated downstream records.
- evidence, configurable tests, requirements traceability, defect lifecycle, risk scoring and ci/cd.

not in scope: production erp connectors or live credentials, payment processing, real invoices being sent, real customer identity, direct external testrail/jira integrations, formal audit opinions, statutory accounting compliance, ai-generated root causes, or reproducing any employer's interface. no public deployment or external users required.

## 2. public data and provenance

primary candidate: daqing chen (2012), online retail ii, uci machine learning repository, https://doi.org/10.24432/C5CG6D ; dataset page: https://archive.ics.uci.edu/dataset/502/online+retail+ii . uci reports 1,067,371 rows, missing values, invoice number, stock code, description, quantity, invoice timestamp, unit price in gbp, customer id and country. cancellation identifiers begin with c (case-insensitive). license cc by 4.0: https://creativecommons.org/licenses/by/4.0/ .

ingestion:
- user imports the official xlsx through the dashboard, or a reproducible fixture-fetch task imports it for ci/benchmarking. no mandatory external dataset access for the small test suite.
- record input filename, source citation, license, sha-256, sheet name and original row ordinal. maintain original raw values and lineage; publish attribution and transformation notice.
- select exactly 1,000,000 raw rows deterministically in canonical sheet/row order; separately allow the full dataset. do not cap the selection after silently filtering invalid records.
- parse dates and gbp decimals; preserve invoice numbers as text. generate a stable line id using file digest, sheet and row number; invoice number and stock code alone are not unique.
- profile missing customers, unusual prices, negative quantities, repeated lines and cancellation codes. flag ambiguous records instead of assuming fraud or inventing a corresponding order. preserve legitimate repeated lines; do not indiscriminately deduplicate.
- normalize cancellations to credit scenarios only when supported by documented mapping; unmatched returns and other ambiguous rows go to quarantine or a separately documented exception population. missing customer ids are retained with explicit unknown/status handling or quarantined under the scenario policy.
- emit accepted, quarantined and excluded totals; source count = accepted + quarantined + excluded. benchmark includes ingestion of the full selected population and reports actual accepted processing count.
- generate synthetic order/fulfillment, ar, receipt/payment allocations, approval events, roles, gl journals and mapping tables using versioned, seeded rules. currency gbp; no fx unless future extension.
- keep raw, normalized, simulated and fault-injected datasets distinguishable. hash snapshot manifests; no source data modifications in place.

## 3. business workflow and cutover

    legacy invoice lines -> staging validation -> canonical sales snapshot
                                   |
                                   v
      mapping/transformation -> target order/billing/credit records
                                   |
                     event outbox -> ar subledger -> gl journals
                                   |
                       simulated receipts and allocations

historical migration preserves eligible line values and business keys. synthetic order headers are reconstructed from grouping rules, not claimed to be real orders. for post-cutover uat, operators create new test orders in a sandbox target application, approve, fulfill, invoice, apply receipt, create credit and close periods; not all paths require every step.

simplified accounting specification (portfolio assumptions):
- invoice posted: debit ar, credit revenue for the invoice amount.
- receipt applied: debit cash, credit ar.
- credit memo: debit sales returns/contra-revenue, credit ar.
- voids/reversals: compensating entries reference original entries, never erase posted history.
- partial payments leave open ar; overpayments/unmatched receipts go to an explicitly modeled unapplied cash liability, with later allocation; no silent revenue change.
- document amounts computed in decimal/minor units with defined rounding; signed source-to-target movement rules are versioned. tax, shipping charges, cogs, inventory accounting and real revenue recognition judgments are out of scope.
- posting date versus original document date and accounting period are distinct. a closed-period posting is blocked, unless an explicitly approved alternate scenario is defined.
- cutover has immutable legacy snapshot, mapping version, idempotency key and reconciliation checkpoint. re-run should not produce duplicate financial effects.

## 4. human workflow and features

1. **requirements intake:** accounting users create requirements with owner, priority, business context, expected behavior, examples, edge cases and acceptance criteria. bulk csv import is optional.
2. **scenario authoring:** tester links scenarios to one/many requirements; record preconditions, role, input, ordered steps, expected ui state and sql assertions. version before approval; edits create a new version.
3. **execute:** from a run form choose environment/snapshot, baseline/release, scenario suite and fault profile. worker launches browser-driven scripts against a separate mock target-app route/service and executes independent parameterized read-only sql checks across stages.
4. **evidence:** capture failed-step screenshots, relevant redacted query excerpts, expected/actual values, assertion counts, timings, build/snapshot/test versions, artifact hashes and run ids. success evidence includes assertion outcomes; screenshots optional by policy.
5. **triage:** failing assertions create/find a defect, fingerprint based on rule plus entity plus environment, group related symptoms without collapsing distinct defects, assign severity and owner, write investigation notes and link reruns.
6. **trace:** click a failed entity and show source, staging, target, ar and gl records side by side, alongside actual/predicted differences and correlation ids.
7. **retest and sign-off:** reviewer verifies correction against a new run, records waiver or approval with justification; reviewer cannot approve own change in modeled roles. original evidence stays available.

uat tracker is an original, purpose-built interface inspired by the workflow, not a clone of testrail or jira. defect states: open -> triaged -> in progress -> ready for retest -> verified -> closed; failed retest returns to open; waiver requires reviewer, scope, reason and expiry.

## 5. minimum test catalog

every scenario includes metadata, fixture, ui steps where applicable, independent sql assertions, expected outcomes and failure evidence. test ids below are initial scope; underlying requirements receive stable ids (`REQ-O2C-xxx`), and controls receive `CTL-O2C-xxx` where relevant. one test may map to multiple requirements/controls.

| id | category | test and expected behavior |
|---|---|---|
| `REC-01` | recon | source eligible keys all appear in target; missing/extras reported separately |
| `REC-02` | recon | source and target gbp amounts agree per line, invoice and population |
| `REC-03` | recon | detect doubled target line/external key without treating legitimate source repeats as duplicates |
| `REC-04` | recon | target invoice total reconciles to ar transaction total |
| `REC-05` | recon | ar signed posting totals reconcile to gl ar movements |
| `REC-06` | recon | each gl journal has zero net debit-credit difference |
| `REC-07` | recon | gl amount can be balanced yet mapped to wrong account; verify expected mapping |
| `REC-08` | recon | beginning ar + invoices - credits - applied receipts = ending ar by customer and period |
| `BIZ-01` | logic | ui creates valid order and db stores expected quantities, price and status |
| `BIZ-02` | logic | fulfillment and invoicing obey configured event/state order |
| `BIZ-03` | logic | partial receipt leaves correct balance and status |
| `BIZ-04` | logic | full receipt settles invoice; no unintended revenue movement |
| `BIZ-05` | logic | partial credit reduces ar and posts contra-revenue |
| `BIZ-06` | logic | valid full cancellation/reversal retains history and offsets original posting |
| `BIZ-07` | logic | unapplied or excess receipt follows defined allocation flow |
| `CTL-01` | control | block posting to closed period, including direct api attempts |
| `CTL-02` | control | require approval for simulated credit above configured threshold |
| `CTL-03` | control | creator cannot approve own controlled credit |
| `CTL-04` | control | journal postings are immutable through normal application functions |
| `AUTH-01` | access | read-only role cannot create or alter business records |
| `AUTH-02` | access | ar clerk cannot perform authorized-only gl tasks |
| `AUTH-03` | access | scoped user cannot retrieve another tenant's records via route/api id substitution |
| `AUTH-04` | access | reviewer cannot modify signed evidence or approve own run/change |
| `ERR-01` | exceptions | unmapped account gets quarantined with reason; no silent gl entry |
| `ERR-02` | exceptions | invalid/missing key or amount is surfaced with provenance |
| `ERR-03` | exceptions | duplicate/replayed event does not duplicate financial effects |
| `ERR-04` | exceptions | transient worker failure retries safely; permanent failures enter dead-letter state |
| `ERR-05` | exceptions | out-of-order prerequisite event is deferred or rejected, with reason |
| `REG-01` | regression | same input/config produces same business outputs across deterministic reruns |
| `REG-02` | regression | known-good baseline vs candidate release compares semantic outputs, not timestamps/uuids |
| `REG-03` | regression | changes to mapping trigger affected reconciliation and control tests |
| `REG-04` | regression | cutover rerun leaves count, amounts and idempotency keys invariant |

all control rules are illustrative project-defined rules, not an audit certification or assertion that a real organization uses them. use project-specific threshold values documented separately.

## 6. trace and root-cause engine (core differentiator)

each entity/event includes run id, dataset snapshot, document/line id, event id, causation id, correlation id, upstream linkage, source row id, stage, stage sequence, transform/mapping version, status and payload digest. use explicit relations to support one-to-many journals, many-to-many receipts and credit links.

compare normalized expected versus observed values independently by stage:
1. retrieve expected source lineage and mapping version.
2. walk ordered causal graph; do not assume timestamps alone establish order.
3. compare keys, signed amount, account, customer, currency, status, period and cardinality at each boundary.
4. identify the earliest observed divergence; distinguish root candidate from downstream symptoms.
5. return rule id, affected entities, link to evidence and a deterministic confidence label: confirmed by observed mismatch, probable, or unresolved. missing logs/ambiguous joins never yield a fabricated definite root cause.
6. present candidate technical remediation as suggestion, e.g., inspect mapping or outbox retry; no automatic financial correction.

example (invented sandbox ids): invoice `INV-0042` expected gbp 120.00. legacy and target invoice both gbp 120.00; ar entry gbp 120.00; gl ar debit gbp 102.00. if journal is also balanced, investigate the gl posting transform because ar->gl is the first observed divergence. display gbp 18.00 mismatch, affected journal id, account, mapping version, and query evidence. if source itself was rejected, locate quarantine and explain downstream absences rather than count every missing stage as independent fault.

### injection profiles and ground truth

faults are introduced only into isolated disposable runs: omitted row, duplicated posting, amount truncation, wrong account, wrong period, dropped event, event replay, invalid transition, orphan receipt, skipped approval, role/tenant isolation flaw, missing linkage and out-of-order event. use fixed seed and explicit eligibility; record requested and actual injected count. profile variants include single, batch and compound faults. baseline contains known source anomalies, separately scored as input quality issues.

store injection manifest in an isolated evaluator schema unavailable to runtime validators and attribution engine. compare reported roots with manifest only after run completes; never copy fault labels into observable transaction fields, and never use the actual faulty output to derive expected result. run both clean and injected scenarios and retain known ambiguous cases.

## 7. architecture

- react + typescript dashboard with accessible tables, filters, pagination and status views.
- python fastapi backend for versioned rest api; pydantic request validation, sqlalchemy/alembic schema management.
- postgresql relational data core; use copy for bulk input, numeric or integer-minor-unit values, set-based sql, indexes on ids and run/stage keys, and query-plan inspection.
- python worker claims queued runs using transactional lock/lease, records progress, supports cancellation, retries and timeout; durable job state survives api restart. postgresql job table avoids extra redis dependency initially.
- playwright browser adapter drives a mock o2c application with separate routes and role enforcement; tests assert ui behavior rather than merely calling api.
- independent sql assertion adapter uses least-privilege read-only database credentials. sql assertions use versioned curated templates, typed/bound parameters, row/time limits; arbitrary user sql execution is out of scope.
- yaml/json declarative test definitions validated against schema; browser actions selected from allowlisted actions, selectors and fixture inputs; no eval, arbitrary shell commands or arbitrary browser scripts.
- evidence store: local artifact directory with immutable-by-application names and sha-256 manifests; database stores metadata. hashing makes tampering detectable if trusted manifests are retained, not physically impossible.
- docker compose proposed for local reproducibility: web, api, worker, postgresql, browser-capable worker dependencies. task commands for developers/ci are not an end-user cli.
- ci: lint, type checks, migrations, unit tests, integration tests and browser tests using bundled synthetic fixtures; scheduled/manual large benchmark with official attributed dataset where permitted. no secrets or raw private evidence in build logs.

### data model (logical tables)

| area | tables and keys |
|---|---|
| provenance | dataset_snapshot, source_row, normalized_line, quarantine_record; snapshot_id + source_row_id |
| legacy | legacy_invoice, legacy_invoice_line; legacy document and source line keys |
| target | customer, sales_order, order_line, fulfillment, invoice, invoice_line, credit_memo |
| finance | ar_entry, cash_receipt, receipt_allocation, gl_journal, gl_line, account_mapping, accounting_period, approval |
| integration | migration_run, integration_event, lineage_edge, dead_letter; run and correlation keys |
| uat | requirement, control, test_case, test_version, requirement_test_link, test_run, step_result, assertion_result |
| issues | finding, defect, defect_event, review_decision, risk_assessment, evidence_artifact |
| security | app_user, role, role_assignment, tenant, activity_log |
| benchmark | benchmark_run, metric, injection_profile, isolated evaluator manifest |

use explicit foreign keys where integrity is expected. faults that intentionally violate structural constraints must be represented through a controlled staging/event simulation or fixture mutation at an allowed boundary; never disable production-like validation globally. tenant/run scoped keys support isolation. financial states and evidence use append-oriented revisions.

### api surface (initial)

get/post /api/v1/requirements; /scenarios; /datasets; /runs; /defects; /reviews.
post /runs/{id}/cancel, /runs/{id}/retest, /defects/{id}/transition.
get /runs/{id}/results, /runs/{id}/trace/{entity_id}, /runs/{id}/evidence, /runs/{id}/summary, /runs/{id}/export.
mock business endpoints: /sandbox/orders, /invoices, /receipts, /credits, /approvals, /periods. explicit server-side authorization on every protected api, entity and artifact; never trust frontend visibility alone.

## 8. dashboard design

- **overview:** migration population, source quality, reconciliation totals, tests pass/fail/error/skipped, open criticals, release readiness and run history. always distinguish source rows from unique invoices, jobs and journals.
- **requirements & tests:** business-user intake, lifecycle/version, traceability matrix showing not covered, covered not run, passed, failed, waived and blocked.
- **run center:** choose snapshots, release baseline, suite and permitted fault profile; live progress, explicit cancellation and run details.
- **target sandbox:** original o2c workflow ui for manual exploration and browser-run scenarios.
- **reconciliation:** per-stage counts, signed amounts, variance trends, searchable discrepancy table and drilldowns.
- **trace explorer:** left-to-right source, target, ar, gl graph; records, links, expected/actual amounts and first divergence. support one-to-many and missing stages.
- **defects:** issue list, severity, owner, status, linked assertions, screenshots, query results and retest history.
- **evidence & sign-off:** export workpaper, manifest, test result and trace package; reviewer decision and gating rationale.
- **benchmarks:** population, scenario, hardware, versions, wall time, peak memory, accuracy and comparison baselines.

no decorative metrics fabricated in a real run; empty state until data exists. dashboard-only end-user product; developer commands are allowed for setup, ci and benchmarking.

## 9. risk scoring and release gate

use transparent 1-5 impact and 1-5 likelihood scales with versioned criteria. risk score = impact x likelihood; 1-4 low, 5-9 moderate, 10-15 high, 16-25 critical. impact considers financial exposure, affected population and authorization/control impact. likelihood reflects recurrence/failure rate using documented denominators, not an unsupported statistical prediction. critical authorization, duplicate posting and material imbalance scenarios receive hard-block rules independent of score. record raw evidence and confidence; display monetary exposure separately from severity.

gate is proposed release readiness, not actual production approval. block on failed mandatory critical assertions, unresolved critical/high issues unless explicitly authorized waiver applies (no waiver for selected hard blockers), unknown execution errors in required tests, missing required evidence and missing reviewer sign-off. skips and quarantines are explicit; never pass a run because tests did not execute. reviewer waiver records scope, justification and expiry. roll up a defect once, not its downstream symptoms.

## 10. automated workpaper/report

export human-readable html/pdf-style print report plus csv/json evidence bundle. include objective, requirement/control mapping, scope, population and exclusions, environment/version, method and query template/parameters, expected versus actual results, exception counts, materiality/threshold policy, screenshots or redacted excerpts, trace, conclusions, limitations, owner/reviewer and artifact manifest. separate uat functional result from evidence sufficient for a control conclusion; absence of exceptions is not proof of complete compliance. capture run and dataset versions for repeatability.

## 11. verification and benchmarks

pre-implementation targets; results must be measured and may require revision based on hardware.

| test objective | proposed acceptance |
|---|---|
| full population | ingest exactly 1,000,000 selected raw lines; account for each accepted/quarantined/excluded row |
| catalog | all 32 named scenarios implemented with requirements, expected result and evidence; required tests run in clean baseline |
| core financial integrity | clean accepted subset has no unexplained count, amount, account or journal imbalance |
| seeded faults | >=95% recall and >=95% precision for supported injected fault instances; report per-fault results and unknowns separately |
| root attribution | >=90% exact stage/root category accuracy on supported single-fault cases; separately report compound and unresolved cases |
| reproducibility | fixed source hash, versions, config and seed reproduce normalized results, findings and benchmark cohort, excluding nondeterministic timestamps |
| performance | initial stretch target: set-based reconciliation <=60 s and import + migrate + full bulk validation <=20 min on documented local hardware; browser tests timed separately |
| usability | users can intake requirement, approve scenario, run, inspect trace, export evidence, record defect and retest entirely through dashboard |
| trace investigation | compare time-to-correct-root using manual sql reference workflow vs trace explorer on same blinded scenarios; if no human participants, report scripted task/query counts rather than human time savings |
| authorization | automated deny tests for unauthorized roles, tenant access, direct endpoint and artifact access |
| ci | passing test suite, reproducible small fixture setup, locked dependencies and migration from empty db |

benchmark design: sizes 10k, 100k, 1m raw rows; three measured trials after documented warm-up, fixed seed and fault rates; record cold versus warm behavior, accepted counts, cpu/ram, os, postgresql version and indexes, wall time for import/migrate/reconcile, peak memory where measurable, throughput and p50/p95 trace-query latency. baseline comparing row-by-row or staged manual-style independent sql checks may be added only with equivalent correctness and workload. report actual timing ranges, median, observed environment and limitations; do not claim enterprise production performance. detection precision = matched distinct supported injections / reported distinct fault findings, recall = matched injections / actual injected detectable faults. define matching by entity + stage + fault category; report extra input-quality findings separately and report unsupported cases. exact root accuracy = correctly attributed supported injected roots / all supported injected roots; unresolved counts as incorrect for that metric.

test architecture: unit tests for parsing/rounding/state/risk/rule logic, integration tests against postgresql, browser end-to-end tests plus sql assertions, property checks for balance/idempotency, security denial tests, fault evaluation and benchmark repeatability. independent expected results derived from documented fixtures/spec and source, not implementation under test.

## 12. implementation sequence and definition of done

phase 1 — foundation: repo, compose, schema, attributed dataset import/fixtures, canonical model, public/simulation labels.
phase 1.5 — source dashboard: react interface, live system health, persistent file imports/progress, searchable source rows, validation, quarantine inspection and provenance. this extends phase 1 without implementing phase 2 business workflows.
phase 2 — business systems: mock target ui, legacy migration, event-driven ar/gl postings, snapshots, independent expected transformations.
phase 3 — test operations: requirement versioning, scenario registry, browser execution, sql asserts, evidence and run center.
phase 4 — differentiation: reconciliation and lineage explorer, fault injection, root attribution, defect lifecycle and retest.
phase 5 — governance: risk and gating, role separation, evidence export, traceability and reviewer sign-off.
phase 6 — validation: ci, security tests, full catalog, reproducible benchmark, docs, limitations and demo walkthrough.

deliverables: source repository, readme and setup instructions, architecture/erd, dataset attribution, rule and scenario catalog, threat model, automated tests, benchmark scripts/results, sample workpaper, demo walkthrough and screenshots. no implementation in this specification phase. use a modular monolith before considering separate services beyond worker and database.

## 13. decisions for approval

- product name: traceledger (working title).
- public source: uci online retail ii; simulated missing workflow and finance metadata are essential.
- benchmark unit: 1m raw invoice lines, not 1m unique orders.
- default currency gbp; simplified ar and gl accounting with no tax/inventory/fx.
- docker compose local deployment, fastapi, postgresql, react and playwright; versioned declarative scenarios and allowlisted assertions.
- original lightweight uat tracker and mock target app; no external integrations initially.
- root attribution deterministic, evidence-first and explicitly uncertain when needed; no llm dependency for v1.
- portfolio goal: reproduce and measure the internship-like workflow, not imply use by real organizations or replace professional auditors.

## 14. resume outcome (only after implementation and verification)

suggested bullet template: built an order-to-cash migration assurance platform automating browser-based uat, sql reconciliation and lineage-based defect investigation across [verified row count] source records, achieving [measured detection metric] on seeded faults and generating traceable audit evidence.

replace placeholders with verified benchmark results only. clearly identify as an independent portfolio simulation.
