"""Real worker acceptance: Playwright actions and independent read-only SQL, small fixtures only."""

import copy
import json
import os
import time
import uuid
from urllib.request import Request, urlopen

import pytest

pytestmark = pytest.mark.uat_e2e
BASE = os.getenv("UAT_TEST_BASE_URL", "http://127.0.0.1:8080") + "/api/v1/uat"


def request(path, body=None):
    call = Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(call, timeout=20) as r:
        data = r.read()
        return json.loads(data) if "json" in r.headers.get("Content-Type", "") else data


def execute(case):
    run = request("/runs", {"case_id": case, "idempotency_key": str(uuid.uuid4())})
    observed = set()
    for _ in range(240):
        result = request("/runs/" + run["id"])
        observed.add(result["status"])
        if result["status"] in ("PASSED", "FAILED", "ERROR"):
            result["observed_statuses"] = sorted(observed)
            return result
        time.sleep(0.5)
    pytest.fail("Actual UAT execution did not reach a terminal state within 120 seconds")


@pytest.mark.parametrize("case", [f"UAT-{i:03}" for i in range(1, 9)])
def test_required_scenarios(case):
    result = execute(case)
    assert result["status"] == "PASSED", json.dumps(result, default=str)
    assert all(step["status"] == "PASSED" for step in result["steps"])
    assert float(result["duration_ms"]) > 0
    assert all(step["actual"] == step["expected"] for step in result["steps"])
    sql = [e for e in result["evidence"] if e["kind"] == "SQL"]
    assert sql and all(
        e["payload"]["read_only"] and e["payload"]["login"] == "traceledger_reader" for e in sql
    )
    assert all("{{" not in json.dumps(e["payload"]["parameters"]) for e in sql)
    again = request("/runs/" + result["id"])
    assert again["steps"] == result["steps"]
    if case in ("UAT-001", "UAT-002"):
        repeat = execute(case)
        assert repeat["status"] == "PASSED"
        assert repeat["context"]["customer_id"] != result["context"]["customer_id"]
        assert repeat["context"]["order_id"] != result["context"]["order_id"]
        assert repeat["context"]["period_code"] != result["context"]["period_code"]


def clone_case(source, change):
    original = request("/cases/" + source)
    body = {
        k: copy.deepcopy(original[k])
        for k in ("title", "description", "requirement_ids", "definition")
    }
    body["id"] = "CHECK-" + uuid.uuid4().hex[:12]
    change(body)
    request("/cases", body)
    return body["id"]


def test_incorrect_expected_sql_is_failed_and_keeps_actual_evidence():
    case = clone_case(
        "UAT-001",
        lambda body: body["definition"]["steps"][-1]["expected"][0].update(amount="501.00"),
    )
    result = execute(case)
    assert result["status"] == "FAILED"
    step = result["steps"][-1]
    assert step["expected"][0]["amount"] == "501.00"
    assert step["actual"][0]["amount"] == "500.00"
    evidence = next(e for e in result["evidence"] if e["kind"] == "SQL")
    saved = request("/evidence/" + evidence["id"])
    assert saved["expected"][0]["amount"] == "501.00"
    assert saved["actual"][0]["amount"] == "500.00"
    assert (
        "SELECT" in saved["sql"]
        and saved["parameters"]["order_id"] == result["context"]["order_id"]
    )


def test_failed_browser_expectation_captures_real_png():
    def change(body):
        body["definition"]["steps"] = body["definition"]["steps"][:1]
        body["definition"]["steps"][0]["expected"] = {
            "http_status": 409,
            "message": "Deliberately incorrect expectation",
        }

    result = execute(clone_case("UAT-001", change))
    assert result["status"] == "FAILED"
    assert result["steps"][0]["actual"] == {"http_status": 201}
    screenshot = next(e for e in result["evidence"] if e["kind"] == "SCREENSHOT")
    data = request("/evidence/" + screenshot["id"])
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(data) > 1000
    assert screenshot["sha256"]
