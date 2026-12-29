# running and checking the code

## local docker setup

i use docker desktop with linux containers. the [readme](../README.md#how-i-start-it) contains the initial `.env` setup. both database passwords must be configured before compose starts.

```powershell
New-Item -ItemType Directory -Force data/raw, artifacts
docker compose config --quiet
docker compose up --build --wait web uat-worker
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health/ready
```

the expected schema is `0008`. six persistent services should be healthy and `migrate` should exit `0`. `docker compose down` keeps saved data. i do not delete the database volume as part of a normal restart.

on linux or macos, i use `mkdir -p data/raw artifacts` and set `LOCAL_UID=$(id -u)` and `LOCAL_GID=$(id -g)` in the shell before starting compose so containers can write to bind mounts.

## automated checks

```powershell
docker compose --profile test run --build --rm checks
docker compose --profile browser run --build --rm browser-checks
docker compose --profile uat-test run --build --rm uat-checks
```

the backend command checks the frozen lockfile, ruff lint/format, migrations, and tests in a uniquely named disposable database. it removes only that database. `scripts/check_phase1.py` retains its filename but runs the current backend suite. results are `artifacts/phase4-backend-tests.xml` and `.json`.

browser checks require the running app. they use actual uploads, browser forms, and database records; screenshots and traces are retained on failure. results are `artifacts/phase4-browser-tests.xml` and `.json`. live-worker checks are separately marked `uat_e2e` and write `artifacts/phase3-uat-runtime.xml`; they are excluded from the normal backend total.

for a focused control check:

```powershell
docker compose --profile test run --build --rm checks tests/test_final_assurance.py
```

## frontend development

i use node 24 from `frontend/`:

```powershell
npm ci
npm run dev
npm run typecheck
npm test
npm run format:check
npm run build
```

vite forwards api requests to the local fastapi service. the docker frontend build runs type, formatting, money-test, and production-build checks. typescript rejects unused local variables and parameters.

## python development

i use python 3.12 and uv 0.14.0 with `uv sync --frozen`. native processes use local postgres settings with host port `5433`. `python -m traceledger.bootstrap` applies migrations and configures the reader. the api, import worker, financial worker, and uat worker run separately; the docker uat image also supplies node, chromium, and the predefined browser runner.

for native backend tests, i supply an isolated `TEST_DATABASE_URL`, set `TRACELEDGER_REQUIRE_POSTGRES=1` and `ASSURANCE_PASSWORD`, and run `uv run pytest -ra`. optional local mode can skip database tests when the url is absent; those skips do not satisfy the required gate. credentials stay in the environment.

## data and evidence

i generate samples with `tools fixture`, fetch the attributed public workbook with `tools fetch-public`, and import through the dashboard's preview/confirmation flow. the explicit cli import uses `tools ingest <path> --origin SYNTHETIC --full`, or `--limit <count>` instead of `--full`. the limit selects original source rows before validation.

[database access](DATABASE_ACCESS.md), [control commands](../CONTROLS.md), and [evidence examples](EVIDENCE_REPORTS.md) cover independent verification. local raw files, uploads, screenshots, generated evidence, credentials, and test output are ignored by git. only selected synthetic report copies and small validation records are published.
