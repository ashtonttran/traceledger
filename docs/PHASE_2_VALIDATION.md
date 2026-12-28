# phase 2 validation

**passed for the assigned local financial-simulation scope. no phase 3 runtime was implemented.** verified 28 december 2026. [machine-readable evidence](validation/phase2_financial.json) and [actual benchmark trials](validation/phase2_benchmarks.json) retain the underlying measured results.

## automated results

| suite | passed | failed | skipped | errored |
|---|---:|---:|---:|---:|
| backend, including all earlier phases | 138 | 0 | 0 | 0 |
| required accounting cases, included above | 39 | 0 | 0 | 0 |
| frontend exact-money cases | 3 | 0 | 0 | 0 |
| real chromium browser cases, including eight source-dashboard cases | 11 | 0 | 0 | 0 |

frozen dependency checks, python lint/format, frontend formatting, typescript, and production builds passed. empty-database migrations and the existing-volume upgrade reached `0004`. all five persistent services were healthy; migration/login setup exited `0`. one existing starlette/anyio test-helper deprecation warning remains visible.

browser checks create actual customers/products/orders, reject premature fulfillment, approve/fulfill/invoice, record and allocate a 200 receipt, issue a 50 credit against a 500 invoice, observe the exact 250 balance, and follow independent ar/gl records. migration reruns, paginated review/original inspection, error/empty/mobile states, and automated wcag 2 a/aa scans passed. automated scans do not replace manual accessibility certification; only chromium was tested.

the reader authenticated on host port `5433`, read all seven schemas, and could not update, delete, or create a table even after disabling its read-only session default. all eleven documented sql examples executed successfully with real record/run identifiers substituted. [connection details and queries](DATABASE_ACCESS.md).

## acceptance criteria

| criterion | status | actual evidence |
|---|---|---|
| docker services start | passed | healthy db/api/web/import-worker/financial-worker; migrate exit 0 |
| database migrations complete | passed | empty-database regression and existing-volume upgrade through 0004 |
| earlier functionality preserved | passed | all earlier backend and eight source-browser cases pass |
| historical source records inspectable | passed | legacy grouping, original cancellations, paginated source queries |
| eligible source records migrate | passed | controlled/public clean-database trials and live 10k background migration |
| users process a sales order | passed | real browser creates, approves, fulfills and invoices an order |
| invoices post to ar and gl | passed | erp/ar/gl/integration catalog and browser source-to-ledger flow |
| receipts, allocations and credits work | passed | 500 invoice - 200 allocation - 50 credit = 250 owed |
| journals balance | passed | `GL-001..009` and zero measured journal variance |
| ar reconciles with gl | passed | `INT-008`, independent reader sql and zero benchmark ar/gl variance |
| migration reruns avoid duplicates | passed | `MIG-007`, committed-load recovery and browser rerun |
| integration failures are visible | passed | transient/permanent/retry-limit tests, event history and retry ui |
| transaction lineage preserved | passed | `MIG-004`, `INT-007`, raw-source/unapplied-receipt cases and browser drilldowns |
| subledger and gl dashboard accessible | passed | actual database queries, full browser suite and automated accessibility |
| read-only sql documented and verified | passed | actual host login, seven readable schemas, denied writes and eleven example queries |
| automated accounting integrity passes | passed | 39/39 required cases; no failed, skipped or errored mandatory tests |
| required benchmark outcomes documented | passed | fixture warm-up, three 10k trials, three 100k trials and one million-line capacity trial |

the 39 mandatory test ids and independent expected results are listed in [the catalog](TEST_CATALOG.md). skipped or errored cases are not counted as passed. all controlled financial differences must be exactly zero; no arbitrary money tolerance was used.

## delivered schemas and entities

- `legacy`: read-only invoice, line, customer, and product views over immutable phase 1 source tables, which remain in `public`.
- `staging`: every migration source row, disposition, reason, and target reference.
- `erp`: customers/products, orders/lines, simulated fulfillment, invoices/lines, receipts/allocations, and credit memos.
- `ar`: independent append-only entries, calculated invoice balances, and configurable aging ranges.
- `gl`: accounts/mappings/configuration, periods, posting batches, journal headers/lines, and trial balances.
- `integration`: migration runs/stages, durable events/history, dead letters, and worker heartbeat.
- `assurance`: this domain migration's reconciliation results; this is not the future reusable assurance engine.

the source naming adaptation and erd are in [architecture](ARCHITECTURE.md). [assurance boundaries](ASSURANCE_BOUNDARIES.md) defines erp/ar/gl as systems under test and keeps future adapters, process definitions, generic assertions, lineage, and evidence separate from domain accounting rules. no speculative runtime or future-phase claim accompanies that design.

## exact startup and access

set `POSTGRES_PASSWORD` and a separate `ASSURANCE_PASSWORD` in local `.env`. create `data/raw` and `artifacts` if absent, then:

```powershell
docker compose up --build --wait web
docker compose --profile test run --build --rm checks
docker compose --profile browser run --build --rm browser-checks
```

open the dashboard at `http://127.0.0.1:8080`:

| view | route |
|---|---|
| historical legacy records | `/systems/legacy` |
| practice order-to-cash operations | `/systems/target` |
| accounts receivable | `/systems/subledger` |
| general ledger | `/systems/general-ledger` |
| historical migration | `/systems/migration` |
| financial events and retries | `/systems/integration` |
| foundational cross-system lineage | `/systems/lineage` |

the api remains at `http://127.0.0.1:8000`; browser requests use nginx's same-origin proxy. independent sql uses `127.0.0.1:5433`, database `traceledger` unless `POSTGRES_DB` overrides it, and username `traceledger_reader`, with the local assurance password. the compose service name is `db`, internal port `5432`.

the live public 10k background migration saved run `da308dab-fb44-43eb-a3c4-13f996b13afa`: 9,764 migrated lines, 236 reviewed lines, 362 invoices/ar postings/gl journals, 1,086 processed events, and gbp `200480.46`, with zero unexplained variance. phase 1's 9,797 normalized/203 reviewed counts remain unchanged; financial migration reviews another 33 lines to avoid incomplete invoices.

## benchmark results and remaining limits

three 10k migration trials: 3.832–4.267 seconds. three 100k trials: 38.021–38.701 seconds. the million-line capacity run took 167.605 seconds to import and 493.305 seconds to migrate. it migrated 966,433 eligible lines into 37,761 invoices/ar entries/gl journals and processed 113,283 events, with 33,567 reviewed rows and zero unexplained discrepancies or duplicate effects. [full measured results](BENCHMARKS.md).

this is a local single-workspace simulator. authentication/tenant isolation, controlled-credit reviewer separation, production deployment, other-browser/manual accessibility, three-trial million-line full-project validation, generic assurance execution, fault injection, and root attribution are not claimed. csv and detail caps, snapshot-scoped identities, concurrent-run retry behavior, reversal limits, and simulated metadata are documented in [known limits](DEFECTS.md).

all discovered implementation defects were corrected and relevant checks rerun. no mandatory phase 2 criterion is failed or pending. later final-project milestones and any production deployment remain separate, unverified work. this report does not assert a github-hosted ci result or a production deployment.

recommended commit message: `feat: add financial simulator and document reusable assurance boundaries`.
