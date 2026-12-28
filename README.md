# traceledger

i'm building traceledger to check that sales records still match when they move from one system to another.

i started with the data: keeping the original files, checking each row, and making sure nothing quietly disappears. i've now added a working sales and accounting simulator, so i can follow records from their source into customer balances and the general ledger.

i use public invoice data and clearly labeled made-up samples. this is my independent practice project, with no employer data or live financial systems.

## what i've built

i can:

- check the app, database, and import worker from a live system-health view.
- upload a workbook and follow its real import progress.
- see completed and failed imports, with saved reasons when something goes wrong.
- search invoice lines, filter their status, and move through pages of results.
- review validation totals and inspect the original values behind a problem row.
- follow a row back to its source file, worksheet, and row number.
- inspect file fingerprints, source details, and licenses, and download the saved manifest.
- inspect historical invoices and move eligible records into a separate practice erp.
- create an order, change its draft lines, approve it, record fulfillment, and issue an invoice.
- record cash, apply it to invoices, issue credits, and reverse posted transactions while keeping the original history.
- inspect customer balances, aging, accounting entries, account mappings, and trial balances.
- follow migration stages, integration failures, retries, and links between systems.
- check the same records independently through a separate read-only database login.

i keep the money values exact, the original files intact, and the dashboard tied to the actual database. i label generated due dates, accounting metadata, and new business activity as simulated. i don't invent historical payments or deliveries from the public invoice data.

i treat the financial simulator as the system i'm testing. i'm keeping the future reusable testing engine separate, with configurable connections, business steps, checks, record links, and evidence. [my architecture notes](docs/ASSURANCE_BOUNDARIES.md) explain that boundary without claiming those later features are already built.

## how i run it

i use docker desktop for the app, frontend, worker, and database. i keep my local database settings in `.env`.

```powershell
# i only copy the example when i'm setting up a new workspace
Copy-Item .env.example .env
# i set separate POSTGRES_PASSWORD and ASSURANCE_PASSWORD values in .env
New-Item -ItemType Directory -Force data/raw, artifacts
docker compose up --build --wait web
```

if my `.env` is already configured, i skip the copy step. i keep that file out of git.

i open **[the dashboard](http://127.0.0.1:8080)**. the first build downloads the tools it needs; later starts reuse the built images. my existing phase 1 snapshots appear in the dataset library.

i open [accounts receivable](http://127.0.0.1:8080/systems/subledger) to see what customers owe, and [the general ledger](http://127.0.0.1:8080/systems/general-ledger) to inspect the accounting entries. i use [the target erp](http://127.0.0.1:8080/systems/target) for practice transactions and [migration](http://127.0.0.1:8080/systems/migration) to move a selected dataset. i can also inspect [legacy records](http://127.0.0.1:8080/systems/legacy), [integration events](http://127.0.0.1:8080/systems/integration), and [transaction links](http://127.0.0.1:8080/systems/lineage).

i use the separate `traceledger_reader` login on `127.0.0.1:5433` for independent sql checks. [database connection instructions and example queries](docs/DATABASE_ACCESS.md) cover psql, dbeaver, and pgadmin.

## how i bring in data

i use **import dataset** in the dashboard, choose an `.xlsx` file, declare its source, and select the whole workbook or the first number of original rows. i can close the panel and return to its saved progress in the import history.

for a small practice file, i generate one first:

```powershell
docker compose run --rm tools fixture data/raw/synthetic.xlsx --seed 42
```

i then select that file in the dashboard as synthetic data. the sample has **10 original rows: 5 accepted, 5 set aside for review, and 0 excluded**. i use a new filename if that sample file already exists.

for public data, i use [online retail ii](https://archive.ics.uci.edu/dataset/502/online+retail+ii), shared by daqing chen through the uci machine learning repository in 2012 under [cc by 4.0](https://creativecommons.org/licenses/by/4.0/). [dataset citation](https://doi.org/10.24432/C5CG6D).

```powershell
docker compose run --rm tools fetch-public data/raw/online_retail_II.xlsx
```

i choose that workbook in the dashboard as public data. my verified first-10,000-row check accepted **9,797 rows** and set aside **203 for review**, with no exclusions.

i count invoice lines separately from whole invoices or orders. i keep repeated source lines, mark missing customers as unknown, and set unclear returns aside rather than inventing a matching sale or credit. i don't infer payments or deliveries from that source file.

## how i check it

i run the backend checks in a temporary database:

```powershell
docker compose --profile test run --build --rm checks
```

i run the browser tests against the working app and database:

```powershell
docker compose --profile browser run --build --rm browser-checks
```

i keep the measured test results in [my progress notes](docs/PROGRESS.md). the frontend build also checks types and tests exact money formatting. the browser suite uses real uploads and saved database records, including failure and retry paths.

i've verified 138 backend tests, 3 money-formatting tests, and 11 browser tests. my million-line migration check accounted for every source row and finished with no unexplained financial differences or duplicate postings. [my measured results](docs/BENCHMARKS.md) include the actual counts, times, computer details, and limits.

i stop the local services with `docker compose down`. that keeps the saved database for the next start.

## my project notes

- [what passed](docs/PROGRESS.md)
- [my build plan](docs/IMPLEMENTATION_PLAN.md)
- [how the parts fit together](docs/ARCHITECTURE.md)
- [how i separate the financial simulator from the future testing engine](docs/ASSURANCE_BOUNDARIES.md)
- [why i made these choices](docs/DECISIONS.md)
- [how i handle the data](docs/DATA_PROVENANCE.md)
- [what my tests cover](docs/TEST_CATALOG.md)
- [what i've measured](docs/BENCHMARKS.md)
- [known issues and limits](docs/DEFECTS.md)
- [other setup options](docs/DEVELOPMENT.md)
- [full project requirements](TraceLedger_Project_Specification.md)
- [my accounting rules](docs/FINANCIAL_MODEL.md)
- [how migration works](docs/MIGRATION_PIPELINE.md)
- [how financial events move](docs/INTEGRATION_PIPELINE.md)
- [my phase 2 validation results](docs/PHASE_2_VALIDATION.md)

i keep the measured migration results separate from the later full-project validation. i don't present this project as an audit opinion or proof of accounting compliance.
