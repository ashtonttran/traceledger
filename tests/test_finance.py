"""Independent Phase 2 accounting examples: expected amounts are literal specification values."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError, OperationalError

from traceledger import finance as f
from traceledger.api import app
from traceledger.financial_worker import drain, process_events, retry_event
from traceledger.ingestion import ingest
from traceledger.migration import finish_runs, migrate, reconciliation, start_run

pytestmark = pytest.mark.integration
DAY = date(2042, 6, 1)


@pytest.fixture
def scenario(pg_engine):
    with pg_engine.begin() as c:
        customer = f.create_customer(c, f"SIMULATED test {uuid.uuid4()}")
        product = f.create_product(c, "SIMULATED product", "50.00")
        order = f.create_order(c, customer["id"])
        line = f.save_line(c, order["id"], product["id"], 10, "50.00")
    return {"customer": customer, "product": product, "order": order, "line": line}


def invoice(engine, s, posting_date=DAY):
    with engine.begin() as c:
        f.transition_order(c, s["order"]["id"], "approve")
        f.transition_order(c, s["order"]["id"], "fulfill")
        result = f.transition_order(c, s["order"]["id"], "invoice", posting_date)
    drain(engine)
    return result


def receipt(engine, s, amount="200.00"):
    with engine.begin() as c:
        result = f.record_receipt(c, s["customer"]["id"], amount, DAY)
    drain(engine)
    return result


def balance(engine, invoice_id):
    with engine.connect() as c:
        return f.execute(
            c, "SELECT sum(amount) FROM ar.entry WHERE invoice_id=:id", {"id": invoice_id}
        ).scalar_one()


@pytest.mark.parametrize("case", range(1, 8), ids=[f"ERP-{n:03}" for n in range(1, 8)])
def test_erp_catalog(pg_engine, scenario, case):
    s = scenario
    if case == 1:
        with pg_engine.connect() as c:
            assert f.one(
                c,
                "SELECT status,customer_id FROM erp.sales_order WHERE id=:id",
                {"id": s["order"]["id"]},
            ) == {"status": "DRAFT", "customer_id": s["customer"]["id"]}
    elif case == 2:
        assert s["line"]["amount"] == Decimal("500.00")
        assert f.line_total(3, "0.335") == Decimal("1.01")
        with pg_engine.begin() as c:
            modified = f.save_line(
                c, s["order"]["id"], s["product"]["id"], 3, "0.335", s["line"]["id"]
            )
            assert modified["amount"] == Decimal("1.01")
    elif case == 3:
        invoice(pg_engine, s)
        with pg_engine.connect() as c:
            assert (
                f.one(
                    c, "SELECT status FROM erp.sales_order WHERE id=:id", {"id": s["order"]["id"]}
                )["status"]
                == "INVOICED"
            )
            assert (
                f.execute(
                    c,
                    "SELECT count(*) FROM erp.fulfillment WHERE order_id=:id",
                    {"id": s["order"]["id"]},
                ).scalar_one()
                == 1
            )
    elif case == 4:
        with pg_engine.begin() as c, pytest.raises(f.BusinessError, match="Invalid order"):
            f.transition_order(c, s["order"]["id"], "fulfill")
    elif case == 5:
        i = invoice(pg_engine, s)
        assert i["amount"] == Decimal("500.00")
        assert i["due_date"].isoformat() == "2042-07-01"
    elif case == 6:
        i = invoice(pg_engine, s)
        with pg_engine.begin() as c, pytest.raises(DBAPIError, match="immutable"):
            f.execute(c, "UPDATE erp.invoice SET amount=1 WHERE id=:id", {"id": i["id"]})
        with pg_engine.begin() as c, pytest.raises(f.BusinessError, match="draft"):
            f.save_line(c, s["order"]["id"], s["product"]["id"], 1, "1.00")
    else:
        i = invoice(pg_engine, s)
        with pg_engine.begin() as c:
            credit = f.adjust_invoice(c, i["id"], "50.00", DAY, reason="SIMULATED return")
        drain(pg_engine)
        assert credit["amount"] == Decimal("50.00")
        assert balance(pg_engine, i["id"]) == Decimal("450.00")


@pytest.mark.parametrize("case", range(1, 9), ids=[f"AR-{n:03}" for n in range(1, 9)])
def test_ar_catalog(pg_engine, scenario, case):
    i = invoice(pg_engine, scenario)
    if case == 1:
        assert balance(pg_engine, i["id"]) == Decimal("500.00")
        return
    r = receipt(pg_engine, scenario, "500.00" if case == 3 else "200.00")
    if case in (2, 3, 5, 6, 7, 8):
        with pg_engine.begin() as c:
            f.adjust_invoice(
                c, i["id"], "500.00" if case == 3 else "200.00", DAY, receipt_id=r["id"]
            )
        drain(pg_engine)
    if case == 2:
        assert balance(pg_engine, i["id"]) == Decimal("300.00")
    elif case == 3:
        assert balance(pg_engine, i["id"]) == Decimal("0.00")
        with pg_engine.connect() as c:
            assert (
                f.one(c, "SELECT status FROM ar.invoice_balance WHERE id=:id", {"id": i["id"]})[
                    "status"
                ]
                == "PAID"
            )
    elif case == 4:
        with pg_engine.connect() as c:
            assert f.execute(
                c,
                "SELECT sum(unapplied_amount) FROM ar.entry WHERE receipt_id=:id",
                {"id": r["id"]},
            ).scalar_one() == Decimal("200.00")
        assert balance(pg_engine, i["id"]) == Decimal("500.00")
    elif case in (5, 6):
        with pg_engine.begin() as c:
            f.adjust_invoice(c, i["id"], "50.00", DAY, reason="SIMULATED return")
        drain(pg_engine)
        assert balance(pg_engine, i["id"]) == Decimal("250.00")
        if case == 6:
            with pg_engine.connect() as c:
                assert f.execute(
                    c,
                    "SELECT sum(amount) FROM ar.entry WHERE customer_id=:id",
                    {"id": scenario["customer"]["id"]},
                ).scalar_one() == Decimal("250.00")
    elif case == 7:
        with pg_engine.begin() as c, pytest.raises(f.BusinessError, match="unapplied"):
            f.adjust_invoice(c, i["id"], "1.00", DAY, receipt_id=r["id"])
        with pg_engine.begin() as c, pytest.raises(f.BusinessError, match="open invoice"):
            f.adjust_invoice(c, i["id"], "301.00", DAY, reason="too much")
    else:
        with pg_engine.begin() as c:
            entry = f.one(
                c,
                (
                    "SELECT * FROM ar.entry WHERE invoice_id=:id AND "
                    "transaction_type='RECEIPT_ALLOCATED'"
                ),
                {"id": i["id"]},
            )
            f.reverse_entry(c, entry["id"], DAY)
        drain(pg_engine)
        assert balance(pg_engine, i["id"]) == Decimal("500.00")
        with pg_engine.connect() as c:
            assert (
                f.execute(
                    c, "SELECT count(*) FROM ar.entry WHERE reversal_of=:id", {"id": entry["id"]}
                ).scalar_one()
                == 1
            )
            assert f.one(c, "SELECT amount FROM ar.entry WHERE id=:id", {"id": entry["id"]})[
                "amount"
            ] == Decimal("-200.00")


@pytest.mark.parametrize("case", range(1, 10), ids=[f"GL-{n:03}" for n in range(1, 10)])
def test_gl_catalog(pg_engine, scenario, case):
    i = invoice(pg_engine, scenario)
    kind, expected = "INVOICE_CREATED", {"1100": ("500.00", "0.00"), "4000": ("0.00", "500.00")}
    if case in (3, 4):
        r = receipt(pg_engine, scenario)
        kind, expected = (
            "RECEIPT_RECORDED",
            {"1000": ("200.00", "0.00"), "2100": ("0.00", "200.00")},
        )
        if case == 4:
            with pg_engine.begin() as c:
                f.adjust_invoice(c, i["id"], "200.00", DAY, receipt_id=r["id"])
            kind, expected = (
                "RECEIPT_ALLOCATED",
                {"2100": ("200.00", "0.00"), "1100": ("0.00", "200.00")},
            )
    if case == 5:
        with pg_engine.begin() as c:
            f.adjust_invoice(c, i["id"], "50.00", DAY, reason="SIMULATED return")
        kind, expected = (
            "CREDIT_MEMO_POSTED",
            {"4100": ("50.00", "0.00"), "1100": ("0.00", "50.00")},
        )
    drain(pg_engine)
    with pg_engine.connect() as c:
        journal = f.one(
            c,
            """SELECT j.* FROM gl.journal j JOIN ar.entry a ON a.id=j.ar_entry_id
            WHERE a.customer_id=:customer AND a.transaction_type=:kind""",
            {"customer": scenario["customer"]["id"], "kind": kind},
        )
    if case in (1, 2, 3, 4, 5):
        with pg_engine.connect() as c:
            lines = f.rows(
                c,
                ("SELECT account_code,debit,credit FROM gl.journal_line WHERE journal_id=:id"),
                {"id": journal["id"]},
            )
            actual = {x["account_code"]: (str(x["debit"]), str(x["credit"])) for x in lines}
            assert actual == expected
            assert sum(x["debit"] - x["credit"] for x in lines) == 0
    elif case == 6:
        with pg_engine.begin() as c:
            f.reverse_entry(c, journal["ar_entry_id"], DAY)
        drain(pg_engine)
        with pg_engine.connect() as c:
            reversed_ = f.one(
                c, "SELECT * FROM gl.journal WHERE reversal_of=:id", {"id": journal["id"]}
            )
            lines = f.rows(
                c,
                ("SELECT account_code,debit,credit FROM gl.journal_line WHERE journal_id=:id"),
                {"id": reversed_["id"]},
            )
            assert {x["account_code"]: (str(x["debit"]), str(x["credit"])) for x in lines} == {
                "1100": ("0.00", "500.00"),
                "4000": ("500.00", "0.00"),
            }
        assert balance(pg_engine, i["id"]) == Decimal("0.00")
    elif case == 7:
        with pg_engine.begin() as c:
            f.execute(c, "UPDATE gl.accounting_period SET status='CLOSED' WHERE code='2042-06'")
        try:
            with pg_engine.begin() as c, pytest.raises(f.BusinessError, match="closed"):
                f.record_receipt(c, scenario["customer"]["id"], "10.00", DAY)
        finally:
            with pg_engine.begin() as c:
                f.execute(c, "UPDATE gl.accounting_period SET status='OPEN' WHERE code='2042-06'")
    elif case == 8:
        # Isolated mapping version, deliberately unknown. Balanced defaults must not hide it.
        with pg_engine.begin() as c:
            r = f.record_receipt(c, scenario["customer"]["id"], "20.00", DAY)
            f.execute(
                c,
                (
                    "UPDATE integration.event SET mapping_version='missing-version' "
                    "WHERE receipt_id=:id"
                ),
                {"id": r["id"]},
            )
        drain(pg_engine)
        with pg_engine.connect() as c:
            failed = f.one(
                c,
                ("SELECT * FROM integration.event WHERE receipt_id=:id AND boundary='AR_GL'"),
                {"id": r["id"]},
            )
            assert failed["status"] == "DEAD_LETTERED"
            assert "mapping" in failed["error_details"]
            assert (
                f.execute(
                    c, "SELECT count(*) FROM gl.journal WHERE event_id=:id", {"id": failed["id"]}
                ).scalar_one()
                == 0
            )
    else:
        for sql in (
            "UPDATE gl.journal_line SET debit=1 WHERE journal_id=:id",
            "DELETE FROM gl.journal_line WHERE journal_id=:id",
            "UPDATE gl.journal SET posting_status='DRAFT' WHERE id=:id",
        ):
            with pg_engine.begin() as c, pytest.raises(DBAPIError):
                f.execute(c, sql, {"id": journal["id"]})


@pytest.mark.parametrize("case", range(1, 9), ids=[f"INT-{n:03}" for n in range(1, 9)])
def test_integration_catalog(pg_engine, scenario, monkeypatch, case):
    from traceledger import financial_worker as worker

    i = invoice(pg_engine, scenario)
    with pg_engine.connect() as c:
        initial = f.rows(
            c,
            ("SELECT * FROM integration.event WHERE invoice_id=:id ORDER BY created_at"),
            {"id": i["id"]},
        )
    assert len(initial) == 3
    assert all(x["status"] == "PROCESSED" for x in initial)
    if case == 2:
        r = receipt(pg_engine, scenario)
        with pg_engine.begin() as c:
            f.adjust_invoice(c, i["id"], "200.00", DAY, receipt_id=r["id"])
        drain(pg_engine)
        assert balance(pg_engine, i["id"]) == Decimal("300.00")
    elif case == 3:
        with pg_engine.begin() as c:
            f.execute(
                c,
                ("UPDATE integration.event SET status='PENDING' WHERE invoice_id=:id"),
                {"id": i["id"]},
            )
        drain(pg_engine)
        with pg_engine.connect() as c:
            assert (
                f.execute(
                    c, "SELECT count(*) FROM ar.entry WHERE invoice_id=:id", {"id": i["id"]}
                ).scalar_one()
                == 1
            )
            assert (
                f.execute(
                    c,
                    (
                        "SELECT count(*) FROM gl.journal j JOIN ar.entry a ON "
                        "a.id=j.ar_entry_id WHERE a.invoice_id=:id"
                    ),
                    {"id": i["id"]},
                ).scalar_one()
                == 1
            )
    elif case in (4, 5):
        original = worker.process_ar
        error = (
            OperationalError("simulated temporary connection failure", {}, None)
            if case == 4
            else f.BusinessError("SIMULATED permanent exception")
        )

        def fail(c, e):
            raise error

        with pg_engine.begin() as c:
            r = f.record_receipt(c, scenario["customer"]["id"], "10.00", DAY)
        monkeypatch.setattr(worker, "process_ar", fail)
        process_events(pg_engine)
        with pg_engine.connect() as c:
            e = f.one(
                c,
                ("SELECT * FROM integration.event WHERE receipt_id=:id AND boundary='ERP_AR'"),
                {"id": r["id"]},
            )
            assert e["status"] == ("FAILED" if case == 4 else "DEAD_LETTERED")
            assert e["retry_count"] == 1
        monkeypatch.setattr(worker, "process_ar", original)
        with pg_engine.begin() as c:
            retry_event(c, e["id"])
        drain(pg_engine)
        with pg_engine.connect() as c:
            assert f.execute(
                c,
                "SELECT sum(unapplied_amount) FROM ar.entry WHERE receipt_id=:id",
                {"id": r["id"]},
            ).scalar_one() == Decimal("10.00")
    elif case == 6:
        with pg_engine.begin() as c:
            r = f.record_receipt(c, scenario["customer"]["id"], "25.00", DAY)
        # Simulate process death after writing a financial effect, before committing the event.
        with pytest.raises(RuntimeError), pg_engine.begin() as c:
            e = f.one(
                c,
                (
                    "SELECT * FROM integration.event WHERE receipt_id=:id AND "
                    "boundary='ERP_AR' FOR UPDATE"
                ),
                {"id": r["id"]},
            )
            worker.process_ar(c, e)
            raise RuntimeError("SIMULATED restart")
        restarted = pg_engine.execution_options()
        drain(restarted)
        with pg_engine.connect() as c:
            assert f.execute(
                c,
                "SELECT sum(unapplied_amount) FROM ar.entry WHERE receipt_id=:id",
                {"id": r["id"]},
            ).scalar_one() == Decimal("25.00")
    elif case == 7:
        with TestClient(app) as client:
            result = client.get(f"/api/v1/finance/lineage/{i['id']}")
            assert result.status_code == 200
            data = result.json()
            assert len(data["invoices"]) == len(data["ar_entries"]) == len(data["journals"]) == 1
            assert len(data["events"]) == 3
            assert data["events"][1]["causation_id"] is not None
    elif case == 8:
        with pg_engine.connect() as c:
            ar = f.execute(
                c,
                "SELECT sum(amount) FROM ar.entry WHERE customer_id=:id",
                {"id": scenario["customer"]["id"]},
            ).scalar_one()
            gl = f.execute(
                c,
                """SELECT sum(l.debit-l.credit) FROM gl.journal_line l
                JOIN gl.journal j ON j.id=l.journal_id JOIN ar.entry a ON a.id=j.ar_entry_id
                WHERE a.customer_id=:id AND l.account_code='1100'""",
                {"id": scenario["customer"]["id"]},
            ).scalar_one()
            assert ar == gl == Decimal("500.00")


@pytest.mark.parametrize("case", range(1, 8), ids=[f"MIG-{n:03}" for n in range(1, 8)])
def test_migration_catalog(pg_engine, workbook, tmp_path, case):
    snapshot = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    with pg_engine.begin() as c:
        run = start_run(c, snapshot["snapshot_id"])
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.connect() as c:
        metrics = reconciliation(c, run["id"])
        status = f.one(
            c, "SELECT status FROM integration.migration_run WHERE id=:id", {"id": run["id"]}
        )["status"]
    assert status == "SUCCEEDED"
    assert metrics["passed"] is True
    if case == 1:
        assert metrics["source_lines"] == metrics["staged_lines"] == 10
        assert metrics["accepted_lines"] == 5
        assert metrics["quarantined_lines"] == 5
    elif case == 2:
        assert metrics["eligible_lines"] == metrics["migrated_lines"] == 5
        assert metrics["target_documents"] == 4
    elif case == 3:
        assert metrics["financial_variance"] == Decimal("0.00")
        with pg_engine.connect() as c:
            repeated = f.rows(
                c,
                (
                    "SELECT amount FROM erp.invoice WHERE source_snapshot_id=:id AND "
                    "source_invoice_number='SYN-0001'"
                ),
                {"id": snapshot["snapshot_id"]},
            )
            assert repeated == [{"amount": Decimal("2.02")}]
    elif case == 4:
        assert metrics["traceable_lines"] == 5
    elif case in (5, 6):
        with pg_engine.connect() as c:
            rejected = f.rows(
                c,
                (
                    "SELECT reasons FROM staging.record WHERE run_id=:id AND "
                    "disposition='QUARANTINED'"
                ),
                {"id": run["id"]},
            )
        assert len(rejected) == 5
        assert any("unmatched_cancellation" in r["reasons"] for r in rejected)
    else:
        with pg_engine.begin() as c:
            rerun = start_run(c, snapshot["snapshot_id"])
        assert migrate(pg_engine, rerun["id"])
        drain(pg_engine)
        finish_runs(pg_engine)
        with pg_engine.connect() as c:
            again = reconciliation(c, rerun["id"])
        assert again["target_documents"] == again["ar_entries"] == again["gl_journals"] == 4
        assert again["duplicate_effects"] == 0
        assert again["passed"] is True


def test_read_only_assurance_role(pg_engine, scenario):
    invoice(pg_engine, scenario)
    with pg_engine.begin() as c:
        f.execute(c, "SET LOCAL ROLE traceledger_assurance")
        assert f.execute(c, "SELECT count(*) FROM gl.journal").scalar_one() > 0
    for sql in (
        "UPDATE erp.invoice SET amount=0",
        "DELETE FROM ar.entry",
        (
            "INSERT INTO gl.account(code,name,account_type,normal_balance) "
            "VALUES ('9999','bad','ASSET','DEBIT')"
        ),
        "CREATE TABLE public.forbidden(id integer)",
    ):
        with pg_engine.begin() as c, pytest.raises(DBAPIError, match="permission denied"):
            f.execute(c, "SET LOCAL ROLE traceledger_assurance")
            f.execute(c, sql)


def test_financial_api_filters_export_and_invalid_writes(pg_engine, scenario):
    i = invoice(pg_engine, scenario)
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/finance/customers",
                json={"name": "SIMULATED browser"},
                headers={"origin": "https://untrusted.example"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/finance/products", json={"description": "SIMULATED", "unit_price": 1.5}
            ).status_code
            == 422
        )
        result = client.get(
            "/api/v1/finance/entries",
            params={"customer_id": str(scenario["customer"]["id"]), "page_size": 1},
        )
        assert result.status_code == 200
        assert result.json()["total"] == 1
        assert result.json()["items"][0]["amount"] == "500.00"
        exported = client.get(
            "/api/v1/finance/entries", params={"invoice_id": str(i["id"]), "export": "true"}
        )
        assert exported.status_code == 200
        assert "500.00" in exported.text
        assert (
            client.get("/api/v1/finance/orders", params={"q": "%_' OR true --"}).json()["total"]
            == 0
        )


@pytest.mark.parametrize("value", [0, "-1", "NaN", "Infinity", "0.001", 1.5, True])
def test_financial_amount_rejections(value):
    with pytest.raises(f.BusinessError):
        f.money(value)


def test_shared_receipt_allocations_are_serialized(pg_engine, scenario):
    first = invoice(pg_engine, scenario)
    with pg_engine.begin() as c:
        second_order = f.create_order(c, scenario["customer"]["id"])
        f.save_line(c, second_order["id"], scenario["product"]["id"], 10, "50.00")
    second = invoice(pg_engine, {**scenario, "order": second_order})
    cash = receipt(pg_engine, scenario)

    def allocate(i):
        try:
            with pg_engine.begin() as c:
                f.adjust_invoice(c, i["id"], "150.00", DAY, receipt_id=cash["id"])
            return "accepted"
        except f.BusinessError:
            return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(allocate, [first, second]))
    assert sorted(outcomes) == ["accepted", "rejected"]
    drain(pg_engine)
    with pg_engine.connect() as c:
        assert f.execute(
            c, "SELECT sum(unapplied_amount) FROM ar.entry WHERE receipt_id=:id", {"id": cash["id"]}
        ).scalar_one() == Decimal("50.00")


def test_reversing_adjustments_then_invoice_preserves_full_history(pg_engine, scenario):
    i = invoice(pg_engine, scenario)
    with pg_engine.begin() as c:
        f.adjust_invoice(c, i["id"], "50.00", DAY, reason="SIMULATED correction")
    drain(pg_engine)
    with pg_engine.connect() as c:
        credit = f.one(
            c,
            (
                "SELECT id FROM ar.entry WHERE invoice_id=:id AND "
                "transaction_type='CREDIT_MEMO_POSTED'"
            ),
            {"id": i["id"]},
        )
        original = f.one(
            c,
            "SELECT id FROM ar.entry WHERE invoice_id=:id AND transaction_type='INVOICE_CREATED'",
            {"id": i["id"]},
        )
    with pg_engine.begin() as c, pytest.raises(f.BusinessError, match="adjustments"):
        f.reverse_entry(c, original["id"], DAY)
    with pg_engine.begin() as c:
        f.reverse_entry(c, credit["id"], DAY)
    drain(pg_engine)
    with pg_engine.begin() as c:
        f.reverse_entry(c, original["id"], DAY)
    drain(pg_engine)
    assert balance(pg_engine, i["id"]) == Decimal("0.00")
    with pg_engine.connect() as c:
        assert (
            f.execute(
                c, "SELECT count(*) FROM ar.entry WHERE invoice_id=:id", {"id": i["id"]}
            ).scalar_one()
            == 4
        )


def test_order_cancellation_and_database_invoice_append_controls(pg_engine, scenario):
    with pg_engine.begin() as c:
        cancelled = f.transition_order(c, scenario["order"]["id"], "cancel")
        assert cancelled["status"] == "CANCELLED"
    with pg_engine.begin() as c, pytest.raises(f.BusinessError):
        f.transition_order(c, scenario["order"]["id"], "approve")
    with pg_engine.begin() as c:
        another = f.create_order(c, scenario["customer"]["id"])
        f.save_line(c, another["id"], scenario["product"]["id"], 10, "50.00")
    i = invoice(pg_engine, {**scenario, "order": another})
    with pg_engine.begin() as c, pytest.raises(DBAPIError, match="cannot be extended"):
        f.execute(
            c,
            """INSERT INTO erp.invoice_line(id,invoice_id,product_id,quantity,unit_price,amount)
            VALUES (gen_random_uuid(),:invoice,:product,1,1,1)""",
            {"invoice": i["id"], "product": scenario["product"]["id"]},
        )


def test_aging_and_period_filtered_trial_balance(pg_engine, scenario):
    invoice(pg_engine, scenario, date(2055, 6, 1))
    with TestClient(app) as client:
        summary = client.get("/api/v1/finance/summary?as_of=2055-08-02").json()
        bucket = next(x for x in summary["aging"] if x["name"] == "31-60 days")
        assert bucket["amount"] == "500.00"
        accounts = client.get("/api/v1/finance/accounts?period=2055-06&account=1100").json()
        assert accounts["items"][0]["net_debit"] == "500.00"
        empty = client.get("/api/v1/finance/accounts?period=2055-07&account=1100").json()
        assert Decimal(empty["items"][0]["net_debit"]) == 0


def test_migration_restart_after_committed_load(pg_engine, workbook, tmp_path):
    from traceledger.migration import run_stage

    snapshot = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    with pg_engine.begin() as c:
        run = start_run(c, snapshot["snapshot_id"])
        f.execute(
            c,
            "UPDATE integration.migration_run SET status='RUNNING' WHERE id=:id",
            {"id": run["id"]},
        )
    p = {
        "run": run["id"],
        "snapshot": snapshot["snapshot_id"],
        "correlation": run["correlation_id"],
    }
    for name in ("extract", "stage", "validate", "transform", "load"):
        with pg_engine.begin() as c:
            run_stage(c, name, p)
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.connect() as c:
        metrics = reconciliation(c, run["id"])
    assert metrics["passed"]
    assert metrics["ar_entries"] == metrics["gl_journals"] == 4


def test_zero_rounded_amount_and_ambiguous_invoice_quarantine(pg_engine, workbook, tmp_path):
    from openpyxl import load_workbook

    book = load_workbook(workbook)
    book.worksheets[0].cell(2, 6, "0.001")
    # Same invoice number with conflicting customers is not split into invented invoices.
    book.worksheets[1].cell(4, 1, "SYN-0002")
    book.save(workbook)
    book.close()
    snapshot = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    with pg_engine.begin() as c:
        run = start_run(c, snapshot["snapshot_id"])
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.connect() as c:
        reasons = f.rows(
            c, "SELECT reasons FROM staging.record WHERE run_id=:id", {"id": run["id"]}
        )
        metrics = reconciliation(c, run["id"])
    assert any("zero_rounded_amount" in r["reasons"] for r in reasons)
    assert any("ambiguous_invoice_relationship" in r["reasons"] for r in reasons)
    assert metrics["accepted_lines"] == 1
    assert metrics["quarantined_lines"] == 9
    assert metrics["passed"]


def test_transient_retry_limit_is_visible_and_has_no_partial_effects(
    pg_engine, scenario, monkeypatch
):
    from traceledger import financial_worker as worker

    with pg_engine.begin() as c:
        r = f.record_receipt(c, scenario["customer"]["id"], "20.00", DAY)

    def fail(c, event):
        raise OperationalError("SIMULATED temporary failure", {}, None)

    monkeypatch.setattr(worker, "process_ar", fail)
    for _ in range(3):
        with pg_engine.begin() as c:
            f.execute(
                c,
                "UPDATE integration.event SET available_at=now() WHERE receipt_id=:id",
                {"id": r["id"]},
            )
        process_events(pg_engine)
    with pg_engine.connect() as c:
        e = f.one(c, "SELECT * FROM integration.event WHERE receipt_id=:id", {"id": r["id"]})
        assert e["status"] == "DEAD_LETTERED"
        assert e["retry_count"] == 3
        assert (
            f.execute(
                c, "SELECT count(*) FROM ar.entry WHERE receipt_id=:id", {"id": r["id"]}
            ).scalar_one()
            == 0
        )


def test_legacy_original_values_and_paginated_migration_review(pg_engine, workbook, tmp_path):
    snapshot = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    sid = snapshot["snapshot_id"]
    with pg_engine.begin() as c:
        run = start_run(c, sid)
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    with TestClient(app) as client:
        header = client.get(
            "/api/v1/finance/legacy",
            params={"snapshot_id": sid, "q": "SYN-0001", "cancellation": "NO"},
        ).json()
        assert header["items"][0]["source_lines"] == 2
        assert header["items"][0]["accepted_amount"] == "2.02"
        cancelled = client.get(
            "/api/v1/finance/legacy",
            params={"snapshot_id": sid, "view": "lines", "cancellation": "YES"},
        ).json()
        assert cancelled["total"] == 1
        assert cancelled["items"][0]["invoice_number"] == "cSYN-0001"
        assert cancelled["items"][0]["quantity"] == "-1"
        url = f"/api/v1/finance/migrations/{run['id']}/records"
        a = client.get(url, params={"disposition": "QUARANTINED", "page_size": 2}).json()
        b = client.get(url, params={"disposition": "QUARANTINED", "page_size": 2, "page": 2}).json()
        assert a["total"] == b["total"] == 5
        assert {r["source_row_id"] for r in a["items"]}.isdisjoint(
            {r["source_row_id"] for r in b["items"]}
        )


def test_unallocated_receipt_lineage_from_entry_and_event(pg_engine, scenario):
    cash = receipt(pg_engine, scenario)
    with pg_engine.connect() as c:
        entry = f.one(c, "SELECT * FROM ar.entry WHERE receipt_id=:id", {"id": cash["id"]})
    with TestClient(app) as client:
        for id_ in (entry["id"], entry["event_id"]):
            r = client.get(f"/api/v1/finance/lineage/{id_}")
            assert r.status_code == 200
            assert len(r.json()["ar_entries"]) == len(r.json()["journals"]) == 1
            assert len(r.json()["events"]) == 3


def test_aging_configuration_rejects_overlaps(pg_engine):
    with TestClient(app) as client:
        result = client.put(
            "/api/v1/finance/aging-buckets",
            json={
                "buckets": [
                    {"name": "first", "min_days": -2147483647, "max_days": 30},
                    {"name": "overlap", "min_days": 30, "max_days": None},
                ]
            },
        )
        assert result.status_code == 409
        assert "nonoverlapping" in result.json()["detail"]
        assert client.get("/api/v1/finance/aging-buckets").json()["total"] == 5


def test_unmigrated_source_lineage_keeps_original_observation(pg_engine, workbook, tmp_path):
    snapshot = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    with pg_engine.connect() as c:
        source = f.one(
            c,
            """SELECT id FROM source_row WHERE snapshot_id=:id
            ORDER BY selection_ordinal LIMIT 1""",
            {"id": snapshot["snapshot_id"]},
        )
    with TestClient(app) as client:
        result = client.get(
            f"/api/v1/finance/lineage/{source['id']}",
            params={"snapshot_id": snapshot["snapshot_id"]},
        )
        assert result.status_code == 200
        assert len(result.json()["legacy_rows"]) == 1
        assert "0.335" in result.json()["legacy_rows"][0]["original_values"]
        assert result.json()["invoices"] == result.json()["source_rows"] == []


def test_migration_waits_for_recoverable_event_and_records_real_stage_times(
    pg_engine, workbook, tmp_path, monkeypatch
):
    from traceledger import financial_worker as worker

    snapshot = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    with pg_engine.begin() as c:
        run = start_run(c, snapshot["snapshot_id"])
    assert migrate(pg_engine, run["id"], raise_errors=True)
    original = worker.process_ar
    failed = False

    def once(c, event):
        nonlocal failed
        if not failed:
            failed = True
            raise OperationalError("SIMULATED transient failure", {}, None)
        return original(c, event)

    monkeypatch.setattr(worker, "process_ar", once)
    process_events(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.begin() as c:
        assert (
            f.one(
                c, "SELECT status FROM integration.migration_run WHERE id=:id", {"id": run["id"]}
            )["status"]
            == "INTEGRATING"
        )
        stage = f.one(
            c,
            ("SELECT * FROM integration.migration_stage WHERE run_id=:id AND name='integrate'"),
            {"id": run["id"]},
        )
        assert stage["status"] == "RUNNING" and stage["finished_at"] is None
        f.execute(
            c,
            ("UPDATE integration.event SET available_at=now() WHERE migration_run_id=:id"),
            {"id": run["id"]},
        )
    drain(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.connect() as c:
        assert (
            f.one(
                c, "SELECT status FROM integration.migration_run WHERE id=:id", {"id": run["id"]}
            )["status"]
            == "SUCCEEDED"
        )
        stages = f.rows(
            c, "SELECT * FROM integration.migration_stage WHERE run_id=:id", {"id": run["id"]}
        )
    assert len(stages) == 8
    assert all(s["finished_at"] >= s["started_at"] and s["duration_ms"] > 0 for s in stages)
