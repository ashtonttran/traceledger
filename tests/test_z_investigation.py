"""Deterministic rule fixtures plus real PostgreSQL evidence and defect/retest transitions."""

import copy
import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from traceledger import finance as f
from traceledger.api import app
from traceledger.financial_worker import drain
from traceledger.ingestion import ingest
from traceledger.investigation import conclude, process_next
from traceledger.investigation_o2c import evaluate, observe
from traceledger.migration import finish_runs, migrate, start_run
from traceledger.uat_adapters import SQLAdapter
from traceledger.uat_models import Plan, resolve
from traceledger.uat_o2c import TEMPLATES
from traceledger.uat_store import Store, query, records


def evidence_fixture():
    return {
        "invoices": [{"id": "I1", "order_id": None, "amount": "500.00"}],
        "invoice_lines": [
            {
                "id": "L1",
                "invoice_id": "I1",
                "quantity": 10,
                "unit_price": "50",
                "amount": "500",
                "source_row_id": None,
            }
        ],
        "events": [
            {
                "id": "E1",
                "boundary": "ERP_AR",
                "source_entity_id": "I1",
                "event_type": "INVOICE_CREATED",
                "amount": "500",
                "status": "PROCESSED",
            },
            {
                "id": "E2",
                "boundary": "AR_GL",
                "source_entity_id": "A1",
                "event_type": "INVOICE_POSTED",
                "amount": "500",
                "status": "PROCESSED",
            },
        ],
        "ar_entries": [
            {
                "id": "A1",
                "event_id": "E1",
                "transaction_type": "INVOICE_CREATED",
                "amount": "500",
                "unapplied_amount": "0",
            }
        ],
        "journals": [
            {"id": "J1", "ar_entry_id": "A1", "posting_status": "POSTED", "reversal_of": None}
        ],
        "journal_lines": [
            {"journal_id": "J1", "account_code": "1100", "debit": "500", "credit": "0"},
            {"journal_id": "J1", "account_code": "4000", "debit": "0", "credit": "500"},
        ],
    }


@pytest.mark.parametrize(
    "mutation,code,location",
    [
        ("missing_ar", "AR_COUNT", "SUBLEDGER_INTEGRATION"),
        ("duplicate_ar", "AR_COUNT", "SUBLEDGER_INTEGRATION"),
        ("wrong_ar", "AR_AMOUNT", "SUBLEDGER_INTEGRATION"),
        ("missing_gl", "GL_COUNT", "GENERAL_LEDGER_POSTING"),
        ("duplicate_gl", "GL_COUNT", "GENERAL_LEDGER_POSTING"),
        ("wrong_account", "GL_MAPPING", "GENERAL_LEDGER_POSTING"),
        ("unbalanced", "GL_BALANCED", "GENERAL_LEDGER_POSTING"),
        ("wrong_erp", "INVOICE_TOTAL", "TARGET_ERP"),
    ],
)
def test_independent_rules_detect_discrepancies_and_earliest_boundary(mutation, code, location):
    data = evidence_fixture()
    assert conclude(evaluate(data, "I1"))["outcome"] == "PASSED"
    if mutation == "missing_ar":
        data["ar_entries"] = []
    elif mutation == "duplicate_ar":
        data["ar_entries"].append(copy.deepcopy(data["ar_entries"][0]))
    elif mutation == "wrong_ar":
        data["ar_entries"][0]["amount"] = "499"
    elif mutation == "missing_gl":
        data["journals"] = []
        data["journal_lines"] = []
    elif mutation == "duplicate_gl":
        data["journals"].append(copy.deepcopy(data["journals"][0]))
    elif mutation == "wrong_account":
        data["journal_lines"][0]["account_code"] = "1000"
    elif mutation == "unbalanced":
        data["journal_lines"][1]["credit"] = "499"
    elif mutation == "wrong_erp":
        data["invoices"][0]["amount"] = "501"
    checks = evaluate(data, "I1")
    assert any(c["code"] == code and c["status"] == "FAILED" for c in checks)
    assert conclude(checks)["suspected_location"] == location
    if mutation in {"wrong_ar", "wrong_account", "missing_gl"}:
        assert any(c["code"] == "AR_GL" and c["status"] == "FAILED" for c in checks)
    if mutation == "unbalanced":
        # Only revenue was changed: the AR control account still matches. Both controls matter.
        assert any(c["code"] == "AR_GL" and c["status"] == "PASSED" for c in checks)


