"""Local financial simulator API. Read models query the ledgers, never cached balances."""

import csv
import io
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from traceledger import finance as f
from traceledger.dashboard import Page, PageSize, escaped_search, response
from traceledger.financial_worker import retry_event
from traceledger.migration import start_run


def local_write(request: Request):
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Financial changes must come from this workspace")
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "Send a JSON request")


router = APIRouter(prefix="/api/v1/finance", dependencies=[Depends(local_write)])


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Customer(Body):
    name: str = Field(min_length=1, max_length=200)


class Product(Body):
    description: str = Field(min_length=1, max_length=300)
    unit_price: str = Field(max_length=40)


class Order(Body):
    customer_id: uuid.UUID


class Line(Body):
    product_id: uuid.UUID
    quantity: StrictInt = Field(gt=0, le=10**9)
    unit_price: str = Field(max_length=40)


class Posting(Body):
    posting_date: date = Field(default_factory=date.today)


class Receipt(Posting):
    customer_id: uuid.UUID
    amount: str = Field(max_length=40)


class Adjustment(Posting):
    amount: str = Field(max_length=40)
    receipt_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=500)


class Migration(Body):
    snapshot_id: str = Field(pattern="^[a-f0-9]{64}$")


class Period(Body):
    status: Literal["OPEN", "CLOSED"]


class Mapping(Body):
    version: str = Field(min_length=1, max_length=100)
    event_type: Literal[
        "INVOICE_CREATED", "RECEIPT_RECORDED", "RECEIPT_ALLOCATED", "CREDIT_MEMO_POSTED"
    ]
    debit_account: str = Field(max_length=20)
    credit_account: str = Field(max_length=20)


class Configuration(Body):
    mapping_version: str = Field(min_length=1, max_length=100)


class AgingBucket(Body):
    name: str = Field(min_length=1, max_length=100)
    min_days: int = Field(ge=-2147483647, le=2147483647)
    max_days: int | None = Field(default=None, ge=-2147483647, le=2147483647)


class AgingPolicy(Body):
    buckets: list[AgingBucket] = Field(min_length=1, max_length=12)


@router.put("/aging-buckets")
def configure_aging(request: Request, body: AgingPolicy):
    buckets = sorted(body.buckets, key=lambda b: b.min_days)
    if (
        buckets[0].min_days != -2147483647
        or buckets[-1].max_days is not None
        or len({b.name for b in buckets}) != len(buckets)
    ):
        raise f.BusinessError("Aging buckets must cover all days and have unique names")
    for index, bucket in enumerate(buckets):
        if bucket.max_days is not None and bucket.max_days < bucket.min_days:
            raise f.BusinessError("Aging range maximum cannot precede its minimum")
        if index < len(buckets) - 1 and (
            bucket.max_days is None or buckets[index + 1].min_days != bucket.max_days + 1
        ):
            raise f.BusinessError("Aging buckets must be contiguous and nonoverlapping")
    with request.app.state.engine.begin() as c:
        f.execute(c, "DELETE FROM ar.aging_bucket")
        for bucket in buckets:
            f.execute(
                c,
                """INSERT INTO ar.aging_bucket(name,min_days,max_days)
                VALUES (:name,:min_days,:max_days)""",
                bucket.model_dump(),
            )
    return response({"buckets": [b.model_dump() for b in buckets]})


@router.put("/configuration")
def configure(request: Request, body: Configuration):
    with request.app.state.engine.begin() as c:
        count = f.execute(
            c,
            """SELECT count(*) FROM gl.account_mapping m
            JOIN gl.account d ON d.code=m.debit_account AND d.active
            JOIN gl.account a ON a.code=m.credit_account AND a.active
            WHERE m.version=:v""",
            {"v": body.mapping_version},
        ).scalar_one()
        if count != 4:
            raise f.BusinessError("A mapping version needs all four active accounting rules")
        return response(
            f.one(
                c,
                """UPDATE gl.configuration SET mapping_version=:v,
            updated_at=now() WHERE id RETURNING *""",
                {"v": body.mapping_version},
            )
        )


