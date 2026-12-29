"""Order-to-cash adapter configuration and INDEPENDENT literal expected results.

The executor never imports ERP posting code. SQL observes the system under test;
expected values are controlled examples from the documented accounting model.
"""

import calendar
import uuid
from datetime import date

from sqlalchemy import text

from traceledger.uat_models import REFERENCE, DefinitionError, Plan

FORMS = {
    "customer": ("name",),
    "product": ("description", "unit_price"),
    "order": ("customer_id",),
    "line": ("order_id", "product_id", "quantity", "unit_price"),
    "receipt": ("customer_id", "amount", "posting_date"),
    "allocation": ("invoice_id", "receipt_id", "amount", "posting_date"),
    "credit": ("invoice_id", "amount", "reason", "posting_date"),
}
CAPTURES = {
    "customer": "customer_id",
    "product": "product_id",
    "order": "order_id",
    "receipt": "receipt_id",
    "line": "line_id",
    "allocation": "allocation_id",
    "credit": "credit_id",
}

TEMPLATES = {
    "order_records": {
        "bindings": ["order_id"],
        "sql": """SELECT o.status,count(l.id)::integer line_count,
            COALESCE(sum(l.quantity),0)::text quantity,
            to_char(COALESCE(sum(l.amount),0),'FM999999999999990.00') amount
            FROM erp.sales_order o LEFT JOIN erp.order_line l ON l.order_id=o.id
            WHERE o.id=CAST(:order_id AS uuid) GROUP BY o.id""",
    },
    "invoice_postings": {
        "bindings": ["invoice_id"],
        "sql": """SELECT to_char(i.amount,'FM999999999999990.00') invoice_amount,
            to_char((SELECT sum(amount) FROM ar.entry WHERE invoice_id=i.id),
                'FM999999999999990.00') ar_balance,
            (SELECT count(*)::integer FROM gl.journal j JOIN ar.entry a ON a.id=j.ar_entry_id
                WHERE a.invoice_id=i.id AND j.posting_status='POSTED') journals
            FROM erp.invoice i WHERE i.id=CAST(:invoice_id AS uuid)""",
    },
    "invoice_accounts": {
        "bindings": ["invoice_id"],
        "sql": """SELECT l.account_code,to_char(l.debit,'FM999999999999990.00') debit,
            to_char(l.credit,'FM999999999999990.00') credit FROM gl.journal_line l
            JOIN gl.journal j ON j.id=l.journal_id JOIN ar.entry a ON a.id=j.ar_entry_id
            WHERE a.invoice_id=CAST(:invoice_id AS uuid)
            AND a.transaction_type='INVOICE_CREATED'
            ORDER BY l.account_code""",
    },
    "receipt_posted": {
        "bindings": ["receipt_id"],
        "sql": """SELECT to_char(sum(unapplied_amount),'FM999999999999990.00') unapplied,
            count(*)::integer entries FROM ar.entry WHERE receipt_id=CAST(:receipt_id
            AS uuid)""",
    },
    "invoice_balance": {
        "bindings": ["invoice_id"],
        "sql": """SELECT to_char(balance,'FM999999999999990.00') balance,status
            FROM ar.invoice_balance WHERE id=CAST(:invoice_id AS uuid)""",
    },
    "invalid_transition": {
        "bindings": ["order_id"],
        "sql": """SELECT status,(SELECT count(*)::integer FROM erp.fulfillment
            WHERE order_id=o.id) fulfillments,
            (SELECT count(*)::integer FROM erp.invoice WHERE order_id=o.id) invoices
            FROM erp.sales_order o WHERE id=CAST(:order_id AS uuid)""",
    },
    "closed_period": {
        "bindings": ["customer_id", "period_code"],
        "sql": """SELECT (SELECT status FROM gl.accounting_period
            WHERE code=:period_code) period_status,
            (SELECT count(*)::integer FROM erp.cash_receipt
            WHERE customer_id=CAST(:customer_id AS uuid)) receipts,
            (SELECT count(*)::integer FROM ar.entry WHERE customer_id=CAST(:customer_id
            AS uuid)) ar_entries,
            (SELECT count(*)::integer FROM gl.journal j JOIN ar.entry a ON a.id=j.ar_entry_id
                WHERE a.customer_id=CAST(:customer_id AS uuid)) journals""",
    },
    "customer_reconciliation": {
        "bindings": ["customer_id"],
        "sql": """WITH a AS (SELECT COALESCE(sum(amount),0) amount,
                COALESCE(sum(unapplied_amount),0) unapplied FROM ar.entry
                WHERE customer_id=CAST(:customer_id AS uuid)),
            g AS (SELECT COALESCE(sum(l.debit-l.credit)
                FILTER(WHERE l.account_code='1100'),0) amount,
                COALESCE(sum(l.debit),0) debits,COALESCE(sum(l.credit),0) credits,
                count(DISTINCT j.id)::integer journals FROM gl.journal_line l
                JOIN gl.journal j ON j.id=l.journal_id JOIN ar.entry e ON e.id=j.ar_entry_id
                WHERE e.customer_id=CAST(:customer_id AS uuid) AND j.posting_status='POSTED')
            SELECT to_char(a.amount,'FM999999999999990.00') ar,
                to_char(g.amount,'FM999999999999990.00') gl_ar,
                to_char(a.amount-g.amount,'FM999999999999990.00') variance,
                to_char(a.unapplied,'FM999999999999990.00') unapplied,
                to_char(g.debits,'FM999999999999990.00') debits,
                to_char(g.credits,'FM999999999999990.00') credits,g.journals FROM a CROSS
            JOIN g""",
    },
    "events_complete": {
        "bindings": ["customer_id"],
        "sql": """SELECT count(*) FILTER(WHERE status<>'PROCESSED')::integer outstanding
            FROM integration.event WHERE customer_id=CAST(:customer_id AS uuid)""",
    },
}


