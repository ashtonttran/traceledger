# what the tests cover

## phase 1.5 dashboard checks

current totals: **78 backend checks, 3 frontend money checks, and 8 browser tests passed**. the backend suite includes 48 real postgresql cases. all required checks ran; none failed or were skipped.

| check group | requirements | independent expectation |
|---|---|---|
| `tests/test_dashboard.py`: dataset detail, row listing, search/filter/page bounds | `REQ-O2C-012`, `REQ-O2C-013` | seed-42 sample has 10 rows, 5 accepted, 5 for review, 4 invoices, and 10,004.78 pounds; repeats remain separate; search input stays bound and literal |
| source-row and canonical manifest endpoints | `REQ-O2C-014`, `REQ-O2C-015` | original values and locations match; another snapshot cannot retrieve the row; downloaded bytes match the trusted canonical fingerprint |
| upload queue, progress, reuse, invalid-header/source/selection failures | `REQ-O2C-011` | jobs begin queued, progress persists while source rows are uncommitted, success links a sealed snapshot, failure gives a reason without a partial import |
| upload bounds, origin/type checks, lease ownership and recovery | `REQ-O2C-011` | invalid requests fail; one worker claims a job; an old lease can't overwrite progress; repeated interruption reaches an explicit failure |
| system state and large decimal serialization | `REQ-O2C-010`, `REQ-O2C-016` | missing worker differs from a healthy database; money and source numeric display values retain their digits |
| `frontend/src/lib/format.test.ts` | `REQ-O2C-016` | three tests check exact pence, missing amounts, and signs without floating-point money calculations |
| `frontend/e2e/dashboard.spec.ts` | `REQ-O2C-010` through `REQ-O2C-016` | eight tests drive real upload, progress, tables, review, provenance/download, failures, empty results, delayed responses, retry, mobile navigation, and accessibility |

the accessibility test scans all six views and the upload dialog with wcag 2 a/aa tags. it doesn't replace manual accessibility review. network-error tests abort or delay actual requests; they never supply fake successful business results. the browser's sample is clearly synthetic, versioned, and seeded with `314159`.

the original 52 phase 1 tests remain part of the 78-test backend suite. the current readiness expectation is migration `0002`, and shared seed-42 fixtures retain the first successful import filename. [current results](PROGRESS.md).

## phase 1 baseline

**all 52 phase 1 tests passed.** 22 checked the real postgresql database; the other 30 checked data rules, file handling, samples, and health responses. none failed or were skipped.

the reference codes connect each check to a requirement in the [plan](IMPLEMENTATION_PLAN.md). the exact test names below help find the code. a row set aside for review is called quarantined in the code.

## value checks

these are in `tests/test_parsing.py`.

| test | requirement | what it checks |
|---|---|---|
| `test_decimal_rounding_and_text_keys` | `REQ-O2C-003`, `REQ-O2C-005` | 3 times 0.335 rounds to 1.01 pounds; ids supplied as text keep their zeros |
| `test_invalid_or_ambiguous_values_quarantined` (19 cases) | `REQ-O2C-005`, `REQ-O2C-006` | missing ids, bad dates, invalid amounts, size limits, and cancellation codes get clear review reasons |
| `test_unknown_customer_retained` | `REQ-O2C-005`, `REQ-O2C-006` | a missing customer is saved as unknown |
| `test_iso_date_and_integral_excel_id` | `REQ-O2C-003`, `REQ-O2C-005` | supported dates and excel-style numeric ids are read correctly |
| `test_large_amount_quarantined_without_overflow` | `REQ-O2C-005` | an amount too large to store goes to review |
| `test_raw_types_and_stable_identity` | `REQ-O2C-003`, `REQ-O2C-007` | original values keep their types; file, sheet, and row references produce stable ids |

## file and sample checks

these are in `tests/test_sources.py`.

| test | requirement | what it checks |
|---|---|---|
| `test_fixture_is_seeded_labeled_and_byte_reproducible` | `REQ-O2C-007`, `REQ-O2C-009` | the same seed gives the same labeled sample; a different seed changes it |
| `test_archive_is_content_addressed_and_tampering_detected` | `REQ-O2C-007`, `REQ-O2C-008` | a changed saved file is detected instead of overwritten |
| `test_concurrent_archive_publication` | `REQ-O2C-007`, `REQ-O2C-008` | two saves at once leave one complete file, without a partial copy |
| `test_public_fetch_pin_and_no_overwrite` | `REQ-O2C-007`, `REQ-O2C-009` | download code rejects the wrong fingerprint or an existing destination; this uses made-up download bytes |
| `test_liveness_does_not_require_database` | `REQ-O2C-001` | the app can report that it's running without contacting the database |
| `test_unavailable_readiness_does_not_leak_configuration` | `REQ-O2C-001` | an unavailable database produces a safe error message |

## database checks

these 22 cases are in `tests/test_postgres.py` and use real postgresql.