@router.post("/customers", status_code=201)
def customer(request: Request, body: Customer):
    with request.app.state.engine.begin() as c:
        return response(f.create_customer(c, body.name), 201)


@router.post("/products", status_code=201)
def product(request: Request, body: Product):
    with request.app.state.engine.begin() as c:
        return response(f.create_product(c, body.description, body.unit_price), 201)


@router.post("/orders", status_code=201)
def order(request: Request, body: Order):
    with request.app.state.engine.begin() as c:
        return response(f.create_order(c, body.customer_id), 201)


@router.post("/orders/{id_}/lines", status_code=201)
def line(request: Request, id_: uuid.UUID, body: Line):
    with request.app.state.engine.begin() as c:
        return response(f.save_line(c, id_, **body.model_dump()), 201)


@router.put("/orders/{id_}/lines/{line_id}")
def edit_line(request: Request, id_: uuid.UUID, line_id: uuid.UUID, body: Line):
    with request.app.state.engine.begin() as c:
        return response(f.save_line(c, id_, **body.model_dump(), line_id=line_id))


@router.post("/orders/{id_}/{action}")
def action(
    request: Request,
    id_: uuid.UUID,
    action: Literal["approve", "fulfill", "invoice", "cancel"],
    body: Posting,
):
    with request.app.state.engine.begin() as c:
        return response(f.transition_order(c, id_, action, body.posting_date))


@router.post("/receipts", status_code=201)
def receipt(request: Request, body: Receipt):
    with request.app.state.engine.begin() as c:
        return response(f.record_receipt(c, **body.model_dump()), 201)


@router.post("/invoices/{id_}/adjustments", status_code=201)
def adjustment(request: Request, id_: uuid.UUID, body: Adjustment):
    with request.app.state.engine.begin() as c:
        return response(f.adjust_invoice(c, id_, **body.model_dump()), 201)


@router.post("/entries/{id_}/reverse")
def reverse(request: Request, id_: uuid.UUID, body: Posting):
    with request.app.state.engine.begin() as c:
        return response(f.reverse_entry(c, id_, body.posting_date), 202)


@router.post("/migrations", status_code=202)
def migration(request: Request, body: Migration):
    with request.app.state.engine.begin() as c:
        return response(start_run(c, body.snapshot_id), 202)


@router.post("/migrations/{id_}/retry")
def retry_migration(request: Request, id_: uuid.UUID):
    with request.app.state.engine.begin() as c:
        run = f.one(
            c, "SELECT * FROM integration.migration_run WHERE id=:id FOR UPDATE", {"id": id_}
        )
        if run["status"] != "FAILED":
            raise f.BusinessError("Only failed runs can be retried")
        f.execute(
            c,
            """UPDATE integration.migration_run SET status='PENDING',stage='extract',
            finished_at=NULL,updated_at=now() WHERE id=:id""",
            {"id": id_},
        )
        return response({"id": id_, "status": "PENDING"})


@router.post("/events/{id_}/retry")
def retry(request: Request, id_: uuid.UUID):
    with request.app.state.engine.begin() as c:
        return response(retry_event(c, id_))


@router.put("/periods/{code}")
def set_period(request: Request, code: str, body: Period):
    with request.app.state.engine.begin() as c:
        return response(
            f.one(
                c,
                """UPDATE gl.accounting_period SET status=:status,updated_at=now()
            WHERE code=:code RETURNING *""",
                {"code": code, "status": body.status},
            )
        )


