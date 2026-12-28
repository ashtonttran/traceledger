# TraceLedger implementation plan

Authoritative requirements: [project specification](../TraceLedger_Project_Specification.md).
This plan implements its six phases. Only Phase 1 is authorized. Every phase is a
reviewable increment; later phases depend on accepted contracts from earlier phases.
There is no authorization to start Phase 2 until the owner approves Phase 1.

## Rules shared by all phases

- Finish backend behavior and independent assertions before dashboard polish.
- Keep public, normalized, simulated and injected populations distinguishable. Use GBP
  Decimal/minor units, explicit signed movement rules and versioned rounding.
- Add stable `REQ-O2C-*` and `CTL-O2C-*` identifiers, test links and tracked defects.
- Run relevant unit, PostgreSQL integration and, when a UI exists, Playwright tests.
- Update progress, architecture, decisions, test catalog and limitations at each gate.
- Record actual outcomes: passed, failed or pending. A skipped required test cannot pass.
- Migrations must work from an empty database; documented startup and fixture setup
  must be reproducible. Keep dependencies locked. No production data or credentials.
- Stop after the assigned phase. Keep future work in this plan rather than placeholders
  that pretend to return business results.

## Phase 1 — repository, PostgreSQL, ingestion and provenance

**Dependencies:** supplied specification; Python 3.12; PostgreSQL 17; Docker Compose
for container verification. Public network access is optional for synthetic tests.

**Deliverables:**

1. Python package with FastAPI liveness/readiness, isolated developer data tasks,
   locked dependencies, lint/format configuration, ignore rules and baseline CI.
2. Dockerfile and Compose database, one-shot migration, API and opt-in data task services;
   loopback API exposure, health dependencies, durable DB storage and externalized local password.
3. Alembic migration for `dataset_snapshot`, `source_row`, `normalized_line` and
   `quarantine_record`; scoped foreign keys, financial constraints, indexes, immutable
   source populations and database-verified sealing.
4. Attributed official XLSX download task with optional expected SHA-256; content-addressed
   raw archive; full import or exact raw-prefix selection in workbook sheet/row order.
5. COPY ingestion in bounded batches inside one transaction; deterministic row/snapshot IDs;
   raw typed values, citation/license, original filename/sheet/row, selection/config version,
   profile, counters and hashed manifest. Idempotent imports, no indiscriminate deduplication.
6. Documented parse, rounding, unknown-customer and ambiguous-return policies. Counts must
   partition the selected population; outside-prefix rows are not silently called excluded.
7. Seeded, labeled synthetic source workbook, offline small tests and real-PostgreSQL tests.
   No synthetic financial workflow records yet; their simulator belongs to Phase 2.
8. README, implementation plan, architecture/ERD, decisions, provenance policy,
   progress/gate matrix, test catalog, benchmarks and tracked limitations.

**Acceptance and automated tests:**

| Requirement | Acceptance | Verification |
|---|---|---|
| REQ-O2C-001 | Package installs from lock; API reports alive and migrated DB readiness | Ruff, frozen install, health tests, empty-DB Alembic upgrade |
| REQ-O2C-002 | Compose defines reproducible dependency-ordered local startup | Compose config, image build, startup and health smoke test (CI/local Docker) |
| REQ-O2C-003 | Every selected raw row has stable file/sheet/row lineage and preserved values | PostgreSQL raw-value, row-ID, cross-sheet and repeated-line tests |
| REQ-O2C-004 | Exact prefix selected before validation; insufficient input fails atomically | Exact seven-row fixture crossing sheets; million-row request on ten-row input rolls back |
| REQ-O2C-005 | GBP uses defined Decimal rounding; malformed input is quarantined | Parameterized parse/edge tests; hand-specified fixture totals; SQL amount constraint |
| REQ-O2C-006 | Source = accepted + quarantined + excluded; ambiguous returns explicit | Fixture counters/profile/reasons; DB sealing counter/child checks |
| REQ-O2C-007 | Origin, attribution and transformation notice persist; manifests detect changes | Fixture/hash/archive tests; official-source smoke import and manifest verification |
| REQ-O2C-008 | Same file/config reuses sealed snapshot; source history cannot be edited | Concurrent/idempotent imports; insert/update/delete rejection; scoped FK tests |
| REQ-O2C-009 | Small suite works offline with deterministic synthetic input | Same/different seed tests; no network in normal Pytest suite |

**Exit:** all implementation tests pass; Docker gate passes on a Docker-equipped host.
If host capabilities prevent that gate, report Phase 1 implementation as delivered with
validation pending, not unconditionally complete. Stop for owner approval.

