# Progress and acceptance

Reported 27 December 2026, America/Chicago.

Phase 1 implementation is delivered; its Docker validation gate remains pending.
**Phase 2 has not started. Owner approval is required before proceeding.**
The [six-phase plan](IMPLEMENTATION_PLAN.md) is the implementation roadmap;
the supplied specification remains authoritative.

## Phase status

| Phase | Status |
|---|---|
| 1 Foundation/provenance | Implementation delivered; local Python/PostgreSQL checks passed; Docker gate pending |
| 2 Business systems | Not started; approval required |
| 3 Test operations | Planned |
| 4 Reconciliation/trace/defects | Planned |
| 5 Governance/export | Planned |
| 6 Full validation/benchmark/demo | Planned |

## Phase 1 acceptance criteria

| ID | Criterion | Result | Evidence / limitation |
|---|---|---|---|
| REQ-O2C-001 | Locked repository, API health, empty-DB migration | Passed | uv frozen installation/lock check; Ruff; PostgreSQL fresh-DB tests; native HTTP readiness |
| REQ-O2C-002 | Reproducible Docker build and healthy Compose startup | **Pending** | Dockerfile/Compose and CI smoke supplied; Docker executable unavailable on this host; LIM-001 |
| REQ-O2C-003 | Raw preservation, stable lineage, cross-sheet order and repeats | Passed | Raw JSON/row-ID integration tests; repeated lines preserved |
| REQ-O2C-004 | Exact raw selection before validation and atomic failure | Passed | Seven-row cross-sheet selection; insufficient million-row request; failure after COPY batch rolls back |
| REQ-O2C-005 | Decimal normalization, bounds and quarantine policy | Passed | Parameterized unit tests; independent seed-42 total; DB financial constraint test |
| REQ-O2C-006 | Partitioned counts and checked dispositions | Passed | Fixture 10 = 5 + 5 + 0; mismatched seal/children rejected; official smoke 10,000 = 9,797 + 203 + 0 |
| REQ-O2C-007 | Attribution, labels, source/manifest hashes and transformation notice | Passed | Archive/hash/tamper tests; generator seed/version persisted; public-mislabel rejection; official-source smoke manifest verified |
| REQ-O2C-008 | Immutable source populations and safe reruns | Passed | Insert/update/delete denial, scoped FK, concurrent reruns, idempotent official-source rerun |
| REQ-O2C-009 | Deterministic offline small fixtures | Passed | Same-seed byte reproducibility and changed-seed difference; ordinary test suite uses no external network |

## Verification actually executed

- Read AGENTS.md and the complete project specification before implementation.
- Frozen Python installation from `uv.lock`; `uv lock --check` passed.
- Ruff lint and format checks passed.
- `pytest -ra --junitxml=artifacts/phase1-tests.xml`: **52 passed**, zero failed,
  zero skipped, one dependency deprecation warning. **22 PostgreSQL integration cases**
  ran against an initially empty `traceledger_phase1_final` database; the remaining
  30 cases cover parsing, fixtures, provenance/transport and health handling.
- PostgreSQL **17.12**, Python **3.12.10**, native Windows environment. Temporary
  PostgreSQL binary ZIP was downloaded from EDB's official distribution and verified
  against its published SHA-256. Server bound only to 127.0.0.1 on port 55432.
- Alembic upgrade from empty DB succeeded; no SQLite substitute was used.
- Official UCI fetch succeeded; source SHA-256:
  `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`.
- Official first-10k import produced **9,797 accepted, 203 quarantined, 0 excluded**;
  **365 distinct accepted invoices**, accepted GBP amount **201,022.28**. Stored
  dispositions and manifest hash independently queried; identical rerun returned the
  same manifest. [Committed smoke evidence](validation/public_10k.json).
- A real native Uvicorn process returned `{"status":"ready","schema_revision":"0001"}`
  over HTTP and was then terminated. This validates native startup, not Docker startup.
- The temporary PostgreSQL instance was stopped after final validation. Its binaries,
  logs and disposable local databases are gitignored under `.local/`.
- Docker config/build/Compose runtime and GitHub-hosted workflow execution were **not run**
  locally. Workflow definitions are supplied; no remote passing result is claimed.

One deprecation warning comes from Starlette's TestClient use of an AnyIO portal alias;
no warning is suppressed. See LIM-002. Previous implementation test failures were fixed
before the final suite: JSON serialization of snapshot parameters was corrected and
verified with real PostgreSQL ingestion. No known failing implementation tests remain.

## Remaining quality gate and handoff

On a Docker-equipped machine run the README Compose setup/synthetic import commands
or the configured CI workflow, then record actual build/startup outcomes here. Until
that happens, Phase 1 is not marked unconditionally complete. Large-scale benchmark,
financial workflow simulation and dashboard are intentionally future work. Stop here
for owner review and approval; do not begin Phase 2 automatically.
