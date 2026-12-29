# traceledger

traceledger automates independent verification of enterprise financial system migrations and integrations, detecting data integrity failures and producing reproducible audit evidence.

i built traceledger to make one question easier to answer: **did the right records and amounts reach the right systems?** i can run a business test, compare the screens with the database, investigate a failure, and keep the evidence together.

i use public invoice data and clearly labeled synthetic samples. the erp, accounts receivable, and general ledger are practice systems i test. the assurance workflow is the main project. this is a local development application using public and synthetic data.

## why i built this

during my accounting internship at amazon, i worked on user acceptance testing for financial system integrations. one of the most time-consuming parts of the process was tracing transactions across interconnected systems and investigating discrepancies using sql.

i built traceledger to explore how that workflow could be automated while preserving the independent verification and supporting evidence needed for technology risk assurance.

rather than recreating amazon's internal systems, i developed a simulated financial environment using public and synthetic data.

## what i learned

- **financial data integrity:** balanced accounting entries do not necessarily mean that every transaction was processed correctly. an underlying integration event can contain an incorrect amount even when the subledger and general ledger reconcile.
- **control effectiveness:** passing tests alone does not demonstrate that a control works. deliberately introducing known discrepancies helped me understand how to evaluate whether a control detects the failures it was designed to identify.
- **transaction traceability:** preserving source identifiers, integration event references, and financial document relationships makes cross-system investigations more efficient.
- **audit evidence:** automated testing is more valuable when its results are reproducible, independently verifiable, and supported by documented exceptions.
- **engineering trade-offs:** i initially focused on building a comprehensive simulation, but learned that narrowing the scope around the actual business problem creates a more useful and understandable product.

## how it works

```mermaid
flowchart LR
    data[source files] --> load[import and migrate]
    load --> systems[practice financial systems]
    systems --> verify[independent read-only checks]
    verify --> evidence[results and evidence]
    evidence --> investigate[investigate and retest]
```

i follow the same workflow throughout the app:

1. **define:** write a requirement and link it to a test case with a clear expected result.
2. **execute:** let playwright perform predefined actions in the actual erp screens.
3. **validate:** read the database through a separate read-only login and compare expected and actual values.
4. **investigate:** follow the affected transaction through the source, erp, customer ledger, and general ledger.
5. **document:** keep the failed steps, sql observations, screenshots, and linked defect.
6. **retest:** run a linked test and keep both the original failure and the new result.

uat means user acceptance testing: checking that a business process does what it is supposed to do. ar, or accounts receivable, tracks what customers owe. gl, or general ledger, holds the accounting entries.

## the two evidence reports

i've included the actual exported files for [the pass report](docs/evidence/pass/summary.json) and [the fail report](docs/evidence/fail/summary.json). these are two different synthetic datasets, so their record counts and invoice totals are different.

| recorded result | pass report | fail demonstration |
|---|---:|---:|
| source rows | 4 | 10 |
| accepted rows | 2 | 5 |
| rows set aside for review | 2 | 5 |
| excluded rows | 0 | 0 |
| migrated invoice lines | 2 | 5 |
| whole invoices | 1 | 4 |
| expected invoice total | GBP 21.01 | GBP 10,004.78 |
| completeness check | pass | pass |
| duplicate check | pass | pass |
| money and accounting check | pass | **fail** |
| review-record traceability check | pass | pass |
| changed event amounts | 0 | **1** |
| event amount difference | GBP 0.00 | **GBP 1.00** |
| ar-to-gl balance difference | GBP 0.00 | GBP 0.00 |
| overall result | **pass** | **fail** |

the pass report shows that all four controls passed for its selected migration. every source row is accounted for, the accepted lines reached the target, there are no unexpected duplicate postings, and the financial checks agree. rows set aside for review still count: they retain their original references and reasons.

for the fail demonstration, i first verified a clean sample in a disposable database. i then increased one already-processed invoice event amount by exactly one pound. the independent reader detected the changed event and returned `ITGC-03 = FAIL`. the already-posted ar and gl balances still agreed; the failure is the corrupted event amount, **not a difference between those ledgers**. the other three controls stayed passing.

