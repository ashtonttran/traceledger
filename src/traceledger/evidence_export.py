"""Independent SELECT-only controls and a three-file, checksum-based evidence pack."""

import argparse
import csv
import hashlib
import json
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from traceledger.db import database_url

SQL_PATH = Path(__file__).resolve().parents[2] / "checks" / "verify_run.sql"
EXCEPTION_HEADERS = [
    "source_record_id",
    "reason_code",
    "source_filename",
    "dataset_id",
    "source_worksheet",
    "source_row_reference",
    "exception_details",
]


class VerificationError(RuntimeError):
    pass


def control_sql():
    source_bytes = SQL_PATH.read_bytes()
    source = source_bytes.decode("utf-8")
    # Only psql's client setting and literal binding syntax differ. All control calculations
    # remain in the same SQL file; user values are always bound by the database driver.
    statement = "\n".join(line for line in source.splitlines() if not line.startswith("\\set "))
    return statement.replace(":'run_id'", ":run_id"), hashlib.sha256(source_bytes).hexdigest()


def verify_connection(connection, run_id):
    statement, checksum = control_sql()
    controls = [
        dict(row)
        for row in connection.execute(
            text(statement), {"run_id": uuid.UUID(str(run_id))}
        ).mappings()
    ]
    if len(controls) != 4 or {c["check_id"] for c in controls} != {
        f"ITGC-{n:02}" for n in range(1, 5)
    }:
        raise VerificationError("Verification did not return all four required controls")
    errors = [
        c["detail"].get("error", "Verification execution failed")
        for c in controls
        if c["status"] == "ERROR"
    ]
    if errors:
        raise VerificationError("; ".join(dict.fromkeys(errors)))
    return controls, checksum


def collect(engine, run_id):
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL statement_timeout='30000ms'"))
            connection.execute(text("SET LOCAL lock_timeout='2000ms'"))
            controls, checksum = verify_connection(connection, run_id)
            captured = connection.execute(text("SELECT transaction_timestamp()")).scalar_one()
            exceptions = connection.execute(
                text("""
                SELECT s.source_row_id,s.reasons,d.id dataset_id,d.input_filename,
                    CASE WHEN COALESCE(d.manifest->>'file_format','')='csv'
                           OR lower(d.input_filename) LIKE '%.csv' THEN ''
                           ELSE r.sheet_name END worksheet,
                    r.row_ordinal,r.flags
                FROM integration.migration_run m JOIN staging.record s ON s.run_id=m.id
                LEFT JOIN public.source_row r ON
                    (r.snapshot_id,r.id)=(s.snapshot_id,s.source_row_id)
                LEFT JOIN public.dataset_snapshot d ON d.id=s.snapshot_id
                WHERE m.id=:id AND s.disposition='QUARANTINED'
                ORDER BY s.snapshot_id,r.selection_ordinal,s.source_row_id
            """),
                {"id": uuid.UUID(str(run_id))},
            ).mappings()
            # Exceptions alone are materialized for export; the controls themselves are set-based.
            rows = []
            for record in exceptions:
                reasons = record["reasons"]
                rows.append(
                    {
                        "source_record_id": record["source_row_id"],
                        "reason_code": ";".join(str(reason) for reason in reasons)
                        if isinstance(reasons, list)
                        else "",
                        "source_filename": record["input_filename"],
                        "dataset_id": record["dataset_id"],
                        "source_worksheet": record["worksheet"],
                        "source_row_reference": record["row_ordinal"],
                        "exception_details": json.dumps(
                            {"reasons": reasons, "source_flags": record["flags"]}, sort_keys=True
                        ),
                    }
                )
    by_id = {item["check_id"]: item["detail"] for item in controls}
    population, duplicate, financial, lineage = (by_id[f"ITGC-{n:02}"] for n in range(1, 5))
    summary = {
        "run_id": str(run_id),
        "evidence_generated_at": datetime.now(UTC).isoformat(),
        "database_snapshot_at": captured.isoformat(),
        "database_login": "traceledger_reader",
        "verification_sql_sha256": checksum,
        "source_dataset_id": population["source_dataset_id"],
        "source_filename": population["source_filename"],
        "source_file_sha256": population["source_file_sha256"],
        "source_hash_basis": "Original file fingerprint retained by source ingestion; "
        "source bytes are not reread by this database-only verifier.",
        **{
            key: population[key]
            for key in (
                "source_rows",
                "accepted_rows",
                "quarantined_rows",
                "excluded_rows",
                "target_record_count",
                "target_document_count",
            )
        },
        "financial_reconciliation": financial,
        "duplicate_posting_count": duplicate["unexpected_duplicate_count"],
        "incomplete_exception_lineage_count": lineage["incomplete_exception_count"],
        "controls": controls,
        "overall_status": "PASS" if all(c["status"] == "PASS" for c in controls) else "FAIL",
    }
    return summary, rows


def export(engine, run_id, output=Path("evidence")):
    run_id = uuid.UUID(str(run_id))
    summary, exceptions = collect(engine, run_id)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    destination = output / f"{run_id}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}"
    with TemporaryDirectory(dir=output, prefix=".evidence-pending-") as temporary:
        folder = Path(temporary)
        (folder / "summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        with (folder / "exceptions.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=EXCEPTION_HEADERS)
            writer.writeheader()
            writer.writerows(exceptions)
        checksums = []
        for name in ("summary.json", "exceptions.csv"):
            with (folder / name).open("rb") as stream:
                checksums.append(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {name}\n")
        (folder / "manifest.txt").write_text("".join(checksums), encoding="utf-8")
        folder.rename(destination)
    return destination, summary["overall_status"]


def reader_engine():
    url = make_url(database_url())
    password = os.getenv("ASSURANCE_PASSWORD")
    if not password:
        raise VerificationError("Set ASSURANCE_PASSWORD for traceledger_reader")
    # Compose supplies db:5432. Direct host execution defaults to the documented published port.
    url = url.set(
        username="traceledger_reader",
        password=password,
        host=os.getenv("PGHOST", "127.0.0.1"),
        port=int(os.getenv("PGPORT", "5433")),
    )
    return create_engine(url, pool_pre_ping=True)


def main():
    parser = argparse.ArgumentParser(
        description="Export independent, read-only migration controls and evidence"
    )
    parser.add_argument("run_id", type=uuid.UUID)
    parser.add_argument("--output", type=Path, default=Path("evidence"))
    args = parser.parse_args()
    engine = None
    try:
        engine = reader_engine()
        destination, status = export(engine, args.run_id, args.output)
        print(f"{status}: {destination}")
        return 0 if status == "PASS" else 1
    except VerificationError as error:
        print(f"Verification error: {error}", file=sys.stderr)
        return 2
    except Exception:
        print(
            "Verification execution error: check the run ID, reader connection, "
            "permissions, and output directory. No PASS evidence was produced.",
            file=sys.stderr,
        )
        return 2
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
