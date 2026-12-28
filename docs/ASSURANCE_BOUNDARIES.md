# financial systems and the future assurance engine

traceledger has two different responsibilities. the financial simulator provides working systems to test. the future assurance engine will test configured systems and keep evidence. the simulator is not the core testing framework.

this document defines the boundary for future phases. it does not add an adapter runtime, process-definition parser, generic assertion engine, evidence service, or business-test orchestrator in phase 2.

## what exists now

| area | implemented responsibility | boundary |
|---|---|---|
| `finance.py` | simulated order-to-cash operations, exact money, states, allocation and reversal rules | financial domain logic; not reusable test-engine logic |
| `finance_api.py` | business operations and financial read models | the simulator's public http boundary |
| `financial_worker.py` | the simulator's erp-to-ar and ar-to-gl integration | part of the systems under test; not an assurance execution worker |
| `migration.py` | historical order-to-cash migration and domain reconciliation | domain pipeline with domain-specific source and financial checks |
| `gl.account_mapping`, `gl.accounting_period`, `ar.aging_bucket` | accounting configuration | belongs to the financial domain |
| `legacy`, `staging`, `erp`, `ar`, `gl`, `integration` | source and simulated-system state | inspect through configured interfaces; never assume these schemas exist in every tested system |
| `assurance.reconciliation` | this migration's saved integrity summary | domain output linked to an o2c migration run; not the future engine's universal test-run model |
| phase 2 pytest/playwright suites | regression checks for the simulator itself | ordinary product tests, not an early implementation of the future reusable engine |

the shared fastapi app, database, react shell, and docker environment are deployment composition. sharing a process or server does not require sharing domain rules. public simulator endpoints, read-only sql, correlation/source keys, and durable event history provide the observation surfaces that phase 3 can independently test.

## intended dependency direction

```mermaid
flowchart TB
    config[configured systems and business process definitions] --> core[future reusable assurance orchestration]
    assertions[generic assertions and independent expectations] --> core
    core --> ports[adapter capabilities]
    ports --> browser[browser adapter]
    ports --> http[http adapter]
    ports --> sql[read-only sql adapter]
    browser --> sut[configured systems under test]
    http --> sut
    sql --> sut
    sut --> o2c[example: simulated erp, ar and gl]
    sut --> other[future supported systems]
    observations[adapter observations] --> lineage[generic entity lineage]
    observations --> evidence[evidence and result collection]
    packs[domain scenario and assertion packs] --> config
    packs --> assertions
```

the future core depends on adapter contracts and neutral result types. it must not import the simulator's posting functions, models, account codes, table names, lifecycle enums, or reconciliation implementation. adapters point outward to systems under test. domain packs configure the engine; the engine does not import a hardcoded financial pack.

the financial simulator must also remain usable without the future assurance engine. starting an order, importing a dataset, and posting an invoice must not require an assurance test run. an assurance run observes and exercises that environment through its configured boundaries.

## future integration boundaries

| boundary | generic responsibility | configured or domain-specific information |
|---|---|---|
| system adapters | discover supported capabilities; connect; perform permitted actions; read observations; normalize transport errors | system identity, browser/http/database endpoints, credential references, timeouts, supported entity mappings |
| business process definitions | identify participants and permitted actions; order steps and preconditions; bind independent expected outcomes | a sales flow's order/fulfillment/payment steps, or a different business process's own vocabulary |
| assertions | compare typed expected and observed values; test equality, population inclusion, uniqueness, relationships, and aggregate differences | expected accounts, document states, posting rules, sql templates, rounding, and business eligibility |
| entity lineage | represent namespaced entities and typed causal/source relationships, including missing links | source/target entity names, mapping rules, allowed relationships, and run scope |
| evidence collection | retain observation/result metadata, safe excerpts, screenshots, timestamps, artifact hashes, and provenance | which fields are sensitive, evidence retention rules, domain descriptions, and approved query/action templates |

an adapter should report unsupported capabilities explicitly. an unavailable browser, unsupported query, or missing entity mapping becomes an error or blocked result, not an invented pass. retries must respect the tested system's idempotency and side-effect rules. a generic adapter must not secretly repair financial records to make a check pass.

process definitions and curated assertion/query templates will be validated and versioned. they will not permit arbitrary executable code, unrestricted browser scripts, or unbounded user sql. endpoint and credential selection belongs to environment configuration; credentials do not belong in process definitions, screenshots, or evidence payloads.

## where accounting rules belong

the rules in [the financial model](FINANCIAL_MODEL.md) remain in the simulated systems and their versioned accounting configuration. future o2c scenario packs may describe independently expected debit/credit mappings, decimal rounding, receipt allocation limits, and balances. they must not call the same posting implementation to derive the expected answer.

for example, a future generic aggregate assertion can compare two configured decimal totals. an o2c pack supplies the queries and states that posted customer obligations must equal the `1100` control-account balance. the generic comparison engine does not know what accounts receivable or account `1100` means. likewise, the engine can compare an observed state with an expected string without embedding the simulator's order lifecycle.

generic assertions alone do not prove accounting correctness. a domain pack must also supply the right independent expectations, population scope, account mappings, and period semantics. balanced but incorrectly classified entries must remain detectable through those independent checks.

## lineage and evidence independence

future entity references should include a system/environment namespace, entity type, external identifier, and applicable dataset/process/run scope. relationships should be explicit edges with their own type and provenance. do not assume one source row produces one invoice, one receipt pays one invoice, one journal has two lines, or every business process follows the same linear stages.

phase 2's actual foreign keys, allocations, event causation, source references, and reversals supply one domain's lineage observations. a future adapter maps those observations into neutral references; the core must not join `erp.invoice` or `ar.entry` directly. domain-specific drilldowns can remain domain-specific alongside a reusable lineage view.

evidence must identify the environment, adapter/configuration versions, inputs, expected and actual values, execution outcome, and artifact fingerprints. passed, failed, skipped, blocked, and errored outcomes remain distinct. unavailable observations and partial lineage cannot become successful evidence.

## implementation timing

- phase 2: implement and validate the financial environment, preserve its observation surfaces, and document this separation.
- phase 3: introduce the first reusable adapter contracts, validated process/scenario definitions, generic assertion execution, and evidence collection against the simulator's browser and read-only sql boundaries.
- phase 4 and later: extend generic lineage and investigation capabilities, with financial domain packs kept separate from the reusable engine.

no future package layout or interface is claimed to exist merely because it is described here. when the engine is implemented, its tests should include a minimal non-financial adapter fixture to demonstrate that the core can run without importing or starting the erp/ar/gl simulator. that is a future acceptance check, not a fabricated phase 2 result.
