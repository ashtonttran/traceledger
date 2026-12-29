"""Actual independent SQL, real reader login, and small isolated data-failure fixtures."""

import csv
import hashlib
import json
import os
import uuid
from datetime import date

import pytest
from psycopg import sql
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from traceledger import finance as f
from traceledger.evidence_export import (
    EXCEPTION_HEADERS,
    SQL_PATH,
    VerificationError,
    collect,
    export,
    verify_connection,
)
from traceledger.financial_worker import drain
from traceledger.fixtures import make_fixture
from traceledger.ingestion import ingest
from traceledger.migration import finish_runs, migrate, start_run
from traceledger.verify_access import verify as verify_access

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def reader(pg_engine):
    password = os.getenv("ASSURANCE_PASSWORD")
    if not password:
        pytest.fail("ASSURANCE_PASSWORD is required to test the actual traceledger_reader login")
    with pg_engine.begin() as c:
        exists = c.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname='traceledger_reader'")
        ).first()
        if not exists:
            with c.connection.driver_connection.cursor() as cursor:
                cursor.execute(
                    sql.SQL(
                        "CREATE ROLE traceledger_reader LOGIN NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE PASSWORD {}"
                    ).format(sql.Literal(password))
                )
            c.execute(text("ALTER ROLE traceledger_reader SET default_transaction_read_only=on"))
        c.execute(text("GRANT traceledger_assurance TO traceledger_reader"))
    engine = create_engine(pg_engine.url.set(username="traceledger_reader", password=password))
    yield engine
    engine.dispose()


@pytest.fixture
def batch(pg_engine, tmp_path):
    path = tmp_path / "SIMULATED-FINAL.xlsx"
    # Each test uses distinct source bytes while preserving the independently known amounts.
    make_fixture(path, 42)
    from openpyxl import load_workbook

    book = load_workbook(path)
    book.active["C2"] = f"SIMULATED final assurance {uuid.uuid4()}"
    book.save(path)
    book.close()
    snapshot = ingest(pg_engine, path, origin="SYNTHETIC", archive=tmp_path / "archive")
    with pg_engine.begin() as c:
        run = start_run(c, snapshot["snapshot_id"])
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.connect() as c:
        invoice = f.one(
            c,
            "SELECT * FROM erp.invoice WHERE source_snapshot_id=:id AND "
            "source_invoice_number='SYN-0001'",
            {"id": snapshot["snapshot_id"]},
        )
    return {"run": run["id"], "snapshot": snapshot, "invoice": invoice}


def controls(reader, run):
    summary, _ = collect(reader, run)
    return {c["check_id"]: c for c in summary["controls"]}


def statuses(result):
    return {key: value["status"] for key, value in result.items()}


def test_clean_baseline_four_controls_and_exact_population(reader, batch):
    result = controls(reader, batch["run"])
    assert statuses(result) == {f"ITGC-{n:02}": "PASS" for n in range(1, 5)}
    population = result["ITGC-01"]["detail"]
    assert (
        population["source_rows"],
        population["accepted_rows"],
        population["quarantined_rows"],
        population["excluded_rows"],
    ) == (10, 5, 5, 0)
    assert population["target_record_count"] == 5
    assert population["target_document_count"] == 4
    assert result["ITGC-03"]["detail"]["expected_source_amount"] == "10004.78"
    assert result["ITGC-03"]["detail"]["unbalanced_posted_journal_count"] == 0


def test_one_missing_eligible_staging_record_is_detected(pg_engine, reader, batch):
    with pg_engine.begin() as c:
        c.execute(
            text(
                "DELETE FROM staging.record WHERE run_id=:run AND source_row_id=(SELECT "
                "s.source_row_id FROM staging.record s JOIN public.source_row r ON "
                "(r.snapshot_id,r.id)=(s.snapshot_id,s.source_row_id) WHERE s.run_id=:run AND "
                "s.disposition='ACCEPTED' ORDER BY r.selection_ordinal LIMIT 1)"
            ),
            {"run": batch["run"]},
        )
    result = controls(reader, batch["run"])
    assert result["ITGC-01"]["status"] == "FAIL"
    assert result["ITGC-01"]["detail"]["discrepancy"] == 1
    assert result["ITGC-01"]["detail"]["missing_staged_records"] == 1
    assert result["ITGC-01"]["detail"]["unexpected_target_records"] == 1
    assert result["ITGC-02"]["status"] == result["ITGC-04"]["status"] == "PASS"
    assert result["ITGC-03"]["status"] == "FAIL"
    assert result["ITGC-03"]["detail"]["source_to_target_variance"] == "1.01"


