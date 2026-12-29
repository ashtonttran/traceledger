"""Assurance-only investigation jobs, transparent findings, and evidence-verified retests."""

import uuid

from traceledger.uat_store import encode, query, records


def uat_checks(run, steps):
    checks = []
    for step in steps:
        if step["status"] in {"BLOCKED", "PENDING", "RUNNING"}:
            continue
        actual = step.get("actual")
        denial = isinstance(actual, dict) and actual.get("http_status") in {401, 403}
        error = step["status"] == "ERROR"
        checks.append(
            {
                "key": f"UAT_STEP_{step['ordinal']}",
                "code": f"UAT_STEP_{step['ordinal']}",
                "entity": str(run["id"]),
                "stage": 5,
                "suspected_location": "UNKNOWN",
                "rule": "RELIABILITY" if error else "ACCESS" if denial else "ASSERTION",
                "status": "PASSED" if step["status"] == "PASSED" else "FAILED",
                "expected": step["expected"],
                "actual": actual,
                "observation_status": step["status"],
                "action": step["action"],
                "note": step.get("failure_message")
                or "Saved UAT expectation versus actual observation.",
            }
        )
    checks.append(
        {
            "key": "UAT_RUN",
            "code": "UAT_RUN",
            "entity": str(run["id"]),
            "stage": 5,
            "suspected_location": "UNKNOWN",
            "rule": "RELIABILITY",
            "expected": "PASSED",
            "actual": run["status"],
            "status": "PASSED"
            if run["status"] == "PASSED"
            else "FAILED"
            if run["status"] == "ERROR" and not checks
            else "INSUFFICIENT",
            "note": "Run-level execution errors are operational failures, not proof of a "
            "financial discrepancy.",
        }
    )
    # A FAILED run already has its individual failed steps; its aggregate is not another defect.
    if run["status"] == "FAILED":
        checks.pop()
    return checks


def conclude(checks):
    failures = sorted(
        (c for c in checks if c["status"] == "FAILED"), key=lambda c: (c["stage"], c["key"])
    )
    unknowns = [c["key"] for c in checks if c["status"] == "INSUFFICIENT"]
    first = failures[0] if failures else None
    return {
        "outcome": "FAILED" if failures else "INSUFFICIENT" if unknowns or not checks else "PASSED",
        "suspected_location": first["suspected_location"] if first else "UNKNOWN",
        "earliest_check": first["key"] if first else None,
        "confirmed_discrepancies": [c["key"] for c in failures],
        "insufficient_checks": unknowns,
        "explanation": "Earliest observable failed boundary in this captured scope; "
        "internal root cause is suspected, not proven."
        if first and first["stage"] < 5
        else "No financial cause can be established from the captured evidence. Review "
        "the saved expectation and any unavailable observations.",
    }


def history(c, finding_id, status, note, investigation_id=None):
    query(
        c,
        """INSERT INTO assurance.finding_history(id,finding_id,status,note,investigation_id)
        VALUES(:id,:finding,:status,:note,:investigation)""",
        {
            "id": uuid.uuid4(),
            "finding": finding_id,
            "status": status,
            "note": note,
            "investigation": investigation_id,
        },
    )


def save_findings(c, job, report, run):
    policy = {r["code"]: r for r in records(c, "SELECT * FROM assurance.risk_rule ORDER BY code")}
    for check in sorted(report["checks"], key=lambda item: item["key"]):
        if check["status"] != "FAILED":
            continue
        rule = policy[check["rule"]]
        issue = f"case:{run['case_id']}:{check['code']}" if run else f"record:{check['key']}"
        p = {
            "id": uuid.uuid4(),
            "issue": issue,
            "investigation": job["id"],
            "key": check["key"],
            "code": check["code"],
            "title": f"{check['code']}: {check['note'] or 'Expected and actual evidence differ'}"[
                :250
            ],
            "rule": rule["code"],
            "category": rule["category"],
            "severity": rule["severity"],
            "policy": encode(rule),
            "expected": encode(check["expected"]),
            "actual": encode(check["actual"]),
            "entities": encode(
                {
                    "affected_entity": check["entity"],
                    "context": run["context"]
                    if run
                    else {"anchor": job["anchor"], "snapshot_id": job["snapshot_id"]},
                }
            ),
            "location": report["suspected_location"],
            "run": run["id"] if run else None,
            "case": run["case_id"] if run else None,
            "requirements": encode(run["requirement_snapshot"] if run else []),
        }
        created = query(
            c,
            """INSERT INTO assurance.finding(id,issue_key,first_investigation_id,
            check_key,check_code,title,rule_code,category,severity,policy_snapshot,expected,actual,
            entities,suspected_location,source_run_id,case_id,requirement_snapshot)
            VALUES(:id,:issue,:investigation,:key,:code,:title,:rule,:category,:severity,
                CAST(:policy AS jsonb),CAST(:expected AS jsonb),CAST(:actual AS jsonb),
                CAST(:entities AS jsonb),:location,:run,:case,CAST(:requirements AS jsonb))
            ON CONFLICT(issue_key) WHERE status<>'RESOLVED' DO NOTHING RETURNING id""",
            p,
        ).scalar_one_or_none()
        found = (
            created
            or query(
                c,
                "SELECT id FROM assurance.finding WHERE issue_key=:issue AND "
                "status<>'RESOLVED' FOR UPDATE",
                p,
            ).scalar_one()
        )
        query(
            c,
            """INSERT INTO assurance.finding_occurrence(finding_id,investigation_id,check_key)
            VALUES(:finding,:investigation,:key) ON CONFLICT DO NOTHING""",
            {**p, "finding": found},
        )
        if created:
            history(
                c,
                found,
                "OPEN",
                "Automatically generated from recorded failed evidence.",
                job["id"],
            )