@router.post("/mappings")
def mapping(request: Request, body: Mapping):
    with request.app.state.engine.begin() as c:
        for account in (body.debit_account, body.credit_account):
            f.one(c, "SELECT code FROM gl.account WHERE code=:id AND active", {"id": account})
        if body.debit_account == body.credit_account:
            raise f.BusinessError("Debit and credit accounts must differ")
        # A version is immutable once used. Configuration is explicit and versioned.
        if f.execute(
            c,
            "SELECT EXISTS(SELECT 1 FROM integration.event WHERE mapping_version=:v)",
            {"v": body.version},
        ).scalar_one():
            raise f.BusinessError("Used mapping versions cannot change; create a new version")
        return response(
            f.one(
                c,
                """INSERT INTO gl.account_mapping(version,event_type,debit_account,credit_account)
            VALUES (:version,:event_type,:debit_account,:credit_account) RETURNING *""",
                body.model_dump(),
            ),
            201,
        )


# All interpolated SQL identifiers below are fixed, application-owned constants.
READ_MODELS = {
    "aging-buckets": ("ar.aging_bucket", "name", "name"),
    "customers": ("erp.customer", "id", "name||source_key"),
    "products": ("erp.product", "id", "description||source_key"),
    "orders": ("erp.sales_order", "id", "id::text||status"),
    "invoices": (
        "ar.invoice_balance",
        "id",
        "id::text||COALESCE(source_invoice_number,'')||status",
    ),
    "receipts": ("erp.cash_receipt", "id", "id::text"),
    "credits": ("erp.credit_memo", "id", "id::text||reason"),
    "entries": ("ar.entry", "id", "id::text||source_document_id::text||transaction_type"),
    "journals": ("gl.journal", "id", "id::text||source_document_id::text||posting_status"),
    "accounts": ("gl.trial_balance", "code", "code||name"),
    "periods": ("gl.accounting_period", "code", "code||status"),
    "mappings": ("gl.account_mapping", "event_type", "version||event_type"),
    "events": ("integration.event", "id", "id::text||event_type||source_entity_id::text"),
    "migrations": ("integration.migration_run", "id", "id::text||snapshot_id||status"),
}


