# measured migration results

verified 28 december 2026. these are measured local phase 2 migration/integrity results, not production performance or fault-detection claims. [raw measured trials](validation/phase2_benchmarks.json) contain the exact timings, stages, populations, snapshots, configuration, and errors.

## method and environment

one deterministic ten-line synthetic fixture (seed 42) ran as the warm-up and controlled correctness check. each public trial started in a new database, applied migrations `0001..0004`, ingested the exact raw prefix, staged every source row, migrated eligible grouped invoices, processed financial events, and independently reconciled the population. the script removed only its own temporary databases. no target effects or previously migrated financial documents were reused.

three measured fresh-database trials ran for 10,000 and 100,000 source invoice lines. one final million-line capacity trial ran successfully. the file/operating-system caches could be warm; these are not cold-host-cache measurements. docker builds and other development checks ran in this shared session, so resource isolation is not claimed. the runtime event batch is 500; the benchmark's documented drain helper uses 1,000-event transactions.

- host: microsoft windows 11 home, version `10.0.26300`; processor `12th Gen Intel(R) Core(TM) i9-12900H`; 14 physical cores / 20 logical processors; 16,437,020 kib visible physical memory.
- docker engine `29.10.2`, compose `5.8.1`, linux/wsl2 containers; 7,960,424 kib memory visible to linux. storage is the local docker postgres named volume; disk throughput was not separately measured.
- python `3.12.10`, postgresql `17.12`; shared buffers 128 mib, work memory 4 mib, maximum connections 100, fsync on, synchronous commit on. indexes and integrity triggers are defined in the committed migrations.
- source: uci online retail ii, first raw rows in canonical worksheet/row order; full workbook sha-256 `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`. public license/citation remain in each snapshot. synthetic input is clearly labeled and separately identified.

peak process memory, sampled cpu utilization, trace-query percentiles, and three-trial million-line distributions were not measured here. the results below make no claim about those measurements.

## actual durations

seconds; medians where three trials exist. migration includes extract/stage/validate/transform/load, financial integration, reconciliation, report persistence, and their commits. source ingestion is timed separately. throughput divides raw source lines by migration time, including rows later reviewed.

| raw source lines | trials | source ingestion median | migration median | migration range | raw lines/second |
|---:|---:|---:|---:|---:|---:|
| 10 | 1 | 0.047 | 0.183 | 0.183–0.183 | 54.79 |
| 10,000 | 3 | 2.243 | 4.016 | 3.832–4.267 | 2,489.84 |
| 100,000 | 3 | 14.262 | 38.162 | 38.021–38.701 | 2,620.41 |
| 1,000,000 | 1 | 167.605 | 493.305 | 493.305–493.305 | 2,027.14 |

the million-line end-to-end import plus migration took **660.910 seconds**. this is one measured capacity observation.

## actual populations and money

these accepted/review populations are **financial migration** outcomes. they can differ from phase 1 normalization because ambiguous, incomplete, and zero-rounded invoices require additional review. no source classification is overwritten and no records disappear. every row is accepted, quarantined, or explicitly excluded.

| raw lines | migrated eligible lines | reviewed lines | excluded | target invoices | ar entries | gl journals | processed events | migrated gbp |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 5 | 5 | 0 | 4 | 4 | 4 | 12 | 10,004.78 |
| 10,000 | 9,764 | 236 | 0 | 362 | 362 | 362 | 1,086 | 200,480.46 |
| 100,000 | 95,848 | 4,152 | 0 | 3,714 | 3,714 | 3,714 | 11,142 | 1,885,834.21 |
| 1,000,000 | 966,433 | 33,567 | 0 | 37,761 | 37,761 | 37,761 | 113,283 | 19,414,490.14 |

all eight runs succeeded. each had zero failed/pending events, zero unexpected duplicate effects, zero mismatched source/target lines, and exactly `0.00` target financial variance, journal variance, and ar/gl variance. migrated eligible lines and traceable eligible lines matched exactly. event completion and lineage coverage were 100% of their stated eligible populations. intentional quarantines are not counted as unexplained discrepancies.

the required accounting catalog independently passed `39/39`, with failed `0`, skipped `0`, and errored `0`. full backend/browser/money counts are recorded in [phase 2 validation](PHASE_2_VALIDATION.md).

## million-line stage measurements

| stage | measured seconds | result |
|---|---:|---|
| `extract` | 0.005961 | succeeded |
| `stage` | 27.305555 | succeeded |
| `validate` | 3.799708 | succeeded |
| `transform` | 2.146283 | succeeded |
| `load` | 122.175964 | succeeded |
| `integrate` | 328.620213 | succeeded |
| `reconcile` | 9.179262 | succeeded |
| `report` | 0.019556 | succeeded |

integration includes queue submission and independent ar/gl event processing. stage measurements include their own persistence boundaries; the full migration stopwatch is the authoritative total. source ingestion is outside these eight stages. the raw report retains the separate load, event-processing, and reconciliation stopwatches too.

## reproducible snapshots

| raw prefix | snapshot id |
|---:|---|
| 10,000 | `f857ec2a8c5d8d9d789a37f78a015e903f262145e37210b4eed20754d237a99b` |
| 100,000 | `7342773ffef7f223fc461024b348fbdb1f728e509e75ad1b2a1cab8c4b0b49a8` |
| 1,000,000 | `d338d0008c86de7772dc8c2ba651759c1cbcb58aa67a9bdc2cac8ac2822d063c` |

the existing script `scripts/benchmark_phase2.py` reproduces the migration trials. with the official workbook available locally, i run:

```powershell
docker compose --profile test run --build --rm -v "${PWD}/data:/app/data" --entrypoint python checks scripts/benchmark_phase2.py --million
```

 timing will vary by machine and workload; counts, rules, source fingerprints, and exact financial outcomes should remain stable.

an earlier exploratory run exposed slow planning and pre-commit timing problems. those were fixed and the required trials rerun. the report linked above is the final measured set; exploratory results are not combined with it. a separate live background migration of the original 10k public snapshot also passed through the actual api/worker and remains inspectable in the dashboard.

## interpreting these measurements

these are historical local migration timings, not the current assurance test results or a production capacity guarantee. no large benchmark was rerun for the documentation and cleanup update. [current assurance results](PROGRESS.md) and [the independent evidence reports](EVIDENCE_REPORTS.md) use small deterministic fixtures.

original source checks are retained in [public-file validation](validation/public_10k.json), [docker verification](validation/phase1_docker.json), and [source dashboard verification](validation/phase15_dashboard.json).
