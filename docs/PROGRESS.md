# what passed

## phase 2: financial systems simulation

**complete for the assigned local scope. phase 3 has not begun.** verified 28 december 2026. [full acceptance report](PHASE_2_VALIDATION.md) | [machine-readable evidence](validation/phase2_financial.json) | [benchmarks](BENCHMARKS.md).

- 138 backend tests passed, including all 78 earlier-phase cases and 39 required accounting integrity cases. failed `0`, skipped `0`, errored `0`.
- 3 exact-money frontend cases and all 11 real chromium browser cases passed, including the original eight source-dashboard cases.
- docker services are healthy; migrations/login setup exited `0`; empty and existing databases reached `0004`. lint, formatting, frozen locks, types, and production builds passed. one existing test-helper warning remains.
- legacy inspection, target order-to-cash operations, independent ar/gl postings, credits/reversals, eight-stage background migration, durable retries/dead letters, and source-to-ledger navigation use actual database state.
- the 500 invoice / 200 allocation / 50 credit example leaves exactly 250 owed. shared receipts, closed periods, posted immutability, replay, worker rollback/restart, and committed-load recovery are tested.
- the separate reader login passed actual host connectivity, seven-schema reads, write denials, and eleven documented sql examples.
- three measured trials each at 10k and 100k lines passed; the million-line capacity run passed with 966,433 migrated lines, 33,567 reviewed rows, 37,761 invoices/ar entries/gl journals, and 113,283 processed events. all measured financial, journal, and ar/gl variances and unexpected duplicates were exactly zero.
- million-line import took 167.605 seconds; migration took 493.305 seconds. exact trials, hardware, database settings, stage timing, and limitations are recorded in the benchmark report.
- the original public 10k snapshot also migrated through the actual api and background worker, preserving the original source classification and explicitly reviewing incomplete invoices.
- [architecture boundaries](ASSURANCE_BOUNDARIES.md) separates the simulated systems under test from the future configurable adapter/process/assertion/lineage/evidence engine. accounting rules stay in domain modules and configurations; no future-phase runtime was added.

all 17 assigned acceptance criteria are **passed** with evidence in the validation report. the application remains local and single-workspace. full application roles/tenant/governance, manual/other-browser accessibility, phase 3 assurance execution, and the final project's full million-line/accuracy validation remain later work. [known limits](DEFECTS.md).

open `http://127.0.0.1:8080/systems/subledger` for receivables and `http://127.0.0.1:8080/systems/general-ledger` for journals and accounts. reproduce with `docker compose up --build --wait web`, then the documented backend and browser test commands. no production deployment or hosted ci success is claimed by this local validation.

---


updated 28 december 2026, america/chicago.

## phase 1.5 history: working source dashboard

**complete. the dashboard uses the real fastapi app and postgresql data. phase 2 has not started.**

the app is available at `http://127.0.0.1:8080`. there are six working views: overview, datasets/imports, transactions, validation, review queue, and provenance. all displayed population counts, quality flags, import states, and health information come from actual backend records or checks.

### verified results

- **78 backend tests passed**, with **0 failures, 0 errors, and 0 skipped tests**. this includes 48 postgresql integration cases and 30 other checks. migration from an empty test database to `0002` passed, and the temporary database was removed afterward.
- **3 frontend money-formatting tests passed**, including exact pennies beyond javascript's safe integer range and missing amounts remaining missing.
- **8 chromium browser tests passed**, with no retries or skipped tests. these use real uploads, the actual api, the import worker, and postgresql.
- typescript checking, the production frontend build, python lint/format, frontend formatting, and the frozen dependency lock checks passed.
- the browser suite verified upload and saved progress, status/search filters, pagination, original-row inspection, quarantine reasons, and the exact hash of a downloaded canonical manifest.
- invalid uploads and failed imports remained explicit. a forced network failure showed retry and recovered; a delayed real response showed loading; an unmatched search returned an empty view.
- desktop and 390-pixel mobile layouts were inspected. mobile navigation worked and transaction tables scrolled within their own container, without widening the page.
- automated wcag 2 a/aa scans found no violations across all six views and the upload dialog. this is automated coverage, not a complete manual accessibility certification.
- the actual 45,622,278-byte public workbook uploaded through the web/api path. its queued job survived an api restart, then resumed when the worker started. the first-10,000-row selection safely reused its existing snapshot: 9,797 accepted, 203 for review, 0 excluded, and 201,022.28 pounds. this was a functional check, not a performance benchmark.

