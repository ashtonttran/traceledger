# what passed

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
| 2: practice sales and accounting workflows | waiting for approval |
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

the million-row benchmark, payment/accounting workflows, browser tests, and dashboard are later work. the current results don't establish speed, fault-detection accuracy, or audit compliance.

## commit and handoff

the verification commit includes the docker test runner, updated automatic checks, saved evidence, and the simpler lowercase docs. prepare the local annotated tag `v0.1.0` on that commit.

`origin` already has `v0.1.0` on the earlier commit `5872ef2`. its original tag object is `e9ca011aee9c2b5d41c4bf73b83180365ed9ee26`. that published tag stays unchanged. this task doesn't push commits or tags.

the app and database are left running and healthy. the setup, tools, and tests finish when their jobs are done.

**stop after phase 1. phase 2 needs explicit approval.**
