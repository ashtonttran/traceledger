# the plan

the project is split into six phases. each phase needs working features, tests, and a clear review point. phase 1 is complete. **phase 2 waits for approval.**

the [full project requirements](../TraceLedger_Project_Specification.md) remain the detailed reference. this page explains the same phase boundaries in simpler terms.

## rules for every phase

- make the underlying features work before spending time on appearance.
- use public data or clearly marked made-up examples.
- use exact money calculations and explain any rounding.
- keep each requirement linked to its tests and any issues found.
- check database changes from an empty database and keep setup repeatable.
- save actual results as passed, failed, or pending. a skipped required check doesn't count as passed.
- update the readme, progress, design, decisions, tests, measurements, and known limits.
- add basic permission checks when each feature appears.
- finish the assigned phase and stop for review.

## phase 1: data and setup foundation

**needs:** the project requirements, python 3.12, postgresql 17, and docker compose. a public download isn't needed for the small test suite.

**deliverables:**

1. a python package, basic app health checks, saved package versions, code checks, and a github actions workflow.
2. docker setup for the database, table setup, app, import tools, and optional tests. local passwords stay outside git. the database keeps its data between starts.
3. tables for saved import batches, original rows, checked rows, and rows needing review. links and amount rules are checked by the database.
4. a download task for the official public file, with attribution and an optional known-file fingerprint check. original files are saved without being overwritten.
5. full-file or exact-row-count imports in sheet and row order. selection happens before validation. every selected row is counted.
6. stable file/sheet/row references, original values, source labels, licenses, saved rule versions, quality flags, and fingerprinted summaries.
7. documented rules for money, dates, missing customers, repeated lines, and unclear returns. repeat imports reuse the same result.
8. clearly labeled, repeatable sample files; offline value tests; real postgresql tests; the required documentation.

**acceptance criteria and tests:**

| reference | done when | automated or direct check |
|---|---|---|
| `REQ-O2C-001` | the app installs repeatably and reports its health | saved-version checks, code checks, empty-database setup, health tests |
| `REQ-O2C-002` | docker builds and starts in the right order | config/build/startup checks, healthy app/database, successful setup job |
| `REQ-O2C-003` | every row keeps its source and original values | source links, original values, cross-sheet order, repeated-line tests |
| `REQ-O2C-004` | exactly the requested original rows are selected | seven-row cross-sheet example; too-short file rollback, including after a loaded batch |
| `REQ-O2C-005` | money calculations and invalid values are handled correctly | rounding/size/date tests, known sample totals, database amount checks |
| `REQ-O2C-006` | every selected row is accounted for | accepted/review/excluded totals and checks before locking a batch |
| `REQ-O2C-007` | source, labels, license, and changes are recorded | sample/file-fingerprint tests and an actual public-file import |
| `REQ-O2C-008` | saved source records are protected and reruns are safe | change/deletion denial, database links, simultaneous/repeated import tests |
| `REQ-O2C-009` | small tests are repeatable and work offline | same/different-seed tests and no public download in the test suite |

**finish point:** all nine requirements pass, setup works in docker, limits are recorded, and the owner can review the results. [verified phase 1 results](PROGRESS.md).

## phase 1.5: a working source-data dashboard

**needs:** the completed phase 1 data foundation. this is the dashboard extension requested before phase 2, not the start of the sales/accounting simulator.

**deliverables:**

- a react/typescript app with original navigation, reusable components, responsive layouts, loading states, empty states, and recoverable errors.
- fastapi endpoints for saved datasets, source rows, validation results, quarantined records, and provenance. searches and pagination run against postgresql.
- workbook upload and persistent import jobs, with actual row progress and errors. a separate file-import worker can recover expired jobs without duplicating the saved snapshot.
- live health information from the app, database, schema, and worker heartbeat.
- exact money values carried as strings to the frontend; source fingerprints and downloadable canonical manifests.
- automated database/api and real-browser integration tests, including mobile layout and accessibility checks.