def test_pending_delivery_and_incomplete_scope_are_not_false_passes():
    data = evidence_fixture()
    data["events"][0]["status"] = "PENDING"
    data["events"] = data["events"][:1]
    data["ar_entries"] = []
    data["journals"] = []
    data["journal_lines"] = []
    report = conclude(evaluate(data, "I1"))
    assert report["outcome"] == "INSUFFICIENT"
    assert report["suspected_location"] == "UNKNOWN"
    data["invoices"] *= 100
    assert conclude(evaluate(data, "I1"))["outcome"] == "INSUFFICIENT"


def test_source_and_migration_rules_use_controlled_eligible_line_evidence():
    data = evidence_fixture()
    data.update(
        source_values=[
            {
                "snapshot_id": "s",
                "source_row_id": "r",
                "disposition": "ACCEPTED",
                "amount_gbp": "500",
            }
        ],
        staged=[
            {"snapshot_id": "s", "source_row_id": "r", "run_id": "m", "disposition": "ACCEPTED"}
        ],
        migrations=[{"id": "m", "status": "SUCCEEDED"}],
    )
    checks = evaluate(data, "r")
    assert any(c["code"] == "SOURCE_TARGET_COUNT" and c["actual"] == 0 for c in checks)
    assert conclude(checks)["suspected_location"] == "MIGRATION_TRANSFORMATION"
    data["source_values"][0]["disposition"] = "QUARANTINED"
    assert conclude(evaluate(data, "r"))["suspected_location"] == "SOURCE_DATA"


@pytest.fixture
def client(pg_engine):
    with TestClient(app) as instance:
        yield instance


def fixture_order(pg_engine):
    with pg_engine.begin() as c:
        customer = f.create_customer(c, "SIMULATED investigation fixture")
        product = f.create_product(c, "SIMULATED investigation item", "50")
        order = f.create_order(c, customer["id"])
        f.save_line(c, order["id"], product["id"], 10, "50")
    return {
        "order_id": str(order["id"]),
        "customer_id": str(customer["id"]),
        "product_id": str(product["id"]),
        "fixture_label": "SIMULATED investigation",
        "posting_date": "2088-04-01",
        "period_code": "2088-04",
    }


def case(client):
    original = client.get("/api/v1/uat/cases/UAT-001").json()
    body = {k: original[k] for k in ("title", "description", "requirement_ids", "definition")}
    body["id"] = "INV-" + uuid.uuid4().hex[:12]
    body["definition"]["steps"][-1]["expected"][0]["amount"] = "501.00"
    assert client.post("/api/v1/uat/cases", json=body).status_code == 201
    return body


def queue(client, case_id):
    return client.post(
        "/api/v1/uat/runs", json={"case_id": case_id, "idempotency_key": str(uuid.uuid4())}
    ).json()["id"]