@router.get("/legacy")
def legacy(
    request: Request,
    snapshot_id: str,
    page: Page = 1,
    page_size: PageSize = 25,
    q: Annotated[str, Query(max_length=100)] = "",
    cancellation: Literal["ALL", "YES", "NO"] = "ALL",
    customer: str = "",
    product: str = "",
    from_date: date | None = None,
    to_date: date | None = None,
    view: Literal["invoices", "lines", "customers", "products"] = "invoices",
):
    p = {
        "snapshot": snapshot_id,
        "q": escaped_search(q),
        "cancel": cancellation,
        "customer": escaped_search(customer),
        "product": escaped_search(product),
        "from": from_date,
        "to": to_date,
        "size": page_size,
        "offset": (page - 1) * page_size,
    }
    where = """r.snapshot_id=:snapshot AND
        (COALESCE(r.raw_values->'Invoice'->>'value','') ILIKE :q
        OR COALESCE(r.raw_values->'Customer ID'->>'value','') ILIKE :q
        OR COALESCE(r.raw_values->'StockCode'->>'value','') ILIKE :q)
        AND COALESCE(r.raw_values->'Customer ID'->>'value','') ILIKE :customer
        AND COALESCE(r.raw_values->'StockCode'->>'value','') ILIKE :product
        AND (:cancel='ALL' OR r.cancellation=(:cancel='YES'))
        AND (CAST(:from AS date) IS NULL OR r.invoice_at::date>=CAST(:from AS date))
        AND (CAST(:to AS date) IS NULL OR r.invoice_at::date<=CAST(:to AS date))"""
    if view == "invoices":
        sql = f"""SELECT r.raw_values->'Invoice'->>'value' invoice_number,count(*) source_lines,
            count(*) FILTER(WHERE disposition='ACCEPTED') accepted_lines,
            sum(amount_gbp) accepted_amount,
            min(invoice_at) invoice_at,bool_or(cancellation) cancellation,
            jsonb_agg(DISTINCT r.raw_values->'Customer ID'->>'value') source_customers
            FROM legacy.invoice_line r WHERE {where} GROUP BY r.raw_values->'Invoice'->>'value'"""
    elif view in ("customers", "products"):
        field = "Customer ID" if view == "customers" else "StockCode"
        sql = f"""SELECT r.raw_values->'{field}'->>'value' source_identifier,
            count(*) source_lines,sum(amount_gbp) accepted_amount FROM legacy.invoice_line r
            WHERE {where} GROUP BY r.raw_values->'{field}'->>'value'"""
    else:
        sql = f"""SELECT id,sheet_name,row_ordinal,disposition,raw_values,reasons,
            COALESCE(invoice_number,raw_values->'Invoice'->>'value') invoice_number,
            COALESCE(stock_code,raw_values->'StockCode'->>'value') stock_code,
            COALESCE(quantity::text,raw_values->'Quantity'->>'value') quantity,
            COALESCE(unit_price::text,raw_values->'Price'->>'value') unit_price,amount_gbp,
            COALESCE(invoice_at::text,raw_values->'InvoiceDate'->>'value') invoice_at,
            COALESCE(customer_id,raw_values->'Customer ID'->>'value') customer_id,cancellation
            FROM legacy.invoice_line r WHERE {where}"""
    with request.app.state.engine.connect() as c:
        f.one(c, "SELECT id FROM dataset_snapshot WHERE id=:snapshot AND sealed", p)
        total = f.execute(c, f"SELECT count(*) FROM ({sql}) results", p).scalar_one()
        items = f.rows(
            c, f"SELECT * FROM ({sql}) results ORDER BY 1 NULLS LAST LIMIT :size OFFSET :offset", p
        )
        # Raw JSON numbers are source values, returned as text to preserve browser precision.
        for item in items:
            for cell in item.get("raw_values", {}).values():
                if cell["type"] in ("int", "float"):
                    cell["value"] = str(cell["value"])
    return response(
        {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "source": "immutable public/synthetic dataset; no historical financial metadata",
        }
    )


@router.get("/summary")
def summary(request: Request, as_of: date | None = None):
    as_of = as_of or date.today()
    with request.app.state.engine.connect() as c:
        totals = f.one(
            c,
            """SELECT
            (SELECT COALESCE(sum(amount),0) FROM ar.entry) ar_balance,
            (SELECT COALESCE(sum(balance),0) FROM ar.invoice_balance WHERE balance>0)
                open_invoices,
            (SELECT COALESCE(sum(balance),0) FROM ar.invoice_balance WHERE balance>0 AND
                due_date<:date) overdue,
            (SELECT COALESCE(sum(unapplied_amount),0) FROM ar.entry) unapplied_receipts,
            (SELECT COALESCE(-sum(amount),0) FROM ar.entry WHERE
                transaction_type='RECEIPT_ALLOCATED') applied_receipts,
            (SELECT net_debit FROM gl.trial_balance WHERE code='1100') gl_ar,
            (SELECT COALESCE(sum(debits),0) FROM gl.trial_balance) debits,
            (SELECT COALESCE(sum(credits),0) FROM gl.trial_balance) credits,
            (SELECT count(*) FROM integration.event WHERE status IN('FAILED','DEAD_LETTERED'))
                failed_events,
            (SELECT max(last_seen_at) FROM integration.worker) worker_last_seen""",
            {"date": as_of},
        )
        totals["ar_gl_variance"] = totals["ar_balance"] - totals["gl_ar"]
        totals["aging"] = f.rows(
            c,
            """SELECT b.name,b.min_days,b.max_days,COALESCE(sum(i.balance),0) amount
            FROM ar.aging_bucket b LEFT JOIN ar.invoice_balance i ON i.balance>0
            AND (:date-i.due_date)>=b.min_days AND (b.max_days IS NULL OR
                (:date-i.due_date)<=b.max_days)
            GROUP BY b.name,b.min_days,b.max_days ORDER BY b.min_days""",
            {"date": as_of},
        )
        totals["customers"] = f.rows(
            c,
            """SELECT c.id,c.name,COALESCE(sum(a.amount),0) balance,
            COALESCE(sum(a.unapplied_amount),0) unapplied FROM erp.customer c
            LEFT JOIN ar.entry a ON a.customer_id=c.id GROUP BY c.id ORDER BY c.name LIMIT
                100""",
        )
    return response(totals)


