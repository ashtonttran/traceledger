"""Read-only observations and independent accounting checks for the example system under test.

No posting implementation is used to calculate expectations. The assurance lifecycle consumes
the neutral checks returned here; its storage and retest rules do not know financial tables.
"""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, localcontext

from sqlalchemy import text

from traceledger.finance_api import lineage_records
from traceledger.migration import reconciliation

VERSION = "o2c-investigation-v1"
ACCOUNTS = {
    "INVOICE_CREATED": ("1100", "4000"),
    "RECEIPT_RECORDED": ("1000", "2100"),
    "RECEIPT_ALLOCATED": ("2100", "1100"),
    "CREDIT_MEMO_POSTED": ("4100", "1100"),
}
LOCATIONS = {
    0: "SOURCE_DATA",
    1: "MIGRATION_TRANSFORMATION",
    2: "TARGET_ERP",
    3: "SUBLEDGER_INTEGRATION",
    4: "GENERAL_LEDGER_POSTING",
    5: "UNKNOWN",
}


def check(code, entity, rule, stage, expected, actual, note="", waiting=False):
    return {
        "key": f"{code}:{entity}",
        "code": code,
        "entity": str(entity),
        "rule": rule,
        "stage": stage,
        "suspected_location": LOCATIONS[stage],
        "expected": expected,
        "actual": actual,
        "status": "INSUFFICIENT" if waiting else ("PASSED" if expected == actual else "FAILED"),
        "note": note,
    }


def money(value):
    return Decimal(str(value))


class Recorder:
    """Capture the existing fixed lineage/reconciliation SQL and its actual bounded results."""

    def __init__(self, connection):
        self.connection, self.evidence = connection, []

    def execute(self, statement, parameters=None):
        frozen = self.connection.execute(statement, parameters or {}).freeze()
        rows = [dict(row) for row in frozen().mappings()]
        if len(rows) > 2000:
            raise ValueError("Investigation evidence limit exceeded")
        self.evidence.append(
            {
                "template": f"o2c-read-{len(self.evidence) + 1}",
                "sql": str(statement),
                "parameters": parameters or {},
                "rows": rows,
            }
        )
        return frozen()

    def rows(self, sql, parameters):
        return [dict(row) for row in self.execute(text(sql), parameters).mappings()]