| test | requirement | what it checks |
|---|---|---|
| `test_full_population_provenance_and_amounts` | `REQ-O2C-003`, `REQ-O2C-005`, `REQ-O2C-006`, `REQ-O2C-007` | seed-42 sample gives 10 rows, 5 accepted, 5 for review, 4 accepted invoices, and 10,004.78 pounds; source details and fingerprints are saved |
| `test_exact_selection_is_before_quarantine_and_crosses_sheets` | `REQ-O2C-003`, `REQ-O2C-004`, `REQ-O2C-006` | first 7 original rows cross two sheets and give 3 accepted plus 4 for review |
| `test_insufficient_population_rolls_back_all_database_rows` | `REQ-O2C-004` | asking for a million rows from a ten-row sample fails without saving a batch |
| `test_rerun_and_concurrent_imports_are_idempotent` | `REQ-O2C-008` | repeat and simultaneous imports reuse the result; the row count stays 10 |
| `test_sealed_population_rejects_update_and_delete` (4 cases) | `REQ-O2C-008` | locked batches and their original, usable, and review rows can't be changed or deleted |
| `test_sealed_snapshot_rejects_new_children` | `REQ-O2C-008` | extra rows can't be added to a locked batch |
| `test_bad_header_rejected_atomically` | `REQ-O2C-003`, `REQ-O2C-004` | unexpected column names reject the file without a partial save |
| `test_invalid_limits_rejected` (4 cases) | `REQ-O2C-004` | zero, negative, fractional, or true/false row limits are rejected |
| `test_readiness_checks_migrated_postgres` | `REQ-O2C-001` | the app becomes ready after a fresh database setup |
| `test_sealing_checks_actual_population` | `REQ-O2C-006` | a batch can't be locked if its stated totals don't match stored rows |
| `test_sealing_requires_disposition_children` | `REQ-O2C-006` | accepted and review rows need their matching detail records |
| `test_lineage_fk_and_decimal_constraint` (2 cases) | `REQ-O2C-003`, `REQ-O2C-005`, `REQ-O2C-008` | rows can't link to another batch, and an incorrect rounded amount is rejected |
| `test_copy_batch_is_rolled_back_on_later_failure` | `REQ-O2C-004` | a failure after more than 2,000 loaded rows still saves none of that import |
| `test_origin_must_be_explicit` | `REQ-O2C-007` | an unsupported source label is rejected |
| `test_generated_fixture_cannot_be_mislabeled_public` | `REQ-O2C-007`, `REQ-O2C-009` | a generated sample can't be labeled as the public dataset |

## checks beyond the test files

docker configuration, image builds, database setup, health, the real 10,000-row import, repeat imports, and restart persistence passed. [actual results](PROGRESS.md).

the docker `checks` job creates a new empty test database and removes it afterward. it also checks saved package versions, code style, and formatting. a skipped required test makes the check fail. the local non-docker option can skip database tests if `TEST_DATABASE_URL` is missing; setting `TRACELEDGER_REQUIRE_POSTGRES=1` makes that an error.

the small suite never downloads the public file. real-file verification is separate from the made-up download test. one dependency warning remains visible. no test timing is used as a performance claim.

## tests planned for later phases

these are the 32 business scenarios in the [full requirements](../TraceLedger_Project_Specification.md). phase 1 file checks don't count as implementing them.

| reference group | when it will be built and checked |
|---|---|
| `BIZ-01..07`, `CTL-01..04`, `ERR-01..05` | business behavior in phase 2; saved test scenarios in phase 3; full coverage in phase 6 |
| `REC-01..08` | record and amount comparisons in phase 4 |
| `AUTH-01..04` | basic permission checks as each feature appears; full permission matrix in phases 5 and 6 |
| `REG-01..04` | repeatable business runs from phase 2; full change/release comparisons in phase 6 |

later phases will store the links between requirements, tests, failures, fixes, and review decisions inside the app. phase 1 links are recorded here and in [known limits](DEFECTS.md).

## phase 2 financial simulator regression

`tests/test_finance.py` contains 60 cases, alongside the unchanged behavioral coverage from 78 earlier-phase cases. the current full backend run passes 138 tests with zero failures, errors, or skips. the 39 required accounting cases below use controlled fixtures and independently stated expected amounts, states, mappings, and populations. expectations are not calculated by the posting implementation.

