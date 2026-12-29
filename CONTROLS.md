# independent verification controls

these four illustrative SOX-relevant IT application and data integrity controls retain the `ITGC-01` through `ITGC-04` identifiers for continuity. they do **not** constitute a comprehensive ITGC framework. passing automated checks does not establish formal SOX compliance or replace independent audit judgment.

| control | objective | technology risk addressed | independent verification methodology | exact implementation | evidence artifact | known limitations |
|---|---|---|---|---|---|---|
| ITGC-01 | completeness | lost, unclassified, or unlinked migration records | count actual source and run-specific staging records; reconcile mutually exclusive dispositions; match accepted source identifiers to target lines and recorded target document references; detect unexpected targets | [verify_run.sql](checks/verify_run.sql): `source`, `staged`, `eligible`, `target`, `population`, and `results` | `summary.json` → `controls[ITGC-01]`, source/target counts, expected/actual count and discrepancy | uses the completed migration run's selected snapshot and final staging eligibility, not the original unfiltered public workbook; does not independently reparse source bytes |
| ITGC-02 | processing uniqueness | duplicate target documents or financial effects | group target lines by snapshot/source-row key, invoices by source invoice key, AR effects by source document/type, and journals by AR entry; count excess records, not legitimate journal lines | [verify_run.sql](checks/verify_run.sql): `duplicates` and `results` | `summary.json` → `duplicate_posting_count`, stage-specific duplicate counts and ITGC-02 result | tests the implemented model's business keys; intentionally distinct documents cannot be declared duplicates merely because their amounts match |
| ITGC-03 | financial accuracy and integrity | wrong amounts, missing postings, wrong account classification, or ledger imbalance | independently calculate eligible normalized-source line amounts using exact NUMERIC; compare source/target lines and headers, ERP document effects/AR entries, AR/GL control account, each posted journal, independent account pairs, event amounts and missing/offsetting effects; include credits, allocations, receipts and compensating reversals | [verify_run.sql](checks/verify_run.sql): `base_effects`, `reversal_events`, `effects`, `mapping`, journal line CTEs, `financial`, and `results` | `summary.json` → `financial_reconciliation` and ITGC-03 result | GBP illustrative model only; no tax, FX, COGS or inventory assertion; normalized source values are the source amount basis; current scoped financial state may change after capture |
| ITGC-04 | exception traceability | exceptions that cannot be investigated or reproduced | check each quarantined staging record for a nonempty reason-code array, source dataset/file identity, source-row reference, and worksheet for XLSX; CSV requires no worksheet identifier | [verify_run.sql](checks/verify_run.sql): `exception_lineage` and `results` | `exceptions.csv`; `summary.json` → `incomplete_exception_lineage_count` and ITGC-04 result | checks reference/reason completeness, not the correctness of an investigator's conclusion or the appropriateness of a business exception |

## scope and safeguards

- the input is one **completed migration run UUID**, not a dataset id or UAT execution id. queries are scoped to its snapshot, staged source keys, target documents and related financial effects. repeated migrations of the same immutable snapshot reuse the same source-linked documents.
- source counts come from `public.source_row`; accepted/quarantined/excluded counts come from `staging.record` for the selected run, after migration validation. source money is calculated as `round(normalized_line.quantity * normalized_line.unit_price, 2)` and cross-checked against the stored normalized amount. no application reconciliation summaries or cached run totals supply control results.
- gross source-to-target verification remains separate from net receivable verification. credits and allocations reduce obligations; cash receipt postings affect unapplied cash; reversals compensate the original document effect. related shared receipts contribute only the scoped effects: another invoice's allocation is not silently added to this run's receivables. these are transaction-cohort controls, not a claim to reproduce the entire customer's or receipt's lifetime balance.
- the independent expected accounts are cash `1000`, AR `1100`, unapplied cash `2100`, revenue `4000`, and returns `4100`. `mapping` in the SQL is the reviewed expectation, not a read of the posting implementation's mapping table. changing this illustrative accounting model requires reviewing these expectations.
- nonexistent, unsuccessful, unfinished/unsealed, empty, or zero-eligible runs produce `ERROR`, never a vacuous pass. all eight existing migration stages must have completed successfully. pending scoped financial events also produce `ERROR`; failed events or mismatched/missing effects produce `FAIL`.
- the script is SELECT-only and checks the reader identity, read-only session and relevant write privileges. the exporter uses a read-only repeatable-read transaction and the same SQL file, adapting only psql's input placeholder to a safely bound driver parameter. it does not import posting functions or maintain another set of calculations.
- the source hash is the original ingestion-retained file fingerprint. this database-only verifier does not independently reread archived source bytes or invent missing metadata. the summary records the verification SQL file's actual byte checksum and the database observation time.

