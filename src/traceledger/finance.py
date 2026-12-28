"""Exact-money business operations. Business documents and outbox share one transaction."""

import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

from sqlalchemy import text


class BusinessError(ValueError):
    """An explicit, safe-to-display business rejection."""


def rows(connection, sql, params=None):
    return [dict(r) for r in connection.execute(text(sql), params or {}).mappings()]


def one(connection, sql, params=None):
    result = rows(connection, sql, params)
    if not result:
        raise BusinessError("Record not found")
    return result[0]


def execute(connection, sql, params=None):
    return connection.execute(text(sql), params or {})


def money(value, *, price=False):
    # Reject JSON floats: callers must submit decimal strings, never binary approximations.
    if isinstance(value, (float, bool)):
        raise BusinessError("Send financial amounts as decimal strings")
    try:
        number = Decimal(value)
        if not number.is_finite() or number <= 0 or number >= Decimal("1e18"):
            raise BusinessError("Amount must be positive and below 10^18")
        places = 6 if price else 2
        if number.as_tuple().exponent < -places:
            raise BusinessError(f"Amount supports at most {places} decimal places")
        return number
    except (InvalidOperation, TypeError):
        raise BusinessError("Invalid decimal amount") from None


def line_total(quantity, price):
    if isinstance(quantity, bool) or not isinstance(quantity, int) or not 0 < quantity <= 10**9:
        raise BusinessError("Quantity must be a positive integer at most one billion")
    with localcontext() as ctx:
        ctx.prec = 50
        result = (quantity * money(price, price=True)).quantize(Decimal(".01"), ROUND_HALF_UP)
    if result <= 0 or result >= Decimal("1e24"):
        raise BusinessError("Rounded line amount is outside the supported range")
    return result


