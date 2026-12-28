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

setup changes use numbered database updates called migrations. the current version is `0001`. saved source records can't be edited through the app. future changes add a new migration; restoring a trusted backup is the rollback option for this first version.
