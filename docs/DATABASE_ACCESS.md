# reading the database independently

the application uses its existing local database owner account. assurance checks use a separate login, `traceledger_reader`, which inherits only `traceledger_assurance` read permissions. financial data is public or explicitly simulated.

## connection settings

| setting | from this computer | from another compose service |
|---|---|---|
| host | `127.0.0.1` | `db` |
| port | `5433` | `5432` |
| database | `traceledger` by default; `POSTGRES_DB` in `.env` | same |
| username | `traceledger_reader` | `traceledger_reader` |
| password | `ASSURANCE_PASSWORD` in local `.env` | pass through a local environment variable |
| compose database service | `db` | `db` |

the host port is bound to loopback. it is not a public network database. `.env.example` contains placeholders only. set separate `POSTGRES_PASSWORD` and `ASSURANCE_PASSWORD` values in `.env`; never put real passwords in source, screenshots, saved connection strings, or sql examples. the migration service reads the assurance password and configures the login without printing it.

start the application with `docker compose up --build --wait web uat-worker`. `migrate` applies alembic revisions through `0008` and configures the reader. database records survive normal container restarts; `docker compose down` keeps the volume. deleting volumes removes the database and is not part of normal startup.

## psql

from an installed postgres client on this computer:

```powershell
psql -h 127.0.0.1 -p 5433 -U traceledger_reader -d traceledger -W
```

or use the client already inside docker:

```powershell
docker compose exec db psql -h 127.0.0.1 -p 5432 -U traceledger_reader -d traceledger -W
```

enter the local assurance password at the prompt. if `POSTGRES_DB` differs, replace the database argument with that configured name. a reproducible automatic grant check uses `docker compose run --rm --no-deps --entrypoint python migrate -m traceledger.verify_access`.

## dbeaver and pgadmin

in dbeaver, create a postgresql connection using host `127.0.0.1`, port `5433`, database `traceledger` (or `POSTGRES_DB`), username `traceledger_reader`, and the assurance password. test the connection and inspect the seven schemas. use local password storage according to your computer's security settings.

in pgadmin, register a server with any local display name. on its connection settings enter host `127.0.0.1`, port `5433`, maintenance database `traceledger` (or `POSTGRES_DB`), username `traceledger_reader`, and the assurance password. open the query tool for that database. these settings assume the desktop client runs on this computer; a client container would use `db:5432` on the compose network.

## example read-only sql

replace the illustrative uuid and snapshot placeholders with real values from the dashboard. these queries do not change financial records.

```sql
-- target invoice and its independently calculated open balance
SELECT * FROM ar.invoice_balance
WHERE id = '00000000-0000-0000-0000-000000000001'::uuid;

-- the matching subledger history
SELECT * FROM ar.entry
WHERE invoice_id = '00000000-0000-0000-0000-000000000001'::uuid
ORDER BY created_at,id;

-- related journals and individual debit/credit lines
SELECT j.id,j.reversal_of,j.period_code,l.account_code,l.debit,l.credit
FROM ar.entry a JOIN gl.journal j ON j.ar_entry_id=a.id
JOIN gl.journal_line l ON l.journal_id=j.id
WHERE a.invoice_id='00000000-0000-0000-0000-000000000001'::uuid
ORDER BY j.created_at,j.id,l.account_code;

-- compare each migrated eligible source line with its target
SELECT s.run_id,s.source_row_id,n.invoice_number,n.amount_gbp expected,
       l.amount actual,l.amount-n.amount_gbp variance,l.invoice_id
FROM staging.record s JOIN public.normalized_line n
 ON (n.snapshot_id,n.source_row_id)=(s.snapshot_id,s.source_row_id)
LEFT JOIN erp.invoice_line l
 ON (l.source_snapshot_id,l.source_row_id)=(s.snapshot_id,s.source_row_id)
WHERE s.run_id='00000000-0000-0000-0000-000000000002'::uuid
 AND s.disposition='ACCEPTED';

-- unexpected duplicate postings; both result sets should be empty
SELECT event_id,count(*) FROM ar.entry GROUP BY event_id HAVING count(*)>1;
SELECT ar_entry_id,count(*) FROM gl.journal GROUP BY ar_entry_id HAVING count(*)>1;

-- every posted journal must balance individually
SELECT j.id,sum(l.debit) debits,sum(l.credit) credits,
       sum(l.debit-l.credit) variance
FROM gl.journal j JOIN gl.journal_line l ON l.journal_id=j.id
WHERE j.posting_status='POSTED'
GROUP BY j.id HAVING sum(l.debit-l.credit)<>0;

-- current posted customer obligations and unapplied receipts
SELECT c.id,c.name,coalesce(sum(a.amount),0) balance,
       coalesce(sum(a.unapplied_amount),0) unapplied
FROM erp.customer c LEFT JOIN ar.entry a ON a.customer_id=c.id
GROUP BY c.id,c.name ORDER BY c.name;

-- receivables against the gl control account; variance must be zero after processing
WITH ar_total AS (SELECT coalesce(sum(amount),0) balance FROM ar.entry),
gl_total AS (
 SELECT coalesce(sum(l.debit-l.credit),0) balance
 FROM gl.journal_line l JOIN gl.journal j ON j.id=l.journal_id
 WHERE j.posting_status='POSTED' AND l.account_code='1100'
)
SELECT a.balance ar_balance,g.balance gl_balance,a.balance-g.balance variance
FROM ar_total a CROSS JOIN gl_total g;

-- visible exceptions and the source population accounting
SELECT id,event_type,status,error_details FROM integration.event
WHERE status IN ('FAILED','DEAD_LETTERED');
SELECT id,source_count,accepted_count,quarantined_count,excluded_count,status
FROM integration.migration_run ORDER BY created_at DESC;
```

an ar/gl difference while events are pending is timing evidence, not a fabricated success. inspect processing status and exceptions before drawing a conclusion.

## permissions checked

automated tests use `SET LOCAL ROLE traceledger_assurance` to confirm reads and denied writes. a second check connects as the actual password-authenticated `traceledger_reader` login, reads all seven schemas, disables the session's convenient read-only default, then verifies that update, delete, and create-table operations still fail with postgres permission error `42501`. the default is not the only protection.

the reader has no write, schema ownership, superuser, create-role, or create-database rights. this is separate from the application owner. full application role separation, tenant isolation, and governance remain later-phase work.

## recorded independent verification

i verified the reader login over host tcp on `127.0.0.1:5433`. select access to the seven financial/assurance schemas succeeded; update, delete, and create attempts were denied even after switching off the session default read-only setting. [the saved access result](validation/reader_verification.json) records that check. uat assertions and exported controls use the same separate reader identity. [the report comparison](EVIDENCE_REPORTS.md) explains the actual pass and fail observations.
