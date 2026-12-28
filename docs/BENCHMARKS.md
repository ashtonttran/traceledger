# what has been measured

**the phase 1 setup and data checks passed. large-scale speed and fault-detection measurements haven't been run yet.**

## what was checked

all 52 phase 1 tests passed on windows with a local database, then again inside docker with postgresql 17.12 and python 3.12.10. the docker run included 22 database tests. app startup, table setup, health checks, repeat imports, and restart persistence also passed.

one real public-file check imported the first 10,000 invoice lines:

| result | verified count |
|---|---:|
| original rows selected | 10,000 |
| accepted | 9,797 |
| set aside for review | 203 |
| excluded | 0 |
| different accepted invoice numbers | 365 |
| accepted amount, in pounds | 201,022.28 |

the same counts and amount were checked again in docker. saved rows and file fingerprints were checked directly in the database. repeat imports reused the same result.

source file fingerprint: `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`.

[original results](validation/public_10k.json) | [docker results](validation/phase1_docker.json)

the selected rows also included 175 cancellation codes, 193 negative quantities, 2,805 missing customers, 16 missing descriptions, 28 unusual prices, and 94 repeated lines beyond the first matching occurrence. these counts overlap. they aren't separate defects or extra rejected rows.

this was a working-data check, not a timed performance comparison. there are no claims yet about speed, fault-detection accuracy, or time saved. test-suite duration isn't an import benchmark. remote github actions results haven't been observed in this verification.

## what phase 6 will measure

use 10,000, 100,000, and 1,000,000 original rows. keep the file fingerprint, rules, seed, and test settings fixed. report accepted, review, excluded, unique-invoice, and generated-record counts separately.

record the computer's processor, memory, storage, operating system, software versions, database indexes, and whether data was already cached. document a warm-up, then run three measured trials for each size. save the raw timings, ranges, median, memory use where measurable, and trace lookup times. time browser tests separately.

for deliberately introduced faults:

- precision asks how many reported faults were correct.
- recall asks how many introduced, detectable faults were found.
- root accuracy asks how often the first faulty stage was identified correctly.

match each fault by record, stage, and fault type. compare with the hidden answer list only after the run finishes. report unsupported cases, unclear cases, and original data problems separately. an unresolved root counts as incorrect for the single-fault accuracy measure. report combined faults separately.

planned targets are at least 95% precision and recall, and at least 90% root accuracy on supported single faults. speed targets are 60 seconds or less for bulk comparisons and 20 minutes or less for import, migration, and bulk checks. these are goals, not current results.

any comparison must use equivalent data and checks. claims about human time saved require actual measured human tasks. otherwise report query or task counts. failed targets and setup limits stay visible.
