# what the tests cover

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
