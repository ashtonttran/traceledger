from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from traceledger.api import app
from traceledger.fixtures import make_fixture
from traceledger.ingestion import ingest
from traceledger.provenance import digest, line_id

pytestmark = pytest.mark.integration


def load(engine, workbook, tmp_path, **kwargs):
    return ingest(engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive", **kwargs)


def test_full_population_provenance_and_amounts(pg_engine, tmp_path):
    workbook = tmp_path / "SYNTHETIC.xlsx"
    make_fixture(workbook, 42)
    manifest = load(pg_engine, workbook, tmp_path)
    assert (
        manifest["source_count"],
        manifest["accepted_count"],
        manifest["quarantined_count"],
        manifest["excluded_count"],
    ) == (10, 5, 5, 0)
    assert manifest["accepted_unique_invoices"] == 4
    assert manifest["profile"] == {
        "missing_customer": 1,
        "missing_description": 1,
        "cancellation_code": 1,
        "negative_quantity": 2,
        "unusual_price": 2,
        "repeated_line_occurrences_beyond_first": 1,
    }
    assert manifest["origin"] == "SYNTHETIC"
    assert manifest["synthetic_fixture"] == {"version": "synthetic-source-v1", "seed": 42}
    sid = manifest["snapshot_id"]
    with pg_engine.connect() as c:
        snapshot = (
            c.execute(text("SELECT * FROM dataset_snapshot WHERE id=:id"), {"id": sid})
            .mappings()
            .one()
        )
        assert snapshot["sealed"]
        assert snapshot["input_filename"] == "SYNTHETIC.xlsx"
        assert snapshot["manifest_sha256"] == digest(manifest)
        total = c.execute(
            text("SELECT sum(amount_gbp) FROM normalized_line WHERE snapshot_id=:id"), {"id": sid}
        ).scalar_one()
        assert total == Decimal("10004.78")  # independently specified seed-42 fixture total
        rows = (
            c.execute(
                text("SELECT * FROM source_row WHERE snapshot_id=:id ORDER BY selection_ordinal"),
                {"id": sid},
            )
            .mappings()
            .all()
        )
        assert len(rows) == 10
        assert rows[0]["id"] != rows[1]["id"]
        assert rows[0]["raw_values"] == rows[1]["raw_values"]
        assert rows[0]["id"] == line_id(manifest["file_sha256"], "SYNTHETIC_A", 2)
        assert rows[6]["sheet_name"] == "SYNTHETIC_B"
        assert rows[6]["row_ordinal"] == 2


def test_exact_selection_is_before_quarantine_and_crosses_sheets(pg_engine, workbook, tmp_path):
    manifest = load(pg_engine, workbook, tmp_path, limit=7)
    assert manifest["source_count"] == 7
    assert manifest["accepted_count"] == 3
    assert manifest["quarantined_count"] == 4
    assert [s["selected_rows"] for s in manifest["sheets"]] == [6, 1]


def test_insufficient_population_rolls_back_all_database_rows(pg_engine, workbook, tmp_path):
    with pg_engine.connect() as c:
        before = c.execute(text("SELECT count(*) FROM dataset_snapshot")).scalar()
    with pytest.raises(ValueError, match="found 10"):
        load(pg_engine, workbook, tmp_path, limit=1_000_000)
    with pg_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM dataset_snapshot")).scalar() == before


def test_rerun_and_concurrent_imports_are_idempotent(pg_engine, workbook, tmp_path):
    # Archive is prepared first; this test specifically exercises database concurrency.
    first = load(pg_engine, workbook, tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(load, pg_engine, workbook, tmp_path) for _ in range(2)]
        assert all(job.result() == first for job in jobs)
    with pg_engine.connect() as c:
        assert (
            c.execute(
                text("SELECT count(*) FROM source_row WHERE snapshot_id=:id"),
                {"id": first["snapshot_id"]},
            ).scalar()
            == 10
        )


@pytest.mark.parametrize(
    "table", ["dataset_snapshot", "source_row", "normalized_line", "quarantine_record"]
)
def test_sealed_population_rejects_update_and_delete(pg_engine, workbook, tmp_path, table):
    manifest = load(pg_engine, workbook, tmp_path)
    key = "id" if table == "dataset_snapshot" else "snapshot_id"
    for statement in (
        f"DELETE FROM {table} WHERE {key}=:id",
        f"UPDATE {table} SET {key}={key} WHERE {key}=:id",
    ):
        with pytest.raises(DBAPIError), pg_engine.begin() as c:
            c.execute(text(statement), {"id": manifest["snapshot_id"]})


def test_sealed_snapshot_rejects_new_children(pg_engine, workbook, tmp_path):
    manifest = load(pg_engine, workbook, tmp_path)
    with pytest.raises(DBAPIError, match="sealed"), pg_engine.begin() as c:
        c.execute(
            text("""INSERT INTO source_row
            SELECT snapshot_id, :new_id, sheet_name, sheet_ordinal, 9999, 9999,
                   raw_values,payload_sha256,disposition,flags
            FROM source_row WHERE snapshot_id=:id LIMIT 1"""),
            {"id": manifest["snapshot_id"], "new_id": "f" * 64},
        )


def test_bad_header_rejected_atomically(pg_engine, workbook, tmp_path):
    book = load_workbook(workbook)
    book.active["A1"] = "unknown_column"
    book.save(workbook)
    book.close()
    with pytest.raises(ValueError, match="columns"):
        load(pg_engine, workbook, tmp_path)


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_limits_rejected(pg_engine, workbook, tmp_path, limit):
    with pytest.raises(ValueError, match="positive integer"):
        load(pg_engine, workbook, tmp_path, limit=limit)


def test_readiness_checks_migrated_postgres(pg_engine):
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json()["schema_revision"] == "0004"


def clone_open_snapshot(connection, original, new_id):
    connection.execute(
        text("""INSERT INTO dataset_snapshot
        (id,file_sha256,input_filename,origin,citation,license,rules_version,selection,
         source_count,accepted_count,quarantined_count,excluded_count,profile,manifest,
         manifest_sha256)
        SELECT :new_id,file_sha256,input_filename,origin,citation,license,rules_version,selection,
               source_count,accepted_count,quarantined_count,excluded_count,profile,manifest,
               manifest_sha256 FROM dataset_snapshot WHERE id=:original"""),
        {"new_id": new_id, "original": original},
    )


def test_sealing_checks_actual_population(pg_engine, workbook, tmp_path):
    manifest = load(pg_engine, workbook, tmp_path)
    new_id = digest([manifest["snapshot_id"], "wrong-counts"])
    with pytest.raises(DBAPIError, match="counters"), pg_engine.begin() as c:
        clone_open_snapshot(c, manifest["snapshot_id"], new_id)
        c.execute(text("UPDATE dataset_snapshot SET sealed=true WHERE id=:id"), {"id": new_id})


def test_sealing_requires_disposition_children(pg_engine, workbook, tmp_path):
    manifest = load(pg_engine, workbook, tmp_path)
    new_id = digest([manifest["snapshot_id"], "missing-children"])
    with pytest.raises(DBAPIError, match="children"), pg_engine.begin() as c:
        clone_open_snapshot(c, manifest["snapshot_id"], new_id)
        c.execute(
            text("""INSERT INTO source_row SELECT :new_id,id,sheet_name,sheet_ordinal,
            row_ordinal,selection_ordinal,raw_values,payload_sha256,disposition,flags
            FROM source_row WHERE snapshot_id=:original"""),
            {"new_id": new_id, "original": manifest["snapshot_id"]},
        )
        c.execute(text("UPDATE dataset_snapshot SET sealed=true WHERE id=:id"), {"id": new_id})


@pytest.mark.parametrize("mutation", ["foreign_key", "amount"])
def test_lineage_fk_and_decimal_constraint(pg_engine, workbook, tmp_path, mutation):
    manifest = load(pg_engine, workbook, tmp_path)
    new_id = digest([manifest["snapshot_id"], mutation])
    with pytest.raises(DBAPIError), pg_engine.begin() as c:
        clone_open_snapshot(c, manifest["snapshot_id"], new_id)
        if mutation == "amount":
            c.execute(
                text("""INSERT INTO source_row SELECT :new_id,id,sheet_name,sheet_ordinal,
                row_ordinal,selection_ordinal,raw_values,payload_sha256,disposition,flags
                FROM source_row WHERE snapshot_id=:original"""),
                {"new_id": new_id, "original": manifest["snapshot_id"]},
            )
        amount = "amount_gbp+1" if mutation == "amount" else "amount_gbp"
        c.execute(
            text(f"""INSERT INTO normalized_line
            SELECT :new_id,source_row_id,invoice_number,stock_code,description,quantity,unit_price,
                   {amount},invoice_at,customer_id,customer_status,country,currency
            FROM normalized_line WHERE snapshot_id=:original LIMIT 1"""),
            {"new_id": new_id, "original": manifest["snapshot_id"]},
        )


def test_copy_batch_is_rolled_back_on_later_failure(pg_engine, workbook, tmp_path):
    book = load_workbook(workbook)
    sheet = book.worksheets[1]
    good = list(next(book.worksheets[0].iter_rows(min_row=2, max_row=2, values_only=True)))
    for _ in range(2001):
        sheet.append(good)
    book.save(workbook)
    book.close()
    with pg_engine.connect() as c:
        before = c.execute(text("SELECT count(*) FROM source_row")).scalar()
    with pytest.raises(ValueError, match="found 2011"):
        load(pg_engine, workbook, tmp_path, limit=2012)
    with pg_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM source_row")).scalar() == before


def test_origin_must_be_explicit(pg_engine, workbook, tmp_path):
    with pytest.raises(ValueError, match="Explicit origin"):
        ingest(pg_engine, workbook, origin="HISTORICAL_PAYMENTS", archive=tmp_path)


def test_generated_fixture_cannot_be_mislabeled_public(pg_engine, workbook, tmp_path):
    with pytest.raises(ValueError, match="cannot be imported as PUBLIC"):
        ingest(pg_engine, workbook, origin="PUBLIC", archive=tmp_path)
