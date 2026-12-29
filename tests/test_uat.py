"""Focused UAT persistence, boundaries, read-only observations and controlled failures."""

import copy
import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from traceledger.api import app
from traceledger.uat_adapters import SQLAdapter
from traceledger.uat_models import DefinitionError, Plan, Step, resolve, same
from traceledger.uat_o2c import catalog, prepare_fixture, validate
from traceledger.uat_store import Store, claim, query, records
from traceledger.uat_worker import execute_plan


@pytest.fixture
def client(pg_engine, tmp_path, monkeypatch):
    monkeypatch.setenv("UAT_EVIDENCE_DIR", str(tmp_path / "evidence"))
    with TestClient(app) as c:
        yield c


def enqueue(client, case="UAT-001", key=None):
    response = client.post(
        "/api/v1/uat/runs", json={"case_id": case, "idempotency_key": key or str(uuid.uuid4())}
    )
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_seeded_cases_have_eight_valid_independent_definitions(client):
    assert client.get("/api/v1/uat/cases").json()["total"] == 8
    assert client.get("/api/v1/uat/requirements").json()["total"] == 8
    fixed = json.loads(
        Path("migrations/versions/0005_uat_catalog.json").read_text(encoding="utf-8")
    )
    assert [c["definition"] for c in fixed] == [c["definition"] for c in catalog()]
    assert fixed[7]["definition"]["steps"][-1]["expected"] == [
        {
            "ar": "250.00",
            "gl_ar": "250.00",
            "variance": "0.00",
            "unapplied": "0.00",
            "debits": "950.00",
            "credits": "950.00",
            "journals": 4,
        }
    ]


def test_requirement_edit_case_version_and_queued_snapshot(client, pg_engine):
    code = "REQ-" + uuid.uuid4().hex[:12]
    requirement = {
        "id": code,
        "title": "Original requirement",
        "description": "Synthetic sample",
        "acceptance_criteria": "Ten at fifty must total five hundred",
    }
    assert client.post("/api/v1/uat/requirements", json=requirement).status_code == 201
    case = client.get("/api/v1/uat/cases/UAT-001").json()
    body = {k: case[k] for k in ("title", "description", "definition")}
    body.update(id="CASE-" + uuid.uuid4().hex[:12], requirement_ids=[code])
    assert client.post("/api/v1/uat/cases", json=body).json()["revision"] == 1
    id_ = enqueue(client, body["id"])
    requirement["title"] = "Changed after queue"
    assert client.put("/api/v1/uat/requirements/" + code, json=requirement).status_code == 200
    body["definition"]["steps"][-1]["expected"][0]["amount"] = "501.00"
    assert client.put("/api/v1/uat/cases/" + body["id"], json=body).json()["revision"] == 2
    saved = client.get("/api/v1/uat/runs/" + id_).json()
    assert saved["revision"] == 1
    assert saved["definition"]["steps"][-1]["expected"][0]["amount"] == "500.00"
    assert saved["requirement_snapshot"][0]["title"] == "Original requirement"
    assert [s["ordinal"] for s in saved["steps"]] == [1, 2, 3, 4, 5]
    assert all(s["status"] == "PENDING" for s in saved["steps"])
    with pg_engine.begin() as c, pytest.raises(DBAPIError, match="immutable"):
        query(
            c,
            "UPDATE assurance.uat_case_version SET definition='{}' WHERE case_id=:id",
            {"id": body["id"]},
        )


