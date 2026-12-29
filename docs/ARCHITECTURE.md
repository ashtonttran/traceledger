# how the parts fit together

i keep the assurance workflow separate from the practice financial systems. both use the same local docker environment and postgresql server, but they have different responsibilities.

```mermaid
flowchart TB
    browser[react dashboard] --> web[nginx on localhost 8080]
    web --> api[fastapi on localhost 8000]
    api --> db[(postgresql)]
    files[original csv and xlsx files] --> imports[import worker]
    imports --> db
    db --> finance[financial worker]
    finance --> db
    uat[uat worker] --> playwright[predefined browser actions]
    playwright --> web
    uat --> reader[read-only sql adapter]
    reader --> db
    uat --> results[steps, evidence, investigation, defects]
    results --> db
    export[evidence exporter] --> reader
    export --> pack[summary, exceptions, checksums]
```

## the running services

| service | responsibility |
|---|---|
| `db` | postgresql 17.12 with a persistent docker volume |
| `migrate` | apply alembic migrations through `0008` and configure the reader login; exits after setup |
| `api` | source, financial, uat, and investigation endpoints |
| `web` | built react/typescript app and same-origin api proxy |
| `import-worker` | confirmed csv/xlsx imports, leases, and saved progress |
| `financial-worker` | historical migration and durable accounting events |
| `uat-worker` | browser/sql test execution and queued investigations |
| `tools` | short-lived dataset and evidence commands |
| `checks`, `browser-checks`, `uat-checks` | backend, dashboard, and live-worker test commands |

six persistent services report health. migration setup must exit `0`. the database is reachable from compose as `db:5432` and from this computer as `127.0.0.1:5433`. passwords remain in the environment. the browser never receives database credentials.

## database responsibilities

| schema | records |
|---|---|
| `public` | immutable source snapshots, original rows, normalized lines, review reasons, file-import jobs, canonical mapped-row view |
| `legacy` | read-only historical invoice/customer/product views |
| `staging` | per-run source dispositions and migration reasons |
| `erp` | simulated customers, products, orders, fulfillment, invoices, receipts, allocations, and credits |
| `ar` | posted customer obligations, invoice balances, receipt history, and aging configuration |
| `gl` | accounts, versioned mappings, periods, journal headers and lines, posting batches, reversals |
| `integration` | durable events, attempts, retries, dead letters, and worker state |
| `assurance` | migrations/reconciliation, requirements, case revisions, executions, step evidence, investigations, findings, and retest history |

```mermaid
erDiagram
    dataset_snapshot ||--|{ source_row : contains
    source_row ||--o| normalized_line : validates
    source_row ||--o| quarantine_record : reviews
    source_row ||--o{ staging_record : stages
    migration_run ||--o{ staging_record : scopes
    source_row |o--o{ invoice_line : traces
    invoice ||--|{ invoice_line : groups
    invoice ||--o{ receipt_allocation : receives
    cash_receipt ||--o{ receipt_allocation : funds
    invoice ||--o{ integration_event : emits
    integration_event ||--o| ar_entry : posts
    ar_entry ||--o| gl_journal : integrates
    gl_journal ||--|{ gl_journal_line : contains
    requirement }o--o{ test_case : links
    test_case ||--o{ execution : runs
    execution ||--o{ step_result : records
    execution ||--o{ investigation : investigates
    investigation ||--o{ finding_occurrence : observes
    finding ||--o{ finding_occurrence : groups
    finding ||--o{ finding_retest : preserves
```

the diagram uses plain entity labels; actual table names are defined by the migrations. relationships are not assumed to be one source row per invoice or one payment per invoice.

## importing and posting

i stream uploads, retain their original bytes, preview the first ten records, and require mapping confirmation. snapshot identity includes the file hash, origin, selection, and mapping. repeating that combination reuses the sealed snapshot. source-row identity also retains the worksheet and original row reference; csv uses logical record numbers.

ingestion uses one source transaction and batched loading. a failure rolls back the imported database population. progress is committed separately so the browser can observe real work. expired leases recover interrupted imports; stale owners cannot overwrite the new owner's progress.

migration records extract, stage, validate, transform, load, integrate, reconcile, and report. eligible historical lines are grouped into invoices without inventing order or delivery history. business documents and outgoing events commit together. erp-to-ar and ar-to-gl processing have separate transactional boundaries and idempotent effects under replay. [migration details](MIGRATION_PIPELINE.md) and [event details](INTEGRATION_PIPELINE.md).

money uses decimal arithmetic and postgresql `NUMERIC`. line amounts round half-up to pence. posted amounts remain immutable; credits and reversals preserve the original history. [accounting rules](FINANCIAL_MODEL.md).

## assurance execution and evidence

`uat_models.py` validates bounded case definitions and compares results. `uat_store.py` stores revisions, execution snapshots, step state, and leases. `uat_worker.py` executes steps through the adapters in `uat_adapters.py`. `uat_o2c.py` contains the simulator-specific actions, sql templates, and fixture setup. the browser runner drives actual forms in `frontend/uat/runner.mjs`.

`investigation.py` manages findings, occurrences, lifecycle, and retests. `investigation_o2c.py` collects financial lineage and independently compares observed values. a confirmed discrepancy and its suspected cause remain separate. insufficient evidence stays unknown. the same uat worker handles queued investigations.

`checks/verify_run.sql` defines the four migration-cohort controls. `evidence_export.py` runs that sql in a read-only repeatable-read transaction as `traceledger_reader` and publishes exactly three finalized files. it does not call financial posting functions to calculate expected results. [control definitions](../CONTROLS.md) and [published reports](EVIDENCE_REPORTS.md).

## frontend and persistence

i reuse tables, pagination, loading/error/empty states, exact money formatting, and native dialogs. pages query the real backend. sql evidence contains predefined queries and bound parameters; arbitrary sql and executable case scripts are rejected. interrupted browser runs become explicit errors rather than replaying financial actions.

source originals, uploads, and screenshots stay under local `data/`; test artifacts under `artifacts/`; generated evidence under `evidence/`. curated synthetic report copies are published under `docs/evidence/`. normal shutdown retains the database volume. this is a local, single-workspace deployment.