def finish_fixture_run(pg_engine, run_id, context):
    # Controlled persistence fixture. Browser acceptance is executed separately against real UI.
    token = uuid.uuid4()
    with pg_engine.begin() as c:
        query(
            c,
            "UPDATE assurance.uat_run SET status='RUNNING',lease_token=:token,"
            "started_at=now() WHERE id=:id",
            {"id": run_id, "token": token},
        )
        run = records(c, "SELECT * FROM assurance.uat_run WHERE id=:id", {"id": run_id})[0]
    store = Store(pg_engine, {**run, "lease_token": token})
    store.context(context)
    for ordinal, step in enumerate(Plan.model_validate(run["definition"]).steps, 1):
        inputs = resolve(step.inputs, context)
        store.start(ordinal, inputs)
        result = (
            SQLAdapter(pg_engine, TEMPLATES, role="traceledger_assurance", timeout=0).observe(
                step, inputs
            )
            if step.kind == "SQL"
            else {"status": "PASSED", "actual": step.expected}
        )
        store.finish(
            ordinal,
            result["status"],
            result["actual"],
            context,
            Decimal("1"),
            result.get("message"),
            result.get("evidence"),
        )
        if result["status"] != "PASSED":
            store.complete(result["status"])
            return
    store.complete("PASSED")


def investigate_until(client, pg_engine, run_id=None, investigation_id=None):
    if run_id:
        investigation_id = client.post(
            f"/api/v1/assurance/runs/{run_id}/investigate", json={}
        ).json()["id"]
    for _ in range(100):
        item = client.get(f"/api/v1/assurance/investigations/{investigation_id}").json()
        if item["status"] == "COMPLETE":
            return item
        assert process_next(
            pg_engine,
            pg_engine,
            lambda reader, scope: observe(reader, scope, role="traceledger_assurance"),
        )
    pytest.fail("Investigation did not complete")