def period(connection, posting_date):
    """Create a simulated monthly period on first use; never reopen an existing period."""
    start = posting_date.replace(day=1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    code = start.strftime("%Y-%m")
    execute(
        connection,
        """INSERT INTO gl.accounting_period(code,starts_on,ends_on)
        VALUES (:code,:start,:end) ON CONFLICT(code) DO NOTHING""",
        {"code": code, "start": start, "end": end},
    )
    p = one(
        connection, "SELECT * FROM gl.accounting_period WHERE code=:code FOR SHARE", {"code": code}
    )
    if p["status"] != "OPEN":
        raise BusinessError("Accounting period is closed")
    return code


def emit(
    connection,
    kind,
    entity_type,
    entity_id,
    customer_id,
    amount,
    posting_date,
    correlation_id,
    *,
    invoice_id=None,
    receipt_id=None,
    migration_run_id=None,
    causation_id=None,
    boundary="ERP_AR",
    payload=None,
    key=None,
    mapping=None,
):
    import json

    if mapping is None:
        mapping = execute(
            connection, "SELECT mapping_version FROM gl.configuration WHERE id"
        ).scalar_one()
    event_id = uuid.uuid4()
    execute(
        connection,
        """INSERT INTO integration.event
        (id,event_type,boundary,source_entity_type,source_entity_id,customer_id,invoice_id,
receipt_id,amount,posting_date,period_code,correlation_id,causation_id,migration_run_id,
         payload,idempotency_key,mapping_version)
        VALUES (:id,:kind,:boundary,:entity_type,:entity,:customer,:invoice,:receipt,:amount,
         :date,:period,:correlation,:cause,:run,CAST(:payload AS jsonb),:key,:mapping)
        ON CONFLICT(idempotency_key) DO NOTHING""",
        {
            "id": event_id,
            "kind": kind,
            "boundary": boundary,
            "entity_type": entity_type,
            "entity": entity_id,
            "customer": customer_id,
            "invoice": invoice_id,
            "receipt": receipt_id,
            "amount": amount,
            "date": posting_date,
            "period": period(connection, posting_date),
            "correlation": correlation_id,
            "cause": causation_id,
            "run": migration_run_id,
            "payload": json.dumps(payload or {}),
            "key": key or f"{boundary}:{kind}:{entity_id}",
            "mapping": mapping,
        },
    )
    return event_id


def create_customer(connection, name, key=None):
    if not name.strip():
        raise BusinessError("Customer name is required")
    id_ = uuid.uuid4()
    return one(
        connection,
        """INSERT INTO erp.customer(id,source_key,name)
        VALUES (:id,:key,:name) RETURNING *""",
        {"id": id_, "key": key or f"SIMULATED:{id_}", "name": name.strip()},
    )


def create_product(connection, description, unit_price):
    if not description.strip():
        raise BusinessError("Product description is required")
    id_ = uuid.uuid4()
    return one(
        connection,
        """INSERT INTO erp.product(id,source_key,description,unit_price)
        VALUES (:id,:key,:description,:price) RETURNING *""",
        {
            "id": id_,
            "key": f"SIMULATED:{id_}",
            "description": description.strip(),
            "price": money(unit_price, price=True),
        },
    )


def create_order(connection, customer_id):
    one(connection, "SELECT id FROM erp.customer WHERE id=:id", {"id": customer_id})
    return one(
        connection,
        """INSERT INTO erp.sales_order(id,customer_id,correlation_id)
        VALUES (:id,:customer,:correlation) RETURNING *""",
        {"id": uuid.uuid4(), "customer": customer_id, "correlation": uuid.uuid4()},
    )


def save_line(connection, order_id, product_id, quantity, unit_price, line_id=None):
    order = one(
        connection, "SELECT * FROM erp.sales_order WHERE id=:id FOR UPDATE", {"id": order_id}
    )
    if order["status"] != "DRAFT":
        raise BusinessError("Only draft order lines can change")
    one(connection, "SELECT id FROM erp.product WHERE id=:id AND active", {"id": product_id})
    total = line_total(quantity, unit_price)
    params = {
        "id": line_id or uuid.uuid4(),
        "order": order_id,
        "product": product_id,
        "quantity": quantity,
        "price": money(unit_price, price=True),
        "amount": total,
    }
    if line_id:
        return one(
            connection,
            """UPDATE erp.order_line SET product_id=:product,
            quantity=:quantity,unit_price=:price,amount=:amount,updated_at=now()
            WHERE id=:id AND order_id=:order RETURNING *""",
            params,
        )
    return one(
        connection,
        """INSERT INTO erp.order_line
        (id,order_id,product_id,quantity,unit_price,amount)
        VALUES (:id,:order,:product,:quantity,:price,:amount) RETURNING *""",
        params,
    )


def transition_order(connection, order_id, action, posting_date=None):
    order = one(
        connection, "SELECT * FROM erp.sales_order WHERE id=:id FOR UPDATE", {"id": order_id}
    )
    expected = {
        "approve": ("DRAFT", "APPROVED"),
        "fulfill": ("APPROVED", "FULFILLED"),
        "invoice": ("FULFILLED", "INVOICED"),
    }
    if action == "cancel":
        if order["status"] not in ("DRAFT", "APPROVED"):
            raise BusinessError("Only draft or approved unfulfilled orders can be cancelled")
        target = "CANCELLED"
    else:
        if action not in expected or order["status"] != expected[action][0]:
            raise BusinessError("Invalid order state transition")
        target = expected[action][1]
    lines = rows(
        connection, "SELECT * FROM erp.order_line WHERE order_id=:id ORDER BY id", {"id": order_id}
    )
    if action != "cancel" and not lines:
        raise BusinessError("An order needs at least one line")
    result = None
    if action == "fulfill":
        execute(
            connection,
            "INSERT INTO erp.fulfillment(id,order_id) VALUES (:id,:order)",
            {"id": uuid.uuid4(), "order": order_id},
        )
    if action == "invoice":
        posting_date = posting_date or date.today()
        id_ = uuid.uuid4()
        with localcontext() as context:
            context.prec = 50
            amount = sum((x["amount"] for x in lines), Decimal(0))
        if amount >= Decimal("1e24"):
            raise BusinessError("Invoice total exceeds the supported range")
        result = one(
            connection,
            """INSERT INTO erp.invoice
            (id,customer_id,order_id,amount,document_date,posting_date,due_date,correlation_id)
            VALUES (:id,:customer,:order,:amount,:date,:date,:due,:correlation) RETURNING *""",
            {
                "id": id_,
                "customer": order["customer_id"],
                "order": order_id,
                "amount": amount,
                "date": posting_date,
                "due": posting_date + timedelta(days=30),
                "correlation": order["correlation_id"],
            },
        )
        execute(
            connection,
            """INSERT INTO erp.invoice_line
            (id,invoice_id,product_id,quantity,unit_price,amount)
            SELECT gen_random_uuid(),:invoice,product_id,quantity,unit_price,amount
            FROM erp.order_line WHERE order_id=:order""",
            {"invoice": id_, "order": order_id},
        )
        emit(
            connection,
            "INVOICE_CREATED",
            "invoice",
            id_,
            order["customer_id"],
            amount,
            posting_date,
            order["correlation_id"],
            invoice_id=id_,
        )
    updated = one(
        connection,
        """UPDATE erp.sales_order SET status=:status,updated_at=now()
        WHERE id=:id RETURNING *""",
        {"id": order_id, "status": target},
    )
    return result or updated


def ensure_settled(connection, invoice_id=None, receipt_id=None):
    pending = execute(
        connection,
        """SELECT EXISTS(SELECT 1 FROM integration.event
        WHERE boundary='ERP_AR' AND status<>'PROCESSED'
        AND ((CAST(:invoice AS uuid) IS NOT NULL AND invoice_id=CAST(:invoice AS uuid))
          OR (CAST(:receipt AS uuid) IS NOT NULL AND receipt_id=CAST(:receipt AS uuid))))""",
        {
            "invoice": str(invoice_id) if invoice_id else None,
            "receipt": str(receipt_id) if receipt_id else None,
        },
    ).scalar_one()
    if pending:
        raise BusinessError("Wait for pending financial events to post, or resolve failed events")


def record_receipt(connection, customer_id, amount, posting_date):
    amount = money(amount)
    one(connection, "SELECT id FROM erp.customer WHERE id=:id", {"id": customer_id})
    id_, correlation = uuid.uuid4(), uuid.uuid4()
    result = one(
        connection,
        """INSERT INTO erp.cash_receipt
        (id,customer_id,amount,posting_date,correlation_id) VALUES
            (:id,:customer,:amount,:date,:c)
        RETURNING *""",
        {
            "id": id_,
            "customer": customer_id,
            "amount": amount,
            "date": posting_date,
            "c": correlation,
        },
    )
    emit(
        connection,
        "RECEIPT_RECORDED",
        "receipt",
        id_,
        customer_id,
        amount,
        posting_date,
        correlation,
        receipt_id=id_,
    )
    return result


def adjust_invoice(connection, invoice_id, amount, posting_date, *, receipt_id=None, reason=None):
    # A common lock order serializes allocations/credits/reversals against the same invoice.
    invoice = one(
        connection, "SELECT * FROM erp.invoice WHERE id=:id FOR UPDATE", {"id": invoice_id}
    )
    ensure_settled(connection, invoice_id=invoice_id, receipt_id=receipt_id)
    balance = execute(
        connection, "SELECT balance FROM ar.invoice_balance WHERE id=:id", {"id": invoice_id}
    ).scalar_one()
    amount = money(amount)
    if amount > balance:
        raise BusinessError("Amount exceeds the posted open invoice balance")
    if posting_date < invoice["posting_date"]:
        raise BusinessError("Adjustment cannot predate the invoice")
    id_, correlation = uuid.uuid4(), invoice["correlation_id"]
    params = {
        "id": id_,
        "invoice": invoice_id,
        "amount": amount,
        "date": posting_date,
        "c": correlation,
    }
    if receipt_id:
        receipt = one(
            connection, "SELECT * FROM erp.cash_receipt WHERE id=:id FOR UPDATE", {"id": receipt_id}
        )
        # Another invoice may have waited for this shared receipt lock. Recheck after it.
        ensure_settled(connection, invoice_id=invoice_id, receipt_id=receipt_id)
        if receipt["customer_id"] != invoice["customer_id"]:
            raise BusinessError("Receipt and invoice must have the same customer")
        if posting_date < receipt["posting_date"]:
            raise BusinessError("Allocation cannot predate the receipt")
        available = execute(
            connection,
            "SELECT COALESCE(sum(unapplied_amount),0) FROM ar.entry WHERE receipt_id=:id",
            {"id": receipt_id},
        ).scalar_one()
        if amount > available:
            raise BusinessError("Allocation exceeds unapplied receipt amount")
        result = one(
            connection,
            """INSERT INTO erp.receipt_allocation
            (id,invoice_id,receipt_id,amount,posting_date,correlation_id)
            VALUES (:id,:invoice,:receipt,:amount,:date,:c) RETURNING *""",
            {**params, "receipt": receipt_id},
        )
        kind, entity = "RECEIPT_ALLOCATED", "allocation"
    else:
        if not reason or not reason.strip():
            raise BusinessError("A credit memo needs a reason")
        result = one(
            connection,
            """INSERT INTO erp.credit_memo
            (id,invoice_id,amount,posting_date,reason,correlation_id)
            VALUES (:id,:invoice,:amount,:date,:reason,:c) RETURNING *""",
            {**params, "reason": reason},
        )
        kind, entity = "CREDIT_MEMO_POSTED", "credit"
    emit(
        connection,
        kind,
        entity,
        id_,
        invoice["customer_id"],
        amount,
        posting_date,
        correlation,
        invoice_id=invoice_id,
        receipt_id=receipt_id,
    )
    return result


def reverse_entry(connection, entry_id, posting_date):
    entry = one(connection, "SELECT * FROM ar.entry WHERE id=:id", {"id": entry_id})
    if entry["invoice_id"]:
        one(
            connection,
            "SELECT id FROM erp.invoice WHERE id=:id FOR UPDATE",
            {"id": entry["invoice_id"]},
        )
    if entry["receipt_id"]:
        one(
            connection,
            "SELECT id FROM erp.cash_receipt WHERE id=:id FOR UPDATE",
            {"id": entry["receipt_id"]},
        )
    ensure_settled(connection, entry["invoice_id"], entry["receipt_id"])
    if (
        entry["reversal_of"]
        or execute(
            connection,
            (
                "SELECT EXISTS(SELECT 1 FROM integration.event WHERE "
                "event_type='TRANSACTION_REVERSED' AND source_entity_id=:id)"
            ),
            {"id": entry_id},
        ).scalar_one()
    ):
        raise BusinessError("Transaction is already reversed, or is itself a reversal")
    if posting_date < entry["posting_date"]:
        raise BusinessError("Reversal cannot predate the original transaction")
    if entry["transaction_type"] == "INVOICE_CREATED":
        outstanding = execute(
            connection,
            """SELECT count(*) FROM ar.entry a WHERE invoice_id=:id
            AND transaction_type<>'INVOICE_CREATED' AND reversal_of IS NULL
            AND NOT EXISTS(SELECT 1 FROM ar.entry r WHERE r.reversal_of=a.id)""",
            {"id": entry["invoice_id"]},
        ).scalar_one()
        if outstanding:
            raise BusinessError("Reverse invoice adjustments before reversing the invoice")
    if entry["transaction_type"] == "RECEIPT_RECORDED":
        outstanding = execute(
            connection,
            """SELECT count(*) FROM ar.entry a WHERE receipt_id=:id
            AND transaction_type<>'RECEIPT_RECORDED' AND reversal_of IS NULL
            AND NOT EXISTS(SELECT 1 FROM ar.entry r WHERE r.reversal_of=a.id)""",
            {"id": entry["receipt_id"]},
        ).scalar_one()
        if outstanding:
            raise BusinessError("Reverse receipt allocations before reversing the receipt")
    journal = one(
        connection,
        "SELECT id FROM gl.journal WHERE ar_entry_id=:id AND posting_status='POSTED'",
        {"id": entry_id},
    )
    return {
        "event_id": emit(
            connection,
            "TRANSACTION_REVERSED",
            "ar_entry",
            entry_id,
            entry["customer_id"],
            abs(entry["amount"]) or abs(entry["unapplied_amount"]),
            posting_date,
            entry["correlation_id"],
            invoice_id=entry["invoice_id"],
            receipt_id=entry["receipt_id"],
            payload={"reversal_of": str(entry_id), "journal_reversal_of": str(journal["id"])},
        )
    }
