# Decisions

## Phase 1 — 27 December 2026

| ID | Decision | Reason / consequence |
|---|---|---|
| ADR-001 | Keep the specification's six phases and stop after Phase 1 | No speculative business/UI implementation; [plan](IMPLEMENTATION_PLAN.md) defines review gates |
| ADR-002 | Python 3.12, FastAPI, SQLAlchemy Core, psycopg COPY, Alembic, PostgreSQL 17 | Required stack; explicit SQL schema and simple data tasks avoid extra services |
| ADR-003 | Freeze dependencies with cross-platform uv.lock and uv 0.14.0 | Same resolver and lock used by host, image and CI |
| ADR-004 | Implement provenance schema now; downstream schemas arrive with behavior | Avoid a large untested empty model for future phases; architecture documents the boundary |
| ADR-005 | Immutable source snapshots, atomic DB import and database seal checks | Partial/invalid imports never appear as successful complete populations |
| ADR-006 | Deterministic raw prefix, before validation; no source deduplication | A million-row cohort remains exactly a million raw invoice lines |
| ADR-007 | Price six decimal places, line amount half-up to pence, source-local timestamps | Explicit bounded precision and no invented source timezone; unsupported inputs quarantined |
| ADR-008 | Unknown customers accepted, all ambiguous returns quarantined | No fabricated original-order matches or unsupported historical credit claims |
| ADR-009 | Seed/version labeled synthetic workbook; public data fetched only from official UCI | Offline suite independent of network; public attribution retained |
| ADR-010 | Manifest semantic identity omits filenames/timestamps; first import filename retained | Renaming the same input does not create a second financial population |
| ADR-011 | Developer tasks substitute for upload only in foundation phase | Specification explicitly permits fixture-fetch ingestion; dashboard upload belongs to Phase 3 |
| ADR-012 | Health-only API and no worker/frontend in Phase 1 | Functional foundation before business and UI; no placeholder results |
| ADR-013 | Loopback API, internal database, env-local password and unprivileged image | Local development scope; future protected business surfaces require roles/tenant checks |
| ADR-014 | Use verified temporary PostgreSQL binaries for local integration validation | Docker unavailable here; actual DB tests can run, Docker startup remains pending |
| ADR-015 | CI begins in Phase 1 and expands with later features | Lint, migrations, unit/integration tests, image build and Compose synthetic smoke are repeatable gates now |
| ADR-016 | Raw archives publish by atomic hard link; immutable schema is forward-only | Concurrent readers avoid partial files; same-filesystem hard-link support required; restore backups for rollback |

No owner approval of Phase 2 is recorded. Decisions change via a new entry and new
rules/schema revision when semantics change; never edit historical snapshot data.