| reference | done when | verification |
|---|---|---|
| `REQ-O2C-010` | health reflects real app/database/worker state | health api tests and browser connection checks |
| `REQ-O2C-011` | uploads, progress, failures, and safe recovery are saved | queue/lease/rollback tests and browser upload flows |
| `REQ-O2C-012` | rows can be searched, filtered, and paginated | bounded api filters, literal search tests, and browser table checks |
| `REQ-O2C-013` | validation summaries come from saved records | independent sample totals and overlapping-reason checks |
| `REQ-O2C-014` | a review row shows its original values and reasons | scoped row api tests and browser review inspection |
| `REQ-O2C-015` | source details and fingerprints remain traceable | manifest download/hash tests and provenance browser checks |
| `REQ-O2C-016` | the dashboard works on desktop/mobile and handles errors | type/build checks, exact-money tests, browser navigation/loading/retry/empty/accessibility checks |

**finish point:** verified app/backend/database integration, reproducible docker startup, recorded results and limits, and no phase 2 business implementation.

## phase 2: practice sales and accounting workflows

**needs:** verified phase 1/1.5 source imports, immutable snapshots, postgres connectivity, and the existing dashboard. the owner's detailed phase 2 scope defines this delivery. no phase 3 test orchestration is included.

| step | independent deliverable | depends on | acceptance check | automated coverage |
|---|---|---|---|---|
| 2a | reproducible financial schemas and read-only legacy views | phase 1 source tables | migrations upgrade an empty and existing database; grouped invoices retain all source rows | baseline regression, migration tests, legacy api checks |
| 2b | target customers, products, orders, fulfillment, billing, receipts, allocations, credits | 2a | backend rejects invalid transitions and changes to issued documents; exact line totals | `ERP-001..007`, concurrency, cancellation, and immutable-line checks |
| 2c | independent ar, double-entry gl, chart/mappings, periods, aging, reversals | 2a/2b | documented 500/200/50 example leaves exactly 250 owed; closed periods and unknown accounts fail explicitly | `AR-001..008`, `GL-001..009`, aging and period-filter checks |
| 2d | background eight-stage migration and durable event integration | 2a–2c | all source rows accounted for; safe rerun/restart; zero unexplained count/amount/posting variance | `MIG-001..007`, `INT-001..008`, committed-load recovery and retry-limit cases |
| 2e | six working financial system pages plus basic lineage | backend apis from 2b–2d | real database search, pagination, filters, drilldowns, failures, exports, and operations | playwright order/payment/credit flow, migration rerun, accessibility/mobile/error coverage |
| 2f | independent sql access, actual benchmarks, and updated documentation | all earlier steps | reader cannot write; 39 mandatory integrity cases pass with no skips; controlled/10k/100k benchmarks recorded; attempt 1m | actual reader-login denial checks; clean-database benchmark script; backend and browser gates |

requirement references for this phase:

| reference | scope |
|---|---|
| `REQ-O2C-020` | separate schemas, reproducible migrations, and preserved earlier phases |
| `REQ-O2C-021` | grouped read-only legacy records and provenance |
| `REQ-O2C-022` | exact-money target order-to-cash workflows and state controls |
| `REQ-O2C-023` | versioned chart/account mappings and accounting periods |
| `REQ-O2C-024` | independent ar, allocation limits, balances, and aging |
| `REQ-O2C-025` | balanced immutable gl and compensating reversals |
| `REQ-O2C-026` | reproducible staged migration, quarantine, and reconciliation |
| `REQ-O2C-027` | durable outbox, retries, dead letters, restart recovery, and replay safety |
| `REQ-O2C-028` | source-to-target/event/ar/gl lineage and cross-system links |
| `REQ-O2C-029` | functional financial dashboard without mock results |
| `REQ-O2C-030` | documented, verified read-only sql access |
| `REQ-O2C-031` | independent expected accounting results and all mandatory integrity cases |
| `REQ-O2C-032` | measured fixture, 10k, 100k, and attempted 1m benchmarks |