@router.get("/lineage/{id_}")
def lineage(request: Request, id_: str, snapshot_id: str | None = None):
    with request.app.state.engine.connect() as c:
        # Resolve invoice, source row, order, receipt, credit, allocation, event, AR or GL id.
        docs = f.rows(
            c,
            """SELECT DISTINCT i.* FROM erp.invoice i WHERE i.id::text=:id
            OR i.order_id::text=:id OR (i.source_invoice_number=:id AND
                i.source_snapshot_id=:snapshot)
            OR EXISTS(SELECT 1 FROM erp.invoice_line l WHERE l.invoice_id=i.id AND
                l.source_row_id=:id
                AND (CAST(:snapshot AS text) IS NULL OR l.source_snapshot_id=:snapshot))
            OR EXISTS(SELECT 1 FROM integration.event e WHERE e.invoice_id=i.id
                AND (e.id::text=:id OR e.source_entity_id::text=:id OR e.receipt_id::text=:id))
            OR EXISTS(SELECT 1 FROM ar.entry a LEFT JOIN gl.journal j ON j.ar_entry_id=a.id
                WHERE a.invoice_id=i.id AND (a.id::text=:id OR j.id::text=:id)) LIMIT 100""",
            {"id": id_, "snapshot": snapshot_id},
        )
        ids = [d["id"] for d in docs]
        receipts = f.rows(
            c,
            """SELECT id FROM erp.cash_receipt WHERE id::text=:id
            UNION SELECT receipt_id FROM integration.event WHERE id::text=:id
            UNION SELECT a.receipt_id FROM ar.entry a LEFT JOIN gl.journal j ON
                j.ar_entry_id=a.id
            WHERE a.id::text=:id OR j.id::text=:id""",
            {"id": id_},
        )
        receipt_ids = [r["id"] for r in receipts if r["id"]]
        p = {"ids": ids, "id": id_, "receipts": receipt_ids}
        result = {
            "invoices": docs,
            "legacy_rows": f.rows(
                c,
                """SELECT r.snapshot_id,r.id source_row_id,
                r.sheet_name,r.row_ordinal,r.disposition,r.raw_values::text original_values
                FROM source_row r WHERE r.id=:id OR EXISTS(SELECT 1 FROM erp.invoice_line l
                    WHERE l.invoice_id=ANY(:ids) AND (l.source_snapshot_id,l.source_row_id)=
                        (r.snapshot_id,r.id))
                ORDER BY r.snapshot_id,r.selection_ordinal LIMIT 1000""",
                p,
            ),
            "source_rows": f.rows(
                c,
                """SELECT s.snapshot_id,s.source_row_id,s.run_id,s.disposition,s.reasons,
                r.sheet_name,r.row_ordinal FROM staging.record s JOIN source_row r
                ON (s.snapshot_id,s.source_row_id)=(r.snapshot_id,r.id)
                WHERE s.target_invoice_id=ANY(:ids) OR s.source_row_id=:id ORDER BY
                    s.run_id,s.source_row_id LIMIT 1000""",
                p,
            ),
            "events": f.rows(
                c,
                (
                    "SELECT * FROM integration.event WHERE receipt_id=ANY(:receipts) OR "
                    "invoice_id=ANY(:ids) OR "
                    "id::text=:id OR receipt_id::text=:id ORDER BY created_at LIMIT "
                    "1000"
                ),
                p,
            ),
            "ar_entries": f.rows(
                c,
                (
                    "SELECT * FROM ar.entry WHERE receipt_id=ANY(:receipts) OR "
                    "invoice_id=ANY(:ids) OR "
                    "receipt_id::text=:id OR id::text=:id ORDER BY created_at LIMIT "
                    "1000"
                ),
                p,
            ),
            "journals": f.rows(
                c,
                """SELECT j.* FROM gl.journal j JOIN ar.entry a ON a.id=j.ar_entry_id
                WHERE a.receipt_id=ANY(:receipts) OR a.invoice_id=ANY(:ids)
                OR a.receipt_id::text=:id OR j.id::text=:id ORDER
                    BY j.created_at LIMIT 1000""",
                p,
            ),
        }
        result["limits"] = {"invoices": 100, "related_records_per_category": 1000}
    return response(result)