| required id | independent expected result | case family | requirements |
|---|---|---|---|
| `MIG-001` | ten source rows = five accepted + five reviewed | `test_migration_catalog` | `REQ-O2C-026` |
| `MIG-002` | five eligible physical lines become five target lines and four invoices | migration | `REQ-O2C-026` |
| `MIG-003` | repeated `0.335 × 3` lines total `2.02`; no amount variance | migration | `REQ-O2C-022`, `REQ-O2C-026` |
| `MIG-004` | all five eligible lines retain downstream lineage | migration | `REQ-O2C-028` |
| `MIG-005` | five rejected records remain visible with reasons | migration | `REQ-O2C-026` |
| `MIG-006` | original cancellation remains reviewed, not invented into a sale | migration | `REQ-O2C-021`, `REQ-O2C-026` |
| `MIG-007` | repeated migration still has four invoice postings and journals | migration | `REQ-O2C-026`, `REQ-O2C-027` |
| `ERP-001` | order stores its selected customer in draft | `test_erp_catalog` | `REQ-O2C-022` |
| `ERP-002` | ten at 50 totals 500; three at 0.335 rounds to 1.01 | erp | `REQ-O2C-022` |
| `ERP-003` | approved → fulfilled → invoiced, with one fulfillment | erp | `REQ-O2C-022` |
| `ERP-004` | fulfillment before approval is rejected | erp | `REQ-O2C-022` |
| `ERP-005` | issued invoice totals 500 with a labeled thirty-day due date | erp | `REQ-O2C-022` |
| `ERP-006` | issued invoice and nondraft lines cannot change | erp | `REQ-O2C-022`, `REQ-O2C-025` |
| `ERP-007` | credit of 50 leaves 450 owed | erp | `REQ-O2C-022`, `REQ-O2C-024` |
| `AR-001` | invoice creates a 500 receivable | `test_ar_catalog` | `REQ-O2C-024` |
| `AR-002` | allocating 200 leaves 300 owed | ar | `REQ-O2C-024` |
| `AR-003` | allocating 500 settles the invoice | ar | `REQ-O2C-024` |
| `AR-004` | unallocated receipt leaves 200 unapplied and invoice at 500 | ar | `REQ-O2C-024` |
| `AR-005` | allocation 200 plus credit 50 leaves 250 | ar | `REQ-O2C-024` |
| `AR-006` | customer entry sum is 250 in the controlled example | ar | `REQ-O2C-024` |
| `AR-007` | over-allocation and excess credit are rejected | ar | `REQ-O2C-024` |
| `AR-008` | reversal restores balance and retains original allocation | ar | `REQ-O2C-024`, `REQ-O2C-025` |
| `GL-001` | individual invoice journal balances exactly | `test_gl_catalog` | `REQ-O2C-025` |
| `GL-002` | invoice debit 1100 / credit 4000, each 500 | gl | `REQ-O2C-023`, `REQ-O2C-025` |
| `GL-003` | receipt debit 1000 / credit 2100, each 200 | gl | `REQ-O2C-023`, `REQ-O2C-025` |
| `GL-004` | allocation debit 2100 / credit 1100, each 200 | gl | `REQ-O2C-023`, `REQ-O2C-025` |
| `GL-005` | credit debit 4100 / credit 1100, each 50 | gl | `REQ-O2C-023`, `REQ-O2C-025` |
| `GL-006` | reversal swaps original debit/credit and retains reference | gl | `REQ-O2C-025` |
| `GL-007` | closed period rejects posting | gl | `REQ-O2C-023` |
| `GL-008` | missing mapping produces a visible dead letter and no journal | gl | `REQ-O2C-023`, `REQ-O2C-027` |
| `GL-009` | posted journal headers and lines reject modification | gl | `REQ-O2C-025` |
| `INT-001` | invoice reaches one ar entry and one gl journal | `test_integration_catalog` | `REQ-O2C-027` |
| `INT-002` | receipt and allocation reach correct independent ledgers | integration | `REQ-O2C-027` |
| `INT-003` | replay creates no second ar entry or journal | integration | `REQ-O2C-027` |
| `INT-004` | transient failure retries without a partial effect | integration | `REQ-O2C-027` |
| `INT-005` | permanent error is visible and explicitly retryable after correction | integration | `REQ-O2C-027` |
| `INT-006` | interrupted posting transaction rolls back; restarted processing posts once | integration | `REQ-O2C-027` |
| `INT-007` | document, event causation, ar, and gl links are complete | integration | `REQ-O2C-028` |
| `INT-008` | customer ar and gl control-account movement both equal 500 | integration | `REQ-O2C-024`, `REQ-O2C-025` |

all 39 required cases passed: pass rate `39/39`, failed `0`, skipped `0`, errored `0`. additional cases cover decimal rejection, actual read-only grants, literal/bounded api search, exports, shared-receipt concurrency, cancellation, invoice-line append protection, reversal dependencies, configured aging and period filtering, committed-load restart recovery, zero/ambiguous source quarantine, retry exhaustion, original cancellation values, paginated review, unallocated-receipt lineage, rejected aging overlaps, and waiting for transient recovery with actual stage timestamps.

these are financial-domain regression tests. they do not implement the future reusable assurance engine or count as saved phase 3 scenario executions. [the boundary design](ASSURANCE_BOUNDARIES.md) explains that separation.

`frontend/e2e/financial.spec.ts` adds actual browser order/payment/credit operations, legacy inspection, migration rerun/reconciliation, review inspection, cross-ledger navigation, accessible financial views, mobile layout, and empty/error states. the original eight source-dashboard browser tests remain part of the full browser gate. [final phase 2 validation](PHASE_2_VALIDATION.md) records its actual totals.