that fail is the intended outcome of the demonstration: the control caught the known discrepancy. it is separate from a failed automated regression test. the disposable database was removed, and existing migrated records were untouched. [the report guide](docs/EVIDENCE_REPORTS.md) explains the files, run ids, command, checksums, and limits.

## what i can do in the app

| area | what i use it for | dashboard route |
|---|---|---|
| source data | upload, map columns, search records, inspect review reasons and original files | `/datasets`, `/transactions`, `/validation`, `/quarantine`, `/provenance` |
| system health | check database connectivity and worker state | `/overview` |
| historical records | inspect original invoice history without editing it | `/systems/legacy` |
| target erp | create a practice order, approve it, fulfill it, issue an invoice, record payments and credits | `/systems/target` |
| customer ledger | inspect outstanding invoices, payments, balances, aging, and transaction history | `/systems/subledger` |
| general ledger | inspect journals, accounts, debit/credit totals, and the trial balance | `/systems/general-ledger` |
| migration | select a saved dataset and inspect the actual migration stages and reconciliation | `/systems/migration` |
| integration | inspect posting events, failures, processing history, and eligible retries | `/systems/integration` |
| transaction links | follow related source, erp, ar, and gl records | `/systems/lineage` |
| requirements and cases | save requirements and define linked tests | `/uat/requirements`, `/uat/cases` |
| test history and investigation | inspect steps and evidence, trace failures, review defects, and retest | `/uat/executions` |

all displayed business results come from the backend and database. detail and edit actions open in a window over the current page. i can close it with escape or the close button.

## how i start it

i use docker desktop with linux containers. in a new checkout, i create my local settings once:

```powershell
Copy-Item .env.example .env
New-Item -ItemType Directory -Force data/raw, artifacts
```

i set separate `POSTGRES_PASSWORD` and `ASSURANCE_PASSWORD` values in `.env`. if that file is already configured, i keep it. passwords stay out of git.

```powershell
docker compose up --build --wait web uat-worker
docker compose ps
```

