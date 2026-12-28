# other setup options

these are the extra setup details for people working on the code. the main [readme](../README.md) covers the usual docker setup.

## linux and macos

```bash
cp .env.example .env
# set a local password in .env
mkdir -p data/raw artifacts
export LOCAL_UID=$(id -u) LOCAL_GID=$(id -g)
docker compose up --build --wait api
curl --fail http://127.0.0.1:8000/health/ready
docker compose --profile test run --build --rm checks
```

skip the copy command if your `.env` is already set up. the user and group settings let the containers write sample files and test results to your project folder. windows uses the defaults with docker desktop.

## run python without docker

use python 3.12, uv 0.14.0, and postgresql 17. uv installs the exact package versions saved in `uv.lock`.

```powershell
python -m pip install uv==0.14.0
uv sync --frozen
# set PGHOST, PGPORT, PGUSER, PGPASSWORD, and PGDATABASE locally
uv run alembic upgrade head
uv run uvicorn traceledger.api:app --host 127.0.0.1 --port 8000
```

`DATABASE_URL` can be used instead of the separate database settings. if a password contains special url characters, escape them correctly. don't put real passwords in the repository or command output.

## run tests without docker

create a separate empty test database first. use a local practice database, never a production one.

```powershell
$env:TEST_DATABASE_URL='postgresql+psycopg://user:escaped-password@localhost:5432/traceledger_test'
$env:TRACELEDGER_REQUIRE_POSTGRES='1'
uv run ruff check .
uv run ruff format --check .
uv run pytest -ra
```

the tests set up their tables and leave saved sample records in that database. repeat imports are safe. if `TEST_DATABASE_URL` is missing, database tests are skipped in optional local mode. setting `TRACELEDGER_REQUIRE_POSTGRES=1` makes the required check fail instead.

for just the small tests that don't need a database:

```powershell
uv run pytest -m "not integration"
```

the docker `checks` command handles the temporary test database for you. the database user needs `CREATEDB` permission; the default local compose owner has it. test-only packages stay out of the normal app image.

## data import options

use `--limit 10000` to select exactly the first 10,000 original data rows before checking them. use `--full` for the whole file. don't combine the two options.

the planned million-row run uses:

```powershell
docker compose run --rm tools ingest data/raw/online_retail_II.xlsx --origin PUBLIC --limit 1000000
```

this command is available, but the full million-row benchmark hasn't been run yet.

`fetch-public --expected-sha256 <digest>` checks a download against a previously trusted file fingerprint. without that option, the download's actual fingerprint is recorded. public files come from the official uci download link. a caller choosing `PUBLIC` is declaring the file's source; that label alone doesn't prove that an arbitrary file is public.

files are never silently overwritten. use a new path for a new sample or download.

## health checks and saved results

- `GET /health/live`: the app process is running.
- `GET /health/ready`: the database is reachable and its setup is current.
- `artifacts/phase1-docker-tests.xml`: detailed test results.
- `artifacts/phase1-docker-tests.json`: test totals and pass/fail status.
- `docs/validation/phase1_docker.json`: the saved phase 1 docker verification report.

setup changes use numbered database updates called migrations. the current version is `0004`. saved source and posted financial records can't be edited through the app. future changes add a new migration; restoring a trusted backup is the rollback option for retained history.

## phase 1.5 dashboard

`docker compose up --build --wait web` starts the app, file-import worker, and dashboard. open `http://127.0.0.1:8080`. the existing api remains on port 8000.

for frontend work outside docker, use node 24: `cd frontend`, `npm ci`, then `npm run dev`. vite forwards api requests to the local fastapi service. start the import worker in another project-root terminal with `uv run python -m traceledger.import_jobs`, using the same database settings and working directory as the api.

`npm run build` checks types and builds the frontend. `npm test` checks exact money formatting, and `npm run format:check` checks formatting. browser checks run with `docker compose --profile browser run --build --rm browser-checks` after starting the web service.

phase 1.5 result files are `artifacts/phase15-backend-tests.xml`, `artifacts/phase15-backend-tests.json`, `artifacts/phase15-browser-tests.xml`, and `artifacts/phase15-browser-tests.json`. screenshots and failure traces are also saved under `artifacts/`. the browser's temporary download directory is inside its container so chromium can finish downloads before copying them onto the windows mount.

## phase 2 financial services

set separate `POSTGRES_PASSWORD` and `ASSURANCE_PASSWORD` values in local `.env`. `docker compose up --build --wait web` starts postgres, migrations/login setup, api, import worker, financial worker, and web. `migrate` should exit `0`; five persistent services should be healthy. run `docker compose run --rm migrate` to rerun the idempotent setup.

for a native developer setup, run `uv run python -m traceledger.bootstrap` for migrations/login configuration and `uv run python -m traceledger.financial_worker` in a separate terminal, alongside the api and existing import worker. all use the same postgres environment. financial services require current migrations.

the old `scripts/check_phase1.py` command now runs all backend phases. use `docker compose --profile test run --build --rm checks`; output is `artifacts/phase2-backend-tests.xml` and `.json`. frontend type/build/money/format checks run in the frontend build. `docker compose --profile browser run --build --rm browser-checks` runs the complete real-browser suite and writes `artifacts/phase2-browser-tests.xml` and `.json`.

with the official source at `data/raw/online_retail_II.xlsx`, reproduce clean-database benchmarks using:

```powershell
docker compose --profile test run --build --rm `
  -v "${PWD}/data:/app/data" --entrypoint python checks `
  scripts/benchmark_phase2.py --million
```

the script performs one fixture warm-up, three independent fresh-database trials at 10k and 100k lines, and one optional million-line capacity trial. it drops only the uniquely named databases it creates and saves measured output in `artifacts/phase2-benchmarks.json`. it does not benchmark an existing target as a fresh migration.

open `/systems/target` for manual operations, `/systems/subledger` for receivables, `/systems/general-ledger` for journals/accounts, `/systems/migration` for runs, `/systems/integration` for events, and `/systems/lineage` for cross-system references. [database access](DATABASE_ACCESS.md) gives exact psql/dbeaver/pgadmin settings and independent sql examples. [validation](PHASE_2_VALIDATION.md) lists verified results and limits.