**scope decisions:** historical migration creates invoices directly and never invents real fulfillment/payment history. application tenancy, reviewer/self-approval controls, controlled-credit thresholds, business test execution, and advanced root attribution remain in their later phases. source import jobs retain their existing recovery policy; the financial worker has separate durable state. migration cancellation controls are not added in this assigned phase.

**finish point:** verify every phase 2 acceptance criterion, record failures/pending items honestly, update the required documents, and stop before phase 3. publishing and later work are separate tasks.

## phase 3: plan tests and keep the results

follow [the assurance boundary design](ASSURANCE_BOUNDARIES.md): introduce reusable adapter and result contracts without importing the simulator's financial services into the core. configured domain packs supply accounting expectations; generic assertions compare observations collected through browser/http/read-only sql adapters. include a minimal non-financial adapter fixture to verify independence when that phase is implemented.

**needs:** approved phase 2, working practice screens, the job worker, and independent expected results.

**deliverables:**

- requirements with owners, priority, examples, edge cases, and acceptance criteria.
- versioned test scenarios linked to requirements. each has a role, starting conditions, ordered steps, and expected outcomes. edits make a new version.
- validated json/yaml test definitions. only approved browser actions and saved database checks can run; arbitrary code and queries aren't allowed.
- browser runs against the practice app, plus separate read-only database checks with bound inputs and time/row limits.
- runs with saved source, build, rule, and test versions. show completed, failed, error, skipped, cancelled, and retry states clearly.
- saved results, failure screenshots, safe query excerpts, expected/actual values, timings, and file fingerprints. old evidence stays available.
- simple screens for requirements, scenarios, file upload, source details, starting runs, and viewing results. uploads keep phase 1's import rules and have size/type limits.

**acceptance criteria:**

- someone can link a requirement, approve a scenario version, run it, and inspect the results from the dashboard.
- changing a scenario doesn't overwrite its approved history.
- a restart, cancellation, or error leaves an honest run status.
- missing checks or missing required evidence can't turn into a pass.

**automated tests:** version/link tests; invalid-definition and unsafe-input denial; read-only database limits; worker restart/cancellation; evidence fingerprints and redaction; browser flow from requirement to run; intentional failure with a screenshot.

**finish point:** browser and database tests run together and keep useful evidence. coverage shows untested, failed, and skipped work clearly. stop for review.

## phase 4: compare records and find where they changed

**needs:** approved phase 3 and links between each step's records.

**deliverables:**

- bulk comparisons of record counts, keys, signed amounts, accounts, dates, periods, and expected numbers of linked records. usable and review populations stay separate.
- links across source, staging, target, customer balances, receipts, credits, and accounting entries, including one-to-many and many-to-many links.
- a trace view showing the first observed point where expected and actual values differ. use causal links, not timestamps alone.
- clear confidence labels: confirmed, probable, or unresolved. missing logs or unclear links don't produce a made-up definite cause. suggested fixes never post money automatically.
- repeatable, disposable runs with deliberate test faults: missing/duplicate rows, wrong amounts/accounts/periods, lost/repeated/out-of-order events, bad transitions, orphan receipts, skipped approval, permission flaws, and missing links.
- saved requested/actual fault counts. a hidden answer list stays in a separate evaluator area that runtime checks can't read.
- linked findings and issues, with ownership, notes, severity, state changes, and retest history. group related symptoms without merging separate defects.
- simple comparison, trace, and issue screens. a failed retest reopens the issue and keeps the original evidence.

**acceptance criteria:**

- clean sample records match independently calculated expectations.
- original source problems remain separate from deliberately added faults.
- supported single faults point to the correct first faulty step.
- unclear or combined cases remain explicit.
- related symptoms and distinct issues aren't confused.

**automated tests:** `REC-01..08`; clean/single/combined fault samples; missing-link and missing-log cases; hidden-answer access denial; repeatable fault selection; issue grouping/state/retest tests; a browser path from failed record to trace to issue to retest.

**finish point:** publish small-sample results by fault type with the actual counts and unclear cases. large-scale accuracy claims wait for phase 6. stop for review.