def observe(reader, scope, role=None):
    with reader.begin() as raw:
        raw.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        if role:
            if role != "traceledger_assurance":
                raise ValueError("Unsupported observation role")
            raw.execute(text("SET LOCAL ROLE traceledger_assurance"))
        raw.execute(text("SET LOCAL statement_timeout='2000ms'"))
        raw.execute(text("SET LOCAL lock_timeout='1000ms'"))
        login = raw.execute(text("SELECT current_user")).scalar_one()
        if login not in {"traceledger_reader", "traceledger_assurance"}:
            raise ValueError("Investigation requires the read-only assurance role")
        captured = raw.execute(text("SELECT clock_timestamp()")).scalar_one()
        c = Recorder(raw)
        context = scope.get("context", {})
        anchor = scope.get("anchor") or next(
            (
                context[k]
                for k in ("invoice_id", "order_id", "receipt_id", "credit_id", "customer_id")
                if context.get(k)
            ),
            "",
        )
        trace = lineage_records(c, anchor, scope.get("snapshot_id"))
        ids = [row["id"] for row in trace["invoices"]]
        p = {"ids": ids, "anchor": anchor, "snapshot": scope.get("snapshot_id")}
        trace["orders"] = c.rows(
            """SELECT * FROM erp.sales_order WHERE id::text=:anchor OR id IN
            (SELECT order_id FROM erp.invoice WHERE id=ANY(:ids)) ORDER BY id LIMIT 201""",
            p,
        )
        order_ids = [row["id"] for row in trace["orders"]]
        trace["order_lines"] = c.rows(
            "SELECT * FROM erp.order_line WHERE order_id=ANY(:ids) ORDER BY id LIMIT 201",
            {"ids": order_ids},
        )
        trace["invoice_lines"] = c.rows(
            "SELECT * FROM erp.invoice_line WHERE invoice_id=ANY(:ids) ORDER BY id LIMIT 201", p
        )
        trace["receipts"] = c.rows(
            """SELECT * FROM erp.cash_receipt WHERE id::text=:anchor OR id IN
                        (SELECT receipt_id FROM integration.event WHERE invoice_id=ANY(:ids))
            ORDER BY id LIMIT 201""",
            p,
        )
        trace["allocations"] = c.rows(
            """SELECT * FROM erp.receipt_allocation WHERE invoice_id=ANY(:ids)
            OR receipt_id::text=:anchor OR id::text=:anchor ORDER BY id LIMIT 201""",
            p,
        )
        trace["credits"] = c.rows(
            "SELECT * FROM erp.credit_memo WHERE invoice_id=ANY(:ids) OR id::text=:anchor"
            " ORDER BY id LIMIT 201",
            p,
        )
        trace["journal_lines"] = c.rows(
            "SELECT * FROM gl.journal_line WHERE journal_id=ANY(:ids) ORDER BY id LIMIT 2000",
            {"ids": [j["id"] for j in trace["journals"]]},
        )
        trace["source_values"] = c.rows(
            """SELECT r.snapshot_id,r.id source_row_id,r.disposition,
            r.canonical_values->'Invoice'->>'value' invoice_number,r.sheet_name,r.row_ordinal,
            n.amount_gbp,COALESCE(q.reasons,'[]'::jsonb) reasons
            FROM public.source_row_canonical r LEFT JOIN public.normalized_line n ON
                (n.snapshot_id,n.source_row_id)=(r.snapshot_id,r.id)
                        LEFT JOIN public.quarantine_record q ON
            (q.snapshot_id,q.source_row_id)=(r.snapshot_id,r.id)
            WHERE (r.id=:anchor AND (CAST(:snapshot AS text) IS NULL OR r.snapshot_id=:snapshot))
                        OR EXISTS(SELECT 1 FROM erp.invoice i WHERE i.id=ANY(:ids) AND
            i.source_snapshot_id=r.snapshot_id
                AND i.source_invoice_number=btrim(r.canonical_values->'Invoice'->>'value'))
            ORDER BY r.snapshot_id,r.row_ordinal LIMIT 201""",
            p,
        )
        trace["staged"] = c.rows(
            "SELECT * FROM staging.record WHERE source_row_id=ANY(:ids) ORDER BY "
            "created_at LIMIT 201",
            {"ids": [r["source_row_id"] for r in trace["source_values"]]},
        )
        run_ids = {str(r["run_id"]) for r in trace["staged"]}
        if scope.get("migration_run_id"):
            run_ids.add(str(scope["migration_run_id"]))
        trace["migrations"] = c.rows(
            "SELECT * FROM integration.migration_run WHERE id::text=ANY(:ids) ORDER BY "
            "created_at LIMIT 11",
            {"ids": sorted(run_ids)},
        )
        migration_metrics = []
        if len(run_ids) <= 10:
            for run in trace["migrations"]:
                migration_metrics.append(
                    {
                        "id": str(run["id"]),
                        "status": run["status"],
                        "metrics": reconciliation(c, run["id"]),
                    }
                )
        checks = evaluate(trace, anchor, migration_metrics, bool(scope.get("source_run_id")))
        return {
            "adapter_version": VERSION,
            "captured_at": captured,
            "login": login,
            "read_only": True,
            "trace": trace,
            "sql_evidence": c.evidence,
            "checks": checks,
            "migration_reconciliation": migration_metrics,
        }


