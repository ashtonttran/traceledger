# how financial events move

postgresql provides the durable outbox and processing history. there is no broker or extra database. business operations create their immutable documents and corresponding outbox event in one transaction.

```mermaid
flowchart LR
    erp[erp document + outbox commit] --> queue[ERP_AR events]
    queue --> ar[ar entry + downstream event commit]
    ar --> next[AR_GL events]
    next --> gl[balanced gl journal + notice commit]
    gl --> notice[JOURNAL_POSTED notice]
    queue --> failure[visible failed or dead-lettered event]
    next --> failure
    failure --> retry[explicit retry with saved history]
    retry --> queue
```

## event semantics

| type | meaning |
|---|---|
| `INVOICE_CREATED` | issued target invoice requests receivable and revenue posting |
| `INVOICE_POSTED` | committed ar invoice posting requests the corresponding gl journal |
| `RECEIPT_RECORDED` | cash receipt requests cash and unapplied-liability posting |
| `RECEIPT_ALLOCATED` | a receipt allocation requests a reduction in unapplied cash and receivables |
| `CREDIT_MEMO_POSTED` | issued credit memo requests returns and receivable posting |
| `TRANSACTION_REVERSED` | a compensating transaction references its original ar entry and journal |
| `JOURNAL_POSTED` | committed gl posting notice; no additional financial effect |

invoice processing uses `INVOICE_CREATED` at `ERP_AR` and `INVOICE_POSTED` at `AR_GL`; the versioned invoice account rule remains keyed by the original business type. other business event names are retained across the two boundaries. boundary, causation id, linked ar entry, and posting status distinguish requests from downstream results. order approval precedes invoicing, so a separate invoice-approval event is not applicable.

every event contains a uuid, source type/id, customer and invoice/receipt references as applicable, exact amount, posting date/period, correlation id, causation id, optional migration run id, mapping version, payload/version, unique idempotency key, status, retry count, timestamps, and error details. the initial cause may be null; downstream causes reference the exact preceding event.

## independent processing boundaries

1. the api or historical loader commits the business document and `ERP_AR` event.
2. the financial worker claims a bounded batch using `FOR UPDATE SKIP LOCKED`. within each event's savepoint it creates the append-only ar entry and the `AR_GL` event. this boundary commits independently of gl.
3. a later claim creates a posting batch, draft journal, debit/credit lines, posted status, and notice atomically. database triggers reject invalid journals before commit.
4. the notice is marked processed without creating another financial effect.

the batch defaults to 500 events in the runtime worker; each event has its own savepoint. unrelated events survive a business posting rejection. the test/benchmark drain helper uses 1,000-event batches and separate transactions. benchmark timings therefore describe that documented batch configuration.

delivery is **at least once**, with idempotent financial effects. unique `ar.entry.event_id`, `gl.journal.event_id`, `gl.journal.ar_entry_id`, source references, and outbox keys prevent duplicates. replay finds existing effects and completes the event without posting them again. this is not a claim of exactly-once event delivery.

`PENDING -> PROCESSING -> PROCESSED` occurs in a locked database transaction. a worker restart rolls back unfinished financial effects and processing status together; another worker can claim the still-pending event. processing history records successful processing and failures. a separate heartbeat keeps worker connectivity visible during long migration stages.

recoverable database errors become `FAILED`, wait two seconds, and retry up to three processing attempts before `DEAD_LETTERED`. permanent business errors, such as a closed period or missing active mapping, go directly to `DEAD_LETTERED`. a dead-letter record and safe error message remain available. infrastructure messages omit connection strings and credentials.

`POST /api/v1/finance/events/{id}/retry` resets an eligible failed/dead-lettered event to pending and records an operator action. original dead-letter evidence remains. processed or actively pending events cannot be retried through this endpoint. a manual retry begins a new three-attempt budget; earlier attempts remain in event history.

## navigation and limits

`/systems/integration` filters saved events by type/status, shows exact source ids, and exposes history, failures, and retry actions in record details. `/systems/lineage` joins source rows, staging outcomes, target invoices, events, ar entries, and gl journals. receipt allocations are explicit many-to-many links, and journals retain separate lines and reversal references.

business writes remain local and single-workspace, with allowed-host and browser-origin checks. database assurance access uses a separate read-only login. uat observes the real browser and database, while investigation records captured evidence and suspected failure locations.

## why event evidence matters

in the recorded [fail demonstration](EVIDENCE_REPORTS.md), one processed invoice event was changed by GBP 1.00 after posting. posted ar and gl totals still agreed, but the independent event-to-document comparison returned `ITGC-03 FAIL`. event evidence therefore checks a different relationship from journal balancing alone.