def test_actual_duplicate_business_posting_is_detected_without_counting_journal_lines(
    pg_engine, reader, batch
):
    invoice = batch["invoice"]
    with pg_engine.begin() as c:
        f.emit(
            c,
            "INVOICE_CREATED",
            "invoice",
            invoice["id"],
            invoice["customer_id"],
            invoice["amount"],
            invoice["posting_date"],
            invoice["correlation_id"],
            invoice_id=invoice["id"],
            migration_run_id=batch["run"],
            key=f"SIMULATED-duplicate-{uuid.uuid4()}",
        )
    drain(pg_engine)
    result = controls(reader, batch["run"])
    assert result["ITGC-02"]["status"] == "FAIL"
    assert result["ITGC-02"]["detail"]["unexpected_duplicate_count"] == 1
    assert result["ITGC-02"]["detail"]["journal_duplicates"] == 0
    assert result["ITGC-03"]["status"] == "FAIL"
    assert result["ITGC-03"]["detail"]["target_to_subledger_variance"] == "2.02"
    assert result["ITGC-01"]["status"] == result["ITGC-04"]["status"] == "PASS"


def test_mutated_processed_event_amount_is_independently_detected(pg_engine, reader, batch):
    with pg_engine.begin() as c:
        c.execute(
            text(
                "UPDATE integration.event SET amount=amount+1 WHERE boundary='ERP_AR' AND"
                " event_type='INVOICE_CREATED' AND source_entity_id=:id"
            ),
            {"id": batch["invoice"]["id"]},
        )
    result = controls(reader, batch["run"])
    assert result["ITGC-03"]["status"] == "FAIL"
    assert result["ITGC-03"]["detail"]["mutated_event_amount_count"] == 1
    assert result["ITGC-03"]["detail"]["event_amount_variance"] == "1.00"
    assert (
        result["ITGC-01"]["status"]
        == result["ITGC-02"]["status"]
        == result["ITGC-04"]["status"]
        == "PASS"
    )


def test_one_incomplete_exception_reason_is_detected(pg_engine, reader, batch):
    with pg_engine.begin() as c:
        c.execute(
            text(
                "UPDATE staging.record SET reasons='[]' WHERE run_id=:run AND "
                "source_row_id=(SELECT source_row_id FROM staging.record WHERE "
                "run_id=:run AND disposition='QUARANTINED' ORDER BY source_row_id LIMIT "
                "1)"
            ),
            {"run": batch["run"]},
        )
    result = controls(reader, batch["run"])
    assert result["ITGC-04"]["status"] == "FAIL"
    assert result["ITGC-04"]["detail"]["incomplete_exception_count"] == 1
    assert (
        result["ITGC-01"]["status"]
        == result["ITGC-02"]["status"]
        == result["ITGC-03"]["status"]
        == "PASS"
    )


@pytest.mark.parametrize("operation", ["amount", "missing_target", "duplicate_target"])
def test_existing_financial_preventive_constraints_are_not_weakened(
    pg_engine, reader, batch, operation
):
    with pg_engine.begin() as c, pytest.raises(DBAPIError):
        if operation == "amount":
            c.execute(
                text("UPDATE erp.invoice SET amount=amount+1 WHERE id=:id"),
                {"id": batch["invoice"]["id"]},
            )
        elif operation == "missing_target":
            c.execute(
                text("DELETE FROM erp.invoice_line WHERE invoice_id=:id"),
                {"id": batch["invoice"]["id"]},
            )
        else:
            c.execute(
                text(
                    "INSERT INTO erp.invoice_line SELECT "
                    "gen_random_uuid(),invoice_id,product_id,quantity,unit_price,amount,source_snapshot_id,source_row_id,now()"
                    " FROM erp.invoice_line WHERE invoice_id=:id LIMIT 1"
                ),
                {"id": batch["invoice"]["id"]},
            )
    assert all(c["status"] == "PASS" for c in controls(reader, batch["run"]).values())


def test_shared_cash_credits_and_reversals_follow_existing_accounting_rules(
    pg_engine, reader, batch
):
    invoice = batch["invoice"]
    with pg_engine.begin() as c:
        receipt = f.record_receipt(c, invoice["customer_id"], "2.00", date(2089, 1, 1))
    drain(pg_engine)
    with pg_engine.begin() as c:
        f.adjust_invoice(c, invoice["id"], "2.00", date(2089, 1, 1), receipt_id=receipt["id"])
    drain(pg_engine)
    with pg_engine.begin() as c:
        credit = f.adjust_invoice(
            c, invoice["id"], "0.01", date(2089, 1, 1), reason="SIMULATED credit"
        )
    drain(pg_engine)
    assert all(c["status"] == "PASS" for c in controls(reader, batch["run"]).values())
    with pg_engine.begin() as c:
        entry = f.one(
            c,
            "SELECT id FROM ar.entry WHERE source_document_id=:id AND "
            "transaction_type='CREDIT_MEMO_POSTED'",
            {"id": credit["id"]},
        )
        f.reverse_entry(c, entry["id"], date(2089, 1, 2))
    drain(pg_engine)
    assert all(c["status"] == "PASS" for c in controls(reader, batch["run"]).values())