def evaluate(trace, anchor="", migrations=(), from_uat=False):
    """Deterministic checks over observations. Also testable with controlled evidence fixtures."""
    checks = []
    add = checks.append
    for name, rows in trace.items():
        if isinstance(rows, list) and len(rows) >= (
            100
            if name == "invoices"
            else 1000
            if name in {"events", "ar_entries", "journals", "legacy_rows", "source_rows"}
            else 2000
            if name == "journal_lines"
            else 11
            if name == "migrations"
            else 201
        ):
            add(
                check(
                    "LIMIT", name, "RELIABILITY", 5, "complete scope", "limit reached", waiting=True
                )
            )
            return checks
    invoices = trace.get("invoices", [])
    events = trace.get("events", [])
    entries = trace.get("ar_entries", [])
    journals = trace.get("journals", [])
    lines = trace.get("journal_lines", [])
    sources = trace.get("source_values", [])
    found_entity = any(
        trace.get(k) for k in ("invoices", "orders", "receipts", "credits", "source_values")
    )
    if found_entity:
        add(
            check(
                "ENTITY", anchor, "RELIABILITY", 5, "traceable transaction", "traceable transaction"
            )
        )
    else:
        add(
            check(
                "ENTITY",
                anchor or "not-captured",
                "RELIABILITY",
                5,
                "traceable transaction",
                "no transaction evidence",
                "No financial entity was captured or the identifier is unknown.",
                waiting=from_uat or not anchor,
            )
        )
    for source in sources:
        key = f"{source['snapshot_id']}:{source['source_row_id']}"
        add(
            check(
                "SOURCE_VALID",
                key,
                "SOURCE",
                0,
                "ACCEPTED",
                source["disposition"],
                "Quarantined rows are intentional source review items, not evidence of a "
                "posting defect.",
            )
        )
        staged = [
            s
            for s in trace.get("staged", [])
            if s["source_row_id"] == source["source_row_id"]
            and s["snapshot_id"] == source["snapshot_id"]
        ]
        latest = staged[-1] if staged else None
        targets = [
            line
            for line in trace.get("invoice_lines", [])
            if str(line.get("source_snapshot_id")) == str(source["snapshot_id"])
            and line.get("source_row_id") == source["source_row_id"]
        ]
        if latest and latest["disposition"] == "ACCEPTED":
            run = next((r for r in trace.get("migrations", []) if r["id"] == latest["run_id"]), {})
            waiting = not targets and run.get("status") in {"PENDING", "RUNNING"}
            add(
                check(
                    "SOURCE_TARGET_COUNT",
                    key,
                    "MIGRATION",
                    1,
                    1,
                    len(targets),
                    "Expected one target line for this eligible source line.",
                    waiting,
                )
            )
            for line in targets:
                add(
                    check(
                        "SOURCE_TARGET_AMOUNT",
                        key,
                        "MIGRATION",
                        1,
                        money(source["amount_gbp"]),
                        money(line["amount"]),
                    )
                )
    for order in trace.get("orders", []):
        if order["status"] == "INVOICED":
            add(
                check(
                    "ORDER_INVOICE",
                    order["id"],
                    "TARGET",
                    2,
                    1,
                    sum(1 for i in invoices if i.get("order_id") == order["id"]),
                )
            )
    with localcontext() as precision:
        precision.prec = 60
        for invoice in invoices:
            own_lines = [
                line
                for line in trace.get("invoice_lines", [])
                if line["invoice_id"] == invoice["id"]
            ]
            expected = sum(
                (money(line["quantity"]) * money(line["unit_price"])).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                for line in own_lines
            )
            add(
                check(
                    "INVOICE_TOTAL", invoice["id"], "TARGET", 2, expected, money(invoice["amount"])
                )
            )
    effects = [(i, "INVOICE_CREATED") for i in invoices]
    effects += [
        (r, "RECEIPT_RECORDED")
        for r in trace.get("receipts", [])
        if str(r["id"]) == anchor
        or any(e["boundary"] == "ERP_AR" and e["source_entity_id"] == r["id"] for e in events)
    ]
    effects += [(a, "RECEIPT_ALLOCATED") for a in trace.get("allocations", [])]
    effects += [(a, "CREDIT_MEMO_POSTED") for a in trace.get("credits", [])]
    for document, kind in effects:
        emitted = [
            e
            for e in events
            if e["boundary"] == "ERP_AR"
            and e["source_entity_id"] == document["id"]
            and e["event_type"] == kind
        ]
        add(check("ERP_EVENT_COUNT", document["id"], "TARGET", 2, 1, len(emitted)))
        for event in emitted:
            add(
                check(
                    "ERP_EVENT_AMOUNT",
                    event["id"],
                    "TARGET",
                    2,
                    money(document["amount"]),
                    money(event["amount"]),
                )
            )
    for event in events:
        if event["boundary"] in {"ERP_AR", "AR_GL"} and event["status"] in {
            "FAILED",
            "DEAD_LETTERED",
        }:
            add(
                check(
                    "POSTING_EVENT",
                    event["id"],
                    "AR" if event["boundary"] == "ERP_AR" else "GL",
                    3 if event["boundary"] == "ERP_AR" else 4,
                    "PROCESSED",
                    event["status"],
                    "A processing attempt failed; retries may recover. Cause is suspected.",
                )
            )
        if event["boundary"] != "ERP_AR":
            continue
        matched = [entry for entry in entries if entry["event_id"] == event["id"]]
        waiting = not matched and event["status"] in {"PENDING", "PROCESSING", "FAILED"}
        add(
            check(
                "AR_COUNT",
                event["id"],
                "AR",
                3,
                1,
                len(matched),
                f"Status {event['status']}; retryable delivery is inconclusive.",
                waiting,
            )
        )
        for entry in matched:
            kind, amount = event["event_type"], money(event["amount"])
            obligation, unapplied = Decimal(0), Decimal(0)
            if kind == "INVOICE_CREATED":
                obligation = amount
            elif kind == "RECEIPT_RECORDED":
                unapplied = amount
            elif kind == "RECEIPT_ALLOCATED":
                obligation, unapplied = -amount, -amount
            elif kind == "CREDIT_MEMO_POSTED":
                obligation = -amount
            elif kind == "TRANSACTION_REVERSED":
                original = next(
                    (
                        a
                        for a in entries
                        if str(a["id"]) == event.get("payload", {}).get("reversal_of")
                    ),
                    None,
                )
                if original is None:
                    add(
                        check(
                            "REVERSAL_SOURCE",
                            entry["id"],
                            "AR",
                            3,
                            "original entry",
                            None,
                            waiting=True,
                        )
                    )
                    continue
                obligation, unapplied = (
                    -money(original["amount"]),
                    -money(original["unapplied_amount"]),
                )
            else:
                add(check("AR_TYPE", event["id"], "AR", 3, "supported event", kind, waiting=True))
                continue
            add(
                check(
                    "AR_AMOUNT",
                    entry["id"],
                    "AR",
                    3,
                    [obligation, unapplied],
                    [money(entry["amount"]), money(entry["unapplied_amount"])],
                )
            )
    for entry in entries:
        own = [
            j
            for j in journals
            if j["ar_entry_id"] == entry["id"] and j["posting_status"] == "POSTED"
        ]
        downstream = [
            e for e in events if e["boundary"] == "AR_GL" and e["source_entity_id"] == entry["id"]
        ]
        waiting = not own and any(
            e["status"] in {"PENDING", "PROCESSING", "FAILED"} for e in downstream
        )
        add(
            check(
                "GL_COUNT",
                entry["id"],
                "GL",
                4,
                1,
                len(own),
                "Retryable or in-flight GL delivery is not a confirmed permanent loss.",
                waiting,
            )
        )
        for journal in own:
            own_lines = [line for line in lines if line["journal_id"] == journal["id"]]
            debit = sum((money(line["debit"]) for line in own_lines), Decimal(0))
            credit = sum((money(line["credit"]) for line in own_lines), Decimal(0))
            add(check("GL_BALANCED", journal["id"], "BALANCE", 4, Decimal(0), debit - credit))
            actual = defaultdict(lambda: [Decimal(0), Decimal(0)])
            for line in own_lines:
                actual[line["account_code"]][0] += money(line["debit"])
                actual[line["account_code"]][1] += money(line["credit"])
            expected = {}
            if journal.get("reversal_of"):
                original = [
                    line for line in lines if str(line["journal_id"]) == str(journal["reversal_of"])
                ]
                if not original:
                    add(
                        check(
                            "GL_REVERSAL_SOURCE",
                            journal["id"],
                            "GL",
                            4,
                            "original journal",
                            None,
                            waiting=True,
                        )
                    )
                    continue
                for line in original:
                    pair = expected.setdefault(line["account_code"], [Decimal(0), Decimal(0)])
                    pair[0] += money(line["credit"])
                    pair[1] += money(line["debit"])
            elif entry["transaction_type"] in ACCOUNTS:
                dr, cr = ACCOUNTS[entry["transaction_type"]]
                amount = abs(money(entry["amount"])) or abs(money(entry["unapplied_amount"]))
                expected = {dr: [amount, Decimal(0)], cr: [Decimal(0), amount]}
            else:
                add(
                    check(
                        "GL_MAPPING_UNKNOWN",
                        journal["id"],
                        "GL",
                        4,
                        "independent mapping rule",
                        None,
                        waiting=True,
                    )
                )
                continue
            add(check("GL_MAPPING", journal["id"], "GL", 4, expected, dict(actual)))
    ar = sum((money(a["amount"]) for a in entries), Decimal(0))
    gl = sum(
        (
            money(line["debit"]) - money(line["credit"])
            for line in lines
            if line["account_code"] == "1100"
        ),
        Decimal(0),
    )
    if entries or journals:
        waiting = any(c["status"] == "INSUFFICIENT" for c in checks if c["code"] == "GL_COUNT")
        add(
            check(
                "AR_GL",
                anchor,
                "BALANCE",
                4,
                ar,
                gl,
                "Scoped AR obligations versus the GBP 1100 control account.",
                waiting,
            )
        )
    for run in migrations:
        metrics = run["metrics"]
        for code, expected, actual in (
            ("MIGRATION_COMPLETENESS", metrics["eligible_lines"], metrics["migrated_lines"]),
            ("MIGRATION_VARIANCE", Decimal(0), metrics["financial_variance"]),
            ("MIGRATION_DUPLICATES", 0, metrics["duplicate_effects"]),
            ("MIGRATION_LINE_VALUES", 0, metrics["mismatched_lines"]),
            ("MIGRATION_POPULATION", True, metrics["population_balances"]),
        ):
            add(
                check(
                    code,
                    run["id"],
                    "MIGRATION",
                    1,
                    expected,
                    actual,
                    "Existing migration reconciliation; scope is the referenced run.",
                    run["status"] in {"PENDING", "RUNNING", "INTEGRATING"},
                )
            )
    return checks
