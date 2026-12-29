"""Run all implemented backend phases against a disposable PostgreSQL database.

Use through `docker compose --profile test run --build --rm checks`.
Credentials are inherited via libpq variables and never placed in command arguments.
Only the uniquely named database created here is removed in cleanup.
"""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from xml.etree import ElementTree

from sqlalchemy import text

from traceledger.db import make_engine


def main() -> int:
    for command in (
        ["uv", "lock", "--check", "--offline"],
        ["ruff", "check", "."],
        ["ruff", "format", "--check", "."],
    ):
        result = subprocess.run(command, check=False)
        if result.returncode:
            return result.returncode

    artifacts = Path("artifacts")
    artifacts.mkdir(exist_ok=True)
    junit = artifacts / "phase4-backend-tests.xml"
    summary = artifacts / "phase4-backend-tests.json"
    # Avoid stale evidence from a previous successful run if this run fails early.
    junit.unlink(missing_ok=True)
    summary.unlink(missing_ok=True)
    database = f"traceledger_phase1_tests_{uuid.uuid4().hex}"
    engine = make_engine()
    created = False
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            # Identifier contains a fixed prefix and locally generated hexadecimal UUID only.
            connection.execute(text(f'CREATE DATABASE "{database}"'))
            created = True
        environment = os.environ.copy()
        environment["TEST_DATABASE_URL"] = engine.url.set(database=database).render_as_string(
            hide_password=False
        )
        environment["TRACELEDGER_REQUIRE_POSTGRES"] = "1"
        result = subprocess.run(
            [
                "pytest",
                "-ra",
                "-o",
                "cache_dir=/tmp/traceledger-pytest",
                f"--junitxml={junit}",
                *sys.argv[1:],
            ],
            env=environment,
            check=False,
        )
        if not junit.exists():
            return result.returncode or 1
        suites = ElementTree.parse(junit).getroot().findall("testsuite")
        counts = {
            key: sum(int(s.get(key, 0)) for s in suites)
            for key in ("tests", "failures", "errors", "skipped")
        }
        passed = (
            result.returncode == 0
            and counts["tests"] > 0
            and not any(counts[key] for key in ("failures", "errors", "skipped"))
        )
        report = {
            "scope": "Phase 4 and prior-phase backend automated gate",
            "disposable_database": True,
            "passed": passed,
            "pytest_exit_code": result.returncode,
            **counts,
        }
        summary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report))
        return 0 if passed else 1
    finally:
        if created:
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
                connection.execute(text(f'DROP DATABASE "{database}" WITH (FORCE)'))
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