def test_nonexistent_incomplete_and_wrong_login_never_pass(pg_engine, reader, batch):
    with pytest.raises(VerificationError, match="does not exist"):
        collect(reader, uuid.uuid4())
    with pg_engine.begin() as c:
        new = start_run(c, batch["snapshot"]["snapshot_id"])
    with pytest.raises(VerificationError, match="incomplete"):
        collect(reader, new["id"])
    with pg_engine.connect() as c, pytest.raises(VerificationError, match="reader"):
        verify_connection(c, batch["run"])
    assert verify_access(reader.url)["denied_operations"] == ["UPDATE", "DELETE", "CREATE"]


def test_evidence_three_files_exact_hashes_and_failed_pack(reader, pg_engine, batch, tmp_path):
    folder, status = export(reader, batch["run"], tmp_path / "evidence")
    assert status == "PASS"
    assert {p.name for p in folder.iterdir()} == {"summary.json", "exceptions.csv", "manifest.txt"}
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    assert summary["source_file_sha256"] == batch["snapshot"]["file_sha256"]
    assert summary["verification_sql_sha256"] == hashlib.sha256(SQL_PATH.read_bytes()).hexdigest()
    assert summary["source_rows"] == 10 and summary["target_record_count"] == 5
    with (folder / "exceptions.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 5 and list(rows[0]) == EXCEPTION_HEADERS
    for line in (folder / "manifest.txt").read_text().splitlines():
        expected, name = line.split("  ")
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected
    with pg_engine.begin() as c:
        c.execute(
            text(
                "UPDATE staging.record SET reasons='[]' WHERE run_id=:id AND "
                "disposition='QUARANTINED'"
            ),
            {"id": batch["run"]},
        )
    failed, status = export(reader, batch["run"], tmp_path / "evidence")
    assert status == "FAIL"
    assert (
        json.loads((failed / "summary.json").read_text())["incomplete_exception_lineage_count"] == 5
    )


def test_shared_receipt_does_not_pull_another_invoice_into_the_run(pg_engine, reader, batch):
    invoice = batch["invoice"]
    with pg_engine.begin() as c:
        product = f.create_product(c, "SIMULATED outside-cohort product", "10")
        order = f.create_order(c, invoice["customer_id"])
        f.save_line(c, order["id"], product["id"], 1, "10")
        f.transition_order(c, order["id"], "approve")
        f.transition_order(c, order["id"], "fulfill")
        other = f.transition_order(c, order["id"], "invoice", date(2089, 2, 1))
    drain(pg_engine)
    with pg_engine.begin() as c:
        receipt = f.record_receipt(c, invoice["customer_id"], "5", date(2089, 2, 1))
    drain(pg_engine)
    for document, amount in [(invoice, "1"), (other, "2")]:
        with pg_engine.begin() as c:
            f.adjust_invoice(c, document["id"], amount, date(2089, 2, 1), receipt_id=receipt["id"])
        drain(pg_engine)
    result = controls(reader, batch["run"])
    assert all(control["status"] == "PASS" for control in result.values())
    assert result["ITGC-01"]["detail"]["target_document_count"] == 4
    assert result["ITGC-03"]["detail"]["unapplied_receipt_variance"] == "0.00"


def test_no_exception_csv_keeps_headers_and_csv_needs_no_worksheet(pg_engine, reader, tmp_path):
    path = tmp_path / f"SIMULATED-{uuid.uuid4()}.csv"
    path.write_text(
        "Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"
        "SYN-FINAL-001,P1,SIMULATED,3,2042-06-01,0.335,C1,UK\n",
        encoding="utf-8",
    )
    source = ingest(pg_engine, path, origin="SYNTHETIC", archive=tmp_path / "archive")
    with pg_engine.begin() as c:
        run = start_run(c, source["snapshot_id"])
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    folder, status = export(reader, run["id"], tmp_path / "evidence")
    assert status == "PASS"
    with (folder / "exceptions.csv").open(encoding="utf-8", newline="") as stream:
        table = csv.DictReader(stream)
        assert table.fieldnames == EXCEPTION_HEADERS
        assert list(table) == []


def test_zero_eligible_rows_are_rejected_instead_of_vacuous_pass(pg_engine, reader, batch):
    with pg_engine.begin() as c:
        c.execute(text("DELETE FROM staging.record WHERE run_id=:id"), {"id": batch["run"]})
    with pytest.raises(VerificationError, match="No eligible"):
        collect(reader, batch["run"])
