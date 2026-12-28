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

## phase 1.5 choices

recorded 28 december 2026.

| reference | choice | why |
|---|---|---|
| `ADR-020` | add the source dashboard before business simulation | use working phase 1 data without inventing later financial results |
| `ADR-021` | use react/typescript and a same-origin nginx proxy | reach the real api without exposing database settings or adding cross-origin setup |
| `ADR-022` | store import jobs and leases in postgresql | save actual progress and recover interrupted work without another queue service |
| `ADR-023` | bound and validate uploads | stream at most 80 mib; reject bad containers or excessive expansion; use generated paths and block xml entities |
| `ADR-024` | send money and numeric display values as text | preserve pennies and large digits in browsers while keeping stored raw types and fingerprints |
| `ADR-025` | add migration `0002` | upgrade existing phase 1 databases without rewriting source history |
| `ADR-026` | test through a real browser and database | check actual uploads, rows, failure states, and downloaded manifest hashes |
| `ADR-027` | write temporary browser downloads inside the container | chromium cancelled downloads on the windows artifact mount; copy completed files out afterward |
| `ADR-028` | keep the readme in first person | use the owner's lowercase voice without workflow-approval text |

## phase 2 choices

| reference | choice | why |
|---|---|---|
| `ADR-029` | retain phase 1 source tables in `public`; add the seven financial schemas | preserve sealed source history while separating legacy, staging, erp, ar, gl, integration, and assurance |
| `ADR-030` | historical migration creates invoices directly | the public data does not prove order approval, fulfillment, or payment history |
| `ADR-031` | reject ambiguous and partial invoices from the financial load | avoid inventing customer relationships or silently transferring an incomplete invoice |
| `ADR-032` | use exact decimal strings and line-level half-up rounding | independently tested pennies must match postgres numeric checks |
| `ADR-033` | use a postgres outbox with independent erp/ar and ar/gl commits | durable recovery and idempotent effects without a broker; no exactly-once delivery claim |
| `ADR-034` | derive balances from immutable entries and compensating reversals | preserve original history and independently reconcile ar against gl |
| `ADR-035` | version mappings and simulate monthly periods/due dates | unknown mappings and closed periods become visible exceptions rather than silent defaults |
| `ADR-036` | add a separate reader login and loopback sql port `5433` | independently test browser-created data without owner write permissions or conflicting with a local postgres port |
| `ADR-037` | separate migration data commits from completion timestamps | include deferred database checks in measured stage duration; recover idempotently if completion evidence is interrupted |
| `ADR-038` | wait for recoverable event retries before terminal migration reconciliation | transient failures should recover instead of prematurely failing an otherwise recoverable run |
| `ADR-039` | keep this phase local and single-workspace | the assigned phase 2 scope requests a read-only database role; application tenancy, reviewer separation, controlled-credit thresholds, and governance remain later-phase work |
| `ADR-040` | benchmark clean temporary databases with real public prefixes | count invoice lines separately from invoices/postings; avoid measuring an idempotent reuse as a fresh load |
| `ADR-041` | separate the simulator from the future reusable assurance engine | erp/ar/gl are systems under test; future orchestration depends on configurable adapters, process definitions, generic assertions, lineage, and evidence contracts. accounting rules stay in domain modules/configuration. no future-phase runtime is implemented now. [boundary design](ASSURANCE_BOUNDARIES.md) |

the phase 2 financial simulator is separate from phase 3 test orchestration. source and ledger history remain intact; later changes need new schema or rule versions. benchmark methodology and known limits are recorded with the measured results.