def test_execution_request_reuse_never_creates_second_run(client):
    key = str(uuid.uuid4())
    first = enqueue(client, key=key)
    assert enqueue(client, key=key) == first
    assert (
        client.post(
            "/api/v1/uat/runs", json={"case_id": "UAT-002", "idempotency_key": key}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/uat/runs",
            json={"case_id": "UAT-001", "idempotency_key": str(uuid.uuid4())},
            headers={"Origin": "https://outside.example"},
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "mutation", ["script", "sql", "identifier", "date", "label", "adapter", "forward"]
)
def test_unsafe_or_out_of_scope_definitions_are_rejected(mutation):
    data = copy.deepcopy(catalog()[0]["definition"])
    if mutation == "script":
        data["steps"][0]["action"] = "evaluate_javascript"
    elif mutation == "sql":
        data["steps"][-1]["action"] = "SELECT 1; DROP TABLE erp.invoice"
    elif mutation == "identifier":
        data["steps"][2]["inputs"]["customer_id"] = str(uuid.uuid4())
    elif mutation == "date":
        data = copy.deepcopy(catalog()[2]["definition"])
        data["steps"][9]["inputs"]["posting_date"] = "2026-01-01"
    elif mutation == "label":
        data["steps"][0]["inputs"]["name"] = "Unlabeled customer"
    elif mutation == "adapter":
        data["adapter"] = "external-system"
    else:
        data["steps"][0]["inputs"]["name"] = "{{invoice_id}}"
    with pytest.raises(DefinitionError):
        validate(Plan.model_validate(data))


def test_readonly_sql_adapter_exact_comparison_and_incorrect_expectation(pg_engine):
    template = {"probe": {"sql": "SELECT CAST(:value AS text) observed", "bindings": ["value"]}}
    adapter = SQLAdapter(pg_engine, template, role="traceledger_assurance", timeout=0)
    step = Step(
        title="Neutral observation",
        kind="SQL",
        action="probe",
        inputs={"value": "sample"},
        expected=[{"observed": "sample"}],
    )
    result = adapter.observe(step, {"value": "sample"})
    assert result["status"] == "PASSED"
    assert result["evidence"]["login"] == "traceledger_assurance"
    assert result["evidence"]["read_only"] is True
    step.expected = [{"observed": "deliberately incorrect"}]
    result = adapter.observe(step, {"value": "sample"})
    assert result["status"] == "FAILED" and result["actual"] == [{"observed": "sample"}]
    assert result["evidence"]["expected"] == [{"observed": "deliberately incorrect"}]
    assert same(True, 1) is False
    assert same("500.00", 500) is False


def test_sql_adapter_denies_writes_and_limits_evidence(pg_engine):
    step = Step(title="Denied", kind="SQL", action="probe", expected=[])
    for statement in ("DELETE FROM erp.invoice RETURNING id", "SELECT generate_series(1,21) n"):
        result = SQLAdapter(
            pg_engine, {"probe": {"sql": statement}}, role="traceledger_assurance", timeout=0
        ).observe(step, {})
        assert result["status"] == "ERROR"
        assert result["actual"] is None
        assert "password" not in json.dumps(result).lower()


def test_fixture_periods_are_new_and_do_not_change_existing_period(pg_engine):
    with pg_engine.connect() as c:
        before = records(c, "SELECT code,status FROM gl.accounting_period ORDER BY code")
    first = prepare_fixture(pg_engine, uuid.uuid4(), "CLOSED")
    second = prepare_fixture(pg_engine, uuid.uuid4(), "OPEN")
    assert first["period_code"] != second["period_code"]
    with pg_engine.connect() as c:
        after = records(c, "SELECT code,status FROM gl.accounting_period ORDER BY code")
    assert all(row in after for row in before)
    assert {"code": first["period_code"], "status": "CLOSED"} in after


def test_executor_uses_neutral_adapters_and_persists_failure(client, pg_engine):
    # Replace only the browser transport for this unit/integration case, not runtime acceptance.
    id_ = enqueue(client)
    with pg_engine.begin() as c:
        query(
            c,
            "UPDATE assurance.uat_run SET status='ERROR' WHERE status='QUEUED' AND id<>:id",
            {"id": id_},
        )
    job = claim(pg_engine)
    assert str(job["id"]) == id_
    plan = Plan(
        adapter="neutral-test",
        steps=[
            Step(
                title="A neutral browser result",
                kind="BROWSER",
                action="probe",
                expected={"text": "expected"},
            )
        ],
    )

    class NeutralBrowser:
        def observe(self, step, inputs):
            return {
                "status": "FAILED",
                "actual": {"text": "different"},
                "message": "Independent mismatch",
            }

        def screenshot(self, path):
            return None

    execute_plan(Store(pg_engine, job), plan, {}, NeutralBrowser(), None)
    saved = client.get("/api/v1/uat/runs/" + id_).json()
    assert saved["status"] == "FAILED"
    assert saved["steps"][0]["actual"] == {"text": "different"}
    assert saved["steps"][0]["expected"] == catalog()[0]["definition"]["steps"][0]["expected"]
    assert saved["steps"][1]["status"] == "BLOCKED"
    assert saved["duration_ms"] is not None
    with pg_engine.begin() as c, pytest.raises(DBAPIError, match="immutable"):
        query(c, "UPDATE assurance.uat_run SET status='PASSED' WHERE id=:id", {"id": id_})


def test_abandoned_run_is_error_not_replayed(client, pg_engine):
    id_ = enqueue(client)
    job = claim(pg_engine)
    assert str(job["id"]) == id_
    Store(pg_engine, job).start(1, {})
    with pg_engine.begin() as c:
        query(
            c,
            "UPDATE assurance.uat_run SET lease_expires_at=now()-interval '1 minute' WHERE id=:id",
            {"id": id_},
        )
    assert claim(pg_engine) is None
    saved = client.get("/api/v1/uat/runs/" + id_).json()
    assert saved["status"] == "ERROR"
    assert saved["steps"][0]["status"] == "ERROR"
    assert all(s["status"] == "BLOCKED" for s in saved["steps"][1:])


def test_capture_references_fail_without_executing_unknown_values():
    with pytest.raises(DefinitionError):
        resolve({"id": "{{missing}}"}, {})
