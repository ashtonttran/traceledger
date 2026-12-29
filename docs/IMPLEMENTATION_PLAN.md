# the working assurance workflow

this guide follows the implemented application from input to evidence. [current checks](PROGRESS.md) record what has been verified.

| step | what i do | saved result |
|---|---|---|
| prepare | start docker services and check readiness | current schema and worker health |
| import | preview csv/xlsx, map columns, confirm ingestion | original file, sealed snapshot, accepted/review rows, mapping |
| migrate | select a sealed snapshot and start a run | staged dispositions, target invoices, events, reconciliation |
| define | create a requirement and linked case | requirement and versioned case definition |
| execute | run ordered browser actions and read-only assertions | execution snapshot and individual step results |
| validate | compare independent expected values with observations | expected/actual values, sql rows, timings, failure screenshots |
| investigate | inspect the failed run and trace related transactions | confirmed discrepancies, suspected location, supporting evidence |
| document | inspect the linked finding and risk classification | defect, occurrence history, original failure |
| retest | mark ready and execute a linked case | passing or failing retest and verified lifecycle outcome |
| export | verify a completed migration using the reader | summary, quarantined-source details, finalized checksums |

case ids `UAT-001` through `UAT-008` cover order creation, invoices, partial and full payments, credits, invalid transitions, closed periods, and ar/gl reconciliation. [the readme](../README.md) gives dashboard and command instructions; [the report guide](EVIDENCE_REPORTS.md) explains the pass and fail demonstrations.
