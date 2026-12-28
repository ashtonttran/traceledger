# why i made these choices

phase 1 decisions, recorded 27 december 2026.

| reference | choice | why |
|---|---|---|
| `ADR-001` | build one phase at a time | each phase needs working code, tests, and review before the next starts |
| `ADR-002` | use python and postgresql | they fit the required stack and can handle exact amounts and linked records |
| `ADR-003` | save exact package versions in `uv.lock` | local runs, containers, and automated checks use the same versions |
| `ADR-004` | add tables when their features are built | future business tables won't pretend to be working features |
| `ADR-005` | save imports as locked batches | failed imports roll back; completed source records keep their history |
| `ADR-006` | select original rows before checking them | a 10,000-row import still means 10,000 original rows, including problem rows |
| `ADR-007` | use exact decimal amounts and clear rounding | avoids rounding drift; original dates keep their supplied local time |
| `ADR-008` | keep unknown customers and set unclear returns aside | avoids inventing customer details or matching a return to the wrong invoice |
| `ADR-009` | clearly label made-up samples | the small tests work without a download and can't be mistaken for public history |
| `ADR-010` | identify a batch by its file and settings | renaming the same file doesn't create another copy of the same result |
| `ADR-011` | use developer import commands in phase 1 | file upload through a dashboard is planned for phase 3 |
| `ADR-012` | finish the data foundation before adding screens | health checks work now; business screens belong to later phases |
| `ADR-013` | keep the app local and passwords outside the repo | the app stays on this computer and the database stays inside docker |
| `ADR-014` | first test with a temporary local postgresql install | docker wasn't available at first; the docker checks have now passed too |
| `ADR-015` | add automatic checks from the start | code style, database setup, tests, and docker startup can be checked again |
| `ADR-016` | save complete original files without overwriting them | file publication is atomic using a hard link; the first database migration is forward-only |
| `ADR-017` | give docker tests their own temporary database | all 52 tests run without putting test records in the app database |
| `ADR-018` | prepare the release tag locally and leave the published tag alone | `origin` already has `v0.1.0` on `5872ef2`; this task doesn't push or replace that published tag |
| `ADR-019` | use lowercase, plain-language project docs | keep the readme easy to follow and explain technical details where needed; commands, ids, and saved evidence keep their exact spelling |

phase 2 hasn't been approved. later changes to data rules or tables need a new version and a new decision entry. saved historical source data stays unchanged.