## Phase 2 — simulated legacy and target business systems

**Dependencies:** approved Phase 1; immutable canonical snapshots and rule contracts.

**Deliverables:**

- Versioned mapping and independent expected-transformation module; tenant/run scoped
  legacy invoices, target customers/orders/invoice lines/credits, accounting periods and mappings.
- Immutable cutover checkpoint and idempotency keys; historical migration preserves eligible
  source business keys and values; reconstructed order headers labeled SIMULATED.
- PostgreSQL durable worker with claim/lease, cancellation, timeout, retries, outbox,
  causation/correlation IDs, dead letters and explicit prerequisite ordering.
- Append-oriented AR/GL postings, receipts, allocations, overpayment/unapplied liability,
  compensating reversals and illustrative approval/closed-period rules.
- Seeded, versioned missing-workflow simulator with explicit credit/return linking policy.
  Baseline expected values come from source and rules independently of observed target data.
- Minimal React/TypeScript target sandbox for create/approve/fulfill/invoice/receive/credit;
  enforce business states and baseline role/tenant boundaries on backend routes immediately.

**Acceptance:** eligible source count/amounts preserved; accounting examples have exact GBP
results and balanced journals; replay and migration rerun create no duplicate financial effect;
invalid transitions and closed periods are rejected; worker recovery survives API restart.

**Automated tests:** unit rounding/state/expected-mapping tests; property checks for balanced
postings and conserved AR; PostgreSQL migration/outbox/retry/lease tests; API role/tenant denies;
Playwright sandbox smoke flows with independent DB assertions. Establish BIZ-01..07,
CTL-01..04 and ERR-01..05 behavior fixtures; full catalog execution is gated later.

**Exit:** reviewed accounting/rule policy, verified migration and sandbox, runnable seeded demo;
documented limitations and no unimplemented success responses. Stop for review.

## Phase 3 — requirement-driven test operations and evidence

**Dependencies:** approved Phase 2; working sandbox, worker and independent SQL expectations.

**Deliverables:**

- Requirements/control registry and versioned scenarios with owner, priority, preconditions,
  roles, steps, examples, acceptance criteria and many-to-many requirement/test links.
- Validated declarative JSON/YAML schema; allowlisted browser actions/selectors and curated
  bound SQL assertion templates with least-privilege read-only DB role, time/row limits.
- Durable test runs with snapshot/build/scenario/rule versions, status transitions, cancellation,
  retry/error/skip semantics, independent assertion outcomes and progress.
- Playwright execution against the separate sandbox routes; failure screenshots, redacted
  query excerpts and expected/actual assertions; no arbitrary script or SQL execution.
- Local evidence directory with append-oriented metadata, artifact/manifest hashes and run IDs.
- Basic requirement/scenario views, dataset upload/provenance view, run form and results UI.
  Validate upload size/type; preserve the same ingestion contract introduced in Phase 1.

**Acceptance:** a user can link a requirement, approve a version, run it from dashboard and
inspect assertions/evidence; edits create new versions; restart/cancel/error paths remain
explicit; missing required assertions/evidence never produce success.

**Automated tests:** registry/version/link integration tests; definition rejection and injection
tests; bounded SQL and read-only permission tests; worker recovery/cancel tests; evidence hash
and redaction tests; Playwright intake-to-run and intentional-failure screenshot flow.

**Exit:** end-to-end scenario execution has independent financial assertions and preserved
evidence; traceability matrix reports untested/failed/skipped correctly. Stop for review.

## Phase 4 — reconciliation, causal trace and defect operations

**Dependencies:** approved Phase 3; observable stage lineage and independent expected data.

**Deliverables:**

- Set-based count/key/amount/account/period/cardinality reconciliation with clear accepted,
  quarantined and excluded populations. Source repeats are distinct from replayed target keys.
- Explicit lineage graph supporting one-to-many GL, many-to-many allocations and credits;
  ordered causal traversal, missing-stage handling and first observed divergence.
- Deterministic root candidate with rule, evidence and confirmed/probable/unresolved label;
  suggestions only, no automated financial correction or invented definite roots.
- Isolated disposable fault profiles for every specified supported category; fixed seed,
  eligibility, requested/actual injected counts and evaluator-only hidden manifest schema.
  Runtime validator credentials cannot read evaluator ground truth.
- Finding fingerprints and symptom grouping; defect state machine, assignment/notes, linked
  reruns, failed retest reopening and retained original evidence.
- Reconciliation dashboard, trace explorer and defect views with real observed data.

**Acceptance:** clean deterministic fixtures reconcile independently; known anomalies remain
input-quality findings; injected single faults produce expected earliest divergence; missing
linkage/compound ambiguity stays explicit; distinct defects aren't merged by symptom grouping.

