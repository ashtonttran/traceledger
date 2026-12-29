"""Independent PostgreSQL/API checks for Phase 1.5 source-data operations."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text

from traceledger.api import app
from traceledger.fixtures import make_fixture
from traceledger.import_jobs import claim_job, process_job
from traceledger.ingestion import ingest
from traceledger.provenance import canonical_json, digest

pytestmark = pytest.mark.integration


@pytest.fixture
def client(pg_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("TRACELEDGER_DATA_DIR", str(tmp_path / "data"))
    with TestClient(app) as instance:
        yield instance


@pytest.fixture
def snapshot(pg_engine, tmp_path):
    source = tmp_path / "SYNTHETIC.xlsx"
    make_fixture(source, 42)
    return ingest(pg_engine, source, origin="SYNTHETIC", archive=tmp_path / "archive")


def upload(client, workbook, **overrides):
    params = {"filename": "browser-sample.xlsx", "origin": "SYNTHETIC", **overrides}
    uploaded = client.post(
        "/api/v1/imports",
        params=params,
        content=workbook.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    if uploaded.status_code != 202:
        return uploaded
    job = uploaded.json()
    preview = job["preview"]
    return client.post(
        f"/api/v1/imports/{job['id']}/confirm",
        json={
            "column_mapping": preview["column_mapping"],
            "mapping_digest": preview["mapping_digest"],
        },
    )


def finish(pg_engine, job_id):
    job = claim_job(pg_engine, "test-worker")
    assert str(job["id"]) == job_id
    process_job(pg_engine, job, "test-worker")


def test_real_dataset_details_and_exact_amounts(client, snapshot):
    sid = snapshot["snapshot_id"]
    listed = client.get("/api/v1/datasets", params={"q": sid}).json()
    assert listed["total"] == 1
    assert listed["items"][0]["source_count"] == 10
    item = client.get(f"/api/v1/datasets/{sid}").json()
    assert item["amount_gbp"] == "10004.78"
    assert item["accepted_unique_invoices"] == 4
    assert item["unknown_customer_lines"] == 1
    assert item["manifest_verified"] is True
    assert item["manifest_sha256"] == digest(snapshot)


def test_transactions_pagination_search_status_and_duplicate_preservation(client, snapshot):
    url = f"/api/v1/datasets/{snapshot['snapshot_id']}/transactions"
    first = client.get(url, params={"page_size": 5}).json()
    second = client.get(url, params={"page_size": 5, "page": 2}).json()
    assert first["total"] == second["total"] == 10
    assert [x["selection_ordinal"] for x in first["items"]] == [1, 2, 3, 4, 5]
    assert [x["selection_ordinal"] for x in second["items"]] == [6, 7, 8, 9, 10]
    matched = client.get(url, params={"q": "SYN-0001", "disposition": "ACCEPTED"}).json()
    assert matched["total"] == 2
    assert matched["items"][0]["id"] != matched["items"][1]["id"]
    assert matched["items"][0]["amount_gbp"] == "1.01"
    assert matched["items"][0]["quantity"] == "3"
    assert client.get(url, params={"disposition": "QUARANTINED"}).json()["total"] == 5
    assert client.get(url, params={"reason": "unmatched_cancellation"}).json()["total"] == 1


@pytest.mark.parametrize("query", ["%", "_", "' OR 1=1 --", "not-present"])
def test_search_is_bound_and_wildcards_are_literal(client, snapshot, query):
    data = client.get(
        f"/api/v1/datasets/{snapshot['snapshot_id']}/transactions", params={"q": query}
    ).json()
    assert data["total"] == 0
    assert data["items"] == []


def test_validation_reasons_and_overlapping_flags(client, snapshot):
    result = client.get(f"/api/v1/datasets/{snapshot['snapshot_id']}/validation").json()
    assert result["counts_balance"]
    assert result["quarantined_count"] == 5
    reasons = {x["reason"]: x["count"] for x in result["reasons"]}
    assert reasons == {
        "unmatched_cancellation": 1,
        "unsupported_negative_quantity": 2,
        "non_positive_price": 1,
        "missing_invoice": 1,
        "invalid_invoice_date": 1,
    }
    assert sum(reasons.values()) > result["quarantined_count"]
    assert result["profile"]["repeated_line_occurrences_beyond_first"] == 1


def test_original_row_inspection_is_scoped_to_snapshot(
    client, snapshot, pg_engine, workbook, tmp_path
):
    sid = snapshot["snapshot_id"]
    row = client.get(f"/api/v1/datasets/{sid}/transactions").json()["items"][0]
    detail = client.get(f"/api/v1/datasets/{sid}/rows/{row['id']}").json()
    assert detail["raw_values"]["Invoice"] == {"type": "str", "value": "SYN-0001"}
    assert detail["row_ordinal"] == 2
    assert detail["amount_gbp"] == "1.01"
    other = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    assert (
        client.get(f"/api/v1/datasets/{other['snapshot_id']}/rows/{row['id']}").status_code == 404
    )


@pytest.mark.parametrize(
    "parameters", [{"page": 0}, {"page_size": 101}, {"disposition": "invented"}, {"q": "x" * 101}]
)
def test_read_api_rejects_invalid_filters(client, snapshot, parameters):
    assert (
        client.get(
            f"/api/v1/datasets/{snapshot['snapshot_id']}/transactions", params=parameters
        ).status_code
        == 422
    )


def test_missing_entities_return_not_found(client):
    assert client.get(f"/api/v1/datasets/{'f' * 64}").status_code == 404
    assert client.get(f"/api/v1/imports/{uuid.uuid4()}").status_code == 404


def test_upload_queue_worker_and_persisted_progress(client, pg_engine, workbook, monkeypatch):
    posted = upload(client, workbook, filename=r"C:\fakepath\uploaded-original.xlsx")
    assert posted.status_code == 202
    job_id = posted.json()["id"]
    assert posted.json()["filename"] == "uploaded-original.xlsx"
    assert posted.json()["processed_rows"] == 0
    assert posted.json()["snapshot_id"] is None
    assert "storage_name" not in posted.json()
    # Another app connection sees the committed queue before any worker execution.
    with TestClient(app) as another:
        assert another.get(f"/api/v1/imports/{job_id}").json()["status"] == "QUEUED"
    events = []
    original = ingest

    def observed(*args, **kwargs):
        callback = kwargs["progress"]

        def report(values):
            callback(values)
            saved = client.get(f"/api/v1/imports/{job_id}").json()
            assert saved["status"] == "RUNNING"
            events.append(saved)

        kwargs["progress"] = report
        return original(*args, **kwargs)

    monkeypatch.setattr("traceledger.import_jobs.ingest", observed)
    finish(pg_engine, job_id)
    job = client.get(f"/api/v1/imports/{job_id}").json()
    assert job["status"] == "SUCCEEDED"
    assert (job["processed_rows"], job["accepted_rows"], job["quarantined_rows"]) == (10, 5, 5)
    assert any(x["stage"] == "loading_rows" and x["processed_rows"] == 10 for x in events)
    detail = client.get(f"/api/v1/datasets/{job['snapshot_id']}").json()
    assert detail["input_filename"] == "uploaded-original.xlsx"
    assert detail["manifest_verified"]
    assert client.get("/api/v1/system").json()["worker"] == "online"


def test_repeat_upload_reuses_the_sealed_snapshot(client, pg_engine, workbook):
    first = upload(client, workbook).json()
    finish(pg_engine, first["id"])
    second = upload(client, workbook).json()
    finish(pg_engine, second["id"])
    a = client.get(f"/api/v1/imports/{first['id']}").json()
    b = client.get(f"/api/v1/imports/{second['id']}").json()
    assert a["snapshot_id"] == b["snapshot_id"]
    assert b["reused_snapshot"] is True


@pytest.mark.parametrize(
    "settings,reason",
    [({"origin": "PUBLIC"}, "cannot be imported as PUBLIC"), ({"limit": 11}, "found 10")],
)
def test_failed_job_has_a_reason_and_no_partial_snapshot(
    client, pg_engine, workbook, settings, reason
):
    with pg_engine.connect() as connection:
        before = connection.execute(text("SELECT count(*) FROM dataset_snapshot")).scalar_one()
    job = upload(client, workbook, **settings).json()
    finish(pg_engine, job["id"])
    result = client.get(f"/api/v1/imports/{job['id']}").json()
    assert result["status"] == "FAILED"
    assert reason in result["error_message"]
    assert result["snapshot_id"] is None
    with pg_engine.connect() as connection:
        assert (
            connection.execute(text("SELECT count(*) FROM dataset_snapshot")).scalar_one() == before
        )


def test_invalid_header_prevents_confirmation(client, pg_engine, workbook):
    book = load_workbook(workbook)
    book.active["A1"] = "wrong header"
    book.save(workbook)
    book.close()
    result = upload(client, workbook)
    assert result.status_code == 422
    assert "Missing required mapping: Invoice ID" in result.json()["detail"]


def test_invalid_workbook_and_oversize_upload_are_rejected(client, workbook, tmp_path, monkeypatch):
    invalid = workbook.with_name("invalid.xlsx")
    invalid.write_bytes(b"this is not a workbook")
    assert upload(client, invalid).status_code == 400
    monkeypatch.setenv("TRACELEDGER_MAX_UPLOAD_BYTES", "10")
    assert upload(client, workbook).status_code == 413
    assert not list((tmp_path / "data" / "uploads").glob("*"))


def test_browser_write_origin_and_content_type_are_enforced(client, workbook):
    result = client.post(
        "/api/v1/imports",
        params={"filename": "data.xlsx", "origin": "SYNTHETIC"},
        content=workbook.read_bytes(),
        headers={"Content-Type": "application/octet-stream", "Origin": "https://evil.test"},
    )
    assert result.status_code == 403
    assert (
        client.post(
            "/api/v1/imports",
            params={"filename": "data.xlsx", "origin": "SYNTHETIC"},
            content=workbook.read_bytes(),
            headers={"Content-Type": "text/plain"},
        ).status_code
        == 415
    )


def test_expired_lease_resumes_and_old_worker_cannot_overwrite(client, pg_engine, workbook):
    posted = upload(client, workbook).json()
    old = claim_job(pg_engine, "old-worker")
    with pg_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE dataset_import SET lease_expires_at=now()-interval '1 second' WHERE id=:id"
            ),
            {"id": posted["id"]},
        )
    new = claim_job(pg_engine, "new-worker")
    assert old["id"] == new["id"]
    assert old["lease_token"] != new["lease_token"]
    process_job(pg_engine, old, "old-worker")
    assert client.get(f"/api/v1/imports/{posted['id']}").json()["status"] == "RUNNING"
    process_job(pg_engine, new, "new-worker")
    saved = client.get(f"/api/v1/imports/{posted['id']}").json()
    assert saved["status"] == "SUCCEEDED"
    assert saved["attempts"] == 2


def test_concurrent_claims_take_a_job_only_once(client, pg_engine, workbook):
    posted = upload(client, workbook).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(claim_job, pg_engine, f"worker-{i}") for i in range(2)]
        claimed = [x.result() for x in futures]
    jobs = [job for job in claimed if job is not None]
    assert len(jobs) == 1
    assert str(jobs[0]["id"]) == posted["id"]
    process_job(pg_engine, jobs[0], "finishing-worker")


def test_manifest_download_matches_canonical_fingerprint(client, snapshot):
    result = client.get(f"/api/v1/datasets/{snapshot['snapshot_id']}/manifest")
    assert result.status_code == 200
    assert result.text == canonical_json(snapshot)
    assert "attachment" in result.headers["content-disposition"]


def test_health_distinguishes_a_missing_worker_from_an_online_database(client, pg_engine):
    with pg_engine.begin() as connection:
        connection.execute(text("UPDATE ingestion_worker SET last_seen_at=now()-interval '1 hour'"))
    state = client.get("/api/v1/system").json()
    assert state["database"] == "online"
    assert state["schema_revision"] == "0008"
    assert state["worker"] == "unavailable"
    assert state["database_latency_ms"] >= 0


def test_exhausted_worker_recovery_marks_job_failed(client, pg_engine, workbook):
    posted = upload(client, workbook).json()
    claimed = claim_job(pg_engine, "failed-worker")
    assert str(claimed["id"]) == posted["id"]
    with pg_engine.begin() as connection:
        connection.execute(
            text("""
            UPDATE dataset_import SET attempts=3,lease_expires_at=now()-interval '1 second'
            WHERE id=:id
        """),
            {"id": posted["id"]},
        )
    assert claim_job(pg_engine, "recovery-worker") is None
    saved = client.get(f"/api/v1/imports/{posted['id']}").json()
    assert saved["status"] == "FAILED"
    assert "stopped repeatedly" in saved["error_message"]
    assert saved["snapshot_id"] is None


def test_large_accepted_amount_is_serialized_without_float_loss(
    client, pg_engine, workbook, tmp_path
):
    book = load_workbook(workbook)
    book.active["D2"] = 1
    book.active["F2"] = "9007199254740993.19"
    book.save(workbook)
    book.close()
    manifest = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    row = client.get(f"/api/v1/datasets/{manifest['snapshot_id']}/transactions").json()["items"][0]
    assert row["amount_gbp"] == "9007199254740993.19"
    detail = client.get(f"/api/v1/datasets/{manifest['snapshot_id']}/rows/{row['id']}").json()
    assert detail["raw_values"]["Quantity"] == {"type": "int", "value": "1"}
