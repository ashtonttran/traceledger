# the practice accounting model

traceledger simulates sales and accounting in gbp. it does not send invoices, move real money, or claim statutory accounting compliance. tax, foreign exchange, stock valuation, and cost of goods sold are outside this phase.

## original history and simulated information

`public.dataset_snapshot`, `source_row`, `normalized_line`, and `quarantine_record` retain phase 1 records and fingerprints. `legacy` contains read-only views of those records. original workbook cells remain available, including cancellations and invalid values.

historical invoice lines are grouped by snapshot and invoice number. an eligible invoice has one customer identity and document date, positive rounded amounts, and no rejected source lines. unknown customer ids retain an explicit unknown identity. conflicting relationships and incomplete invoices go to staging review rather than becoming invented orders. legitimate repeated source lines remain separate.

historical migration creates invoices directly. it does **not** reconstruct approval, order, fulfillment, receipt, or actual payment history. source dates and line prices remain linked to their originals. posting dates, thirty-day due dates, account mappings, customer display labels, and financial effects are simulated. a product catalog uses the first version's minimum source description/price; each invoice line preserves its own original normalized price. missing descriptions receive an explicitly simulated fallback label.

## exact money and rounding

- prices: `NUMERIC(24,6)`; document and ledger amounts: `NUMERIC(26,2)`.
- api financial inputs are decimal strings. binary floats, nonfinite amounts, excessive decimal places, and nonpositive amounts are rejected.
- each line rounds `quantity × unit price` half-up to two places. postgres `round(numeric,2)` independently enforces this rule. three units at `0.335` produce `1.01`; two such lines total `2.02`.
- new quantities are positive integers, at most one billion. entered amounts/prices are below `10^18`; line and invoice totals must fit below `10^24`. python uses sufficient decimal precision before summing or rounding.
- invoice totals sum the rounded lines, rather than rounding one combined unrounded total. zero-rounded historical lines are reviewed before migration.
- money crosses the api as text. react formats pennies using strings and big integers.

## business states

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> APPROVED: approve nonempty order
    APPROVED --> FULFILLED: record simulated fulfillment
    FULFILLED --> INVOICED: issue invoice and outbox event
    DRAFT --> CANCELLED
    APPROVED --> CANCELLED
```

only draft order lines can be added or changed. fulfilled orders cannot be cancelled. issued invoices cannot be deleted, edited, or extended. a posted invoice is corrected through a credit memo or reversal, not cancellation. orders, fulfillments, issued documents, ar entries, and posted journal history stay available.

invoice payment state is derived from ar entries: `PENDING` before posting, `OPEN` at the original amount, `PARTIALLY_PAID` below that amount, and `PAID` at zero. an invoice whose original posting was reversed shows `REVERSED`, separately from payment settlement. credits and allocations do not rewrite the invoice amount.

## chart of accounts and posting rules

| code | account | type | normal balance |
|---|---|---|---|
| `1000` | cash | asset | debit |
| `1100` | accounts receivable | asset | debit |
| `2100` | unapplied cash receipts | liability | credit |
| `4000` | sales revenue | revenue | credit |
| `4100` | sales returns and allowances | contra revenue | debit |

| business event | debit | credit | ar obligation | unapplied cash |
|---|---|---|---|---|
| invoice | `1100` | `4000` | increase | no change |
| receipt | `1000` | `2100` | no change | increase |
| allocation | `2100` | `1100` | decrease | decrease |
| credit memo | `4100` | `1100` | decrease | no change |
| reversal | original credit accounts | original debit accounts | opposite original movement | opposite original movement |

the controlled example is an invoice of `500.00`, receipt of `200.00`, allocation of `200.00`, and credit of `50.00`. remaining receivable is exactly `250.00`; cash is `200.00`, unapplied cash is zero, revenue is `500.00`, and returns are `50.00`.

`gl.account_mapping` stores versioned rules. `POST /api/v1/finance/mappings` creates an unused version's rule; `PUT /api/v1/finance/configuration` selects a complete four-rule version for new business events. existing events preserve their version. unknown or inactive accounts produce a visible integration exception. a used mapping version cannot be edited through the api. database-owner sql is an administrative capability, not an application permission.

## balances, periods, and corrections

`ar.entry` is an independent append-only subledger. sum its posted `amount` by invoice or customer to calculate obligations; sum `unapplied_amount` by receipt to calculate available cash. there are no manually maintained customer balance columns. `ar.invoice_balance` is a query view. `gl.trial_balance` independently aggregates posted debit and credit lines.

allocation requires the same customer, enough posted open receivable and unapplied cash, and dates no earlier than either source document. credits cannot exceed open receivables. pending or failed erp-to-ar events block conflicting changes. row locks and a post-lock recheck serialize shared receipts across different invoices.

monthly accounting periods are generated on first use. new business operations and ledger posting reject closed periods. period status can be set with `PUT /api/v1/finance/periods/{YYYY-MM}`. there is no closed-period override. documents retain their original document date separately from the simulated posting date.

reversal requires the original ar entry and posted journal. it creates a new ar entry, event chain, and swapped journal lines, with unique links to the originals. reverse active allocations/credits before their parent receipt/invoice. a reversal cannot be reversed again in this phase. duplicate reversal requests are rejected.

aging uses configurable `ar.aging_bucket` ranges and simulated due dates. defaults are not due, 1–30, 31–60, 61–90, and 91+ days. `/finance/summary?as_of=YYYY-MM-DD` changes the aging observation date; reported balances remain the current posted balances, not a historical balance-sheet reconstruction. `PUT /finance/aging-buckets` accepts a `buckets` array of name/min_days/max_days entries and rejects gaps, overlaps, duplicate names, and incomplete coverage. the first range begins at `-2147483647`; the last has `max_days: null`.

the gl rejects unbalanced, empty, negative, dual-sided, inactive-account, and closed-period postings. triggers prevent editing posted headers/lines, adding lines to an issued invoice, and committing a draft journal or mismatched invoice total. superuser access remains capable of bypassing database controls and must not be used as assurance access.
