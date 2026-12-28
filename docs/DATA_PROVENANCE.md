# where the data comes from

this page explains how the original data stays traceable and what happens to rows with problems. the current rules are called `source-v1`.

## the public file

the source is online retail ii, shared by daqing chen through the uci machine learning repository in 2012.

- [official dataset](https://archive.ics.uci.edu/dataset/502/online+retail+ii)
- [citation and doi](https://doi.org/10.24432/C5CG6D)
- [cc by 4.0 license](https://creativecommons.org/licenses/by/4.0/)

the dataset describes 1,067,371 invoice lines, with missing values and prices in british pounds. invoice numbers beginning with `C` or `c` indicate cancellations.

## the made-up samples

the sample generator creates independent practice data under `CC0-1.0`. its invoice, product, and customer ids start with `SYN-`. descriptions say `SIMULATED`, and sheet names say `SYNTHETIC`.

the file also records the generator version, `synthetic-source-v1`, and its seed. a seed is the starting number that makes the same sample repeatable. the default is `42`. these details are saved with the import.

some download tests use these made-up files to check the download code. those tests aren't presented as proof of importing the real public file. the real-file check is recorded separately in [the results](PROGRESS.md).

## keep the original

the original file is stored at `data/raw/archive/<sha256>.xlsx`. its filename comes from a fingerprint of its contents. an existing copy is checked before reuse and isn't overwritten.

each saved source row keeps its original file, sheet name, sheet position, row number, and values. the snapshot records the first import filename. the saved workbook keeps excel's formatting too. formulas are kept as text and aren't run.

## choose rows before checking them

rows are selected in workbook sheet order, then original row order. row 1 is the header, so data starts at row 2.

- `--limit 10000` selects exactly the first 10,000 original rows, including invalid or empty rows inside the sheet's used range.
- `--full` selects all data rows in that used range.
- if the file has too few rows, the import fails and its database changes are rolled back.
- rows after a chosen limit are outside that saved batch. they aren't quietly counted as excluded.

the expected column names must be present. `InvoiceNo`, `UnitPrice`, and `CustomerID` are accepted alternatives to the official workbook headings. missing, repeated, or unexpected column names reject the file.

## how values are handled

| value | rule |
|---|---|
| invoice and product ids | keep as text; trim outside spaces; missing ids go to review |
| leading zeros | keep zeros supplied as text; don't invent zeros from a numeric display format |
| quantity | accept a positive whole number within the database's range; zero, negative, fractional, or invalid values go to review |
| price | use exact decimals; require a positive value below 10^18 with no more than six decimal places |
| line amount | multiply quantity by price and round half-up to the nearest penny; amounts at or above 10^24 go to review |
| date | accept an excel datetime or supported iso date/datetime text; keep the source's local time; invalid or timezone-bearing values go to review |
| missing customer | keep the row if its other values are valid; save a null customer id and the explicit status `UNKNOWN` |
| description and country | allow missing values; flag a missing description |
| cancellation or negative quantity | keep the original row and set it aside; don't guess which original sale it reverses |
| repeated line | keep every original occurrence with its own row id |
| unusual price | flag zero/negative prices and send them to review; flag prices of 10,000 pounds or more but allow them if otherwise valid |

an unusual-price flag isn't a fraud finding. several flags can apply to one row, so adding flag counts won't give the number of review rows.

technical review reasons include `unmatched_cancellation` and `unsupported_negative_quantity`. the [test list](TEST_CATALOG.md) shows checks for the other invalid values. no credit, shipment, payment, approval, or accounting history is invented during import.

## account for every selected row

**original rows = accepted rows + rows set aside for review + excluded rows.**

the database checks the stored rows before locking a batch. phase 1 has no exclusion rule, so the excluded total is always zero.

`accepted_unique_invoices` counts different accepted invoice numbers. it isn't an order count.

## the saved summary

each batch has a summary called a manifest. it records the file fingerprint, source, license, rule version, selected sheets, row counts, quality flags, and sample seed/version where available. it also explains the changes made when values were checked.

the summary has its own sha-256 fingerprint. identical file contents and import settings produce the same saved result. a different file, seed, source label, selection, or rule version creates a new batch. timestamps and renamed filenames don't change that identity; the first successful import filename stays recorded.

`PUBLIC` is a declaration made by the caller. the download task fetches only from the official uci link, and a known file fingerprint can be required. a label alone doesn't verify an arbitrary file's source. generated samples can't be imported with a public label.

keep trusted fingerprints alongside the original files. someone who controls both the files and saved fingerprints could change both. later simulated business records and deliberately introduced test faults will be stored separately from these source rows.

## dashboard imports

the phase 1.5 dashboard accepts an `.xlsx` upload and an explicit public/synthetic declaration. files are streamed with an 80 mib limit and checked for a valid unencrypted workbook, at most 2,000 archive entries, and at most 1 gib of expanded contents. the same original-row selection and source rules still apply.

storage paths use server-generated names. the original filename is passed separately to the importer. progress, attempts, failures, and the snapshot link are stored in `dataset_import`. running counts are provisional until the source transaction finishes. failed source imports don't publish partial datasets.

inspection shows the original type beside each value. numeric values are sent as text to preserve their digits in the browser; original stored values and fingerprints stay unchanged. the dashboard doesn't modify quarantine rows or invent a missing sale.

manifest downloads contain the exact canonical json bytes used for their stored fingerprint. a mismatch blocks download with an error. a matching manifest confirms that saved summary, not the authenticity of the caller's source declaration.
