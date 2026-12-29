# operating limits

these limits help me interpret the recorded results correctly.

| area | current behavior |
|---|---|
| deployment | local, single-workspace practice application using public and synthetic data |
| evidence scope | completed migration and related current financial effects at a recorded database snapshot time |
| source verification | normalized values and retained ingestion fingerprints; no independent reparse of archived bytes |
| hashes | consistency with a trusted manifest; a privileged owner can replace both data and checksums |
| finance | gbp practice model with five documented accounts; generated periods and due dates are simulated |
| original history | ambiguous, incomplete, unsupported cancellation, and invalid records keep review reasons |
| snapshot identity | deduplication within the selected file/settings snapshot; overlapping snapshots are separate populations |
| uploads | 80 mib; utf-8 comma csv or xlsx; 32 worksheets and 128 unique columns in preview; csv field limit 131,072 characters |
| review/export | filtered financial csv exports cap at 10,000 rows and disclose matching counts; detail and lineage responses are bounded |
| aging | current posted balance at the observation date, not a reconstructed historical balance sheet |
| recovery | import leases expire before retry; interrupted browser executions become errors requiring a fresh run |
| financial replay | at-least-once processing with idempotent effects; no exactly-once delivery claim |
| reversals | reverse dependent allocations/credits first; an existing reversal cannot itself be reversed |
| concurrent migration | uniqueness conflicts can require a safe explicit retry without duplicate effects |
| findings | suspected causes remain hypotheses; insufficient observations stay unknown |
| retests | revised expectations are recorded separately from evidence of a repaired system |
| file storage | atomic source publication requires hard-link support, verified on this windows/docker setup |
| browser coverage | chromium desktop/mobile checks; automated accessibility scans supplement manual review |
| performance | historical local migration measurements, not a production capacity guarantee |

no unresolved implementation failure was observed in the recorded 200 backend, 18 browser, and 3 money tests. the expected fail report demonstrates detection of an isolated one-pound event discrepancy. [current checks](PROGRESS.md) distinguish measured results from pending verification.

the existing starlette/anyio deprecation warning remained visible without failing those runs. hosted ci results must be checked on the pushed commit before treating the remote build as verified.
