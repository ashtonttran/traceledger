# Test catalog and traceability

Phase 1 requirement IDs are defined in the [plan](IMPLEMENTATION_PLAN.md). Catalog
entries below refer to executable tests. The specification's REC/BIZ/CTL/AUTH/ERR/REG
catalog describes future business/UAT scenarios; none are falsely marked implemented
by source-ingestion tests.

| Test file / cases | Requirement links | Independent expectation |
|---|---|---|
| `test_parsing.py::test_decimal_rounding_and_text_keys` | REQ-O2C-003,005 | 3 × 0.335 = GBP 1.01; text zeros retained |
| `test_invalid_or_ambiguous_values_quarantined` (19 cases) | REQ-O2C-005,006 | Explicit expected reason for keys, signs, precision, numeric bounds, dates and C/c cancellation |
| `test_unknown_customer_retained` | REQ-O2C-005,006 | UNKNOWN with null customer, not silently discarded |
| `test_iso_date_and_integral_excel_id` | REQ-O2C-003,005 | Source-local ISO datetime and integral Excel key handling |
| `test_large_amount_quarantined_without_overflow` | REQ-O2C-005 | Numeric storage overflow becomes explicit quarantine |
| `test_raw_types_and_stable_identity` | REQ-O2C-003,007 | Typed raw values, canonical hash and file/sheet/row-sensitive IDs |
| `test_sources.py::test_fixture_is_seeded_labeled_and_byte_reproducible` | REQ-O2C-007,009 | Same seed same bytes; changed seed different hash; synthetic keys/sheets |
| `test_archive_is_content_addressed_and_tampering_detected` | REQ-O2C-007,008 | Existing raw corruption detected, not overwritten |
| `test_concurrent_archive_publication` | REQ-O2C-007,008 | Complete identical published archive and no partial temporary files |
| `test_public_fetch_pin_and_no_overwrite` | REQ-O2C-007,009 | Synthetic HTTP transport fixture; wrong digest/no overwrite rejection |
| `test_liveness_does_not_require_database` | REQ-O2C-001 | Liveness is available without DB connection |
| `test_unavailable_readiness_does_not_leak_configuration` | REQ-O2C-001 | 503 with generic details on DB error |
| `test_postgres.py::test_full_population_provenance_and_amounts` | REQ-O2C-003,005,006,007 | Hand-specified seed-42 fixture counts 10/5/5/0, 4 accepted invoices, GBP 10,004.78; persisted seed/version/raw lineage/hash |
| `test_exact_selection_is_before_quarantine_and_crosses_sheets` | REQ-O2C-003,004,006 | First 7 rows -> 3 accepted + 4 quarantined, including 1 row of sheet B |
| `test_insufficient_population_rolls_back_all_database_rows` | REQ-O2C-004 | Request 1M against 10 rows fails, no new DB snapshot |
| `test_rerun_and_concurrent_imports_are_idempotent` | REQ-O2C-008 | Existing snapshot reused; raw count remains 10 |
| `test_sealed_population_rejects_update_and_delete` (4 cases) | REQ-O2C-008 | Snapshot/raw/normalized/quarantine append-only protection |
| `test_sealed_snapshot_rejects_new_children` | REQ-O2C-008 | Sealed population rejects added raw rows |
| `test_bad_header_rejected_atomically` | REQ-O2C-003,004 | Unknown column rejects source rather than dropping data |
| `test_invalid_limits_rejected` (4 cases) | REQ-O2C-004 | Zero, negative, boolean and fractional limits rejected |
| `test_readiness_checks_migrated_postgres` | REQ-O2C-001 | Fresh migration reaches current revision and readiness succeeds |
| `test_sealing_checks_actual_population` | REQ-O2C-006 | Counter declarations cannot seal absent raw population |
| `test_sealing_requires_disposition_children` | REQ-O2C-006 | Raw rows without normalized/quarantine children cannot seal |
| `test_lineage_fk_and_decimal_constraint` (2 cases) | REQ-O2C-003,005,008 | Cross-snapshot source reference and wrong rounded amount rejected |
| `test_copy_batch_is_rolled_back_on_later_failure` | REQ-O2C-004 | Selection shortage after >2,000 COPY rows leaves DB unchanged |
| `test_origin_must_be_explicit` | REQ-O2C-007 | Unsupported/missing origin labels rejected |
| `test_generated_fixture_cannot_be_mislabeled_public` | REQ-O2C-007,009 | Workbook synthetic metadata prevents PUBLIC declaration |

Final local run: **52 passed**, including **22 real PostgreSQL integration cases**;
zero skipped with required-PostgreSQL gate enabled. See [progress](PROGRESS.md).
Tests use no public network; mocked transport tests are explicitly synthetic and do
not count as live UCI verification. Live source smoke evidence is recorded separately.

## Additional reproducibility checks

Frozen dependency install, Ruff lint/format, empty-DB Alembic upgrade, official 10k
source import + idempotent rerun + independent stored count/hash check, and native
Uvicorn HTTP readiness have passed locally. Compose config/build/health/import checks
are defined in `.github/workflows/ci.yml` and remain pending execution on Docker.
Missing TEST_DATABASE_URL skips integration only in optional local mode; CI and the
required gate fail without it. No benchmark result is derived from Pytest duration.

## Future specification scenario mapping

| Initial scope | Planned behavior / integrated execution |
|---|---|
| BIZ-01..07, CTL-01..04, ERR-01..05 | Phase 2 behavior, Phase 3 executable scenarios, Phase 6 full catalog |
| REC-01..08 | Phase 4 reconciliation and independent SQL scenarios |
| AUTH-01..04 | Baseline authorization as routes appear; complete matrix in Phase 5/6 |
| REG-01..04 | Deterministic business reruns from Phase 2; full cohort/candidate regression in Phase 6 |

Requirement/control links, scenario versions, assertions, defects and reviewer decisions
become persisted product entities in their assigned phases. Phase 1 requirement-to-test
links remain documented here and linked to limitations in [DEFECTS.md](DEFECTS.md).
