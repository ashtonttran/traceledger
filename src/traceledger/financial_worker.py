"""Durable, at-least-once outbox delivery with idempotent financial effects.

Each boundary commits separately. Row locks cover processing and financial effects;
a dead worker rolls back its unfinished transaction, leaving an immediately retryable event.
"""

import socket
import threading
import time
import uuid

from sqlalchemy.exc import OperationalError, SQLAlchemyError

from traceledger.db import make_engine
from traceledger.finance import BusinessError, emit, execute, one, rows

MAX_RETRIES = 3


def process_ar(connection, event):
    existing = rows(connection, "SELECT id FROM ar.entry WHERE event_id=:id", {"id": event["id"]})
    if existing:
        return
    kind = event["event_type"]
    amount, unapplied, reversal = 0, 0, None
    if kind == "INVOICE_CREATED":
        amount = event["amount"]
    elif kind == "RECEIPT_RECORDED":
        unapplied = event["amount"]
    elif kind == "RECEIPT_ALLOCATED":
        amount, unapplied = -event["amount"], -event["amount"]
    elif kind == "CREDIT_MEMO_POSTED":
        amount = -event["amount"]
    elif kind == "TRANSACTION_REVERSED":
        original = one(
            connection,
            "SELECT * FROM ar.entry WHERE id=:id",
            {"id": uuid.UUID(event["payload"]["reversal_of"])},
        )
        amount, unapplied, reversal = (
            -original["amount"],
            -original["unapplied_amount"],
            original["id"],
        )
    else:
        raise BusinessError("Unsupported financial event type")
    id_ = uuid.uuid4()
    execute(
        connection,
        """INSERT INTO ar.entry
        (id,customer_id,invoice_id,receipt_id,source_document_id,transaction_type,amount,
unapplied_amount,posting_date,period_code,correlation_id,event_id,migration_run_id,reversal_of)
        VALUES (:id,:customer,:invoice,:receipt,:source,:kind,:amount,:unapplied,:date,:period,
         :c,:event,:run,:reversal)""",
        {
            "id": id_,
            "customer": event["customer_id"],
            "invoice": event["invoice_id"],
            "receipt": event["receipt_id"],
            "source": event["source_entity_id"],
            "kind": kind,
            "amount": amount,
            "unapplied": unapplied,
            "date": event["posting_date"],
            "period": event["period_code"],
            "c": event["correlation_id"],
            "event": event["id"],
            "run": event["migration_run_id"],
            "reversal": reversal,
        },
    )
    emit(
        connection,
        "INVOICE_POSTED" if kind == "INVOICE_CREATED" else kind,
        "ar_entry",
        id_,
        event["customer_id"],
        event["amount"],
        event["posting_date"],
        event["correlation_id"],
        invoice_id=event["invoice_id"],
        receipt_id=event["receipt_id"],
        migration_run_id=event["migration_run_id"],
        causation_id=event["id"],
        boundary="AR_GL",
        mapping=event["mapping_version"],
        payload=event["payload"],
    )


def process_gl(connection, event):
    if rows(connection, "SELECT id FROM gl.journal WHERE event_id=:id", {"id": event["id"]}):
        return
    p = one(
        connection,
        "SELECT status FROM gl.accounting_period WHERE code=:code FOR SHARE",
        {"code": event["period_code"]},
    )
    if p["status"] != "OPEN":
        raise BusinessError("Accounting period is closed")
    entry = one(
        connection, "SELECT * FROM ar.entry WHERE id=:id", {"id": event["source_entity_id"]}
    )
    reversal = event["payload"].get("journal_reversal_of")
    mapping = None
    if not reversal:
        mappings = rows(
            connection,
            """SELECT m.* FROM gl.account_mapping m
            JOIN gl.account d ON d.code=m.debit_account AND d.active
            JOIN gl.account c ON c.code=m.credit_account AND c.active
            WHERE m.version=:version AND m.event_type=:type""",
            {
                "version": event["mapping_version"],
                "type": (
                    "INVOICE_CREATED"
                    if event["event_type"] == "INVOICE_POSTED"
                    else event["event_type"]
                ),
            },
        )
        if not mappings:
            raise BusinessError("Missing or inactive account mapping; no journal was posted")
        mapping = mappings[0]
    id_ = uuid.uuid4()
    execute(
        connection,
        "INSERT INTO gl.posting_batch(id,event_id) VALUES (:id,:event)",
        {"id": id_, "event": event["id"]},
    )
    execute(
        connection,
        """INSERT INTO gl.journal
        (id,batch_id,source_document_id,accounting_date,period_code,correlation_id,event_id,
         ar_entry_id,migration_run_id,reversal_of,mapping_version)
        VALUES (:id,:id,:source,:date,:period,:c,:event,:entry,:run,:reversal,:version)""",
        {
            "id": id_,
            "source": entry["source_document_id"],
            "date": event["posting_date"],
            "period": event["period_code"],
            "c": event["correlation_id"],
            "event": event["id"],
            "entry": entry["id"],
            "run": event["migration_run_id"],
            "reversal": uuid.UUID(reversal) if reversal else None,
            "version": event["mapping_version"],
        },
    )
    if reversal:
        execute(
            connection,
            """INSERT INTO gl.journal_line
            (id,journal_id,account_code,debit,credit,description)
            SELECT gen_random_uuid(),:id,account_code,credit,debit,'Reversal: '||description
            FROM gl.journal_line WHERE journal_id=:original""",
            {"id": id_, "original": uuid.UUID(reversal)},
        )
    else:
        execute(
            connection,
            """INSERT INTO gl.journal_line
            (id,journal_id,account_code,debit,credit,description) VALUES
            (gen_random_uuid(),:id,:debit,:amount,0,:description),
            (gen_random_uuid(),:id,:credit,0,:amount,:description)""",
            {
                "id": id_,
                "debit": mapping["debit_account"],
                "credit": mapping["credit_account"],
                "amount": event["amount"],
                "description": event["event_type"],
            },
        )
    execute(
        connection,
        "UPDATE gl.journal SET posting_status='POSTED',updated_at=now() WHERE id=:id",
        {"id": id_},
    )
    emit(
        connection,
        "JOURNAL_POSTED",
        "journal",
        id_,
        event["customer_id"],
        event["amount"],
        event["posting_date"],
        event["correlation_id"],
        invoice_id=event["invoice_id"],
        receipt_id=event["receipt_id"],
        migration_run_id=event["migration_run_id"],
        causation_id=event["id"],
        boundary="NOTICE",
        key=f"journal:{id_}",
    )


