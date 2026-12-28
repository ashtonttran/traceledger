"""Measured clean-database migration trials. Only uniquely created databases are dropped."""

import argparse
import json
import os
import platform
import time
import uuid
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from traceledger.db import make_engine
from traceledger.finance import one, rows
from traceledger.financial_worker import drain
from traceledger.fixtures import make_fixture
from traceledger.ingestion import ingest
from traceledger.migration import finish_runs, migrate, reconciliation, start_run


def trial(admin, path, size, origin, output):
    database = f"traceledger_bench_{uuid.uuid4().hex}"
    url = admin.url.set(database=database)
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text(f'CREATE DATABASE "{database}"'))
    engine = create_engine(url)
    old = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    try:
        command.upgrade(Config("alembic.ini"), "head")
        start = time.perf_counter()
        manifest = ingest(engine, path, origin=origin, limit=size, archive=Path("data/raw/archive"))
        ingestion_seconds = time.perf_counter() - start
        with engine.begin() as c:
            run = start_run(c, manifest["snapshot_id"])
        start = time.perf_counter()
        if not migrate(engine, run["id"], raise_errors=True):
            raise RuntimeError("Migration did not run")
        loaded = time.perf_counter()
        drain(engine)
        processed = time.perf_counter()
        finish_runs(engine)
        ended = time.perf_counter()
        with engine.connect() as c:
            metrics = reconciliation(c, run["id"])
            stages = rows(
                c,
                "SELECT * FROM integration.migration_stage "
                "WHERE run_id=:id ORDER BY started_at,name",
                {"id": run["id"]},
            )
            config = rows(
                c,
                """SELECT name,setting,unit FROM pg_settings
                WHERE name IN ('server_version','shared_buffers','work_mem',
                    'max_connections','fsync','synchronous_commit') ORDER BY name""",
            )
            status = one(
                c, "SELECT status FROM integration.migration_run WHERE id=:id", {"id": run["id"]}
            )["status"]
        result = {
            "size": size or manifest["source_count"],
            "origin": origin,
            "snapshot_id": manifest["snapshot_id"],
            "file_sha256": manifest["file_sha256"],
            "run_id": str(run["id"]),
            "status": status,
            "ingestion_seconds": ingestion_seconds,
            "migration_seconds": ended - start,
            "load_seconds": loaded - start,
            "event_processing_seconds": processed - loaded,
            "reconciliation_seconds": ended - processed,
            "source_lines_per_second": str(
                Decimal(manifest["source_count"]) / Decimal(str(ended - start))
            ),
            "metrics": metrics,
            "stages": stages,
            "database_configuration": config,
        }
        output.append(result)
        Path("artifacts/phase2-benchmark-live.json").write_text(
            json.dumps(output, default=str, indent=2) + "\n"
        )
        print(
            json.dumps(
                {
                    k: result[k]
                    for k in (
                        "size",
                        "status",
                        "ingestion_seconds",
                        "migration_seconds",
                        "event_processing_seconds",
                    )
                }
            ),
            flush=True,
        )
        if not metrics["passed"]:
            raise RuntimeError("Financial reconciliation failed")
    finally:
        if old is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old
        engine.dispose()
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.execute(text(f'DROP DATABASE "{database}" WITH (FORCE)'))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path("data/raw/online_retail_II.xlsx"))
    parser.add_argument("--sizes", type=int, nargs="+", default=[10000, 100000])
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--million", action="store_true")
    args = parser.parse_args()
    admin = make_engine()
    output = []
    start = time.perf_counter()
    fixture = Path("/tmp/SYNTHETIC-benchmark.xlsx")
    make_fixture(fixture, 42)
    environment = {
        "os": platform.platform(),
        "python": platform.python_version(),
        "logical_cpus": os.cpu_count(),
        "cpu": next(
            (
                s.split(":", 1)[1].strip()
                for s in Path("/proc/cpuinfo").read_text().splitlines()
                if s.startswith("model name")
            ),
            "unknown",
        ),
        "memory_kib": next(
            s for s in Path("/proc/meminfo").read_text().splitlines() if s.startswith("MemTotal")
        ),
        "method": (
            "one fixture warm-up; three fresh database trials per required size; "
            "optional million-line capacity trial; ingestion and migration timed separately; "
            "no existing target effects reused"
        ),
    }
    try:
        trial(admin, fixture, None, "SYNTHETIC", output)
        for size in args.sizes:
            for _ in range(args.trials):
                trial(admin, args.source, size, "PUBLIC", output)
        if args.million:
            trial(admin, args.source, 1000000, "PUBLIC", output)
        report = {
            "environment": environment,
            "trials": output,
            "duration_seconds": time.perf_counter() - start,
            "passed": all(r["status"] == "SUCCEEDED" for r in output),
        }
        Path("artifacts/phase2-benchmarks.json").write_text(
            json.dumps(report, default=str, indent=2) + "\n"
        )
    finally:
        admin.dispose()


if __name__ == "__main__":
    main()