### requirement checks

| reference | feature | result | evidence |
|---|---|---|---|
| `REQ-O2C-010` | real health monitoring | passed | measured database query, schema `0002`, worker heartbeat, browser connection status |
| `REQ-O2C-011` | import management and saved progress | passed | upload, queue, batch progress, persisted errors, idempotent reuse, lease ownership/recovery and retry-limit tests |
| `REQ-O2C-012` | searchable, paginated records | passed | bound literal searches, status/reason filters, page bounds, browser pagination/search checks |
| `REQ-O2C-013` | validation summaries | passed | independent sample totals, correct accepted amount, balanced populations, overlapping review reasons |
| `REQ-O2C-014` | quarantined record inspection | passed | source-scoped row api; browser inspection of original values, row locations, and multiple reasons |
| `REQ-O2C-015` | dataset provenance | passed | origin, citation, license, source/rule/seed details, verified manifest and byte-exact download/hash test |
| `REQ-O2C-016` | reusable responsive interface | passed | shared components, navigation, loading/error/empty states, mobile layout, type checks, real browser integration and accessibility scans |

### how it is reproduced

```powershell
docker compose up --build --wait web
docker compose --profile test run --build --rm checks
docker compose --profile browser run --build --rm browser-checks
```

the frontend build also runs its type, formatting, and money checks. new tables and indexes use migration `0002`; the original migration and sealed source snapshots aren't rewritten. the file-import worker is separate from future sales/accounting or business test workers.

current local artifacts are `artifacts/phase15-backend-tests.xml`, `artifacts/phase15-backend-tests.json`, `artifacts/phase15-browser-tests.xml`, and `artifacts/phase15-browser-tests.json`. desktop/mobile screenshots and the downloaded manifest are also retained in `artifacts/`. the machine-readable summary is [phase 1.5 evidence](validation/phase15_dashboard.json).

### issues resolved and remaining limits

browser checks found and corrected a source-selector label, low text contrast, missing chart semantics, and mobile table overflow. the test browser now uses the web service's localhost network. chromium's temporary downloads use the container filesystem; completed files are copied onto the windows artifact mount. an older shared test fixture was aligned with the existing first-import filename rule.

the existing single starlette/anyio deprecation warning is still visible. this remains a local, single-workspace app; authentication, company separation, cancellation/deletion controls, and other-browser/manual accessibility coverage are not implemented in this phase. upload and recovery limits are listed in [known limits](DEFECTS.md). no hosted ci run, million-row benchmark, accounting workflow, or audit result is claimed.

the readme uses the owner's first-person, lowercase voice and omits workflow-approval language. phase 1.5 work stops here before phase 2.

## phase 1 history

updated 27 december 2026, america/chicago.

**phase 1 is complete. all nine requirements passed, including docker startup. phase 2 hasn't started.**

## the short version

- all app images built, and the app and database are running and healthy.
- database setup finished successfully at version `0001`.
- all **52 tests passed**, including **22 tests against a real postgresql database**.
- there were **0 failures, 0 errors, and 0 skipped tests**.
- the sample import and the real 10,000-row import matched the expected counts and amounts.
- importing the same file again reused its result. restarting the app and database kept the saved records intact.
- one minor warning from a test dependency remains documented. no app defect was found during the docker check.

## phase status

| phase | status |
|---|---|
| 1: data and setup foundation | complete |
| 1.5: source-data dashboard | complete |
| 2: practice sales and accounting workflows | complete; current verification above |
| 3: test planning and saved evidence | planned |
| 4: record comparison and issue tracing | planned |
| 5: review, permissions, and reports | planned |
| 6: full testing and measurements | planned |

## each phase 1 requirement

the reference codes connect the plan, tests, and issues. they keep their original spelling so they can be searched in the code.

