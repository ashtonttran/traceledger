# assurance and financial-system boundaries

i use the financial simulator as a system under test. the testing workflow controls execution and evidence; accounting rules belong to the financial modules and their configuration.

| responsibility | implementation | boundary |
|---|---|---|
| business operations and accounting | `finance.py`, `financial_worker.py`, `migration.py`, `finance_api.py` | simulated financial environment |
| case definition and result comparison | `uat_models.py` | validated actions, inputs, expectations, and generic comparison |
| case and execution storage | `uat_store.py` | immutable revisions, queued snapshots, evidence, and leases |
| ordered execution | `uat_worker.py` | calls adapters and persists outcomes |
| browser and read-only observations | `uat_adapters.py` | bounded transport and queries |
| financial test configuration | `uat_o2c.py`, seeded case catalog, `frontend/uat/runner.mjs` | simulator-specific actions, query templates, fixtures, and literal accounting expectations |
| investigation lifecycle | `investigation.py`, `investigation_api.py` | findings, occurrences, risk classification, and retest verification |
| financial investigation | `investigation_o2c.py` | source-to-ledger lineage and deterministic financial checks |
| independent cohort controls | `checks/verify_run.sql`, `evidence_export.py` | reads underlying tables with separately defined expectations |

sharing fastapi, postgresql, and the dashboard keeps deployment simple. it does not make a journal-posting function an assertion. the minimum runner is configured for this simulator; its sql templates and browser actions are domain-specific. it is not presented as a universal connector framework.

## independent expectations

i define expected results separately from the operation under test. for example, the test catalog states that a GBP 500 invoice debits ar and credits revenue by GBP 500. the browser and reader observe the actual result; they do not ask the posting code to produce the expected answer.

the four exported controls also have their own fixed account expectations. they read source, staged, target, ar, gl, and event records rather than treating saved application reconciliation totals as proof.

## lineage and evidence

entity ids, source row ids, correlation ids, event causation, allocations, and journal references preserve links across systems. source rows can share an invoice; one receipt can fund several invoices; journals contain several lines. investigations preserve captured sql, parameters, observed rows, expected values, and existing screenshots.

the reader identity observes financial records; an application connection stores execution and finding results. browser subprocesses do not receive database passwords. financial operations remain usable independently of a test execution.