def validate(plan: Plan):
    if plan.adapter != "o2c-ui-v1":
        raise DefinitionError("This deployment supports the registered o2c-ui-v1 adapter only")
    known = {"fixture_label", "posting_date", "period_code"}
    for step in plan.steps:
        if step.kind == "SQL":
            if step.action not in TEMPLATES or set(step.inputs) != set(
                TEMPLATES[step.action]["bindings"]
            ):
                raise DefinitionError(
                    "Choose a predefined SQL assertion with its required bindings"
                )
            if not isinstance(step.expected, list) or len(step.expected) > 20:
                raise DefinitionError("SQL expected values must be an array of at most 20 rows")
        else:
            if step.action in FORMS:
                if set(step.inputs) != set(FORMS[step.action]):
                    raise DefinitionError("Browser form fields do not match the predefined action")
            elif step.action in ("approve", "fulfill", "invoice"):
                if set(step.inputs) != {"order_id"}:
                    raise DefinitionError("Order action requires its captured order identifier")
            else:
                raise DefinitionError("Unknown predefined browser action")
            if (
                not isinstance(step.expected, dict)
                or not set(step.expected) <= {"http_status", "message"}
                or type(step.expected.get("http_status")) is not int
                or step.expected["http_status"] not in (200, 201, 409)
            ):
                raise DefinitionError("Browser expectations require a supported HTTP outcome")
            if step.expected["http_status"] == 409 and not isinstance(
                step.expected.get("message"), str
            ):
                raise DefinitionError(
                    "A rejected action requires its independently expected failure message"
                )
        for value in step.inputs.values():
            if len(value) > 500 or any(m[1] not in known for m in REFERENCE.finditer(value)):
                raise DefinitionError("Unknown or forward identifier reference")
        for key, value in step.inputs.items():
            if key.endswith("_id") or key in ("period_code", "posting_date"):
                if value != "{{" + key + "}}":
                    raise DefinitionError(
                        "Identifiers must reference this execution's isolated fixture"
                    )
        if step.kind == "BROWSER" and step.action in ("customer", "product"):
            field = "name" if step.action == "customer" else "description"
            if "{{fixture_label}}" not in step.inputs[field]:
                raise DefinitionError(
                    "New fixture records must carry the synthetic execution label"
                )
        if step.kind == "BROWSER" and step.expected["http_status"] < 400:
            known.add(
                CAPTURES.get(step.action, "invoice_id" if step.action == "invoice" else "order_id")
            )
    return plan


