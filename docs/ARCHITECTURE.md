# how the parts fit together

phase 2 extends the existing source dashboard with a functional practice erp, independent receivables and general ledgers, historical migration, and a durable financial-event worker. the original imports, source snapshots, and dashboard remain available.

the simulator is a **system under test**. it is separate from the future reusable assurance engine. that engine will depend on configured system adapters, process definitions, generic assertions, entity lineage, and evidence collection—not on the simulator's schemas or posting functions. [the boundary design](ASSURANCE_BOUNDARIES.md) defines the dependency direction and keeps accounting rules in financial domain modules/configuration without implementing later phases.

## the dashboard connection

```mermaid
flowchart LR
    browser[react dashboard] --> web[local web server]
    web --> api[fastapi endpoints]
    api --> db[(postgresql)]
    api --> upload[saved upload]
    worker[file-import worker] --> upload
    worker --> db
```

the dashboard uses relative `/api/v1` requests through nginx on `127.0.0.1:8080`. database credentials never enter frontend code. nginx serves the built frontend and resolves the api through docker's dns, including after api replacement.

datasets, searches, pagination, validation summaries, review details, and source manifests come from postgresql queries. only locked snapshots appear as datasets. money and large source numbers cross the api as text; the frontend formats money using strings and big integers.

## what happens to a file

```mermaid
flowchart LR
    file[public file or made-up sample] --> copy[save the original file]
    copy --> pick[select rows in file order]
    pick --> check[check values and amounts]
    check --> accepted[save usable rows]
    check --> review[save rows that need review]
    accepted --> seal[check totals and lock the saved batch]
    review --> seal
    seal --> report[save a summary and file fingerprints]
```

nothing gets dropped just because it has a problem. every selected row is counted and keeps its file, sheet, and row reference. repeated lines stay separate.

a saved batch is called a snapshot. it contains the rows from one file and one set of import settings. importing the same file with the same settings reuses that snapshot.

## the docker services

| name | job | expected result |
|---|---|---|
| `db` | stores the data in postgresql | stays running and healthy |
| `migrate` | sets up or updates database tables | finishes with exit code `0` |
| `api` | runs the python app and health checks | stays running and healthy |
| `web` | serves the react dashboard and forwards api requests | stays running and healthy on port 8080 |
| `import-worker` | claims uploaded files and saves real progress | stays running and reports a heartbeat |
| `financial-worker` | runs historical migrations and separate erp/ar/gl event boundaries | stays running and reports a heartbeat during long stages |
| `tools` | creates samples and imports files | finishes after each command |
| `checks` | runs tests in its own temporary database | finishes with exit code `0` if every required test passes |
| `browser-checks` | drives chromium against the working dashboard | finishes with exit code `0` if all browser tests pass |

the database gets ready first. then migrations and the read-only login setup run. the app starts after that succeeds. api access is local at `127.0.0.1:8000`, the dashboard is at `127.0.0.1:8080`, and independent sql access is bound only to `127.0.0.1:5433`.

the database uses a saved docker volume. the `data/` and `artifacts/` folders are shared with the short-lived tools and test containers when needed. stopping the app doesn't erase the database.

## what the database stores

| table | plain meaning |
|---|---|
| `dataset_snapshot` | the file's source, import settings, totals, and saved summary |
| `source_row` | each original row, its values, its location, and what happened to it |
| `normalized_line` | usable rows with checked dates, customer status, and amounts |
| `quarantine_record` | rows set aside for review, with the reasons listed |
| `dataset_import` | upload details, queue state, processed counts, errors, and the resulting snapshot |
| `ingestion_worker` | worker identity and latest observed heartbeat |

these additions are migration `0002`; migration `0001` and locked source records stay intact. import progress uses separate transactions, so a browser can read it while the source import runs. running counts are provisional; the dataset becomes available only after its import commits and passes final checks.

the worker claims jobs with transactional locks and a unique lease token. it refreshes its lease as batches finish. a stopped worker's job can be claimed after five minutes. a previous worker cannot overwrite a new owner's progress. after three interrupted attempts, the job fails with a visible reason. recovery can safely reuse an already sealed snapshot.

uploads are streamed with an 80 mib limit. file type, workbook structure, entry count, expanded size, browser origin, and allowed host are checked. xml entities are blocked with defusedxml. files get server-generated storage names; the original filename is recorded separately. original and uploaded files stay in local data folders.

```mermaid
erDiagram
    dataset_snapshot ||--|{ source_row : contains
    source_row ||--o| normalized_line : accepted
    source_row ||--o| quarantine_record : needs_review
```

database links prevent a checked row from accidentally pointing to a different saved batch. a row's stable id comes from the file fingerprint, sheet name, and original row number. invoice number plus product code isn't enough because real files can repeat those values.

## how amounts and original records are protected

prices use exact decimal values with up to six decimal places. line amounts round half-up to two decimal places, in british pounds. the database checks the calculation too. the technical fields are `unit_price NUMERIC(24,6)` and `amount_gbp NUMERIC(26,2)`.