def finalize_retests(c, job, report):
    retests = records(
        c,
        """SELECT t.*,f.check_code FROM assurance.finding_retest t
        JOIN assurance.finding f ON f.id=t.finding_id WHERE
        t.investigation_id=:id OR t.run_id=:run ORDER BY t.id""",
        {"id": job["id"], "run": job["source_run_id"]},
    )
    for retest in retests:
        finding = records(
            c,
            "SELECT * FROM assurance.finding WHERE id=:id FOR UPDATE",
            {"id": retest["finding_id"]},
        )[0]
        if finding["status"] != "READY_FOR_RETEST":
            continue
        matched = [check for check in report["checks"] if check["code"] == retest["check_code"]]
        passed = (
            report["outcome"] == "PASSED"
            and bool(matched)
            and all(check["status"] == "PASSED" for check in matched)
        )
        new_status = "RESOLVED" if passed else "OPEN"
        query(
            c,
            """UPDATE assurance.finding SET status=:status,verified_investigation_id=:inv,
            updated_at=clock_timestamp() WHERE id=:id""",
            {"id": finding["id"], "status": new_status, "inv": job["id"] if passed else None},
        )
        note = (
            "Successful linked retest and complete investigation verified resolution."
            if passed
            else "Retest failed or evidence was incomplete; finding remains open."
        )
        if retest["expectations_changed"]:
            note += (
                " Expected values changed; resolution verifies the revised scenario, "
                "not a repair to the system under test."
            )
        history(c, finding["id"], new_status, note, job["id"])


def process_next(engine, reader, observer):
    token = uuid.uuid4()
    with engine.begin() as c:
        found = records(
            c,
            """SELECT * FROM assurance.investigation WHERE status='PENDING' OR
            (status='RUNNING' AND lease_expires_at<now()) ORDER BY created_at,id
            FOR UPDATE SKIP LOCKED LIMIT 1""",
        )
        if not found:
            return False
        job = found[0]
        if job["attempts"] >= 3:
            query(
                c,
                """UPDATE assurance.investigation SET status='ERROR',
                error_message='Investigation interrupted repeatedly; evidence remains unavailable',
                finished_at=clock_timestamp() WHERE id=:id""",
                job,
            )
            return True
        query(
            c,
            """UPDATE assurance.investigation SET status='RUNNING',attempts=attempts+1,
            lease_token=:token,lease_expires_at=now()+interval '120 seconds',
            started_at=clock_timestamp() WHERE id=:id""",
            {**job, "token": token},
        )
        run = records(
            c, "SELECT * FROM assurance.uat_run WHERE id=:id", {"id": job["source_run_id"]}
        )
        run = run[0] if run else None
        steps = records(
            c,
            "SELECT * FROM assurance.uat_step_result WHERE run_id=:id ORDER BY ordinal",
            {"id": job["source_run_id"]},
        )
        evidence = records(
            c,
            "SELECT id,ordinal,kind,sha256 FROM assurance.uat_evidence WHERE run_id=:id "
            "ORDER BY ordinal,kind",
            {"id": job["source_run_id"]},
        )
    checks = uat_checks(run, steps) if run else []
    scope = {**job, "context": run["context"] if run else {}}
    try:
        observed = observer(reader, scope)
        observed["checks"].append(
            {
                "key": "OBSERVATION",
                "code": "OBSERVATION",
                "entity": str(job["id"]),
                "rule": "RELIABILITY",
                "stage": 5,
                "suspected_location": "UNKNOWN",
                "status": "PASSED",
                "expected": "available",
                "actual": "available",
                "note": "Read-only observation completed.",
            }
        )
    except Exception:
        observed = {
            "trace": {},
            "sql_evidence": [],
            "checks": [
                {
                    "key": "OBSERVATION",
                    "code": "OBSERVATION",
                    "entity": job["anchor"] or str(job["source_run_id"]),
                    "rule": "RELIABILITY",
                    "stage": 5,
                    "suspected_location": "UNKNOWN",
                    "status": "FAILED",
                    "expected": "available",
                    "actual": "unavailable",
                    "note": "Read-only observation failed; no financial cause is assigned.",
                }
            ],
        }
    observed["checks"] = checks + observed["checks"]
    report = {
        **observed,
        **conclude(observed["checks"]),
        "original_evidence": evidence,
        "original_run_finished_at": run["finished_at"] if run else None,
        "timing_notice": "Original failure evidence is immutable. Transaction "
        "observations are a later consistent database snapshot, not a "
        "reconstruction of the failure instant.",
    }
    with engine.begin() as c:
        owned = query(
            c,
            "SELECT id FROM assurance.investigation WHERE id=:id AND lease_token=:token "
            "AND status='RUNNING' FOR UPDATE",
            {**job, "token": token},
        ).first()
        if not owned:
            return True
        query(
            c,
            """UPDATE assurance.investigation SET status='COMPLETE',report=CAST(:report AS jsonb),
            finished_at=clock_timestamp(),lease_expires_at=NULL WHERE id=:id""",
            {**job, "report": encode(report)},
        )
        save_findings(c, job, report, run)
        finalize_retests(c, job, report)
    return True