| reference | what needs to work | result | how it was checked |
|---|---|---|---|
| `REQ-O2C-001` | repeatable setup and a working app | passed | exact package versions, code checks, empty-database setup, and live/ready responses |
| `REQ-O2C-002` | working docker startup | passed | all images built; app and database healthy; setup job exited `0`; database query worked; restart kept records |
| `REQ-O2C-003` | each row links back to its source | passed | original values, sheet/row locations, repeated lines, and database links checked |
| `REQ-O2C-004` | select the requested rows before reviewing them | passed | first-seven-row example crossed sheets; too-short input failed without saving a partial import |
| `REQ-O2C-005` | correct money calculations and clear invalid values | passed | decimal and rounding tests; known sample total; database amount check |
| `REQ-O2C-006` | account for every selected row | passed | usable, review, and excluded counts matched; incorrect totals couldn't lock a batch |
| `REQ-O2C-007` | record source, labels, license, and file fingerprints | passed | real and sample files checked; saved summary fingerprints matched; samples couldn't be labeled public |
| `REQ-O2C-008` | protect saved records and handle repeat imports | passed | changes to locked records were blocked; simultaneous/repeated imports stayed consistent; restart preserved them |
| `REQ-O2C-009` | small, repeatable tests without a public download | passed | same seed gave the same sample; another seed changed it; small suite stayed offline |

## actual import results

| result | made-up sample, seed 42 | public file, first 10,000 rows |
|---|---:|---:|
| selected rows | 10 | 10,000 |
| accepted | 5 | 9,797 |
| set aside for review | 5 | 203 |
| excluded | 0 | 0 |
| different accepted invoice numbers | 4 | 365 |
| accepted amount, in pounds | 10,004.78 | 201,022.28 |

the saved database counts, amounts, and summary fingerprints were checked directly. both imports were repeated and returned the same saved result. the original files stayed unchanged. [data rules](DATA_PROVENANCE.md).

## how the docker check ran

the computer used docker engine **29.10.2**, compose **v5.8.1**, python **3.12.10**, and postgresql **17.12**. linux containers ran through docker desktop on windows.

1. checked the compose configuration and built `api`, `migrate`, `tools`, and `checks`.
2. started a new database volume and ran its table setup. `alembic current` returned `0001 (head)`. the setup job exited `0`.
3. checked `/health/live` and `/health/ready`: both returned http `200`. a connection from the app container ran `SELECT 1` successfully.
4. ran table setup again successfully. restarted the app and database, then recreated the app containers. their health checks passed and saved batches stayed intact.
5. created and imported the sample through the shared windows folder, then imported the public file. checked saved counts, amounts, fingerprints, and repeat imports.
6. ran the full test suite in a new empty temporary database. all 52 tests passed. that database was removed afterward; a separate check found no leftover test databases.
7. checked the saved package versions, code style, and formatting. confirmed test-only packages weren't installed in the normal app image.

repeat the automated check with:

```powershell
docker compose --profile test run --build --rm checks
```

the earlier native windows run also passed all 52 tests against a real database. this docker run adds checks for containers, networking, shared files, and restarts.

## saved evidence

- [docker verification report](validation/phase1_docker.json): service states, test counts, source details, file fingerprints, and image ids.
- [earlier public-file check](validation/public_10k.json): the original 10,000-row result.
- `artifacts/phase1-docker-tests.xml`: full local test output in a standard test-results format.
- `artifacts/phase1-docker-tests.json`: local test totals and pass/fail status.

raw files, local test artifacts, and `.env` stay out of git. the recorded reports contain measured results. github-hosted checks haven't been observed in this task; these are local docker results.

## what's still open

the earlier docker blocker, `LIM-001`, is resolved. `LIM-002` is one visible warning from starlette's test helper using an older anyio name. all tests pass with it. [known limits](DEFECTS.md).

at the end of phase 1, the dashboard and browser work remained for later. the source dashboard and its integration tests are now covered in phase 1.5 above. million-row measurements and payment/accounting workflows remain future work.

## commit and handoff

the phase 1 verification commit included the docker test runner, automatic checks, saved evidence, and lowercase docs. release tag `v0.1.0` points to verified commit `c827f78`.

the release was subsequently pushed to `origin` at the owner's request. the old tag object was retained locally before its guarded replacement. phase 1.5 doesn't alter that release tag or publish a new release.

the app and database are left running and healthy. the setup, tools, and tests finish when their jobs are done.

this phase 1 checkpoint is retained as history; the current phase 2 status is recorded above.
