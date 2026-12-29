"""Versioned, set-based historical migration with separately committed stage evidence."""

import json
import time
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from traceledger.finance import BusinessError, execute, one, period, rows
from traceledger.provenance import digest


def start_run(connection, snapshot_id):
    snapshot = one(
        connection, "SELECT * FROM dataset_snapshot WHERE id=:id AND sealed", {"id": snapshot_id}
    )
    if digest(snapshot["manifest"]) != snapshot["manifest_sha256"]:
        raise BusinessError("Snapshot manifest fingerprint mismatch")
    return one(
        connection,
        """INSERT INTO integration.migration_run
        (id,snapshot_id,correlation_id,source_checksum,source_count,mapping_version)
        VALUES (:id,:snapshot,:correlation,:checksum,:count,
            (SELECT mapping_version FROM gl.configuration WHERE id)) RETURNING *""",
        {
            "id": uuid.uuid4(),
            "snapshot": snapshot_id,
            "correlation": uuid.uuid4(),
            "checksum": snapshot["file_sha256"],
            "count": snapshot["source_count"],
        },
    )


def migrate(engine, run_id, *, raise_errors=False):
    # Session lock survives stage commits, disappears on disconnect, and allows restart recovery.
    with engine.connect() as owner:
        locked = execute(
            owner, "SELECT pg_try_advisory_lock(hashtextextended(:id,42))", {"id": str(run_id)}
        ).scalar_one()
        owner.commit()
        if not locked:
            return False
        try:
            with engine.begin() as c:
                run = one(
                    c,
                    "SELECT * FROM integration.migration_run WHERE id=:id FOR UPDATE",
                    {"id": run_id},
                )
                if run["status"] not in ("PENDING", "RUNNING"):
                    return False
                execute(
                    c,
                    """UPDATE integration.migration_run SET status='RUNNING',
attempts=attempts+1,started_at=COALESCE(started_at,now()),error_message=NULL,
                    updated_at=now() WHERE id=:id""",
                    {"id": run_id},
                )
            sid = run["snapshot_id"]
            params = {"run": run_id, "snapshot": sid, "correlation": run["correlation_id"]}
            for stage in ("extract", "stage", "validate", "transform", "load", "integrate"):
                started = time.perf_counter()
                with engine.begin() as c:
                    execute(
                        c,
                        """INSERT INTO integration.migration_stage(run_id,name,status)
                        VALUES (:run,:name,'RUNNING') ON CONFLICT(run_id,name) DO UPDATE
                        SET
status='RUNNING',started_at=now(),finished_at=NULL,error_message=NULL""",
                        {**params, "name": stage},
                    )
                    execute(
                        c,
                        (
                            "UPDATE integration.migration_run SET "
                            "stage=:stage,updated_at=now() WHERE id=:run"
                        ),
                        {**params, "stage": stage},
                    )
                with engine.begin() as c:
                    output = run_stage(c, stage, params)
                # The stage's data commit (including deferred checks) precedes completion.
                with engine.begin() as c:
                    execute(
                        c,
                        """UPDATE integration.migration_stage SET status=:status,
finished_at=CASE WHEN :name='integrate' THEN NULL ELSE clock_timestamp() END,
duration_ms=:ms,input_count=:input,output_count=:output
                        WHERE run_id=:run AND name=:name""",
                        {
                            **params,
                            "name": stage,
                            "status": "RUNNING" if stage == "integrate" else "SUCCEEDED",
                            "ms": Decimal(str((time.perf_counter() - started) * 1000)),
                            "input": run["source_count"],
                            "output": output,
                        },
                    )
            with engine.begin() as c:
                execute(
                    c,
                    """UPDATE integration.migration_run SET status='INTEGRATING',stage='integrate',
                    updated_at=now() WHERE id=:id""",
                    {"id": run_id},
                )
            return True
        except Exception as error:
            message = (
                str(error)[:500]
                if isinstance(error, BusinessError)
                else (
                    "Migration failed; inspect schema, mappings and database "
                    "connectivity before retry"
                )
            )
            with engine.begin() as c:
                execute(
                    c,
                    """UPDATE integration.migration_run SET status='FAILED',
                    error_message=:message,finished_at=clock_timestamp(),updated_at=now() WHERE
                        id=:id""",
                    {"id": run_id, "message": message},
                )
                execute(
                    c,
                    """UPDATE integration.migration_stage
                    SET status='FAILED',error_message=:message,
                    finished_at=clock_timestamp() WHERE run_id=:id AND status='RUNNING'""",
                    {"id": run_id, "message": message},
                )
            if raise_errors:
                raise
            return False
        finally:
            execute(
                owner, "SELECT pg_advisory_unlock(hashtextextended(:id,42))", {"id": str(run_id)}
            )
            owner.commit()


