# Dataset provenance and source-v1 policy

## Attribution and licensing

Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D . Official page:
https://archive.ics.uci.edu/dataset/502/online+retail+ii .
License: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The official page describes 1,067,371 invoice lines, missing values, GBP prices and
cancellation invoice codes starting with C, case-insensitively.

Synthetic fixture data is generated independently by TraceLedger under CC0-1.0 and
is not a historical transaction population. Generated invoice/SKU/customer keys have
`SYN-` prefixes, descriptions say SIMULATED, sheet names say SYNTHETIC, and workbook
custom properties record `synthetic-source-v1` and the integer seed. These fields
are included in snapshot manifests when present. Source fixture seed defaults to 42.
No generated data is presented as the public dataset. Tests of HTTP transport use
synthetic bytes and do not establish real public-ingestion outcomes.

## Capture and selection

The raw file is archived at `data/raw/archive/<sha256>.xlsx` without overwriting an
existing source; existing copies are verified before reuse. Workbook bytes retain the
original Excel representation. Source-row JSON stores typed logical cell values:
null, string, integer/float, boolean and ISO date/datetime; formulas are preserved as
strings, never evaluated. Original filename, sheet name/ordinal, physical row ordinal
(header is row 1) and selected ordinal are stored.

Canonical order is workbook sheet ordinal, then physical row ordinal starting at 2.
`--limit N` selects exactly N raw rows **before** validation, including invalid/empty
rows in the worksheet's used range. It fails atomically if too few rows are available.
`--full` selects all used data rows; header-only/empty populations fail. Unselected
rows beyond a prefix are outside the snapshot, not counted as exclusions.
Required columns match the official workbook; InvoiceNo/UnitPrice/CustomerID aliases
are also accepted. Unexpected/duplicate/missing headers reject the workbook. There is
no silent column dropping, row filtering or source deduplication.

## Normalization and quarantine

Rules version: **source-v1**. GBP only; no FX/tax/COGS/shipping policy is invented.

| Input | Policy |
|---|---|
| Invoice and stock keys | Retain as text, trim surrounding whitespace; missing/blank keys quarantine; integral Excel numbers convert to integral text |
| Excel display zeros | Actual text zeros retained; numeric display-mask zeros cannot be reconstructed as facts; raw workbook preserves mask |
| Quantity | Finite whole signed source value in bigint range; positive accepted; zero/negative/invalid quarantine |
| Unit price | `Decimal(str(cell value))`; finite positive, <10^18, at most 6 decimal places; unsupported/zero/negative quarantine |
| Amount | Quantity × price in Decimal, `ROUND_HALF_UP` to 0.01 GBP; magnitude <10^24 or quarantine |
| Date | Excel datetime or ISO datetime text; retain source-local naive value; invalid, date-only object or timezone-bearing values quarantine |
| Customer | Null/blank -> customer_id NULL and status UNKNOWN; accepted if other fields valid |
| Description/country | Optional; empty description flagged; raw value retained |
| C/c cancellation code | Flag and quarantine as unmatched_cancellation; no inferred original invoice/credit link |
| Negative source quantity | Flag and quarantine as unsupported_negative_quantity, even if a cancellation code is also present |
| Repeated logical raw row | Preserve each physical occurrence and stable line ID; profile repeats beyond first by raw payload digest across selected population |
| Unusual price | <=0 flagged and quarantined; >=GBP 10,000 flagged but accepted if otherwise valid; illustrative quality flag, not a fraud finding |

Quarantine may have multiple reasons. Profile counters overlap; they must not be summed
to estimate quarantine count. Unsupported fields retain their raw values. Accepted
rows represent eligible sales lines only; quarantined returns are an explicitly
separate exception population until a supported versioned mapping exists.

`source_count = accepted_count + quarantined_count + excluded_count`. Phase 1 has no
exclusion rule, so excluded_count is always zero. The database checks that counters
match actual dispositions and that accepted/quarantined children match before sealing.
`accepted_unique_invoices` counts distinct accepted invoice numbers, not orders.

## Manifest and repeatability

The deterministic JSON manifest records source digest, snapshot ID, origin, citation,
license, transformation notice, rules version, exact selection, selected sheets,
population totals, accepted unique invoices, profile and available generator metadata.
Canonical sorted compact UTF-8 JSON is SHA-256 hashed in `dataset_snapshot`.
Creation timestamps, archive paths and filenames are outside semantic identity.
Changing seed, source bytes, declared origin, selection or rules makes a new snapshot.
Importing identical bytes/config returns the prior sealed manifest.

Retain the archive plus trusted DB manifest hashes for verification. Hashes are not
digital signatures and do not prevent a privileged owner changing both content and
the stored hash. Future simulated and fault-injected datasets will use separate run
entities and labels, not modifications to these source rows.