@router.get("/migrations/{id_}/records")
def migration_records(
    request: Request,
    id_: uuid.UUID,
    page: Page = 1,
    page_size: PageSize = 25,
    disposition: Literal["ALL", "ACCEPTED", "QUARANTINED", "EXCLUDED"] = "ALL",
):
    with request.app.state.engine.connect() as c:
        f.one(c, "SELECT id FROM integration.migration_run WHERE id=:id", {"id": id_})
        p = {"id": id_, "status": disposition, "size": page_size, "offset": (page - 1) * page_size}
        where = "s.run_id=:id AND (:status='ALL' OR s.disposition=:status)"
        total = f.execute(c, f"SELECT count(*) FROM staging.record s WHERE {where}", p).scalar_one()
        items = f.rows(
            c,
            f"""SELECT s.*,r.sheet_name,r.row_ordinal,r.raw_values::text original_values
            FROM staging.record s JOIN source_row r
            ON (r.snapshot_id,r.id)=(s.snapshot_id,s.source_row_id)
            WHERE {where} ORDER BY r.selection_ordinal LIMIT :size OFFSET :offset""",
            p,
        )
    return response({"items": items, "total": total, "page": page, "page_size": page_size})


@router.get("/{resource}/{id_}")
def detail(request: Request, resource: str, id_: uuid.UUID):
    if resource not in READ_MODELS or READ_MODELS[resource][1] != "id":
        raise HTTPException(404, "Unknown financial resource")
    table = READ_MODELS[resource][0]
    with request.app.state.engine.connect() as c:
        item = f.one(c, f"SELECT * FROM {table} WHERE id=:id", {"id": id_})
        if resource == "orders":
            item["lines"] = f.rows(
                c, "SELECT * FROM erp.order_line WHERE order_id=:id ORDER BY id", {"id": id_}
            )
            invoices = f.rows(c, "SELECT id FROM erp.invoice WHERE order_id=:id", {"id": id_})
            if invoices:
                item["invoice_id"] = invoices[0]["id"]
        if resource == "invoices":
            item["lines"] = f.rows(
                c, "SELECT * FROM erp.invoice_line WHERE invoice_id=:id ORDER BY id", {"id": id_}
            )
            item["entries"] = f.rows(
                c, "SELECT * FROM ar.entry WHERE invoice_id=:id ORDER BY created_at", {"id": id_}
            )
        if resource == "journals":
            item["lines"] = f.rows(
                c,
                "SELECT * FROM gl.journal_line WHERE journal_id=:id ORDER BY account_code",
                {"id": id_},
            )
            entry = f.one(
                c,
                "SELECT invoice_id,receipt_id FROM ar.entry WHERE id=:id",
                {"id": item["ar_entry_id"]},
            )
            item.update(entry)
            item["debits"] = sum(line["debit"] for line in item["lines"])
            item["credits"] = sum(line["credit"] for line in item["lines"])
        if resource == "events":
            item["history"] = f.rows(
                c,
                "SELECT * FROM integration.event_history WHERE event_id=:id ORDER BY id",
                {"id": id_},
            )
        if resource == "migrations":
            item["duration_seconds"] = (
                ((item["finished_at"] or datetime.now(UTC)) - item["started_at"]).total_seconds()
                if item["started_at"]
                else None
            )
            item["stages"] = f.rows(
                c,
                (
                    "SELECT * FROM integration.migration_stage WHERE run_id=:id ORDER "
                    "BY started_at,name"
                ),
                {"id": id_},
            )
            item["quarantine"] = f.rows(
                c,
                (
                    "SELECT * FROM staging.record WHERE run_id=:id AND "
                    "disposition='QUARANTINED' ORDER BY source_row_id LIMIT 100"
                ),
                {"id": id_},
            )
    return response(item)


