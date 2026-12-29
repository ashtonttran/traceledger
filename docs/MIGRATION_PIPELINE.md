# moving historical invoices

the migration uses a sealed source snapshot. public and synthetic sources remain distinguishable, and every selected row receives a staging outcome. migration eligibility is deliberately stricter than source normalization; a usable source line can still belong to an ambiguous or incomplete invoice.

## the eight stages

| stage | saved result |
|---|---|
| extract | snapshot identity, file checksum, source count, verified manifest, unique run and correlation ids |
| stage | one staging row per original source row, with the original snapshot and physical-row identity |
| validate | accepted, quarantined, and excluded populations; original reasons plus migration-specific exceptions |
| transform | stable customer/product keys, mapping version, and `migration-v1` grouping rules |
| load | set-based invoice headers and lines with source references; no invented fulfillment history |
| integrate | durable invoice events; independent ar and gl processing follows |
| reconcile | source/staging/target counts, exact amounts, postings, duplicates, event completion, and lineage |
| report | terminal status, counts, metrics, stage timings, errors, start/finish times, and duration |

```mermaid
sequenceDiagram
    actor user
    participant api
    participant worker as financial worker
    participant source as immutable snapshot
    participant stage as staging
    participant erp
    participant ledger as ar and gl
    user->>api: start selected snapshot
    api-->>user: accepted, saved run id
    worker->>source: verify identity and extract
    worker->>stage: stage all rows and validate
    worker->>erp: transform and load eligible grouped invoices
    worker->>erp: emit transactional outbox events
    worker->>ledger: process durable events at separate boundaries
    worker->>stage: reconcile and save report
    user->>api: inspect saved status and results
```

`POST /api/v1/finance/migrations` takes `{"snapshot_id":"..."}` and returns http `202`. requests do not wait for the migration. `GET /finance/migrations`, `/finance/migrations/{id}`, and the migration dashboard expose saved state. progress shows stage names and measured counts, not fabricated percentages.

## validation policy

original source rejections and cancellation semantics remain intact. unmatched cancellations are quarantined rather than guessed into credits. invoice numbers are text. grouping uses snapshot plus invoice number, requires one customer identity and document date, and preserves every eligible physical line. zero-rounded amounts are reviewed. any rejected line prevents loading a partial version of that invoice. migration reasons include `ambiguous_invoice_relationship`, `zero_rounded_amount`, and `incomplete_source_invoice`.

unknown customers retain an explicit unknown key within that snapshot. products/customers use snapshot-scoped source keys; unrelated snapshots are separate populations and are not silently deduplicated across cutovers. the source workbook is never modified.

## transactions, batching, and recovery

each stage commits its actual data, including deferred database checks, before saving its completion evidence and measured duration. a restart between those commits safely repeats the idempotent stage. postgres session advisory locks allow only one worker to execute a run at once; a lost connection releases the lock. `RUNNING` runs are recoverable after restart. loading and integration use deterministic keys, unique source-line references, and outbox idempotency keys. replaying completed stages cannot duplicate target invoices or financial effects. large source rows use phase 1 `COPY`; migration uses set-based `INSERT ... SELECT` and updates, with refreshed planner statistics after staging.

`FAILED` is never reported as success. `POST /finance/migrations/{id}/retry` explicitly restarts a failed run through its idempotent stages. integration failures retain failed/dead-lettered events; retry them after fixing the cause, then retry the migration report. source imports and financial migration are different jobs with separate status histories.

`INTEGRATING` remains active until all related events have terminal states. a reconciliation with failed events, missing lines, missing postings, duplicate effects, broken lineage, or nonzero unexplained variance fails. intentional quarantine is reported separately and does not masquerade as missing target records.

## reconciliation measures

- source accounting: accepted + quarantined + excluded = source rows = staged rows.
- completeness: migrated eligible lines / eligible source lines; preserve the numerator and denominator, including a zero denominator.
- financial variance: target line amounts − expected eligible normalized line amounts; exactly zero is required.
- duplicate effects: unexpected duplicate ar effects per event; database uniqueness also blocks repeated journals and source lines.
- journal variance: debits − credits; each posted journal must balance independently.
- ar/gl variance: posted ar obligations − the `1100` control-account movement for the same migrated population.
- event completion: processed events / related eligible events; failed and pending counts remain separate.
- lineage coverage: eligible physical lines linked through staging, target, ar, and a posted gl journal / eligible lines.

counts distinguish source lines, unique invoices, ar entries, journals, and events. metrics and terminal results are retained in `assurance.reconciliation` and the run report. financial amounts use exact database numeric sums. there is no rounding tolerance used to hide differences.

live lineage responses are bounded to 100 related invoices and 1,000 related records per category. migration detail includes the first 100 quarantine records; full review is available through paginated migration-record queries and direct read-only sql. investigation reuses these links to identify the earliest observable discrepancy and preserve its supporting evidence.
