# what the tests cover

i use controlled fixtures and independently stated outcomes. the full backend suite has **200 passing tests**, including **14 final-control tests**, with zero failures, errors, or skips. ten live-worker cases are separately selected and are not counted in that total. [current verification](PROGRESS.md) records when each group ran.

## backend coverage

| file | what i check |
|---|---|
| `tests/test_parsing.py` | exact amounts, half-up rounding, valid dates/ids, invalid values, customer handling |
| `tests/test_sources.py` | deterministic synthetic workbooks, original-file retention, fingerprints, public-download handling, safe health responses |
| `tests/test_postgres.py` | migrations, immutable source snapshots, complete population accounting, rollback, stable identities |
| `tests/test_dashboard.py` | real data queries, search/filter/pagination, provenance, confirmed import jobs, leases and recovery |
| `tests/test_finance.py` | migration completeness, order lifecycle, invoices, receipts, allocations, credits, reversals, periods, mappings, balanced journals, replay, lineage, ar/gl reconciliation |
| `tests/test_uat.py` | bounded case definitions, requirements, revisions, result persistence, independently failing expectations, read-only evidence |
| `tests/test_columns.py` | utf-8/bom csv, quoted fields, automatic/manual mapping, required/conflicting mappings, exact money, quarantine, xlsx compatibility, migration/reconciliation |
| `tests/test_z_investigation.py` | missing/duplicate/mismatched financial records, earliest discrepancy, sql evidence, risk rules, finding deduplication, linked retests and preserved history |
| `tests/test_final_assurance.py` | actual reader execution of the shared sql, controlled failures, denied writes, scoped postings, exported files and hashes |

## the eight uat scenarios

| case | independent expectation |
|---|---|
| `UAT-001` create an order | saved order and lines match the explicitly supplied fixture values |
| `UAT-002` generate an invoice | GBP 500 invoice, GBP 500 ar obligation, debit ar/credit revenue GBP 500 |
| `UAT-003` partial payment | GBP 200 applied to GBP 500 leaves GBP 300 outstanding |
| `UAT-004` full payment | GBP 500 applied to GBP 500 leaves zero outstanding |
| `UAT-005` credit memo | GBP 50 credit reduces the GBP 500 obligation to GBP 450 |
| `UAT-006` invalid transition | backend rejects the invalid operation and preserves the document state |
| `UAT-007` closed period | posting is rejected in the execution's isolated closed period |
| `UAT-008` reconciliation | independently queried ar obligation equals the gl ar-control balance |

`tests/test_uat_runtime.py` runs all eight through the actual worker/browser. two additional cases verify deliberately wrong sql/browser expectations, saved failure evidence, and safe repeated execution. the recorded separate ten-test run passed with no failures, errors, or skips. the current dashboard suite also executes real failure investigation and successful linked retesting.

## independent-control faults

| controlled change | required observed result |
|---|---|
| remove one accepted staged row | `ITGC-01 FAIL`, missing row count 1; affected source/target amount difference GBP 1.01 also fails `03` |
| duplicate an invoice's financial effect with a new event key | `ITGC-02 FAIL`, ar duplicate count 1; target/ar difference GBP 2.02 also fails `03` |
| change a processed invoice event by GBP 1.00 | `ITGC-03 FAIL`, changed event count 1 and event amount difference exactly GBP 1.00; other controls pass |
| remove a review record's reason | `ITGC-04 FAIL`, incomplete exception count 1; other controls pass |

these tests run actual sql as `traceledger_reader`. tests also prove that existing database guards reject edits/deletions/duplicates of posted records without disabling protections. invalid or incomplete verification scopes do not produce passing reports. published [pass/fail packs](EVIDENCE_REPORTS.md) preserve actual observations.

## browser and frontend checks

**18 chromium dashboard tests** cover real uploads, column mapping, dataset inspection, financial operations, uat details, dialogs, sql/screenshots, investigation, and linked retesting. tests also check mobile navigation, loading/error/empty states, downloads, and automated accessibility. browser retries are disabled. network-error checks interrupt real requests rather than supply fake successful results.

**3 frontend unit tests** verify exact pence beyond javascript's safe integer range, missing values, and negative/small amounts. typescript, prettier, and the production build run in the web image build.

[development commands](DEVELOPMENT.md) explain the separate backend, browser, and live-worker commands. skipped, errored, deselected, and intentionally failed business checks are never added to passing regression totals.
