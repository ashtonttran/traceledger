"""Small independent CSV/mapping expectations through the real import and finance pipeline."""

import csv
import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import text

from traceledger.api import app
from traceledger.financial_worker import drain
from traceledger.import_jobs import claim_job, process_job
from traceledger.ingestion import ingest
from traceledger.migration import finish_runs, migrate, reconciliation, start_run
from traceledger.provenance import file_digest
from traceledger.source_files import preview_file


@pytest.fixture
def csv_file(tmp_path):
    path = tmp_path / "SIMULATED.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "order_number",
                "product_id",
                "units_sold",
                "price",
                "created_at",
                "customer_code",
                "notes",
                "ignore_me",
            ]
        )
        writer.writerows(
            [
                [
                    "SYNCSV-001",
                    "P1",
                    "3",
                    "0.335",
                    "2042-06-01T10:00:00",
                    "C1",
                    'quoted, "item"\nsecond line',
                    "retained",
                ],
                ["SYNCSV-001", "P2", "2", "10.00", "2042-06-01T10:00:00", "C1", "", ""],
                ["SYNCSV-002", "P1", "bad", "50", "2042-06-01T10:00:00", "C1", "invalid", ""],
                ["SYNCSV-003", "P1", "1", "1,234.56", "01/02/2042", "", "ambiguous", ""],
            ]
        )
    return path


