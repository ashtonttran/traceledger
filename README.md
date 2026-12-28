# TraceLedger

An independent portfolio simulation of order-to-cash migration, automated UAT and
audit assurance. Uses public invoice-line data and clearly labeled synthetic fixtures.
It has no employer data, production ERP connections or real payment processing.

**Phase 1 is implemented.** The Docker startup gate is pending because Docker is not
installed on the implementation host. Phase 2 has not started and requires owner approval.
See the [phase plan](docs/IMPLEMENTATION_PLAN.md), [acceptance status](docs/PROGRESS.md)
and [limitations](docs/DEFECTS.md). There is no product dashboard yet.

## Start with Docker Compose

Requires Docker Engine/Desktop with Compose v2. Copy `.env.example` to `.env` and replace
the password placeholder with a local development password. Never commit `.env`.
The database is internal to Compose; only the API is published, on loopback.

```powershell
Copy-Item .env.example .env
# Edit .env before continuing.
New-Item -ItemType Directory -Force data/raw, artifacts
docker compose config --quiet
docker compose up --build --wait api
Invoke-RestMethod http://127.0.0.1:8000/health/ready
docker compose run --rm tools fixture data/raw/SYNTHETIC.xlsx --seed 42
docker compose run --rm tools ingest data/raw/SYNTHETIC.xlsx --origin SYNTHETIC --full
```

Linux/macOS shell equivalents: `cp .env.example .env`, `mkdir -p data/raw artifacts`,
`export LOCAL_UID=$(id -u) LOCAL_GID=$(id -g)` before running Compose data tasks, and use
`curl --fail http://127.0.0.1:8000/health/ready`. UID/GID match bind-mount ownership;
the application image itself runs as an unprivileged user. Windows defaults normally
work with Docker Desktop mounts.

The migration service must finish successfully before the API or tools start. Expected
fixture outcome: **10 raw lines = 5 accepted + 5 quarantined + 0 excluded**, representing
4 distinct accepted invoice numbers. A duplicate import returns the existing manifest.
Fixtures and downloads refuse to overwrite existing paths: use a new filename for a
different seed. `docker compose down` stops containers while retaining PostgreSQL volume.

## Public dataset task

Attribution: Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository.
[DOI](https://doi.org/10.24432/C5CG6D),
[official dataset page](https://archive.ics.uci.edu/dataset/502/online+retail+ii),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
UCI describes 1,067,371 invoice lines and cancellation identifiers beginning with C.
One million source lines does not mean one million orders or journals.

```powershell
docker compose run --rm tools fetch-public data/raw/online_retail_II.xlsx
docker compose run --rm tools ingest data/raw/online_retail_II.xlsx --origin PUBLIC --limit 10000
# Later benchmark cohort; selects exactly one million RAW lines before validation:
docker compose run --rm tools ingest data/raw/online_retail_II.xlsx --origin PUBLIC --limit 1000000
# Alternative: --full for every source line. Never combine --full and --limit.
```

`fetch-public --expected-sha256 <digest>` pins a previously trusted workbook. Without
that option, the task records the actual digest rather than promising an upstream hash
that UCI has not supplied. Only the official UCI ZIP is fetched. Downloads/raw archives
are gitignored, content-addressed raw copies are retained, and every import declares its
origin. `PUBLIC` is a caller's declaration that this is the official UCI workbook, not
automatic verification that an arbitrary XLSX is public. Labeled generated fixtures
cannot be imported as PUBLIC.

**Transformation notice:** values are parsed into GBP Decimal fields; line totals round
half-up to pence. Raw workbook values and physical row lineage remain available. Repeated
lines are preserved. Missing customers are UNKNOWN. Ambiguous cancellations, negative
quantities and invalid/unsupported values are quarantined without inventing orders or
credits. No fulfillment, receipt, approval or GL history is inferred. See the full
[data policy](docs/DATA_PROVENANCE.md).

## Python development and tests

Python 3.12 and uv **0.14.0** are used by the lock/image/CI. A native PostgreSQL 17
installation can substitute for Docker for local backend tests.

```powershell
python -m pip install uv==0.14.0
uv sync --frozen
# Set standard libpq variables locally: PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE.
# Or use DATABASE_URL=postgresql+psycopg://... with properly URL-escaped credentials.
uv run alembic upgrade head
uv run uvicorn traceledger.api:app --host 127.0.0.1 --port 8000
```

Developer tasks are also available through `uv run traceledger`. Never use a production
database. For integration tests, create a **separate empty test database** first, then:

```powershell
$env:TEST_DATABASE_URL='postgresql+psycopg://user:escaped-password@localhost:5432/traceledger_test'
$env:TRACELEDGER_REQUIRE_POSTGRES='1'
uv run ruff check .
uv run ruff format --check .
uv run pytest -ra
```

Tests apply migrations to that database and leave immutable fixture snapshots. They do
not delete existing records; prefer a disposable test database. Repeated runs are safe
because imports are idempotent. An unset test URL skips integration tests unless
`TRACELEDGER_REQUIRE_POSTGRES=1`, which makes it fail. To run only offline unit tests:
`uv run pytest -m "not integration"`. The small suite never downloads the public dataset.

`GET /health/live` checks process liveness. `GET /health/ready` verifies PostgreSQL and
the current Alembic revision. No business, UAT, or dashboard endpoints are stubbed.
Public dataset fetching is a developer fixture task until dashboard upload in Phase 3.

## Project documentation

- [Implementation plan and approval boundaries](docs/IMPLEMENTATION_PLAN.md)
- [Progress and acceptance criteria](docs/PROGRESS.md)
- [Architecture and ERD](docs/ARCHITECTURE.md)
- [Decisions](docs/DECISIONS.md)
- [Test catalog and requirement links](docs/TEST_CATALOG.md)
- [Data provenance and mapping policy](docs/DATA_PROVENANCE.md)
- [Benchmarks and observed smoke results](docs/BENCHMARKS.md)
- [Defects and limitations](docs/DEFECTS.md)

The source specification remains authoritative. This project does not certify financial
or regulatory compliance. Performance/detection claims will require Phase 6 measurements.
