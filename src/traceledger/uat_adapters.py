"""Bounded browser transport and template-based read-only SQL observations."""

import json
import os
import queue
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from traceledger.db import database_url
from traceledger.uat_models import same


class AdapterError(RuntimeError):
    pass


def reader_engine():
    url = make_url(database_url())
    password = os.environ.get("ASSURANCE_PASSWORD")
    if not password:
        raise AdapterError("Read-only assurance login is not configured")
    return create_engine(
        url.set(username="traceledger_reader", password=password), pool_pre_ping=True
    )


class SQLAdapter:
    def __init__(self, engine, templates, role=None, timeout=12):
        self.engine, self.templates, self.role, self.timeout = engine, templates, role, timeout

    def observe(self, step, inputs):
        template = self.templates[step.action]
        evidence = {
            "template_id": step.action,
            "sql": template["sql"],
            "parameters": inputs,
            "expected": step.expected,
            "observations": 0,
            "started_at": datetime.now(UTC).isoformat(),
        }
        started = time.monotonic()
        while True:
            try:
                with self.engine.begin() as c:
                    c.execute(text("SET TRANSACTION READ ONLY"))
                    if self.role:
                        # A fixed test-only role; never sourced from request data.
                        if self.role != "traceledger_assurance":
                            raise AdapterError("Unsupported read-only role")
                        c.execute(text("SET LOCAL ROLE traceledger_assurance"))
                    c.execute(text("SET LOCAL statement_timeout='2000ms'"))
                    c.execute(text("SET LOCAL lock_timeout='1000ms'"))
                    user = c.execute(text("SELECT current_user")).scalar_one()
                    readonly = c.execute(text("SHOW transaction_read_only")).scalar_one()
                    if (
                        user not in ("traceledger_reader", "traceledger_assurance")
                        or readonly != "on"
                    ):
                        raise AdapterError("SQL assertions require the read-only assurance role")
                    result = c.execute(text(template["sql"]), inputs).mappings().fetchmany(21)
                    if len(result) > 20:
                        raise AdapterError("SQL evidence exceeds the permitted row limit")
                    actual = [dict(r) for r in result]
                    evidence.update(actual=actual, login=user, read_only=True)
            except Exception:
                evidence.update(
                    error="Read-only SQL observation failed",
                    finished_at=datetime.now(UTC).isoformat(),
                )
                return {
                    "status": "ERROR",
                    "actual": None,
                    "message": "Read-only SQL observation failed",
                    "evidence": evidence,
                }
            evidence["observations"] += 1
            if same(step.expected, actual) or time.monotonic() - started >= self.timeout:
                evidence["finished_at"] = datetime.now(UTC).isoformat()
                return {
                    "status": "PASSED" if same(step.expected, actual) else "FAILED",
                    "actual": actual,
                    "message": None
                    if same(step.expected, actual)
                    else "Expected SQL values did not match observed rows",
                    "evidence": evidence,
                }
            time.sleep(0.25)


class BrowserAdapter:
    def __init__(self, context):
        path = Path(os.getenv("UAT_BROWSER_RUNNER", "browser/runner.mjs"))
        self.process = subprocess.Popen(
            ["node", str(path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env={
                key: value
                for key, value in os.environ.items()
                if key
                in (
                    "PATH",
                    "HOME",
                    "USER",
                    "LANG",
                    "TMPDIR",
                    "PLAYWRIGHT_BROWSERS_PATH",
                    "SystemRoot",
                )
            },
        )
        self.sequence = 0
        self.lines = queue.Queue()

        def read():
            for line in self.process.stdout:
                self.lines.put(line)
            self.lines.put(None)

        threading.Thread(target=read, daemon=True).start()
        try:
            self.command(
                {
                    "command": "init",
                    "base_url": os.getenv("UAT_BASE_URL", "http://127.0.0.1:8080"),
                    "posting_date": context["posting_date"],
                }
            )
        except Exception:
            self.close()
            raise

    def command(self, payload):
        try:
            self.sequence += 1
            payload = {**payload, "request_id": self.sequence}
            self.process.stdin.write(json.dumps(payload) + "\n")
            self.process.stdin.flush()
            line = self.lines.get(timeout=35)
            if line is None:
                raise AdapterError("Browser process stopped")
            result = json.loads(line)
            if result.get("request_id") != self.sequence:
                raise AdapterError("Browser response did not match its request")
            if result.get("error"):
                raise AdapterError("Browser interaction failed or timed out")
            return result
        except (OSError, queue.Empty, ValueError):
            self.process.kill()
            raise AdapterError("Browser process unavailable or timed out") from None

    def observe(self, step, inputs):
        result = self.command({"command": "step", "action": step.action, "inputs": inputs})
        actual = result["actual"]
        return {
            "status": "PASSED" if same(step.expected, actual) else "FAILED",
            "actual": actual,
            "entities": result.get("entities", {}),
            "message": None
            if same(step.expected, actual)
            else "Browser outcome did not match the independently defined expectation",
        }

    def screenshot(self, path):
        try:
            self.command({"command": "screenshot", "path": str(path)})
            return path if path.is_file() else None
        except AdapterError:
            return None

    def close(self):
        if self.process.poll() is None:
            try:
                self.command({"command": "close"})
                self.process.wait(timeout=5)
            except Exception:
                self.process.kill()
                self.process.wait(timeout=5)
