# current verification

i have a working local assurance workflow: define a requirement, execute a browser/sql test, inspect its evidence, trace a failure, record a defect, and verify a linked retest. csv/xlsx imports and the financial simulator provide the records and business processes under test.

## actual automated results

| check | passed | failed | skipped | errors | evidence |
|---|---:|---:|---:|---:|---|
| fresh full backend regression after cleanup | 200 | 0 | 0 | 0 | [summary](validation/assurance_backend.json), [junit](validation/assurance_backend.xml) |
| fresh chromium dashboard regression after cleanup | 18 | 0 | 0 | 0 | [summary](validation/assurance_browser.json), [junit](validation/assurance_browser.xml) |
| frontend exact-money tests after cleanup | 3 | 0 | 0 | 0 | successful `docker compose build web` |
| separate earlier live-worker acceptance run | 10 | 0 | 0 | 0 | [junit](validation/uat_runtime.xml) |

the fresh browser rerun passed all eighteen tests with no retries in 103.661785 seconds. the fresh backend run completed in **13.94 seconds** with 200 passed and ten live-worker tests deselected. those ten are not counted as passing in the 200. the earlier separate live-worker run took 94.490 seconds. fourteen final-control tests are included in the backend total, not added on top. the fresh web build passed prettier, typescript, vite, and all three money tests. the starlette/anyio deprecation warning remained visible.

commands used for the cleanup verification:

```powershell
docker compose --profile test run --build --rm checks
docker compose build web
docker compose up -d --no-deps --force-recreate --wait web uat-worker
docker compose --profile browser run --rm --no-deps browser-checks
```

## acceptance checks

| check | status | observed evidence |
|---|---|---|
| reproducible docker setup and current migrations | passed | readiness schema `0008`, six healthy persistent services, migration setup exit `0`; empty-database migration tests |
| source imports, preview, mapping, validation and provenance | passed | backend and real browser csv/xlsx cases; unchanged original values and saved mapping |
| historical migration and accounting simulator | passed | state transitions, payments/credits/reversals, balanced journals, exact reconciliation, safe reruns |
| requirement-linked browser/sql test execution | passed | eight scenarios, persisted case revisions and step evidence, separately recorded real-worker run |
| deliberately incorrect expectations fail | passed | sql/browser negative cases persist failure and evidence |
| investigation, transaction trace and defect workflow | passed | seventeen backend investigation cases and real dashboard failure/retest flows |
| original evidence and retest history preserved | passed | immutable execution snapshots, finding occurrences, lifecycle and linked retest checks |
| independent reader access | passed | [host access result](validation/reader_verification.json), write/ddl denial tests |
| four independent migration controls and exporter | passed | actual shared sql, reader login, completed pass/fail packs, invalid-scope rejection and checksum checks |
| deliberate isolated financial discrepancy detected | passed | `ITGC-03 FAIL`, one changed event, exact GBP 1.00 variance; [demonstration result](validation/failure_injection_demo.json) |
| published evidence bytes and matching sql fingerprint | passed | both finalized manifests and actual sql sha-256 rechecked |
| hosted github actions for the new commit | pending | remote workflow result must be observed after push |

## what the reports prove

[the pass report](evidence/pass/summary.json) accounts for four source rows: two accepted, two quarantined, zero excluded. two accepted lines became one GBP 21.01 invoice. all four controls passed.

[the fail report](evidence/fail/summary.json) uses a different ten-row synthetic fixture: five accepted, five quarantined, zero excluded, five target lines and four invoices for GBP 10,004.78. the clean baseline passed. one already-processed invoice event was increased by GBP 1.00 in a disposable database. the independent reader returned `ITGC-03 FAIL` with changed-event count 1 and `event_amount_variance = "1.00"`. controls `01`, `02`, and `04` stayed passing.

posted ar/gl balances were not changed by that event mutation and still agreed exactly. the successful demonstration is detection of the event discrepancy, not a claim of an ar/gl balance error. the test database was removed and existing migrated records stayed untouched. [report interpretation and exact command](EVIDENCE_REPORTS.md).

## cleanup and documentation

i rewrote the readme in first person with a plain-language project explanation, current routes, startup/import/test instructions, and the report comparison. current architecture, data handling, boundaries, decisions, test catalog, and operating limits replace stale descriptions of unfinished features. historical measured migration trials remain in [benchmarks](BENCHMARKS.md) with their original scope.

i checked runtime imports, routes, commands, frontend exports, stylesheet references, and test references before removing code. the financial simulator and dataset pipeline are active test dependencies and remain. i removed the empty react error hook and unused type import, corrected stale module/command descriptions, and updated ci display names. existing error fallback behavior is retained.

## interpretation and limits

i verify a selected completed migration and its related financial effects, not the entire database. expected source amounts come from stored normalized quantities/prices. source fingerprints are retained ingestion metadata, not an independent reparse. reports record their observation time; later legitimate transactions can change a later report.

incomplete verification and pending events cannot pass. confirmed discrepancies remain distinct from suspected causes. checksums detect changed evidence relative to a trusted manifest; they do not authenticate a reviewer or create immutable storage. this is a local, single-workspace project. [operating limits](DEFECTS.md) explain the practical bounds.