def process_events(engine, batch_size=250):
    """A bounded batch with per-event savepoints; unrelated events survive a bad mapping."""
    count = 0
    with engine.begin() as connection:
        events = rows(
            connection,
            """SELECT * FROM integration.event
            WHERE status IN ('PENDING','FAILED') AND available_at<=now() AND retry_count<:max
            ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT :size""",
            {"size": batch_size, "max": MAX_RETRIES},
        )
        for event in events:
            try:
                with connection.begin_nested():
                    execute(
                        connection,
                        (
                            "UPDATE integration.event SET status='PROCESSING',updated_at=now() "
                            "WHERE id=:id"
                        ),
                        {"id": event["id"]},
                    )
                    execute(
                        connection,
                        (
                            "INSERT INTO integration.event_history(event_id,status) VALUES "
                            "(:id,'PROCESSING')"
                        ),
                        {"id": event["id"]},
                    )
                    if event["boundary"] == "ERP_AR":
                        process_ar(connection, event)
                    elif event["boundary"] == "AR_GL":
                        process_gl(connection, event)
                    execute(
                        connection,
                        """UPDATE integration.event SET status='PROCESSED',
                        error_details=NULL,processed_at=now(),updated_at=now() WHERE id=:id""",
                        {"id": event["id"]},
                    )
                    execute(
                        connection,
                        (
                            "INSERT INTO integration.event_history(event_id,status) VALUES "
                            "(:id,'PROCESSED')"
                        ),
                        {"id": event["id"]},
                    )
            except (BusinessError, SQLAlchemyError, KeyError, ValueError) as error:
                permanent = isinstance(error, (BusinessError, KeyError, ValueError))
                dead = permanent or event["retry_count"] + 1 >= MAX_RETRIES
                status = "DEAD_LETTERED" if dead else "FAILED"
                message = (
                    str(error)
                    if isinstance(error, BusinessError)
                    else "Database posting failed; inspect configuration and retry"
                )
                execute(
                    connection,
                    """UPDATE integration.event SET status=:status,
                    retry_count=retry_count+1,error_details=:message,updated_at=now(),
                    available_at=now()+interval '2 seconds' WHERE id=:id""",
                    {"id": event["id"], "status": status, "message": message},
                )
                execute(
                    connection,
                    """INSERT INTO integration.event_history(event_id,status,message)
                    VALUES (:id,:status,:message)""",
                    {"id": event["id"], "status": status, "message": message},
                )
                if dead:
                    execute(
                        connection,
                        """INSERT INTO integration.dead_letter(event_id,reason)
                        VALUES (:id,:reason) ON CONFLICT DO NOTHING""",
                        {"id": event["id"], "reason": message},
                    )
            count += 1
    return count


def retry_event(connection, id_):
    event = one(connection, "SELECT * FROM integration.event WHERE id=:id FOR UPDATE", {"id": id_})
    if event["status"] not in ("FAILED", "DEAD_LETTERED"):
        raise BusinessError("Only failed or dead-lettered events can be retried")
    execute(
        connection,
        """UPDATE integration.event SET status='PENDING',retry_count=0,
        available_at=now(),updated_at=now() WHERE id=:id""",
        {"id": id_},
    )
    execute(
        connection,
        (
            "INSERT INTO integration.event_history(event_id,status,message) "
            "VALUES (:id,'PENDING','Operator requested retry')"
        ),
        {"id": id_},
    )
    return {"id": id_, "status": "PENDING"}


def drain(engine, max_batches=10000):
    """Deterministic developer/test helper; runtime uses the continuously running worker."""
    for _ in range(max_batches):
        if not process_events(engine, 1000):
            break


def main():
    from traceledger.migration import finish_runs, run_next

    engine = make_engine()
    worker_id = f"finance-{socket.gethostname()}"
    stop = threading.Event()

    def heartbeat():
        while not stop.is_set():
            try:
                with engine.begin() as c:
                    execute(
                        c,
                        """INSERT INTO integration.worker(id) VALUES (:id)
                        ON CONFLICT(id) DO UPDATE SET last_seen_at=now()""",
                        {"id": worker_id},
                    )
            except SQLAlchemyError:
                pass
            stop.wait(5)

    threading.Thread(target=heartbeat, daemon=True).start()
    while True:
        try:
            with engine.begin() as connection:
                execute(
                    connection,
                    """INSERT INTO integration.worker(id) VALUES (:id)
                    ON CONFLICT(id) DO UPDATE SET last_seen_at=now()""",
                    {"id": worker_id},
                )
            worked = run_next(engine)
            worked = process_events(engine, 500) or worked
            finish_runs(engine)
        except OperationalError:
            print("Financial worker waiting for database connectivity", flush=True)
            worked = False
        except SQLAlchemyError:
            print(
                "Financial worker encountered a database error; saved work remains available",
                flush=True,
            )
            worked = False
        if not worked:
            time.sleep(1)


if __name__ == "__main__":
    main()
