"""PostgreSQL-backed file-import queue, progress tracking, and recovery."""

import os
import socket
import time
import uuid
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from traceledger.db import make_engine
from traceledger.ingestion import ingest
from traceledger.provenance import file_digest

LEASE_SECONDS = 300
MAX_ATTEMPTS = 3
PROGRESS_FIELDS = {
    "stage",
    "processed_rows",
    "total_rows",
    "accepted_rows",
    "quarantined_rows",
    "reused_snapshot",
}


def data_dir() -> Path:
    return Path(os.getenv("TRACELEDGER_DATA_DIR", "data"))


def heartbeat(connection, worker_id: str):
    connection.execute(
        text("""
        INSERT INTO ingestion_worker(id) VALUES (:id)
        ON CONFLICT (id) DO UPDATE SET last_seen_at=now()
    """),
        {"id": worker_id},
    )


def claim_job(engine, worker_id: str) -> dict | None:
    with engine.begin() as connection:
        heartbeat(connection, worker_id)
        connection.execute(
            text("""
            UPDATE dataset_import SET status='FAILED',stage='failed',finished_at=now(),
                error_message='Import stopped repeatedly. Upload the file again.',updated_at=now()
            WHERE status='RUNNING' AND lease_expires_at < now() AND attempts >= :max_attempts
        """),
            {"max_attempts": MAX_ATTEMPTS},
        )
        job = (
            connection.execute(
                text("""
            SELECT * FROM dataset_import
            WHERE status='QUEUED' OR
                (status='RUNNING' AND lease_expires_at < now() AND attempts < :max_attempts)
            ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1
        """),
                {"max_attempts": MAX_ATTEMPTS},
            )
            .mappings()
            .first()
        )
        if job is None:
            return None
        token = uuid.uuid4()
        connection.execute(
            text("""
            UPDATE dataset_import SET status='RUNNING',stage='checking_file',lease_token=:token,
                lease_expires_at=now()+make_interval(secs=>:seconds),attempts=attempts+1,
                processed_rows=0,accepted_rows=0,quarantined_rows=0,reused_snapshot=false,
                started_at=COALESCE(started_at,now()),updated_at=now()
            WHERE id=:id
        """),
            {"token": token, "seconds": LEASE_SECONDS, "id": job["id"]},
        )
        return {**job, "lease_token": token}


class LeaseLost(RuntimeError):
    pass


def process_job(engine, job: dict, worker_id: str):
    def progress(values):
        values = {key: value for key, value in values.items() if key in PROGRESS_FIELDS}
        assignment = ",".join(f"{key}=:{key}" for key in values)
        with engine.begin() as connection:
            heartbeat(connection, worker_id)
            result = connection.execute(
                text(f"""
                UPDATE dataset_import SET {assignment},updated_at=now(),
                    lease_expires_at=now()+make_interval(secs=>:seconds)
                WHERE id=:id AND lease_token=:token AND status='RUNNING'
            """),
                {**values, "id": job["id"], "token": job["lease_token"], "seconds": LEASE_SECONDS},
            )
            if result.rowcount != 1:
                raise LeaseLost("Another worker owns this import")

    try:
        # storage_name is server-generated; an upload filename never chooses a local path.
        storage = data_dir() / "uploads" / job["storage_name"]
        if job.get("file_sha256") and file_digest(storage) != job["file_sha256"]:
            raise ValueError("Uploaded file fingerprint changed after confirmation")
        manifest = ingest(
            engine,
            storage,
            origin=job["origin"],
            limit=job["row_limit"],
            archive=data_dir() / "raw" / "archive",
            progress=progress,
            input_filename=job["filename"],
            column_mapping=job.get("column_mapping"),
        )
        # The source transaction has committed before the job becomes successful.
        with engine.begin() as connection:
            connection.execute(
                text("""
                UPDATE dataset_import SET status='SUCCEEDED',stage='complete',snapshot_id=:sid,
                    processed_rows=:n,total_rows=:n,accepted_rows=:a,quarantined_rows=:q,
                    finished_at=now(),updated_at=now(),lease_expires_at=NULL
                WHERE id=:id AND lease_token=:token AND status='RUNNING'
            """),
                {
                    "sid": manifest["snapshot_id"],
                    "n": manifest["source_count"],
                    "a": manifest["accepted_count"],
                    "q": manifest["quarantined_count"],
                    "id": job["id"],
                    "token": job["lease_token"],
                },
            )
    except LeaseLost:
        return
    except Exception as error:
        message = (
            str(error)[:500]
            if isinstance(error, ValueError)
            else ("Import failed. Check the file and local configuration, then upload again.")
        )
        with engine.begin() as connection:
            connection.execute(
                text("""
                UPDATE dataset_import SET status='FAILED',stage='failed',error_message=:error,
                    finished_at=now(),updated_at=now(),lease_expires_at=NULL
                WHERE id=:id AND lease_token=:token AND status='RUNNING'
            """),
                {"error": message, "id": job["id"], "token": job["lease_token"]},
            )


def run_once(engine, worker_id: str) -> bool:
    job = claim_job(engine, worker_id)
    if job is None:
        return False
    process_job(engine, job, worker_id)
    return True


def main():
    engine = make_engine()
    worker_id = f"import-{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
    try:
        while True:
            try:
                worked = run_once(engine, worker_id)
            except SQLAlchemyError:
                # Connection URLs may contain credentials; keep operational logs generic.
                print("Import worker waiting for database connectivity", flush=True)
                worked = False
            if not worked:
                time.sleep(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
