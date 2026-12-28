# traceledger

i'm building traceledger to check that sales records still match when they move from one system to another.

the idea is simple: follow a record from the original file through invoices, payments, and accounting entries. if something changes or goes missing, show where it happened and keep the test results in one place.

this is a personal practice project. it uses public data and clearly marked made-up examples. the payment and accounting steps are planned for later phases.

## where things stand

**phase 1 is done. all 52 tests passed, including the docker checks.**

the project can now:

- start the app and database with docker.
- import the public sales file or a small made-up sample.
- keep the original file and record where each row came from.
- separate usable rows from rows that need review.
- check amounts, save file fingerprints, and safely handle repeat imports.

there's no dashboard yet. phase 2 will start after approval.

[see the results](docs/PROGRESS.md) | [see the plan](docs/IMPLEMENTATION_PLAN.md) | [see the current limits](docs/DEFECTS.md)

## run it

install docker desktop and make sure it's running. copy `.env.example` to `.env`, then set a local database password in `.env`.

run these commands from the project folder in powershell:

```powershell
Copy-Item .env.example .env
# set your password in .env before continuing
New-Item -ItemType Directory -Force data/raw, artifacts
docker compose up --build --wait api
Invoke-RestMethod http://127.0.0.1:8000/health/ready
```

if you already have a working `.env`, keep it and skip the copy command. keep that file private.

the health check should return `ready`. the app is at `http://127.0.0.1:8000`; the database stays inside docker.

## try the sample data

```powershell
docker compose run --rm tools fixture data/raw/synthetic.xlsx --seed 42
docker compose run --rm tools ingest data/raw/synthetic.xlsx --origin SYNTHETIC --full
```

expected result: **10 rows total, 5 accepted, 5 set aside for review, and 0 excluded**. the accepted rows cover 4 invoice numbers.

use a new filename if that sample already exists. importing the same file again reuses the saved result.

## run the tests

```powershell
docker compose --profile test run --build --rm checks
```

this runs the full phase 1 test suite in a separate, temporary database. it removes that test database afterward and saves the results in `artifacts/`. the check fails if a required test fails or is skipped.

`db` and `api` stay running. `migrate`, `tools`, and `checks` finish and exit when their job is done. exit code `0` means success.

stop the app with `docker compose down`. the saved database stays available for the next start.

## where the public data comes from

the source is [online retail ii](https://archive.ics.uci.edu/dataset/502/online+retail+ii), shared by daqing chen through the uci machine learning repository in 2012. it uses the [cc by 4.0 license](https://creativecommons.org/licenses/by/4.0/). [dataset citation](https://doi.org/10.24432/C5CG6D).

```powershell
docker compose run --rm tools fetch-public data/raw/online_retail_II.xlsx
docker compose run --rm tools ingest data/raw/online_retail_II.xlsx --origin PUBLIC --limit 10000
```

the verified 10,000-row import accepted **9,797 rows** and set aside **203 for review**. none were excluded.

one row means one invoice line, not a whole order. the original file stays unchanged. amounts use exact decimal calculations and round to the nearest penny. rows with unclear returns or invalid values stay visible for review. missing customers get an explicit unknown status. repeated source lines are kept.

the public file doesn't tell us whether a customer actually paid, received an order, or got an approval. any examples of those steps will be marked as simulated data.

## more detail

- [what passed](docs/PROGRESS.md)
- [what comes next](docs/IMPLEMENTATION_PLAN.md)
- [how the parts fit together](docs/ARCHITECTURE.md)
- [why i made these choices](docs/DECISIONS.md)
- [how the data is handled](docs/DATA_PROVENANCE.md)
- [what the tests cover](docs/TEST_CATALOG.md)
- [what has been measured](docs/BENCHMARKS.md)
- [known issues and limits](docs/DEFECTS.md)
- [other setup options](docs/DEVELOPMENT.md)
- [full project requirements](TraceLedger_Project_Specification.md)

this project hasn't been tested at the planned million-row size yet. it doesn't provide an audit opinion or certify accounting compliance.