**Automated tests:** REC-01..08; independent clean/injected/compound fixtures; graph/cardinality
and missing-log tests; manifest-access denial; deterministic profile selection; defect lifecycle,
fingerprint and retest tests; Playwright failed entity → trace → defect → retest flow.

**Exit:** publish per-fault small-cohort results with denominators and unknowns. Do not claim
large-scale precision/recall before Phase 6 measurement. Stop for review.

## Phase 5 — governance, review, risk and export

**Dependencies:** approved Phase 4; trustworthy evidence, findings and defect operations.

**Deliverables:**

- Versioned impact/likelihood criteria and raw evidence; score bands from specification,
  monetary exposure separate from severity; hard blockers for specified critical controls.
- Release-readiness gate for required results, execution errors, evidence, high/critical defects,
  reviewer approval and scoped unexpired waivers; no waivers for selected hard blockers.
- Reviewer separation, append-oriented reviews/sign-off, role assignments and activity log;
  entity/artifact/route/API tenant checks consistently enforced.
- Printable HTML workpaper plus CSV/JSON evidence bundle, provenance, query template/bind
  parameters, versions, exclusions, screenshots, conclusions/limitations and hashed manifest.
- Dashboard readiness, coverage, evidence export and reviewer workflow.

**Acceptance:** missing/error/skipped mandatory work blocks release readiness; self-approval
and expired/invalid waivers fail; signed history remains inspectable; exports reproduce the
run population, results and manifest; UAT pass is distinct from control evidence sufficiency.

**Automated tests:** risk boundary/property tests; gate truth table and blocker/waiver expiry
tests; AUTH-01..04 with direct endpoint, cross-tenant ID and artifact denial tests; sign-off
revision tests; bundle/hash/CSV safety checks; Playwright reviewer and export flow.

**Exit:** security/threat-model review and evidence package inspection complete; no claim of
statutory compliance or formal audit opinion. Stop for review.

## Phase 6 — complete catalog, measured validation and demonstration

**Dependencies:** approved Phase 5; all features and curated test/scenario definitions.

**Deliverables:**

- All 32 named scenarios in specification §5 mapped to REQ/CTL IDs, fixtures, independent
  expected results and failure evidence. Mandatory clean baseline executes every required test.
- CI lint/type checks/migration/unit/PostgreSQL/security/browser stages using synthetic data;
  manual/scheduled benchmark path with pinned official public source and artifact retention.
- Reproducible 10k/100k/1M raw-row cohorts; deterministic exact prefix, all disposition counts,
  unique invoices and generated record counts; warm-up plus three measured trials per cohort.
- Record hardware, OS, versions, indexes/query plans, cold/warm conditions, seed/fault rates,
  wall time, throughput, peak memory where measurable and p50/p95 trace latency.
- Evaluate precision/recall using distinct entity + stage + category matches against hidden
  manifest only after run; separate unsupported, ambiguous and input-quality populations.
- Compare supported single-root accuracy, compound cases and unresolved cases separately.
  Compare manual-reference query/task counts to explorer; human time claims require blinded
  human measurements. Preserve equivalent workloads for any baseline comparison.
- Updated architecture/ERD, threat model, catalogs, benchmarks, limitations, screenshots,
  walkthrough and sample workpaper with only verified metrics.

**Acceptance:** exactly 1M selected raw lines fully accounted for; all 32 scenarios operational;
clean accepted financial population has no unexplained variance; reproducibility excludes only
documented timestamps/IDs; proposed >=95% detection precision/recall and >=90% supported single
root accuracy reported as passed/failed against actual denominators. Performance targets
(<=60s set-based reconciliation, <=20min bulk path) are stretch targets with measured results,
not reasons to suppress exceptions or reduce workload silently.

**Automated tests:** full unit/integration/property/security/Playwright/fault catalog;
REG-01..04; benchmark cohort-repeatability/metric-denominator tests; empty-DB deployment and
dashboard-only walkthrough. Rerun failed gates after correction and retain honest results.

**Exit:** report every specification acceptance objective passed/failed/pending, unresolved
defects and reproducible evidence. Owner decides whether to approve the portfolio release.

## Dependency and approval boundaries

`P1 provenance → P2 business data → P3 executable tests → P4 investigation → P5 governance → P6 measurement`.
Within each phase, unit and PostgreSQL modules are independently testable through fixtures;
the phase gate verifies their integration. Security and CI start with the surfaces introduced
in each phase; Phase 5/6 consolidate them rather than defer basic correctness until the end.
