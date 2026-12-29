# understanding the pass and fail reports

i exported both reports using the actual `traceledger_reader` login and [the same independent sql](../checks/verify_run.sql). these are recorded observations, not sample results typed into the dashboard.

## the files

| file | pass report | fail demonstration |
|---|---|---|
| summary | [summary.json](evidence/pass/summary.json) | [summary.json](evidence/fail/summary.json) |
| source rows set aside for review | [exceptions.csv](evidence/pass/exceptions.csv) | [exceptions.csv](evidence/fail/exceptions.csv) |
| finalized file checksums | [manifest.txt](evidence/pass/manifest.txt) | [manifest.txt](evidence/fail/manifest.txt) |

these copies preserve the exported bytes. git treats the published evidence as byte-preserved files so line-ending conversion does not break their checksums. the original generated directories remain local.

## the passing observation

- run: `7f080399-7933-4738-b4e9-aa0c6e9c57af`.
- source: `synthetic-mapped.csv`.
- observed at: `2026-12-28T23:54:14.000806+00:00`.
- original export: `evidence/7f080399-7933-4738-b4e9-aa0c6e9c57af_20261228T235414753372Z/`.
- four source rows = two accepted + two quarantined + zero excluded.
- two accepted lines became one invoice for GBP 21.01.
- all four controls passed; duplicate count and financial variances were zero.

the review records are explained exceptions, not lost transactions. they keep their source references and review reasons. the exception csv contains the two quarantined source records and their reasons. a passing control report can still have explained source exceptions.

## the deliberate failing observation

- run: `194404d2-d386-4164-8e3f-3064a891b04d`.
- source: `SIMULATED-FINAL.xlsx`, the deterministic seed-42 fixture.
- observed at: `2026-12-29T05:41:50.235380+00:00`.
- original export: `evidence/194404d2-d386-4164-8e3f-3064a891b04d_20261229T054150248653Z/`.
- ten source rows = five accepted + five quarantined + zero excluded.
- five accepted lines became four invoices for GBP 10,004.78.

i ran the existing failure test against a newly created disposable database. the baseline passed all four controls. i then increased one processed `ERP_AR` invoice event's amount by GBP 1.00 and verified it independently.

| control | observed status | meaning |
|---|---|---|
| `ITGC-01` | pass | all source rows and accepted target lines were accounted for |
| `ITGC-02` | pass | no unexpected duplicate financial effects |
| `ITGC-03` | **fail** | one changed event amount; `event_amount_variance = "1.00"` |
| `ITGC-04` | pass | review records kept reasons and source references |

the event had already been processed. changing its saved amount did not repost it. source-to-target, target-to-ar, and ar-to-gl variances therefore remained `"0.00"`. the independent event-to-document check still detected the inconsistency. simply checking whether journals balance would have missed this specific fault.

the fail pack's exception csv contains the five quarantined source rows. the injected event discrepancy is recorded in the summary's `ITGC-03` details, not as a new quarantined source row.

the overall report is correctly `FAIL`. the automated demonstration succeeded because it required that failure and the exact one-pound difference. it did not modify existing migrated records. [the demonstration record](validation/failure_injection_demo.json) records the clean baseline, changed value, reader identity, verified checksums, and removal of the disposable database.

## the command i used

```powershell
docker compose --profile test run --rm --no-deps -v "${PWD}/.local/failure_injection_demo.py:/app/failure_injection_demo.py:ro" -v "${PWD}/evidence:/app/evidence" checks python /app/failure_injection_demo.py
```

this is the exact command used for the recorded demonstration. `.local/failure_injection_demo.py` was a local harness around the existing test and exporter; it is not a distributed application command. the reproducible repository test is:

```powershell
docker compose --profile test run --build --rm checks tests/test_final_assurance.py::test_mutated_processed_event_amount_is_independently_detected
```

the focused test creates its own fixture and verifies the same discrepancy. its generated ids and source-container bytes can differ from the recorded demonstration. to export any retained completed migration, i use the exporter command in the [readme](../README.md#how-i-export-independent-evidence).

## how i verify the files

from either published pack directory, i use `sha256sum --check manifest.txt` on linux, or the powershell [checksum procedure](../CONTROLS.md#verifying-evidence-checksums). both summaries record the same sql byte hash:

```text
9c379da580cd1b9bebf18103d21ae3616183115b341e2b9f501d47a7dccbba69
```

a report describes its recorded database snapshot, not the database forever. the verifier reads normalized source values; it does not reparse the original file. source file hashes come from retained ingestion metadata. checksums establish consistency against a trusted manifest, not authorship, immutable storage, or an audit opinion.