def run_stage(c, stage, p):
    if stage == "extract":
        snapshot = one(c, "SELECT * FROM dataset_snapshot WHERE id=:snapshot AND sealed", p)
        if digest(snapshot["manifest"]) != snapshot["manifest_sha256"]:
            raise BusinessError("Snapshot changed")
        return snapshot["source_count"]
    if stage == "stage":
        execute(
            c,
            """INSERT INTO staging.record(run_id,snapshot_id,source_row_id,disposition,reasons)
            SELECT :run,r.snapshot_id,r.id,r.disposition,COALESCE(q.reasons,'[]'::jsonb)
            FROM source_row r LEFT JOIN quarantine_record q ON
                (r.snapshot_id,r.id)=(q.snapshot_id,q.source_row_id)
            WHERE r.snapshot_id=:snapshot ON CONFLICT DO NOTHING""",
            p,
        )
        for table in ("source_row", "normalized_line", "staging.record"):
            execute(c, f"ANALYZE {table}")
    elif stage == "validate":
        mapped = execute(
            c,
            """SELECT count(*) FROM gl.account_mapping m
            JOIN gl.account d ON d.code=m.debit_account AND d.active
            JOIN gl.account a ON a.code=m.credit_account AND a.active
            WHERE m.version=(SELECT mapping_version FROM integration.migration_run WHERE
                id=:run)""",
            p,
        ).scalar_one()
        if mapped != 4:
            raise BusinessError(
                "Migration account mapping is incomplete or inactive; no financial load performed"
            )
        execute(
            c,
            """UPDATE staging.record s SET disposition='QUARANTINED',
            reasons=s.reasons||'["zero_rounded_amount"]'::jsonb FROM normalized_line n
            WHERE s.run_id=:run AND s.disposition='ACCEPTED' AND n.amount_gbp<=0
            AND (n.snapshot_id,n.source_row_id)=(s.snapshot_id,s.source_row_id)""",
            p,
        )
        # An invoice must have one unambiguous customer/date. Invalid lines remain visible.
        execute(
            c,
            """UPDATE staging.record s SET disposition='QUARANTINED',
            reasons=s.reasons||'["ambiguous_invoice_relationship"]'::jsonb
            FROM normalized_line n WHERE s.run_id=:run AND s.disposition='ACCEPTED'
            AND (n.snapshot_id,n.source_row_id)=(s.snapshot_id,s.source_row_id)
            AND n.invoice_number IN (SELECT invoice_number FROM normalized_line
                WHERE snapshot_id=:snapshot GROUP BY invoice_number
                HAVING count(DISTINCT COALESCE(customer_id,'UNKNOWN'))>1
                    OR count(DISTINCT invoice_at::date)>1)""",
            p,
        )
        # Do not load a partial invoice when any of its original lines was rejected.
        execute(
            c,
            """UPDATE staging.record s SET disposition='QUARANTINED',
            reasons=s.reasons||'["incomplete_source_invoice"]'::jsonb
            FROM normalized_line n WHERE s.run_id=:run AND s.disposition='ACCEPTED'
            AND (n.snapshot_id,n.source_row_id)=(s.snapshot_id,s.source_row_id)
            AND n.invoice_number IN (SELECT btrim(r.canonical_values->'Invoice'->>'value')
                FROM source_row_canonical r JOIN staging.record rejected
                ON (rejected.snapshot_id,rejected.source_row_id)=(r.snapshot_id,r.id)
                WHERE rejected.run_id=:run AND rejected.disposition<>'ACCEPTED')""",
            p,
        )
        execute(
            c,
            """UPDATE integration.migration_run SET
            accepted_count=(SELECT count(*) FROM staging.record WHERE run_id=:run AND
                disposition='ACCEPTED'),
            quarantined_count=(SELECT count(*) FROM staging.record WHERE run_id=:run AND
                disposition='QUARANTINED'),
            excluded_count=(SELECT count(*) FROM staging.record WHERE run_id=:run AND
                disposition='EXCLUDED') WHERE id=:run""",
            p,
        )
    elif stage == "transform":
        # Stable target keys use the immutable snapshot plus invoice/customer/product identity.
        execute(
            c,
            """INSERT INTO erp.customer(id,source_key,name,metadata_origin)
            SELECT md5(:snapshot||':customer:'||COALESCE(n.customer_id,'UNKNOWN'))::uuid,
                :snapshot||':'||COALESCE(n.customer_id,'UNKNOWN'),
                'Source customer '||COALESCE(n.customer_id,'UNKNOWN'),'SIMULATED_LABEL'
            FROM normalized_line n JOIN staging.record s ON
                (s.snapshot_id,s.source_row_id)=(n.snapshot_id,n.source_row_id)
            WHERE s.run_id=:run AND s.disposition='ACCEPTED' GROUP BY n.customer_id
            ON CONFLICT DO NOTHING""",
            p,
        )
        execute(
            c,
            """INSERT INTO erp.product(id,source_key,description,unit_price,metadata_origin)
            SELECT md5(:snapshot||':product:'||n.stock_code)::uuid,:snapshot||':'||n.stock_code,
                COALESCE(min(n.description),'SIMULATED label: source description missing'),
                min(n.unit_price),'SOURCE_NORMALIZED_WITH_SIMULATED_FALLBACK_LABEL'
            FROM normalized_line n JOIN staging.record s ON
                (s.snapshot_id,s.source_row_id)=(n.snapshot_id,n.source_row_id)
            WHERE s.run_id=:run AND s.disposition='ACCEPTED' GROUP BY n.stock_code
            ON CONFLICT DO NOTHING""",
            p,
        )
    elif stage == "load":
        today = date.today()
        period(c, today)
        execute(
            c,
            """INSERT INTO erp.invoice(id,customer_id,source_snapshot_id,source_invoice_number,
migration_run_id,amount,document_date,posting_date,due_date,correlation_id,metadata_origin)
            SELECT md5(:snapshot||':invoice:'||n.invoice_number)::uuid,
                md5(:snapshot||':customer:'||COALESCE(n.customer_id,'UNKNOWN'))::uuid,
                :snapshot,n.invoice_number,:run,sum(n.amount_gbp),min(n.invoice_at)::date,
:today,min(n.invoice_at)::date+30,:correlation,'HISTORICAL_MIGRATION_SIMULATED_POSTING'
            FROM normalized_line n JOIN staging.record s ON
                (s.snapshot_id,s.source_row_id)=(n.snapshot_id,n.source_row_id)
            WHERE s.run_id=:run AND s.disposition='ACCEPTED' GROUP BY
                n.invoice_number,n.customer_id
            ON CONFLICT DO NOTHING""",
            {**p, "today": today},
        )
        execute(
            c,
            """INSERT INTO erp.invoice_line(id,invoice_id,product_id,quantity,unit_price,amount,
            source_snapshot_id,source_row_id)
            SELECT md5(:snapshot||':line:'||n.source_row_id)::uuid,
                md5(:snapshot||':invoice:'||n.invoice_number)::uuid,
md5(:snapshot||':product:'||n.stock_code)::uuid,n.quantity,n.unit_price,n.amount_gbp,
                n.snapshot_id,n.source_row_id FROM normalized_line n JOIN staging.record s ON
                (s.snapshot_id,s.source_row_id)=(n.snapshot_id,n.source_row_id)
            WHERE s.run_id=:run AND s.disposition='ACCEPTED'
            AND NOT EXISTS(SELECT 1 FROM erp.invoice_line existing
                WHERE (existing.source_snapshot_id,existing.source_row_id)=
                    (n.snapshot_id,n.source_row_id)) ON CONFLICT DO NOTHING""",
            p,
        )
        execute(
            c,
            """UPDATE staging.record s SET target_invoice_id=l.invoice_id
            FROM erp.invoice_line l WHERE s.run_id=:run AND s.disposition='ACCEPTED'
            AND (s.snapshot_id,s.source_row_id)=(l.source_snapshot_id,l.source_row_id)""",
            p,
        )
    elif stage == "integrate":
        execute(
            c,
            """INSERT INTO integration.event(id,event_type,boundary,source_entity_type,
source_entity_id,customer_id,invoice_id,amount,posting_date,period_code,correlation_id,
            migration_run_id,idempotency_key,mapping_version)
            SELECT
                gen_random_uuid(),'INVOICE_CREATED','ERP_AR','invoice',i.id,i.customer_id,i.id,
                i.amount,i.posting_date,to_char(i.posting_date,'YYYY-MM'),i.correlation_id,
                i.migration_run_id,'ERP_AR:INVOICE_CREATED:'||i.id,
                (SELECT mapping_version FROM integration.migration_run WHERE id=:run)
            FROM erp.invoice i WHERE i.source_snapshot_id=:snapshot ON CONFLICT DO NOTHING""",
            p,
        )
    return execute(
        c, "SELECT count(*) FROM staging.record WHERE run_id=:run AND disposition='ACCEPTED'", p
    ).scalar_one()


