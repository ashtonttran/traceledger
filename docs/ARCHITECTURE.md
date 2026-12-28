# how the parts fit together

phase 1 has three main parts: the original data files, a python app, and a postgresql database. docker starts them in the right order.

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
| `tools` | creates samples and imports files | finishes after each command |
| `checks` | runs tests in its own temporary database | finishes with exit code `0` if every required test passes |

the database gets ready first. then the table setup runs. the app starts after that succeeds. the app is reachable only on this computer at `127.0.0.1:8000`; the database has no public host port.

the database uses a saved docker volume. the `data/` and `artifacts/` folders are shared with the short-lived tools and test containers when needed. stopping the app doesn't erase the database.

## what the database stores

| table | plain meaning |
|---|---|
| `dataset_snapshot` | the file's source, import settings, totals, and saved summary |
| `source_row` | each original row, its values, its location, and what happened to it |
| `normalized_line` | usable rows with checked dates, customer status, and amounts |
| `quarantine_record` | rows set aside for review, with the reasons listed |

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

`scripts/check_phase1.py` checks package versions, code style, and formatting. it creates a new empty test database, runs all phase 1 tests, and removes only that database afterward. failed or skipped required tests make the check fail. results are saved in `artifacts/`.

the normal app image doesn't include test-only tools. the app uses python, fastapi, sqlalchemy, psycopg, and alembic. the package versions are saved in `uv.lock` so another setup can use the same versions.

## what's still planned

there's no dashboard, payment workflow, accounting posting engine, or background test worker yet. the [plan](IMPLEMENTATION_PLAN.md) shows when each part will be built.

user roles and company-level data separation will be added with the business screens and tests. the current database owner is for local development. the saved-file step needs a local drive that supports hard links; the current windows/docker setup passed that check.
