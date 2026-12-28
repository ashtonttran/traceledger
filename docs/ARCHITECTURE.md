# Architecture

## Implemented Phase 1 boundary

Modular Python application with FastAPI health routes and developer fixture/import
tasks; PostgreSQL relational core managed by Alembic. No worker, React application,
target business model, financial posting engine or UAT executor is implemented yet.
There are no mocked business-success responses. Future modules follow the
[implementation plan](IMPLEMENTATION_PLAN.md).

```mermaid
flowchart LR
    UCI[Official UCI ZIP] --> Fetch[Developer fetch task]
    Seed[Seeded synthetic fixture generator] --> XLSX[XLSX input]
    Fetch --> XLSX
    XLSX --> Archive[SHA-256 addressed raw archive]
    Archive --> Select[Workbook sheet / physical row prefix]
    Select --> Parse[Versioned validation + Decimal normalization]
    Parse --> COPY[Bounded COPY batches / one transaction]
    COPY --> DB[(PostgreSQL)]
    DB --> Seal[Counter + disposition validation / seal]
    Seal --> Manifest[Hashed deterministic manifest]
    API[FastAPI health] --> DB
```

Compose starts PostgreSQL, waits for health, runs migrations once, then starts API.
Opt-in tools mount local `data/` and `artifacts/`; DB uses a named volume. API is loopback
only, DB has no host port. A single image is sufficient for Phase 1. Dependencies are
resolved across platforms in `uv.lock`; containers use frozen installs without dev tools.

## Implemented schema

```mermaid
erDiagram
    dataset_snapshot ||--|{ source_row : contains
    source_row ||--o| normalized_line : accepted
    source_row ||--o| quarantine_record : quarantined
    dataset_snapshot {
      text id PK
      text file_sha256
      text origin
      jsonb selection
      bigint source_count
      bigint accepted_count
      bigint quarantined_count
      bigint excluded_count
      jsonb profile
      jsonb manifest
      text manifest_sha256
      boolean sealed
    }
    source_row {
      text snapshot_id PK,FK
      text id PK
      text sheet_name
      int sheet_ordinal
      int row_ordinal
      bigint selection_ordinal
      jsonb raw_values
      text payload_sha256
      text disposition
      jsonb flags
    }
    normalized_line {
      text snapshot_id PK,FK
      text source_row_id PK,FK
      text invoice_number
      text stock_code
      bigint quantity
      numeric unit_price
      numeric amount_gbp
      timestamp invoice_at
      text customer_id
      text customer_status
      text currency
    }
    quarantine_record {
      text snapshot_id PK,FK
      text source_row_id PK,FK
      jsonb reasons
    }
```

Source-row IDs hash `[file SHA-256, sheet name, physical row number]`, independently
of invoice and SKU. Snapshot identity hashes file SHA, declared origin, selection/rules
version and available synthetic generator metadata. Same bytes under another filename
reuse the original snapshot; `input_filename` records the first successful import name.
Composite FKs prevent linking normalized/quarantine rows to a different population.

`unit_price NUMERIC(24,6)`, `amount_gbp NUMERIC(26,2)` and positive bigint quantity
avoid binary financial arithmetic in canonical storage. A SQL check independently
enforces `amount_gbp = round(quantity * unit_price, 2)`. Invoice timestamps are naive
source-local values; there is no unsupported assumption that UCI's dates are UTC.

Raw, normalized and quarantine tables are append-only through row triggers. Sealing
validates actual raw dispositions, child counts and child disposition consistency.
Parent-row locks prevent source inserts racing a seal; advisory transaction locks
serialize identical imports. One transaction rolls back all DB writes on failure, even
after earlier COPY batches. An archived input may remain after a failed import, which
preserves evidence and is not a successful snapshot.

## Trust and operational limits

- PUBLIC/SYNTHETIC comes from the task caller; generated synthetic metadata prevents
  accidental public labeling. `fetch-public` is restricted to the official UCI URL.
- Original XLSX bytes are preserved; raw JSON retains logical types/values, not Excel
  display formatting. Formatting and numeric display masks remain in the archive.
- File/manifest hashes detect changes when compared with trusted hashes. DB owner and
  filesystem owner can still bypass controls; this is not tamper-proof storage.
- Credentials are local environment values; ordinary task failures suppress database
  connection details. This phase has no remote users or sensitive protected APIs.
- Tenant/user roles and least-privilege assertion/evaluator credentials will be introduced
  with the business/UAT surfaces; Compose's development DB owner is not a production role.
- No Redis, message broker or orchestration platform. Durable PostgreSQL jobs start in
  Phase 2. Downstream tables are added only alongside their implemented behavior.
- The raw archive uses atomic publication via a same-filesystem hard link; use a local
  filesystem supporting hard links (standard NTFS/ext4 and Docker Desktop bind mounts).
- Current immutable-snapshot migration is forward-only. Restore a trusted backup instead
  of destructively downgrading provenance. Later schema changes use new revisions.
