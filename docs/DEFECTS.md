# known issues and limits

recorded 27 december 2026. all 52 phase 1 tests pass. the docker startup issue is resolved.

| reference | status | what it means |
|---|---|---|
| `LIM-001` | resolved | docker builds, startup, database setup, health, file import, all tests, and restart checks passed. [saved results](validation/phase1_docker.json) |
| `LIM-002` | open, minor | a test helper uses an older anyio name and prints one warning. all tests still pass. the warning stays visible; no app failure was observed. |
| `LIM-003` | planned for phase 6 | the real-file check used 10,000 rows. the million-row run and speed/accuracy measurements haven't happened yet. |
| `LIM-004` | current data rule | unclear returns and negative quantities stay set aside for review. the app doesn't invent a matching sale or credit. supported links come in phase 2. |
| `LIM-005` | planned for phases 2 and 3 | setup and import use developer commands for now. the dashboard and business screens aren't built yet. |
| `LIM-006` | local-development limit | a full database or file owner can bypass protections. a public-data label is caller-supplied. user permissions and company-level separation will be added with later features. |
| `LIM-007` | current computer verified | saving original files needs hard-link support on the drive. it works on the tested windows/docker folders; some network or virtual drives may not support it. |

the earlier json-saving bug was fixed before the completed phase 1 checks. real database imports, rollback tests, and the full suite passed afterward. no failing tests are hidden or marked as expected failures.

no app defects were found during the docker check. [progress](PROGRESS.md) records exactly what ran and which requirements passed.