@router.get("/{resource}")
def listing(
    request: Request,
    resource: str,
    page: Page = 1,
    page_size: PageSize = 25,
    q: Annotated[str, Query(max_length=100)] = "",
    status: str = "",
    event_type: str = "",
    period: str = "",
    customer_id: uuid.UUID | None = None,
    invoice_id: uuid.UUID | None = None,
    account: str = "",
    export: bool = False,
):
    if resource not in READ_MODELS:
        raise HTTPException(404, "Unknown financial resource")
    table, key, search = READ_MODELS[resource]
    if resource == "accounts":
        table = """(SELECT a.*,COALESCE(t.debits,0) debits,COALESCE(t.credits,0) credits,
            COALESCE(t.debits-t.credits,0) net_debit FROM gl.account a LEFT JOIN (
                SELECT l.account_code,sum(l.debit) debits,sum(l.credit) credits
                FROM gl.journal_line l JOIN gl.journal j ON j.id=l.journal_id
                WHERE j.posting_status='POSTED' AND (:period='' OR j.period_code=:period)
                GROUP BY l.account_code) t ON t.account_code=a.code) accounts"""
    where = [f"({search}) ILIKE :q"]
    p = {
        "q": escaped_search(q),
        "status": status,
        "type": event_type,
        "period": period,
        "customer": customer_id,
        "invoice": invoice_id,
        "account": account,
        "size": 10000 if export else page_size,
        "offset": 0 if export else (page - 1) * page_size,
    }
    if status and resource in ("orders", "invoices", "events", "migrations"):
        where.append("status=:status")
    if status and resource in ("entries", "journals"):
        where.append("posting_status=:status")
    if resource == "events" and event_type:
        where.append("event_type=:type")
    if period and resource in ("entries", "journals", "events"):
        where.append("period_code=:period")
    if customer_id and resource in ("orders", "invoices", "receipts", "entries", "events"):
        where.append("customer_id=:customer")
    if invoice_id and resource in ("entries", "events", "credits"):
        where.append("invoice_id=:invoice")
    if account and resource == "journals":
        where.append("id IN(SELECT journal_id FROM gl.journal_line WHERE account_code=:account)")
    if account and resource == "accounts":
        where.append("code=:account")
    condition = " AND ".join(where)
    with request.app.state.engine.connect() as c:
        total = f.execute(c, f"SELECT count(*) FROM {table} WHERE {condition}", p).scalar_one()
        items = f.rows(
            c,
            f"SELECT * FROM {table} WHERE {condition} ORDER BY {key} LIMIT :size OFFSET :offset",
            p,
        )
    if export:
        output = io.StringIO()
        if items:
            writer = csv.DictWriter(output, fieldnames=items[0].keys())
            writer.writeheader()
            # Prevent spreadsheet formulas from imported/user-controlled strings.
            writer.writerows(
                {
                    k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
                    for k, v in item.items()
                }
                for item in items
            )
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="traceledger-{resource}.csv"',
                "X-Total-Count": str(total),
                "X-Export-Limit": "10000",
            },
        )
    return response({"items": items, "total": total, "page": page, "page_size": page_size})