def reconciliation(c, run_id):
    run = one(c, "SELECT * FROM integration.migration_run WHERE id=:id", {"id": run_id})
    p = {"run": run_id, "snapshot": run["snapshot_id"]}
    metrics = one(
        c,
        """WITH eligible AS (
        SELECT s.source_row_id,n.amount_gbp,n.quantity,n.unit_price
        FROM staging.record s JOIN normalized_line n
        ON (s.snapshot_id,s.source_row_id)=(n.snapshot_id,n.source_row_id)
        WHERE s.run_id=:run AND s.disposition='ACCEPTED'
    ), docs AS (SELECT DISTINCT target_invoice_id id FROM staging.record
        WHERE run_id=:run AND disposition='ACCEPTED')
    SELECT (SELECT count(*) FROM staging.record WHERE run_id=:run) staged_lines,
        (SELECT count(*) FROM eligible) eligible_lines,
        (SELECT count(*) FROM erp.invoice_line l JOIN eligible e ON
            e.source_row_id=l.source_row_id
            WHERE l.source_snapshot_id=:snapshot) migrated_lines,
        (SELECT COALESCE(sum(amount_gbp),0) FROM eligible) expected_amount,
        (SELECT count(*) FROM eligible e JOIN erp.invoice_line l ON
            l.source_row_id=e.source_row_id AND l.source_snapshot_id=:snapshot
            WHERE l.amount<>e.amount_gbp OR l.quantity<>e.quantity OR
                l.unit_price<>e.unit_price)
                mismatched_lines,
        (SELECT COALESCE(sum(l.amount),0) FROM erp.invoice_line l JOIN eligible e
            ON e.source_row_id=l.source_row_id WHERE l.source_snapshot_id=:snapshot)
                target_amount,
        (SELECT count(*) FROM erp.invoice WHERE id IN(SELECT id FROM docs)) target_documents,
        (SELECT count(*) FROM ar.entry WHERE invoice_id IN(SELECT id FROM docs)) ar_entries,
        (SELECT count(*) FROM ar.entry WHERE invoice_id IN(SELECT id FROM docs)
            AND transaction_type='INVOICE_CREATED') invoice_postings,
        (SELECT COALESCE(sum(amount),0) FROM ar.entry WHERE invoice_id IN(SELECT id FROM docs)
            AND transaction_type='INVOICE_CREATED') invoice_posted_amount,
        (SELECT count(*) FROM gl.journal j JOIN ar.entry a ON a.id=j.ar_entry_id
            WHERE a.invoice_id IN(SELECT id FROM docs) AND a.transaction_type='INVOICE_CREATED'
            AND j.posting_status='POSTED') invoice_journals,
        (SELECT count(*) FROM gl.journal j JOIN ar.entry a ON a.id=j.ar_entry_id
            WHERE a.invoice_id IN(SELECT id FROM docs) AND j.posting_status='POSTED')
                gl_journals,
        (SELECT count(*) FROM integration.event WHERE invoice_id IN(SELECT id FROM docs))
            events,
        (SELECT count(*) FROM integration.event WHERE invoice_id IN(SELECT id FROM docs)
            AND status='PROCESSED') processed_events,
        (SELECT count(*) FROM integration.event WHERE invoice_id IN(SELECT id FROM docs)
            AND status IN('FAILED','DEAD_LETTERED')) failed_events,
        (SELECT count(*) FROM integration.event WHERE invoice_id IN(SELECT id FROM docs)
            AND status IN('PENDING','PROCESSING')) pending_events,
        (SELECT COALESCE(sum(amount),0) FROM ar.entry WHERE invoice_id IN(SELECT id FROM docs))
            ar_balance,
        (SELECT COALESCE(sum(l.debit-l.credit),0) FROM gl.journal_line l JOIN gl.journal j ON
            j.id=l.journal_id
            JOIN ar.entry a ON a.id=j.ar_entry_id WHERE a.invoice_id IN(SELECT id FROM docs)
            AND j.posting_status='POSTED' AND l.account_code='1100') gl_ar_balance,
        (SELECT count(*) FROM (SELECT event_id FROM ar.entry WHERE invoice_id IN(SELECT id FROM
            docs)
            GROUP BY event_id HAVING count(*)>1) duplicates) duplicate_effects,
        (SELECT COALESCE(sum(l.debit-l.credit),0) FROM gl.journal_line l JOIN gl.journal j ON
            j.id=l.journal_id
            JOIN ar.entry a ON a.id=j.ar_entry_id WHERE a.invoice_id IN(SELECT id FROM docs))
                journal_variance,
        (SELECT count(*) FROM eligible e WHERE EXISTS(SELECT 1 FROM erp.invoice_line l
            JOIN ar.entry a ON a.invoice_id=l.invoice_id JOIN gl.journal j ON j.ar_entry_id=a.id
            WHERE l.source_snapshot_id=:snapshot AND l.source_row_id=e.source_row_id
            AND j.posting_status='POSTED')) traceable_lines""",
        p,
    )
    metrics.update(
        source_lines=run["source_count"],
        accepted_lines=run["accepted_count"],
        quarantined_lines=run["quarantined_count"],
        excluded_lines=run["excluded_count"],
    )
    metrics["financial_variance"] = metrics["target_amount"] - metrics["expected_amount"]
    metrics["ar_gl_variance"] = metrics["ar_balance"] - metrics["gl_ar_balance"]
    metrics["population_balances"] = (
        metrics["accepted_lines"] + metrics["quarantined_lines"] + metrics["excluded_lines"]
        == metrics["source_lines"]
        == metrics["staged_lines"]
    )
    metrics["passed"] = (
        metrics["population_balances"]
        and metrics["migrated_lines"] == metrics["eligible_lines"] == metrics["traceable_lines"]
        and metrics["financial_variance"] == 0
        and metrics["mismatched_lines"] == 0
        and metrics["invoice_posted_amount"] == metrics["expected_amount"]
        and metrics["ar_gl_variance"] == 0
        and metrics["journal_variance"] == 0
        and metrics["duplicate_effects"] == 0
        and metrics["failed_events"] == 0
        and metrics["pending_events"] == 0
        and metrics["target_documents"]
        == metrics["invoice_postings"]
        == metrics["invoice_journals"]
    )
    return metrics