dates keep the source's local time. the app doesn't guess a time zone that the file hasn't supplied.

rows are loaded in batches using postgresql's `COPY` tool. one database transaction covers the whole import: if a later step fails, none of that import's database changes are saved. the archived original file can remain as evidence of the attempted import.

before a snapshot is locked, the database checks its row totals and the links to usable or review rows. locked snapshots and their source rows can't be changed through normal app operations. database locks keep simultaneous imports from creating duplicate snapshots.

a file fingerprint, also called a sha-256 hash, helps check whether bytes changed. it must be compared with a trusted saved fingerprint. someone with full control of both the files and database could change both; the storage isn't tamper-proof.

## how the checks run

`scripts/check_phase1.py` retains its original command name and now checks all implemented phases. it checks package versions, code style, and formatting, creates an empty test database, runs the entire backend suite, and removes only that database afterward. failed or skipped required tests make the check fail. phase 2 results are saved in `artifacts/phase2-*`.

the normal app image doesn't include test-only tools. the app uses python, fastapi, sqlalchemy, psycopg, and alembic. the package versions are saved in `uv.lock` so another setup can use the same versions.

## what's still planned

phase 3's business test-run orchestration, requirement/scenario registry, and saved test evidence are not implemented. phase 4's fault framework and root attribution and phase 5's application roles/governance remain planned. the [plan](IMPLEMENTATION_PLAN.md) separates these from the implemented financial simulator.

## frontend structure and checks

the frontend is in `frontend/`, with react, typescript, react router, and vite. shared components cover buttons, status labels, panels, loading/error/empty states, dialogs, pagination, and job progress. the review queue reuses the transaction view. searches are bounded and parameterized on the server. slow requests are cancelled when the view changes, and periodic refreshes don't overlap.

playwright uses real uploads, the real api, and postgresql. it also checks mobile navigation, error recovery, loading, empty searches, manifest downloads, and automated accessibility across the six views and upload dialog. its container shares the web service's network and uses the user's localhost address. chromium's temporary downloads stay on the container's linux filesystem before copying to the artifact folder.

application roles and company-level data separation remain later work. the current application database owner is for local development; independent inspection uses a separate password-authenticated read-only login. the saved-file step needs a local drive that supports hard links; the current windows/docker setup passed that check.

## financial system boundaries

```mermaid
flowchart LR
    browser[react business and monitoring pages] --> api[fastapi financial operations]
    source[(public immutable snapshots)] --> legacy[legacy read-only views]
    legacy --> staging[staging validation]
    staging --> erp[erp documents and outbox]
    api --> erp
    erp --> boundary1[ERP_AR event transaction]
    boundary1 --> ar[append-only ar entries]
    ar --> boundary2[AR_GL event transaction]
    boundary2 --> gl[balanced immutable gl journals]
    source --> assurance[run reconciliation and lineage]
    erp --> assurance
    ar --> assurance
    gl --> assurance
    reader[separate read-only sql login] --> assurance
```

`0003` creates `legacy`, `staging`, `erp`, `ar`, `gl`, `integration`, and `assurance`. `0004` adds invoice-total/append controls, atomic journal completion, order transitions, and mapping selection. source tables stay in `public` to preserve phase 1 identifiers and references; this is the only naming adaptation. the existing file-import queue also stays in `public`, separate from financial events.

```mermaid
erDiagram
    dataset_snapshot ||--|{ source_row : contains
    source_row ||--o| normalized_line : normalizes
    source_row ||--o{ staging_record : stages_by_run
    migration_run ||--o{ staging_record : accounts_for
    customer ||--o{ sales_order : places
    sales_order ||--o{ order_line : contains
    sales_order ||--o| fulfillment : simulates
    sales_order |o--o| invoice : generates
    invoice ||--|{ invoice_line : contains
    source_row |o--o| invoice_line : preserves_source
    customer ||--o{ cash_receipt : pays
    cash_receipt ||--o{ receipt_allocation : applies
    invoice ||--o{ receipt_allocation : receives
    invoice ||--o{ credit_memo : credits
    invoice ||--o{ integration_event : emits
    integration_event ||--o| ar_entry : posts
    ar_entry ||--o| gl_journal : integrates
    gl_journal ||--|{ gl_journal_line : balances
    account ||--o{ gl_journal_line : classifies
    migration_run ||--o| reconciliation : reports
```

explicit foreign keys, unique source keys, event idempotency keys, and reversal references preserve lineage. financial postings are append-only and independent ar/gl sums reconcile without a shared manually maintained balance. migration is set-based; event processing is bounded and transactional. see [accounting rules](FINANCIAL_MODEL.md), [migration](MIGRATION_PIPELINE.md), [integration](INTEGRATION_PIPELINE.md), and [independent sql](DATABASE_ACCESS.md).

react reuses financial table/formatting, business-form, detail, and review components. the seven new routes use the same navigation, database-backed requests, loading/error/empty states, and contained scrolling as the six source views. css is original to this project; financial correctness does not depend on presentation.