## execution

with the existing database running, use a PostgreSQL client on the host:

```powershell
$migrationRun = "<completed-migration-run-uuid>"
psql -h 127.0.0.1 -p 5433 -U traceledger_reader -d traceledger -W -v "run_id=$migrationRun" -f checks/verify_run.sql
```

`-W` prompts for the separate reader password. the database name can be changed to the workspace's configured `POSTGRES_DB`. the existing compose database service is `db`; its internal port is `5432`, and its published host port is `127.0.0.1:5433`. credentials stay in `.env`/the process environment, not the SQL or evidence files.

export the same controls and exceptions through the existing tools image:

```powershell
docker compose --profile tools run --build --rm --no-deps --entrypoint python tools -m traceledger.evidence_export $migrationRun --output evidence
```

this reads the configured `ASSURANCE_PASSWORD`, connects as `traceledger_reader`, and writes exactly `summary.json`, `exceptions.csv`, and `manifest.txt` under `evidence/<run_id>_<utc_timestamp>/`. exit `0` means all four controls passed; `1` means a completed FAIL evidence pack was produced; `2` means an input/connection/execution/export error prevented a valid completed pack. SQL `ERROR` rows are explicit execution failures; psql's `ON_ERROR_STOP` also stops on SQL syntax, permission, or connection errors. automation should inspect control statuses rather than equate a successfully executed SELECT with a passing control.

## verifying evidence checksums

`manifest.txt` is written after the JSON and CSV bytes are finalized. from inside the exported directory:

```powershell
Get-Content manifest.txt | ForEach-Object {
    $parts = $_ -split '  ', 2
    if ((Get-FileHash -LiteralPath $parts[1] -Algorithm SHA256).Hash.ToLowerInvariant() -ne $parts[0]) {
        throw "Checksum mismatch: $($parts[1])"
    }
}
```

on systems with `sha256sum`, `sha256sum --check manifest.txt` performs the equivalent check.

this is a **checksum-based evidence integrity mechanism**. it detects changes relative to a trusted manifest; it is not immutable or tamper-proof evidence storage. someone who can replace both the evidence and its manifest can replace the recorded checksums. timestamps and checksums do not authenticate an auditor or establish a chain of custody.

## deterministic validation

[test_final_assurance.py](tests/test_final_assurance.py) creates small isolated source/migration fixtures with an authorized test identity, then executes the actual SQL as the `traceledger_reader` login. it verifies the clean four-control baseline, one missing accepted staging record, one duplicate source-document posting, one changed processed-event amount, and one missing exception reason. each injected fault has independently specified counts/amounts and expected affected/unaffected control statuses; no fault labels determine outcomes.

posted invoice amount edits, target-line deletion and issued-line duplication are blocked by existing database controls. the suite proves those denials and verifies the unchanged clean result instead of disabling constraints. it also checks credits/reversals, a shared receipt allocated to another invoice, CSV/empty-exception exports, invalid/zero-eligible scopes, reader write/DDL denial, and the finalized evidence-file hashes.

## published observations

[the evidence report guide](docs/EVIDENCE_REPORTS.md) links the unchanged synthetic pass and fail packs and explains their different source populations. the deliberate fail has one changed processed-event amount and an exact GBP 1.00 event variance; posted ar/gl balances still agree. both packs retain finalized file checksums and the same verification-sql byte hash.