def finish_runs(engine):
    with engine.connect() as c:
        ids = rows(c, "SELECT id FROM integration.migration_run WHERE status='INTEGRATING'")
    for item in ids:
        with engine.begin() as c:
            run = one(c, "SELECT * FROM integration.migration_run WHERE id=:id FOR UPDATE", item)
            if run["status"] != "INTEGRATING":
                continue
            active = execute(
                c,
                """SELECT EXISTS(SELECT 1 FROM integration.event e
                JOIN erp.invoice i ON i.id=e.invoice_id WHERE i.source_snapshot_id=:snapshot
                AND e.status IN ('PENDING','PROCESSING','FAILED'))""",
                {"snapshot": run["snapshot_id"]},
            ).scalar_one()
            if active:
                continue
            started = time.perf_counter()
            started_at = datetime.now(UTC)
            metrics = reconciliation(c, run["id"])
            reconciled_at = datetime.now(UTC)
            reconciliation_ms = Decimal(str((time.perf_counter() - started) * 1000))
            report_started = time.perf_counter()
            encoded = json.dumps(metrics, default=str)
            status = "SUCCEEDED" if metrics["passed"] else "FAILED"
            execute(
                c,
                """UPDATE integration.migration_stage SET status=:status,
                finished_at=:finished,duration_ms=extract(epoch FROM
                    (CAST(:finished AS timestamptz)-started_at))*1000,
                output_count=:count WHERE run_id=:id AND name='integrate'""",
                {**item, "status": status, "finished": started_at, "count": metrics["gl_journals"]},
            )
            execute(
                c,
                """INSERT INTO assurance.reconciliation(run_id,metrics,passed)
                VALUES (:id,CAST(:metrics AS jsonb),:passed) ON CONFLICT(run_id) DO UPDATE
                SET
metrics=EXCLUDED.metrics,passed=EXCLUDED.passed,created_at=clock_timestamp()""",
                {**item, "metrics": encoded, "passed": metrics["passed"]},
            )
            for name, begin, end_time, duration in [
                ("reconcile", started_at, reconciled_at, reconciliation_ms),
                (
                    "report",
                    reconciled_at,
                    datetime.now(UTC),
                    Decimal(str((time.perf_counter() - report_started) * 1000)),
                ),
            ]:
                execute(
                    c,
                    """INSERT INTO integration.migration_stage
(run_id,name,status,input_count,output_count,started_at,finished_at,duration_ms)
                    VALUES (:id,:name,:status,:input,:output,:started,:finished,:ms)
                    ON CONFLICT(run_id,name) DO UPDATE SET status=EXCLUDED.status,
                    started_at=EXCLUDED.started_at,finished_at=EXCLUDED.finished_at,
                    duration_ms=EXCLUDED.duration_ms,input_count=EXCLUDED.input_count,
                    output_count=EXCLUDED.output_count""",
                    {
                        **item,
                        "name": name,
                        "status": status,
                        "input": metrics["eligible_lines"],
                        "output": metrics["migrated_lines"],
                        "started": begin,
                        "finished": end_time,
                        "ms": duration,
                    },
                )
            execute(
                c,
                """UPDATE integration.migration_run SET status=:status,stage='report',
                metrics=CAST(:metrics AS
                    jsonb),finished_at=clock_timestamp(),updated_at=clock_timestamp(),
                error_message=:error WHERE id=:id""",
                {
                    **item,
                    "status": status,
                    "metrics": encoded,
                    "error": None
                    if metrics["passed"]
                    else (
                        "Reconciliation failed; inspect saved discrepancies and "
                        "integration exceptions"
                    ),
                },
            )


def run_next(engine):
    with engine.connect() as c:
        candidates = rows(
            c,
            """SELECT id FROM integration.migration_run WHERE status IN('PENDING','RUNNING')
            ORDER BY created_at LIMIT 10""",
        )
    for item in candidates:
        if migrate(engine, item["id"]):
            return True
    return False
