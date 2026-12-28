# Benchmarks and observed validation

**No performance, detection precision/recall or root-attribution benchmark has been run.**
Specification targets are proposed Phase 6 objectives, not achieved outcomes. Test
execution duration is not an ingestion/reconciliation benchmark.

## Phase 1 functional observations

Environment: native Windows, Python 3.12.10, PostgreSQL 17.12, locked Python dependencies.
52 tests passed on an empty PostgreSQL validation DB; 22 are integration cases.
No browser or financial posting work exists yet. Native HTTP readiness passed.
Docker and remote CI execution are pending, not successful observations.

Official UCI workbook SHA-256:
`bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`.
Functional smoke cohort: first **10,000 raw lines** of `Year 2009-2010`, in canonical
sheet/row order. **9,797 accepted, 203 quarantined, 0 excluded; 365 distinct accepted
invoice numbers; GBP 201,022.28 accepted line amount**. Counts and hash were independently
queried from storage; a same-config rerun returned the same sealed manifest. This is
one functional smoke import, **not** three timed trials or a full-population validation.
See [machine-readable evidence](validation/public_10k.json).

Overlapping source-quality flags: 175 cancellation codes, 193 negative quantities,
2,805 missing customers, 16 missing descriptions, 28 unusual prices; 94 repeated raw
line occurrences beyond first. Flags are not defect labels or separate quarantined
rows. Unknown customers and legitimate repeats are retained by the documented policy.

## Phase 6 measurement protocol

Use exactly 10k, 100k and 1M raw lines selected before validation. Pin source digest,
seed, rules, baseline/release, fault eligibility/rates and mapping versions. Record
all accepted/quarantined/excluded counts and separately unique invoices/downstream
records. Do not compare differing accepted workloads silently.

Record CPU, RAM, disk, OS, Python/PostgreSQL/browser versions, index definitions,
query plans and cold/warm conditions. Perform documented warm-up then three measured
trials; retain raw timings/ranges/median, wall time per stage, throughput, peak memory
where measurable and p50/p95 trace-query latency. Time browser suites separately.

Compare distinct entity + stage + fault-category matches to hidden evaluator manifest
only after completed execution. Report per-fault actual injected/detectable counts,
precision/recall denominators, unknowns and unsupported cases. Input-quality findings
are separate. Single-fault exact root accuracy counts unresolved as incorrect;
report compound cases separately. No validator may read injection ground truth.

Record results against proposed targets (>=95% detection precision/recall, >=90%
supported single-root accuracy, <=60s set-based reconciliation and <=20min bulk path).
Failures and environment limits remain visible. For investigation comparison, report
scripted tasks/query counts unless actual blinded human measurements exist. Do not
assert production ERP performance, compliance or human time savings without evidence.