@pytest.fixture
def client(pg_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("TRACELEDGER_DATA_DIR", str(tmp_path / "data"))
    with TestClient(app) as instance:
        yield instance


def upload(client, path):
    result = client.post(
        "/api/v1/imports",
        params={"filename": path.name, "origin": "SYNTHETIC"},
        content=path.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert result.status_code == 202, result.text
    return result.json()


def confirm(client, job, preview):
    return client.post(
        f"/api/v1/imports/{job['id']}/confirm",
        json={
            "column_mapping": preview["column_mapping"],
            "mapping_digest": preview["mapping_digest"],
        },
    )


def test_csv_preview_auto_manual_mapping_and_streamed_source_values(csv_file):
    preview = preview_file(csv_file)
    mapping = preview["column_mapping"]["CSV"]
    assert mapping["Invoice"] == "order_number"
    assert mapping["Price"] == "price"
    assert mapping["Customer ID"] == "customer_code"
    assert mapping["Description"] is None
    assert not preview["mapping_errors"]
    first = preview["sheets"][0]["rows"][0]
    assert first["normalized"]["amount_gbp"] == Decimal("1.01")
    assert first["normalized"]["unit_price"] == Decimal("0.335")
    assert first["original"]["notes"]["value"] == 'quoted, "item"\nsecond line'
    mapping["Description"] = "notes"
    mapped = preview_file(csv_file, preview["column_mapping"])
    assert (
        mapped["sheets"][0]["rows"][0]["normalized"]["description"] == 'quoted, "item"\nsecond line'
    )
    assert mapped["sheets"][0]["rows"][3]["errors"] == ["invalid_price", "invalid_invoice_date"]


def test_ambiguous_price_headers_need_a_choice_and_foreign_currency_is_not_reinterpreted(tmp_path):
    path = tmp_path / "currency.csv"
    path.write_text(
        "Invoice,StockCode,Quantity,Price,UnitPrice,InvoiceDate,currency\nS1,P1,1,10,20,2042-06-01,USD\n",
        encoding="utf-8",
    )
    preview = preview_file(path)
    assert preview["column_mapping"]["CSV"]["Price"] is None
    assert any("Unit Price" in error for error in preview["mapping_errors"])
    preview["column_mapping"]["CSV"]["Price"] = "UnitPrice"
    parsed = preview_file(path, preview["column_mapping"])["sheets"][0]["rows"][0]
    assert parsed["normalized"] is None
    assert parsed["errors"] == ["unsupported_source_currency"]


@pytest.mark.integration
def test_confirmation_gate_saved_mapping_csv_migration_and_exact_reconciliation(
    client, pg_engine, csv_file
):
    original_hash = file_digest(csv_file)
    job = upload(client, csv_file)
    assert job["status"] == "AWAITING_CONFIRMATION"
    with pg_engine.connect() as c:
        before = c.execute(text("SELECT count(*) FROM dataset_snapshot")).scalar_one()
    # Worker cannot claim an unconfirmed source.
    assert claim_job(pg_engine, "csv-worker") is None
    mapping = job["preview"]["column_mapping"]
    mapping["CSV"]["Description"] = "notes"
    preview = client.post(
        f"/api/v1/imports/{job['id']}/preview", json={"column_mapping": mapping}
    ).json()
    assert preview["sheets"][0]["rows"][0]["normalized"]["amount_gbp"] == "1.01"
    assert confirm(client, job, preview).status_code == 202
    assert confirm(client, job, preview).status_code == 200  # Same confirmation is idempotent.
    claimed = claim_job(pg_engine, "csv-worker")
    assert str(claimed["id"]) == job["id"]
    process_job(pg_engine, claimed, "csv-worker")
    result = client.get(f"/api/v1/imports/{job['id']}").json()
    assert result["status"] == "SUCCEEDED"
    assert (result["processed_rows"], result["accepted_rows"], result["quarantined_rows"]) == (
        4,
        2,
        2,
    )
    assert result["column_mapping"] == mapping
    sid = result["snapshot_id"]
    snapshot = client.get(f"/api/v1/datasets/{sid}").json()
    assert snapshot["amount_gbp"] == "21.01"
    manifest = client.get(f"/api/v1/datasets/{sid}/manifest").json()
    assert manifest["column_mapping"] == mapping
    assert manifest["file_format"] == "csv"
    assert manifest["file_sha256"] == original_hash
    rows = client.get(f"/api/v1/datasets/{sid}/transactions").json()["items"]
    assert (
        client.get(f"/api/v1/datasets/{sid}/transactions", params={"q": "SYNCSV-001"}).json()[
            "total"
        ]
        == 2
    )
    legacy = client.get(
        "/api/v1/finance/legacy",
        params={"snapshot_id": sid, "q": "SYNCSV-001", "customer": "C1", "product": "P1"},
    ).json()
    assert legacy["total"] == 1
    assert legacy["items"][0]["invoice_number"] == "SYNCSV-001"
    assert legacy["items"][0]["accepted_amount"] == "1.01"
    original = client.get(f"/api/v1/datasets/{sid}/rows/{rows[0]['id']}").json()
    assert original["raw_values"]["ignore_me"]["value"] == "retained"
    assert original["row_ordinal"] == 2
    assert rows[1]["row_ordinal"] == 3  # Logical record, not physical newline count.
    assert file_digest(csv_file) == original_hash
    with pg_engine.begin() as c:
        run = start_run(c, sid)
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.connect() as c:
        metrics = reconciliation(c, run["id"])
        assert metrics["passed"]
        assert metrics["source_lines"] == 4
        assert metrics["migrated_lines"] == 2
        assert metrics["quarantined_lines"] == 2
        assert metrics["target_documents"] == metrics["ar_entries"] == metrics["gl_journals"] == 1
        assert metrics["financial_variance"] == Decimal("0.00")
        assert c.execute(
            text("SELECT amount FROM erp.invoice WHERE source_snapshot_id=:id"), {"id": sid}
        ).scalar_one() == Decimal("21.01")
        assert c.execute(
            text("SELECT sum(amount) FROM ar.entry WHERE migration_run_id=:id"), {"id": run["id"]}
        ).scalar_one() == Decimal("21.01")
        assert c.execute(text("SELECT count(*) FROM dataset_snapshot")).scalar_one() == before + 1


@pytest.mark.integration
def test_missing_conflicting_stale_and_changed_mappings_are_rejected(client, pg_engine, csv_file):
    job = upload(client, csv_file)
    preview = job["preview"]
    mapping = preview["column_mapping"]
    mapping["CSV"]["Invoice"] = None
    assert confirm(client, job, preview).status_code == 422
    mapping["CSV"]["Invoice"] = "order_number"
    mapping["CSV"]["Description"] = "price"
    assert confirm(client, job, preview).status_code == 422
    mapping["CSV"]["Description"] = "notes"
    assert confirm(client, job, preview).status_code == 409  # Previous preview token is stale.
    updated = client.post(
        f"/api/v1/imports/{job['id']}/preview", json={"column_mapping": mapping}
    ).json()
    assert confirm(client, job, updated).status_code == 202
    updated["column_mapping"]["CSV"]["Description"] = None
    assert confirm(client, job, updated).status_code == 409
    process_job(pg_engine, claim_job(pg_engine, "mapping-worker"), "mapping-worker")


@pytest.mark.integration
def test_file_tampering_cannot_be_confirmed(client, csv_file, tmp_path):
    job = upload(client, csv_file)
    path = next((tmp_path / "data" / "uploads").glob("*.csv"))
    path.write_text("changed", encoding="utf-8")
    assert confirm(client, job, job["preview"]).status_code == 409


@pytest.mark.parametrize(
    "content,reason",
    [
        (b'a,b\n"unclosed', "Malformed CSV"),
        (b"a,b\n1,2,3\n", "expected 2"),
        (b"a,a\n1,2\n", "unique"),
        (b"a,b\n\xff,1\n", "UTF-8"),
        (b"a,b\n\x00,1\n", "null bytes"),
        (b"", "named columns"),
    ],
)
def test_unsupported_and_malformed_csv_has_clear_errors(tmp_path, content, reason):
    path = tmp_path / "bad.csv"
    path.write_bytes(content)
    with pytest.raises(ValueError, match=reason):
        preview_file(path)


def test_preview_reads_only_ten_rows_but_ingestion_detects_later_invalid_content(tmp_path):
    path = tmp_path / "bounded.csv"
    path.write_text(
        "Invoice,StockCode,Quantity,Price,InvoiceDate\n"
        + "A,P,1,2,2042-06-01\n" * 10
        + '"unterminated',
        encoding="utf-8",
    )
    assert len(preview_file(path)["sheets"][0]["rows"]) == 10


@pytest.mark.integration
def test_late_csv_parse_failure_rolls_back_every_source_row(client, pg_engine, tmp_path):
    path = tmp_path / "late.csv"
    path.write_text(
        "Invoice,StockCode,Quantity,Price,InvoiceDate\n"
        + "A,P,1,2,2042-06-01\n" * 10
        + '"unterminated',
        encoding="utf-8",
    )
    job = upload(client, path)
    assert confirm(client, job, job["preview"]).status_code == 202
    with pg_engine.connect() as c:
        before = c.execute(text("SELECT count(*) FROM source_row")).scalar_one()
    process_job(pg_engine, claim_job(pg_engine, "late-worker"), "late-worker")
    result = client.get(f"/api/v1/imports/{job['id']}").json()
    assert result["status"] == "FAILED"
    assert "Malformed CSV" in result["error_message"]
    assert result["snapshot_id"] is None
    with pg_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM source_row")).scalar_one() == before


@pytest.mark.integration
def test_renamed_invoice_with_a_rejected_line_cannot_be_partially_migrated(
    client, pg_engine, tmp_path
):
    path = tmp_path / "mixed.csv"
    path.write_text(
        "order_number,product_id,units_sold,price,created_at,customer_code\n"
        "S1,P1,1,10,2042-06-01,C1\n S1 ,P2,bad,20,2042-06-01,C1\n"
        "C9,P3,-1,10,2042-06-01,C1\n",
        encoding="utf-8",
    )
    preview = preview_file(path)
    snapshot = ingest(
        pg_engine,
        path,
        origin="SYNTHETIC",
        column_mapping=preview["column_mapping"],
        archive=tmp_path / "archive",
    )
    sid = snapshot["snapshot_id"]
    cancellations = client.get(
        "/api/v1/finance/legacy", params={"snapshot_id": sid, "cancellation": "YES"}
    ).json()
    assert cancellations["total"] == 1
    assert cancellations["items"][0]["invoice_number"] == "C9"
    with pg_engine.begin() as c:
        run = start_run(c, sid)
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.connect() as c:
        metrics = reconciliation(c, run["id"])
        assert metrics["passed"]
        assert metrics["migrated_lines"] == 0
        assert metrics["quarantined_lines"] == 3
        assert metrics["target_documents"] == metrics["ar_entries"] == metrics["gl_journals"] == 0
        assert c.execute(
            text(
                "SELECT reasons FROM staging.record WHERE run_id=:id AND source_row_id IN "
                "(SELECT source_row_id FROM normalized_line WHERE snapshot_id=:sid)"
            ),
            {"id": run["id"], "sid": sid},
        ).scalar_one() == ["incomplete_source_invoice"]


@pytest.mark.integration
def test_custom_xlsx_sheets_mapping_and_mapping_identity(pg_engine, tmp_path):
    path = tmp_path / f"SIMULATED-{uuid.uuid4()}.xlsx"
    book = Workbook()
    for sheet in [book.active, book.create_sheet("second")]:
        sheet.append(["sale", "sku", "count", "cost", "day", "extra"])
        sheet.append(["X1", "P1", 2, "0.335", "2042-06-01", "preserved"])
    book.save(path)
    book.close()
    preview = preview_file(path)
    assert preview["mapping_errors"]
    mapping = {
        s["name"]: {
            "Invoice": "sale",
            "StockCode": "sku",
            "Quantity": "count",
            "Price": "cost",
            "InvoiceDate": "day",
        }
        for s in preview["sheets"]
    }
    preview = preview_file(path, mapping)
    assert not preview["mapping_errors"]
    a = ingest(
        pg_engine,
        path,
        origin="SYNTHETIC",
        archive=tmp_path / "archive",
        column_mapping=preview["column_mapping"],
    )
    b = ingest(
        pg_engine,
        path,
        origin="SYNTHETIC",
        archive=tmp_path / "archive",
        column_mapping=preview["column_mapping"],
    )
    assert a == b
    assert a["source_count"] == a["accepted_count"] == 2
    preview["column_mapping"]["Sheet"]["Description"] = "extra"
    c = ingest(
        pg_engine,
        path,
        origin="SYNTHETIC",
        archive=tmp_path / "archive",
        column_mapping=preview["column_mapping"],
    )
    assert a["snapshot_id"] != c["snapshot_id"]
    assert a["file_sha256"] == c["file_sha256"]