def prepare_fixture(engine, run_id, policy):
    # Only INSERT a new, unused period. Never close/reopen an existing financial period.
    with engine.begin() as c:
        for _ in range(100):
            nonce = uuid.uuid4().int
            year, month = 6000 + nonce % 3000, 1 + (nonce // 3000) % 12
            start = date(year, month, 1)
            code = start.strftime("%Y-%m")
            inserted = c.execute(
                text("""INSERT INTO gl.accounting_period(code,starts_on,ends_on,status)
                VALUES (:code,:start,:end,:status) ON CONFLICT DO NOTHING RETURNING code"""),
                {
                    "code": code,
                    "start": start,
                    "end": date(year, month, calendar.monthrange(year, month)[1]),
                    "status": policy,
                },
            ).scalar_one_or_none()
            if inserted:
                return {
                    "fixture_label": f"SIMULATED UAT {run_id}",
                    "posting_date": start.isoformat(),
                    "period_code": code,
                }
    raise DefinitionError("No isolated fixture period could be allocated")


def browser(action, inputs, expected=None, title=None):
    return {
        "title": title or action.replace("_", " "),
        "kind": "BROWSER",
        "action": action,
        "inputs": inputs,
        "expected": expected or {"http_status": 201 if action in FORMS else 200},
    }


def sql(action, expected):
    return {
        "title": action.replace("_", " "),
        "kind": "SQL",
        "action": action,
        "inputs": {k: "{{" + k + "}}" for k in TEMPLATES[action]["bindings"]},
        "expected": expected,
    }


def base_order():
    return [
        browser("customer", {"name": "{{fixture_label}}"}),
        browser("product", {"description": "{{fixture_label}}", "unit_price": "50.00"}),
        browser("order", {"customer_id": "{{customer_id}}"}),
        browser(
            "line",
            {
                "order_id": "{{order_id}}",
                "product_id": "{{product_id}}",
                "quantity": "10",
                "unit_price": "50.00",
            },
        ),
    ]


def invoiced():
    return (
        base_order()
        + [browser(k, {"order_id": "{{order_id}}"}) for k in ("approve", "fulfill", "invoice")]
        + [
            sql(
                "invoice_postings",
                [{"invoice_amount": "500.00", "ar_balance": "500.00", "journals": 1}],
            ),
            sql(
                "invoice_accounts",
                [
                    {"account_code": "1100", "debit": "500.00", "credit": "0.00"},
                    {"account_code": "4000", "debit": "0.00", "credit": "500.00"},
                ],
            ),
        ]
    )


def payment(amount):
    return [
        browser(
            "receipt",
            {
                "customer_id": "{{customer_id}}",
                "amount": amount,
                "posting_date": "{{posting_date}}",
            },
        ),
        sql("receipt_posted", [{"unapplied": amount, "entries": 1}]),
        browser(
            "allocation",
            {
                "invoice_id": "{{invoice_id}}",
                "receipt_id": "{{receipt_id}}",
                "amount": amount,
                "posting_date": "{{posting_date}}",
            },
        ),
    ]


def credit():
    return browser(
        "credit",
        {
            "invoice_id": "{{invoice_id}}",
            "amount": "50.00",
            "reason": "SIMULATED UAT credit",
            "posting_date": "{{posting_date}}",
        },
    )


def catalog():
    definitions = [
        (
            "Create an order and verify records",
            base_order()
            + [
                sql(
                    "order_records",
                    [{"status": "DRAFT", "line_count": 1, "quantity": "10", "amount": "500.00"}],
                )
            ],
        ),
        ("Generate an invoice and verify postings", invoiced()),
        (
            "Apply a partial payment",
            invoiced()
            + payment("200.00")
            + [sql("invoice_balance", [{"balance": "300.00", "status": "PARTIALLY_PAID"}])],
        ),
        (
            "Apply a full payment",
            invoiced()
            + payment("500.00")
            + [sql("invoice_balance", [{"balance": "0.00", "status": "PAID"}])],
        ),
        (
            "Process a credit memo",
            invoiced()
            + [
                credit(),
                sql("invoice_balance", [{"balance": "450.00", "status": "PARTIALLY_PAID"}]),
            ],
        ),
        (
            "Reject an invalid order transition",
            base_order()
            + [
                browser(
                    "fulfill",
                    {"order_id": "{{order_id}}"},
                    {"http_status": 409, "message": "Invalid order state transition"},
                ),
                sql("invalid_transition", [{"status": "DRAFT", "fulfillments": 0, "invoices": 0}]),
            ],
        ),
        (
            "Reject a closed-period posting",
            [
                browser("customer", {"name": "{{fixture_label}}"}),
                browser(
                    "receipt",
                    {
                        "customer_id": "{{customer_id}}",
                        "amount": "200.00",
                        "posting_date": "{{posting_date}}",
                    },
                    {"http_status": 409, "message": "Accounting period is closed"},
                ),
                sql(
                    "closed_period",
                    [{"period_status": "CLOSED", "receipts": 0, "ar_entries": 0, "journals": 0}],
                ),
            ],
        ),
        (
            "Verify AR-to-GL reconciliation",
            invoiced()
            + payment("200.00")
            + [
                sql("invoice_balance", [{"balance": "300.00", "status": "PARTIALLY_PAID"}]),
                credit(),
                sql("events_complete", [{"outstanding": 0}]),
                sql(
                    "customer_reconciliation",
                    [
                        {
                            "ar": "250.00",
                            "gl_ar": "250.00",
                            "variance": "0.00",
                            "unapplied": "0.00",
                            "debits": "950.00",
                            "credits": "950.00",
                            "journals": 4,
                        }
                    ],
                ),
            ],
        ),
    ]
    return [
        {
            "id": f"UAT-{i:03}",
            "requirement_id": f"REQ-UAT-{i:03}",
            "title": title,
            "description": (
                "Controlled synthetic fixture; expectations are literal, "
                "independent accounting examples."
            ),
            "acceptance_criteria": str(steps[-1]["expected"]),
            "definition": validate(
                Plan(fixture_policy="CLOSED" if i == 7 else "OPEN", steps=steps)
            ).model_dump(),
        }
        for i, (title, steps) in enumerate(definitions, 1)
    ]