## phase 5: review, permissions, and reports

**needs:** approved phase 4, trustworthy saved evidence, and working issue/retest handling.

**deliverables:**

- documented 1-to-5 impact and likelihood ratings, their evidence, and a versioned score: impact times likelihood. show money exposure separately.
- low/moderate/high/critical bands from the requirements, plus hard blockers for selected serious permission, duplicate-posting, and balance failures.
- a release-readiness check for required tests, errors, missing evidence, open serious issues, reviewer approval, and any allowed exception approvals.
- scoped, justified exception approvals with expiry dates. selected hard blockers can't be waived.
- reviewer separation, saved decisions, role assignments, and an activity log. users can't approve their own controlled change or rewrite signed evidence.
- server checks on every protected route, record, company scope, and evidence file.
- a readable printable report and csv/json evidence bundle. include scope, source, exclusions, versions, checks, expected/actual results, limits, review decisions, and file fingerprints.
- simple readiness, coverage, evidence, and reviewer screens.

**acceptance criteria:**

- failed, skipped, missing, or errored required work blocks a release pass.
- expired exceptions, self-approval, and forbidden overrides fail.
- old signed decisions and evidence remain available.
- exported reports match the saved run and explain limits.
- passing user tests isn't presented as proof of regulatory compliance.

**automated tests:** score boundaries; release/exception rule combinations and expiry; `AUTH-01..04`; direct endpoint and other-company access denial; file access checks; signed-history tests; export/fingerprint/csv safety; reviewer and report browser flows.

**finish point:** review the security risks and a sample evidence package. keep the project clearly separate from a formal audit opinion. stop for review.

## phase 6: full testing and measured results

**needs:** approved phase 5 and all planned features.

**deliverables:**

- all 32 named business scenarios linked to requirements, controls, independent expectations, and evidence. a clean run executes every required scenario.
- automated code, type, empty-database, unit, database, security, and browser checks using made-up samples.
- a manual/scheduled large-run path using the official file and its trusted fingerprint.
- repeatable groups of 10,000, 100,000, and 1,000,000 original rows. account for accepted, review, excluded, unique-invoice, and generated-record counts separately.
- a documented warm-up and three measured trials per size. save hardware, software, indexes, query plans, cold/warm conditions, seeds, fault rates, timings, memory where measurable, throughput, and p50/p95 lookup times. time browser tests separately.
- precision/recall measured against the hidden fault list only after execution, matched by record, stage, and fault type. report source-quality, unsupported, and unclear findings separately.
- root accuracy for supported single faults; unresolved counts as incorrect. report combined faults separately.
- fair comparisons with equivalent workloads. human time-savings claims need measured blinded human tasks; otherwise report scripted task/query counts.
- updated docs, security notes, measured results, limits, sample report, screenshots, and a walkthrough.

**acceptance criteria:**

- exactly one million selected original rows are accounted for, without dropping bad rows before selection.
- all 32 scenarios work and required clean checks actually run.
- accepted clean financial records have no unexplained count, amount, account, or balance mismatch.
- fixed inputs/settings repeat the same meaningful outputs; only documented timestamps or generated ids may differ.
- report passed/failed against the proposed 95% precision/recall and 90% single-root accuracy targets, with actual denominators.
- measure the stretch goals of 60 seconds for bulk comparisons and 20 minutes for the full bulk path. don't reduce work or hide exceptions to claim a pass.
- the user workflow can be completed through the dashboard.

**automated tests:** full unit/database/security/browser/fault suite; `REG-01..04`; repeatable large-run selection and measurement calculations; empty-database startup; dashboard walkthrough. fix failures and keep honest results.

**finish point:** report every objective as passed, failed, or pending, with known issues and repeatable evidence. the owner decides whether the project is ready for release.

## how the phases depend on each other

saved source data comes first. practice business records build on that. test runs use those records. tracing uses the saved run evidence. review and reporting use the findings. large-scale measurements come after those parts work.

each phase has its own tests and review point. basic safety and automated checks start with the features they protect; they aren't postponed until the last phase.
