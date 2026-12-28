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

## phase 2: practice sales and accounting workflows

**needs:** approved phase 1 and its locked source batches.

**deliverables:**

- versioned rules for moving eligible sales lines from an old practice system to a new one. expected results are calculated independently of the new system's output.
- records for customers, orders, deliveries, invoices, credits, accounting periods, and account mappings. each record belongs to a specific company and run.
- a saved migration checkpoint and repeat-run keys, so running a transfer twice doesn't post money twice. reconstructed orders are labeled `SIMULATED`.
- a background worker using the database for queued jobs, progress, cancellation, time limits, safe retries, and recovery after restart.
- stored events with links showing what caused each step. events that can't be processed get clear reasons and a separate failed queue.
- practice accounting entries for invoices, receipts, partial payments, credits, reversals, overpayments, and unapplied cash. posted history is kept.
- rules for closed periods, approvals, who can approve, and which steps must happen first.
- a repeatable generator for missing workflow fields, with a saved seed and version. supported returns need explicit links to their original records.
- a basic react/typescript sandbox for creating, approving, fulfilling, invoicing, receiving payment, and crediting test orders. the server enforces permissions.

**acceptance criteria:**

- eligible source counts, keys, and amounts survive the transfer.
- accounting entries balance and match independently calculated examples.
- partial payments leave the correct amount owed. excess cash follows an explicit later-allocation path.
- repeat transfers and repeated events don't create extra financial entries.
- invalid step order, self-approval where controlled, and closed-period posting are rejected.
- a stopped worker can recover without losing or doubling work.

**automated tests:** amount/state/rule tests; checks that accounting stays balanced; real database transfer/event/retry tests; permission and company-access denial tests; playwright browser flows with separate database checks. establish behavior for `BIZ-01..07`, `CTL-01..04`, and `ERR-01..05`.

**finish point:** a repeatable practice workflow works from source through accounting. the accounting rules and limits are documented. stop for review.

## phase 3: plan tests and keep the results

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
