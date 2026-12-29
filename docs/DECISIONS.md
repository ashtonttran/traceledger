# why i made these choices

these are the choices used by the current application.

| choice | reason |
|---|---|
| one local docker compose environment | repeatable startup with the required database and workers |
| python, fastapi, sqlalchemy, alembic, and postgresql | explicit transactions, schema history, exact amounts, and linked records |
| react/typescript with a same-origin nginx proxy | shared dashboard components and no database credentials in browser code |
| frozen python and node lockfiles | reproduce installed versions |
| keep original source tables in `public` | preserve existing dataset ids and sealed history |
| stream csv/xlsx and save mappings before import | reuse validation while preserving source values and import settings |
| count selected source rows before validation | problem rows remain part of the population |
| sealed snapshots and deterministic identities | repeat imports safely without rewriting original records |
| batch source loads and grouped historical invoices | distinguish lines from invoices and avoid inventing fulfillment |
| decimal arithmetic, numeric columns, half-up line rounding | independently verify exact pennies |
| append-only posted amounts and compensating entries | preserve the financial history |
| postgresql outbox and separate erp/ar and ar/gl commits | recover durable work with idempotent financial effects |
| separate reader login and read-only transactions | independent observations with tested write denial |
| predefined browser actions and parameterized query templates | configurable cases with bounded execution |
| independently stated expected values | prevent the posting implementation from grading itself |
| fresh labeled test records and reserved periods | repeat scenarios without altering migrated invoices |
| case revisions and queued definition snapshots | edits do not rewrite historical execution evidence |
| deterministic investigation rules | show observed discrepancies and qualify suspected causes |
| deduplicate unresolved findings and preserve occurrences | avoid repeated defects while keeping every failure |
| require a passing linked retest before resolution | retain the original failure and demonstrate the new result |
| one sql definition shared by psql and the exporter | avoid conflicting implementations of the same controls |
| publish unchanged synthetic pass/fail packs | let readers inspect real results and verify file hashes |
| preserve evidence bytes in git | prevent line-ending conversion breaking finalized checksums |
| lowercase plain-language owner voice | readable docs while retaining exact commands and evidence |

## documentation and cleanup

i replaced stale phase descriptions with the working architecture, workflow, and measured results. the passing and failing reports are explained separately because they use different datasets. the deliberate failure is an event amount discrepancy while posted ar/gl balances still agree.

i inspected runtime modules, entry points, frontend exports/styles, and test references before cleanup. the financial screens, migrations, dataset tools, adapters, and benchmark script are in use and remain. i removed the empty react error hook and its unused type import, updated stale command/module descriptions, and renamed the ci display labels. the error boundary still handles rendering failures through its state fallback.