i open **[the dashboard](http://127.0.0.1:8080)**. the api is at `http://127.0.0.1:8000`; `/health/ready` confirms database connectivity and schema `0008`. the database, api, web, import worker, financial worker, and uat worker should be healthy. the migration service finishes with exit code `0`.

i open [customer balances](http://127.0.0.1:8080/systems/subledger) or [accounting entries](http://127.0.0.1:8080/systems/general-ledger) directly from the navigation. independent database access uses `traceledger_reader` at `127.0.0.1:5433`. [connection instructions](docs/DATABASE_ACCESS.md) cover psql, dbeaver, and pgadmin.

`docker compose down` stops the services and keeps the database volume.

## how i import data

i select **import dataset**, choose a csv or xlsx file, declare its source, and preview it. i check the first ten records and map the columns before selecting **confirm import**. uploading alone does not start ingestion.

| field | mapping needed |
|---|---|
| invoice id, product code, quantity, unit price, transaction date | required |
| customer id, description, country | optional |

recognizable names match automatically. i can change them with dropdowns and ignore extra columns. the saved mapping becomes part of the dataset's identity and history. the worker checks every selected row, saves valid records, and keeps invalid records with their reasons. original files and raw values remain intact.

for the small csv example, i use [synthetic-mapped.csv](frontend/e2e/fixtures/synthetic-mapped.csv), map unit price to `amount_each`, and optionally map description to `notes`. its four rows produce two accepted lines, two review records, and one GBP 21.01 invoice after migration.

for the deterministic xlsx sample:

```powershell
docker compose run --rm tools fixture data/raw/synthetic.xlsx --seed 42
```

i upload it as synthetic data. it contains ten source rows: five accepted and five for review. i choose a new filename if the sample already exists.

for public history, i use [online retail ii](https://doi.org/10.24432/C5CG6D), shared by daqing chen through the uci machine learning repository under [cc by 4.0](https://creativecommons.org/licenses/by/4.0/):

```powershell
docker compose run --rm tools fetch-public data/raw/online_retail_II.xlsx
```

i count invoice lines separately from whole invoices. historical migration groups eligible lines and creates invoices directly; generated due dates and accounting metadata are labeled simulated. [data handling](docs/DATA_PROVENANCE.md) explains identities, validation, supported values, and file limits.

## how i run and investigate a test

i open **uat test cases**, inspect `UAT-001` through `UAT-008`, and select **execute test case**. the scenarios cover order creation, invoice posting, partial payment, full payment, a credit memo, invalid order rejection, closed-period rejection, and ar/gl reconciliation.

each execution gets fresh `SIMULATED UAT` records and a reserved accounting month. it uses the actual browser forms and predefined read-only sql queries. expected values are stated independently, including a GBP 500 invoice, GBP 200 partial payment, GBP 500 full payment, and GBP 50 credit.

in **uat execution history**, i inspect the ordered browser and database steps, current status, duration, expected and actual values, transaction ids, sql evidence, and failed-browser screenshots. failed tests can be investigated from the same view. deterministic checks identify the earliest observable discrepancy and show the evidence behind the suspected location. insufficient evidence remains unknown.

i can open the linked risk-classified defect, mark it ready for retest, and start a linked execution. resolution requires a successful retest and passing investigation checks. the original failure and retest history remain saved. [the workflow guide](docs/IMPLEMENTATION_PLAN.md) describes the working process.

## how i export independent evidence

i choose a completed migration run id from the migration page:

```powershell
$migrationRun = "<completed-migration-run-uuid>"
psql -h 127.0.0.1 -p 5433 -U traceledger_reader -d traceledger -W -v "run_id=$migrationRun" -f checks/verify_run.sql
docker compose --profile tools run --build --rm --no-deps --entrypoint python tools -m traceledger.evidence_export $migrationRun --output evidence
```

the sql reads underlying records as `traceledger_reader`; it does not accept the app's saved reconciliation totals as proof. the exporter uses the same sql and writes three files under `evidence/<run_id>_<utc_timestamp>/`:

- `summary.json`: scope, counts, amounts, checks, and overall result.
- `exceptions.csv`: quarantined source rows with original references and review reasons; the header remains when there are none. failed-control details are in `summary.json`.
- `manifest.txt`: sha-256 checksums of the finalized summary and csv.

exit `0` means pass, `1` means a completed fail report, and `2` means an execution or export error. incomplete or invalid verification cannot become passing evidence. [the control guide](CONTROLS.md) contains the exact rules and checksum commands.

## how i check the project

```powershell
docker compose --profile test run --build --rm checks
docker compose --profile browser run --build --rm browser-checks
docker compose --profile uat-test run --build --rm uat-checks
```

the backend checks use a temporary database. dashboard and uat-worker checks use isolated synthetic records in the running simulator. the frontend build also checks types, formatting, and exact money display.

the recorded assurance validation passed **200 backend tests, 18 chromium dashboard tests, and 3 money-formatting tests**, with no failures, errors, or skips in those runs. ten live-worker cases are a separate group and are not included in the 200; their earlier successful run is recorded separately. the final-control group contains fourteen tests, including deliberately wrong data that must produce failed controls. [current verification](docs/PROGRESS.md) and [the test catalog](docs/TEST_CATALOG.md) explain the evidence and what ran.

## project notes

- [pass and fail reports explained](docs/EVIDENCE_REPORTS.md)
- [current results and acceptance checks](docs/PROGRESS.md)
- [architecture and database relationships](docs/ARCHITECTURE.md)
- [assurance and financial-system boundaries](docs/ASSURANCE_BOUNDARIES.md)
- [technical choices](docs/DECISIONS.md)
- [development and test commands](docs/DEVELOPMENT.md)
- [accounting rules](docs/FINANCIAL_MODEL.md)
- [migration stages](docs/MIGRATION_PIPELINE.md)
- [financial event processing](docs/INTEGRATION_PIPELINE.md)
- [measured migration performance](docs/BENCHMARKS.md)
- [operating limits](docs/DEFECTS.md)

i keep financial values exact using decimal arithmetic and postgresql numeric values. the evidence records an observation of a selected migration and its related transactions. file checksums detect changes against a trusted manifest; they do not make evidence tamper-proof or replace an audit opinion. the app is intended for local practice use.
