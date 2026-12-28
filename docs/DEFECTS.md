# known issues and limits

recorded 27 december 2026. all 52 phase 1 tests pass. the docker startup issue is resolved.

| reference | status | what it means |
|---|---|---|
| `LIM-001` | resolved | docker builds, startup, database setup, health, file import, all tests, and restart checks passed. [saved results](validation/phase1_docker.json) |
| `LIM-002` | open, minor | a test helper uses an older anyio name and prints one warning. all tests still pass. the warning stays visible; no app failure was observed. |
| `LIM-003` | full-project validation remains phase 6 | phase 2 measures real 10k/100k migrations and attempts a million-line capacity run. three-trial million-line performance, fault accuracy, and full final-project validation remain separate milestones. |
| `LIM-004` | current data rule | unclear source returns and negative quantities stay set aside for review. historical cancellation links aren't invented. explicit target credit memos and reversals work in phase 2. |
| `LIM-005` | resolved | source and financial system dashboards now use actual backend data; future test-operation/governance screens remain separate. |
| `LIM-006` | local-development limit | a full database or file owner can bypass protections. a public-data label is caller-supplied. user permissions and company-level separation will be added with later features. |
| `LIM-007` | current computer verified | saving original files needs hard-link support on the drive. it works on the tested windows/docker folders; some network or virtual drives may not support it. |

the earlier json-saving bug was fixed before the completed phase 1 checks. real database imports, rollback tests, and the full suite passed afterward. no failing tests are hidden or marked as expected failures.

no app defects were found during the docker check. [progress](PROGRESS.md) records exactly what ran and which requirements passed.

## phase 1.5 limits and fixes

- this is a local, single-workspace app for public and labeled synthetic data. authentication, user roles, and company-level separation aren't implemented yet; no production or internet-facing use is claimed.
- uploads support `.xlsx` only, up to 80 mib, 2,000 archive entries, and 1 gib expanded size. original and uploaded files are retained locally. there is no dashboard deletion or job cancellation in this phase.
- worker recovery waits for a five-minute expired lease and stops after three interrupted attempts. it imports source files, not business test runs.
- browser coverage uses chromium at desktop and mobile widths. other browsers and a full manual accessibility review remain unverified.
- the test browser now uses the web service's localhost network. its temporary downloads stay off the windows artifact mount after real downloads cancelled there.
- form labeling, text contrast, chart semantics, and mobile table overflow were corrected during testing. final results are recorded separately from the initial failures.

## phase 2 limits and fixes

- the app remains local and single-workspace. the dedicated database reader is verified; application authentication, multi-company permissions, reviewer separation, and threshold-based credit approval remain later work. no production security claim is made.
- historical invoices load directly. missing customer display labels, due dates, accounting periods, mappings, and posting history are simulated. public data does not establish actual payments or fulfillment.
- ambiguous or incomplete source invoices, cancellations without supported matches, and zero-rounded financial amounts are reviewed. migration quarantine may exceed phase 1 source quarantine; the original source classification is never rewritten.
- source identity is snapshot-scoped. importing different overlapping prefixes creates different snapshots; migrating both is a deliberate separate population, not cross-snapshot deduplication.
- filtered csv exports are capped at 10,000 rows and disclose the full matching count. source/cross-system detail responses have documented caps; migration review has a paginated endpoint and dashboard controls.
- aging reflects current posted balances at a chosen aging observation date. it is not a historical balance-sheet reconstruction. bucket configuration is supported by the api, not a dedicated settings screen.
- a reversal cannot itself be reversed. reverse dependent allocations/credits before a parent receipt/invoice; all original and compensating records remain immutable.
- concurrent migration runs of the same snapshot can encounter a uniqueness conflict and require an explicit safe retry. one run is serialized by an advisory lock; financial effects remain unique.
- the financial worker processes migrations and events in a bounded loop. it has no broker, distributed scheduling, operator cancellation, or production failover guarantee.
- testing fixed nullable-parameter binding, missing source descriptions, shared-receipt locking, reversal dependencies, post-commit stage timing, and premature migration failure during transient event recovery. initial exploratory timings are superseded by final measured runs; no initial failed run is counted as passed.
- fault injection, root attribution, business-test execution, statutory accounting, tax, foreign exchange, inventory valuation, and live payment processing are not implemented in phase 2.