@pytest.mark.integration
def test_failure_evidence_dedup_risk_policy_and_successful_retest(client, pg_engine):
    body = case(client)
    run_id = queue(client, body["id"])
    finish_fixture_run(pg_engine, run_id, fixture_order(pg_engine))
    original = client.get(f"/api/v1/uat/runs/{run_id}").json()
    report = investigate_until(client, pg_engine, run_id)
    assert report["report"]["outcome"] == "FAILED"
    assert (
        report["report"]["suspected_location"] == "UNKNOWN"
    )  # Actual order is correct, expectation is wrong.
    assert report["report"]["login"] == "traceledger_assurance"
    assert report["report"]["sql_evidence"]
    finding = next(f for f in report["findings"] if f["check_code"] == "UAT_STEP_5")
    assert (finding["category"], finding["severity"]) == ("BUSINESS_LOGIC", "MEDIUM")
    assert finding["expected"][0]["amount"] == "501.00"
    assert finding["actual"][0]["amount"] == "500.00"
    repeat = queue(client, body["id"])
    finish_fixture_run(pg_engine, repeat, fixture_order(pg_engine))
    again = investigate_until(client, pg_engine, repeat)
    assert (
        next(f for f in again["findings"] if f["check_code"] == "UAT_STEP_5")["id"] == finding["id"]
    )
    assert (
        client.post(
            f"/api/v1/assurance/findings/{finding['id']}/retest",
            json={"idempotency_key": str(uuid.uuid4()), "note": "Not ready"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/assurance/findings/{finding['id']}/ready",
            json={"note": "Corrected expectation; the order was already correct."},
        ).status_code
        == 200
    )
    body["definition"]["steps"][-1]["expected"][0]["amount"] = "500.00"
    assert client.put(f"/api/v1/uat/cases/{body['id']}", json=body).status_code == 200
    key = str(uuid.uuid4())
    retest = client.post(
        f"/api/v1/assurance/findings/{finding['id']}/retest",
        json={"idempotency_key": key, "note": "Retest the revised expectation"},
    ).json()
    assert retest["expectations_changed"] is True
    assert (
        client.post(
            f"/api/v1/assurance/findings/{finding['id']}/retest",
            json={"idempotency_key": key, "note": "retry"},
        ).json()["run_id"]
        == retest["run_id"]
    )
    finish_fixture_run(pg_engine, retest["run_id"], fixture_order(pg_engine))
    observed = investigate_until(client, pg_engine, retest["run_id"])
    assert observed["report"]["outcome"] == "PASSED"
    saved = client.get(f"/api/v1/assurance/findings/{finding['id']}").json()
    assert saved["status"] == "RESOLVED"
    assert saved["verified_investigation_id"] == observed["id"]
    assert len(saved["occurrences"]) == 2
    assert saved["history"][-1]["status"] == "RESOLVED"
    assert "not a repair" in saved["history"][-1]["note"]
    assert client.get(f"/api/v1/uat/runs/{run_id}").json()["steps"] == original["steps"]
    with pg_engine.begin() as c, pytest.raises(DBAPIError, match="immutable"):
        query(
            c, "UPDATE assurance.investigation SET report='{}' WHERE id=:id", {"id": report["id"]}
        )


@pytest.mark.integration
def test_resolution_requires_proof_and_retest_cannot_remove_failed_steps(client, pg_engine):
    body = case(client)
    run_id = queue(client, body["id"])
    finish_fixture_run(pg_engine, run_id, fixture_order(pg_engine))
    item = investigate_until(client, pg_engine, run_id)
    finding = next(f for f in item["findings"] if f["check_code"] == "UAT_STEP_5")
    with pg_engine.begin() as c, pytest.raises(DBAPIError, match="successful retest"):
        query(
            c, "UPDATE assurance.finding SET status='RESOLVED' WHERE id=:id", {"id": finding["id"]}
        )
    client.post(f"/api/v1/assurance/findings/{finding['id']}/ready", json={"note": "Review"})
    body["definition"]["steps"].pop()
    client.put(f"/api/v1/uat/cases/{body['id']}", json=body)
    result = client.post(
        f"/api/v1/assurance/findings/{finding['id']}/retest",
        json={"idempotency_key": str(uuid.uuid4()), "note": "Missing assertion"},
    )
    assert result.status_code == 409
    assert "retain the original" in result.json()["detail"]


@pytest.mark.integration
def test_real_invoice_lineage_and_independent_ledger_checks(client, pg_engine):
    context = fixture_order(pg_engine)
    with pg_engine.begin() as c:
        f.transition_order(c, uuid.UUID(context["order_id"]), "approve")
        f.transition_order(c, uuid.UUID(context["order_id"]), "fulfill")
        invoice = f.transition_order(c, uuid.UUID(context["order_id"]), "invoice", date(2088, 4, 1))
    drain(pg_engine)
    report = observe(pg_engine, {"anchor": str(invoice["id"])}, role="traceledger_assurance")
    assert conclude(report["checks"])["outcome"] == "PASSED"
    assert (
        len(report["trace"]["invoices"])
        == len(report["trace"]["ar_entries"])
        == len(report["trace"]["journals"])
        == 1
    )
    assert next(c for c in report["checks"] if c["code"] == "AR_GL")["actual"] == Decimal("500.00")
    with pytest.raises(ValueError, match="read-only"):
        observe(pg_engine, {"anchor": str(invoice["id"])})


@pytest.mark.integration
def test_configurable_risk_rules_and_local_write_protection(client):
    before = client.get("/api/v1/assurance/risk-rules").json()
    rule = next(r for r in before if r["code"] == "ASSERTION")
    result = client.put(
        "/api/v1/assurance/risk-rules/ASSERTION",
        json={"category": "BUSINESS_LOGIC", "severity": "LOW"},
    )
    assert result.json()["version"] == rule["version"] + 1
    client.put(
        "/api/v1/assurance/risk-rules/ASSERTION",
        json={"category": rule["category"], "severity": rule["severity"]},
    )
    assert (
        client.put(
            "/api/v1/assurance/risk-rules/ASSERTION",
            json={"category": "BUSINESS_LOGIC", "severity": "EXTREME"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/assurance/investigations",
            json={"anchor": "I1", "idempotency_key": str(uuid.uuid4())},
            headers={"Origin": "https://outside.example"},
        ).status_code
        == 403
    )


@pytest.mark.integration
def test_failed_retest_preserves_original_evidence_and_reopens_finding(client, pg_engine):
    body = case(client)
    failed = queue(client, body["id"])
    finish_fixture_run(pg_engine, failed, fixture_order(pg_engine))
    original = investigate_until(client, pg_engine, failed)
    finding = next(f for f in original["findings"] if f["check_code"] == "UAT_STEP_5")
    client.post(
        f"/api/v1/assurance/findings/{finding['id']}/ready",
        json={"note": "Retry unchanged expectation"},
    )
    response = client.post(
        f"/api/v1/assurance/findings/{finding['id']}/retest",
        json={"note": "Expected to remain failed", "idempotency_key": str(uuid.uuid4())},
    ).json()
    finish_fixture_run(pg_engine, response["run_id"], fixture_order(pg_engine))
    investigate_until(client, pg_engine, response["run_id"])
    saved = client.get(f"/api/v1/assurance/findings/{finding['id']}").json()
    assert saved["status"] == "OPEN"
    assert saved["verified_investigation_id"] is None
    assert len(saved["retests"]) == 1
    assert saved["expected"] == finding["expected"]
    assert (
        client.get(f"/api/v1/assurance/investigations/{original['id']}").json()["report"]
        == original["report"]
    )


@pytest.mark.integration
def test_migrated_source_traces_legacy_target_ar_gl_and_existing_reconciliation(
    client, pg_engine, workbook, tmp_path
):
    snapshot = ingest(pg_engine, workbook, origin="SYNTHETIC", archive=tmp_path / "archive")
    with pg_engine.begin() as c:
        run = start_run(c, snapshot["snapshot_id"])
    assert migrate(pg_engine, run["id"], raise_errors=True)
    drain(pg_engine)
    finish_runs(pg_engine)
    with pg_engine.connect() as c:
        invoice = f.one(
            c,
            "SELECT id FROM erp.invoice WHERE source_snapshot_id=:id "
            "AND source_invoice_number='SYN-0001'",
            {"id": snapshot["snapshot_id"]},
        )
    result = observe(pg_engine, {"anchor": str(invoice["id"])}, role="traceledger_assurance")
    assert conclude(result["checks"])["outcome"] == "PASSED"
    assert len(result["trace"]["legacy_rows"]) == len(result["trace"]["source_values"]) == 2
    assert (
        len(result["trace"]["invoices"])
        == len(result["trace"]["ar_entries"])
        == len(result["trace"]["journals"])
        == 1
    )
    assert result["migration_reconciliation"][0]["metrics"]["financial_variance"] == Decimal("0.00")
    assert any(
        check["code"] == "AR_GL" and check["actual"] == Decimal("2.02")
        for check in result["checks"]
    )


@pytest.mark.integration
def test_observation_failure_is_unknown_and_expired_worker_restarts_without_duplicate_findings(
    client, pg_engine
):
    key = uuid.uuid4()
    created = client.post(
        "/api/v1/assurance/investigations",
        json={"anchor": "SIMULATED-UNKNOWN", "idempotency_key": str(key)},
    ).json()
    with pg_engine.begin() as c:
        query(
            c,
            "UPDATE assurance.investigation SET status='RUNNING',"
            "lease_expires_at=now()-interval '1 second' WHERE id=:id",
            {"id": key},
        )

    def unavailable(reader, scope):
        raise RuntimeError("DO NOT EXPOSE connection secrets")

    for _ in range(100):
        saved = client.get(f"/api/v1/assurance/investigations/{created['id']}").json()
        if saved["status"] == "COMPLETE":
            break
        assert process_next(pg_engine, pg_engine, unavailable)
    assert saved["report"]["suspected_location"] == "UNKNOWN"
    assert saved["report"]["outcome"] == "FAILED"
    assert "DO NOT EXPOSE" not in str(saved)
    assert len(saved["findings"]) == 1
    assert saved["findings"][0]["category"] == "PROCESSING_RELIABILITY"
    assert saved["attempts"] == 1
