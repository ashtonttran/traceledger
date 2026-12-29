# where the data comes from

i keep original data, normalized records, and simulated financial activity distinguishable. provenance means being able to follow a record back to its source and the settings used to import it.

## public data and synthetic samples

i use [online retail ii](https://doi.org/10.24432/C5CG6D), shared by daqing chen through the [uci machine learning repository](https://archive.ics.uci.edu/dataset/502/online+retail+ii) under [cc by 4.0](https://creativecommons.org/licenses/by/4.0/). the original source has invoice lines, including missing values and cancellation codes. a line is not a whole invoice.

my xlsx generator uses `synthetic-source-v1`, seed 42 by default, and a `CC0-1.0` synthetic declaration. its ids, descriptions, and worksheet labels clearly identify practice data. the small mapped csv in `frontend/e2e/fixtures/` is also synthetic. user-uploaded public files retain a user-declared source; that declaration alone does not independently verify their publisher or license.

## original files and identities

i retain original csv/xlsx bytes in the content-addressed archive under `data/raw/archive/`. the saved fingerprint is sha-256. existing originals are verified before reuse and are not overwritten. raw row values keep their original column names and ignored values.

a snapshot records the file, source origin, selected rows, mapping, versions, and manifest. repeating those settings reuses the sealed snapshot; a different mapping creates a different identity. row ids retain file/sheet/row provenance. csv uses logical record numbers, so a quoted newline does not create an extra record. xlsx keeps worksheet and physical row references.

## mapping and validation

before ingestion i preview up to ten records per sheet and confirm the mapping. the canonical input fields are `Invoice`, `StockCode`, `Description`, `Quantity`, `InvoiceDate`, `Price`, `Customer ID`, and `Country`. invoice, product, quantity, date, and price mappings are required. description, customer, and country are optional. recognized aliases match automatically; manual selectors correct them. missing required or conflicting mappings block confirmation.

| value | rule |
|---|---|
| ids | retain text and supplied leading zeros; trim outside spaces |
| quantity | positive whole number within the supported range |
| unit price | positive exact decimal, at most six decimal places, interpreted as gbp per unit |
| line amount | quantity times unit price, rounded half-up to two decimal places |
| date | native excel datetime or supported unambiguous iso text, without inferred timezone |
| customer | missing identity remains explicitly unknown |
| cancellation/negative quantity | preserve the record and review reason; do not invent a matching sale |
| repeated line | retain each source occurrence with its own row id |
| invalid field | keep the original record and record the review reasons |

i do not infer unit price from an invoice total or guess ambiguous date/currency meanings. large values are checked against storage bounds. original formulas are not executed. migration adds invoice-level checks, so its final review population can exceed ingestion's review count.

## populations and limits

selection happens before validation. `--limit 10000` means the first ten thousand original records, including invalid ones; rows beyond the limit are outside that snapshot. accepted + quarantined + excluded must equal the selected population. imports roll back database changes if they cannot complete.

uploads allow csv in utf-8 with or without bom, standard quoted fields, empty values, and xlsx. the upload cap is 80 mib; preview supports up to 32 worksheets and 128 uniquely named columns. csv fields are bounded at 131,072 characters. malformed records produce errors; the first-ten-row preview does not replace full validation. workers stream source rows instead of loading the whole file into memory.

## the recorded examples

| fixture | source | accepted | review | migrated lines | invoices | amount |
|---|---:|---:|---:|---:|---:|---:|
| mapped csv | 4 | 2 | 2 | 2 | 1 | GBP 21.01 |
| seed-42 xlsx | 10 | 5 | 5 | 5 | 4 | GBP 10,004.78 |

these are the sources used for the published [pass and fail reports](EVIDENCE_REPORTS.md). the independent verifier reads stored normalized values and retained source fingerprints; it does not independently reread original file bytes. a hash detects changed bytes relative to a trusted saved hash, not tamper-proof storage.
