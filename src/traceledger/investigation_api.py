"""Small investigation/defect workflow; no financial mutation or arbitrary query interface."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from traceledger.dashboard import Page, PageSize, escaped_search, response
from traceledger.investigation import history
from traceledger.uat_api import local_write, queue_run, require
from traceledger.uat_store import query, records

router = APIRouter(prefix="/api/v1/assurance", dependencies=[Depends(local_write)])


class Reconcile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: uuid.UUID
    anchor: str = Field(min_length=1, max_length=64)
    snapshot_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=1, max_length=1000)


class Retest(Note):
    idempotency_key: uuid.UUID


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    category: Literal[
        "DATA_INTEGRITY",
        "SYSTEMS_INTEGRATION",
        "ACCESS_AUTHORIZATION",
        "BUSINESS_LOGIC",
        "PROCESSING_RELIABILITY",
    ]


@router.post("/runs/{run_id}/investigate", status_code=202)
def investigate_run(request: Request, run_id: uuid.UUID):
    with request.app.state.engine.begin() as c:
        run = require(c, "uat_run", run_id)
        if run["status"] not in {"PASSED", "FAILED", "ERROR"}:
            raise HTTPException(409, "Wait until the execution has finished")
        query(
            c,
            """INSERT INTO assurance.investigation(id,source_run_id)
            VALUES(:id,:run) ON CONFLICT(source_run_id) DO NOTHING""",
            {"id": uuid.uuid4(), "run": run_id},
        )
        return response(
            records(
                c,
                "SELECT id,status FROM assurance.investigation WHERE source_run_id=:id",
                {"id": run_id},
            )[0],
            202,
        )


@router.post("/investigations", status_code=202)
def reconcile(request: Request, body: Reconcile):
    with request.app.state.engine.begin() as c:
        query(
            c,
            """INSERT INTO assurance.investigation(id,anchor,snapshot_id)
            VALUES(:id,:anchor,:snapshot) ON CONFLICT(id) DO NOTHING""",
            {"id": body.idempotency_key, "anchor": body.anchor, "snapshot": body.snapshot_id},
        )
        item = require(c, "investigation", body.idempotency_key)
        if (
            item["anchor"] != body.anchor
            or item["snapshot_id"] != body.snapshot_id
            or item["source_run_id"]
        ):
            raise HTTPException(409, "Request key belongs to another investigation")
        return response({"id": item["id"], "status": item["status"]}, 202)


@router.get("/investigations/{id_}")
def investigation_detail(request: Request, id_: uuid.UUID):
    with request.app.state.engine.connect() as c:
        item = require(c, "investigation", id_)
        item.pop("lease_token", None)
        item.pop("lease_expires_at", None)
        item["findings"] = records(
            c,
            """SELECT DISTINCT f.* FROM assurance.finding f
            JOIN assurance.finding_occurrence o ON o.finding_id=f.id WHERE o.investigation_id=:id
            ORDER BY f.created_at,f.id LIMIT 100""",
            {"id": id_},
        )
    return response(item)


@router.get("/findings")
def findings(
    request: Request,
    page: Page = 1,
    page_size: PageSize = 25,
    q: str = "",
    status: Literal["", "OPEN", "READY_FOR_RETEST", "RESOLVED"] = "",
):
    p = {
        "q": escaped_search(q[:100]),
        "status": status,
        "size": page_size,
        "offset": (page - 1) * page_size,
    }
    where = "(id::text||title||COALESCE(case_id,'')) ILIKE :q AND (:status='' OR status=:status)"
    with request.app.state.engine.connect() as c:
        total = query(c, f"SELECT count(*) FROM assurance.finding WHERE {where}", p).scalar_one()
        items = records(
            c,
            f"SELECT * FROM assurance.finding WHERE {where} "
            "ORDER BY created_at DESC,id LIMIT :size OFFSET :offset",
            p,
        )
    return response({"items": items, "total": total, "page": page, "page_size": page_size})


@router.get("/findings/{id_}")
def finding_detail(request: Request, id_: uuid.UUID):
    with request.app.state.engine.connect() as c:
        item = require(c, "finding", id_)
        item["history"] = records(
            c,
            "SELECT * FROM assurance.finding_history WHERE finding_id=:id ORDER BY "
            "created_at,id LIMIT 100",
            {"id": id_},
        )
        item["retests"] = records(
            c,
            """SELECT t.*,r.status execution_status,i.id observation_id,
            i.status investigation_status,i.report->>'outcome' outcome
            FROM assurance.finding_retest t LEFT JOIN assurance.uat_run r ON r.id=t.run_id
                        LEFT JOIN assurance.investigation i ON (i.id=t.investigation_id OR
            i.source_run_id=t.run_id)
            WHERE t.finding_id=:id ORDER BY t.created_at,t.id LIMIT 100""",
            {"id": id_},
        )
        item["occurrences"] = records(
            c,
            "SELECT * FROM assurance.finding_occurrence WHERE finding_id=:id ORDER BY "
            "created_at,investigation_id LIMIT 100",
            {"id": id_},
        )
        item["history_limit"] = 100
    return response(item)


@router.post("/findings/{id_}/ready")
def ready(request: Request, id_: uuid.UUID, body: Note):
    with request.app.state.engine.begin() as c:
        item = records(c, "SELECT * FROM assurance.finding WHERE id=:id FOR UPDATE", {"id": id_})
        if not item:
            raise HTTPException(404, "Finding not found")
        if item[0]["status"] == "RESOLVED":
            raise HTTPException(409, "Finding is already resolved")
        if item[0]["status"] == "OPEN":
            query(
                c,
                "UPDATE assurance.finding SET "
                "status='READY_FOR_RETEST',updated_at=clock_timestamp() WHERE id=:id",
                {"id": id_},
            )
            history(c, id_, "READY_FOR_RETEST", body.note)
        return response(require(c, "finding", id_))


def compatible(original, current):
    def shape(definition):
        return {
            "adapter": definition["adapter"],
            "fixture_policy": definition["fixture_policy"],
            "steps": [
                {k: step.get(k, {}) for k in ("kind", "action", "inputs")}
                for step in definition["steps"]
            ],
        }

    return shape(original) == shape(current)


@router.post("/findings/{id_}/retest", status_code=202)
def retest(request: Request, id_: uuid.UUID, body: Retest):
    with request.app.state.engine.begin() as c:
        found = records(c, "SELECT * FROM assurance.finding WHERE id=:id FOR UPDATE", {"id": id_})
        if not found:
            raise HTTPException(404, "Finding not found")
        finding = found[0]
        existing = records(
            c, "SELECT * FROM assurance.finding_retest WHERE id=:id", {"id": body.idempotency_key}
        )
        if existing:
            if existing[0]["finding_id"] != id_:
                raise HTTPException(409, "Retest key belongs to another finding")
            return response(existing[0], 202)
        if finding["status"] != "READY_FOR_RETEST":
            raise HTTPException(409, "Mark the finding ready for retest first")
        active = query(
            c,
            """SELECT 1 FROM assurance.finding_retest t LEFT JOIN assurance.uat_run r
            ON r.id=t.run_id
                        LEFT JOIN assurance.investigation i ON(i.id=t.investigation_id OR
            i.source_run_id=t.run_id)
                        WHERE t.finding_id=:id AND (r.status IN('QUEUED','RUNNING') OR i.status
            IN('PENDING','RUNNING')
            OR (t.run_id IS NOT NULL AND i.id IS NULL)) LIMIT 1""",
            {"id": id_},
        ).first()
        if active:
            raise HTTPException(409, "A retest is already in progress")
        run_id = investigation_id = None
        changed = False
        if finding["source_run_id"]:
            original = require(c, "uat_run", finding["source_run_id"])
            current = query(
                c,
                """SELECT v.definition FROM assurance.uat_case s JOIN assurance.uat_case_version v
                ON(v.case_id,v.revision)=(s.id,s.current_revision) WHERE s.id=:id FOR SHARE OF s""",
                {"id": original["case_id"]},
            ).scalar_one()
            requirements = {
                r["requirement_id"]
                for r in records(
                    c,
                    "SELECT requirement_id FROM assurance.uat_case_requirement WHERE case_id=:id",
                    {"id": original["case_id"]},
                )
            }
            if not compatible(original["definition"], current) or not {
                r["id"] for r in original["requirement_snapshot"]
            }.issubset(requirements):
                raise HTTPException(
                    409,
                    "Retest must retain the original actions, inputs, fixture policy, and"
                    " linked requirements",
                )
            changed = [s["expected"] for s in original["definition"]["steps"]] != [
                s["expected"] for s in current["steps"]
            ]
            run_id = queue_run(c, original["case_id"], body.idempotency_key)["id"]
        else:
            original = require(c, "investigation", finding["first_investigation_id"])
            investigation_id = uuid.uuid4()
            query(
                c,
                "INSERT INTO "
                "assurance.investigation(id,anchor,snapshot_id,migration_run_id) "
                "VALUES(:id,:anchor,:snapshot_id,:migration_run_id)",
                {**original, "id": investigation_id},
            )
        query(
            c,
            """INSERT INTO assurance.finding_retest(id,finding_id,run_id,investigation_id,
            expectations_changed,note) VALUES(:id,:finding,:run,:inv,:changed,:note)""",
            {
                "id": body.idempotency_key,
                "finding": id_,
                "run": run_id,
                "inv": investigation_id,
                "changed": changed,
                "note": body.note,
            },
        )
        history(c, id_, "READY_FOR_RETEST", "Retest queued: " + body.note)
        return response(require(c, "finding_retest", body.idempotency_key), 202)


@router.get("/risk-rules")
def policies(request: Request):
    with request.app.state.engine.connect() as c:
        return response(records(c, "SELECT * FROM assurance.risk_rule ORDER BY code"))


@router.put("/risk-rules/{code}")
def set_policy(request: Request, code: str, body: Policy):
    with request.app.state.engine.begin() as c:
        result = records(
            c,
            """UPDATE assurance.risk_rule SET severity=:severity,category=:category,
            version=version+1,updated_at=clock_timestamp() WHERE code=:code RETURNING *""",
            {**body.model_dump(), "code": code},
        )
        if not result:
            raise HTTPException(404, "Risk rule not found")
        return response(result[0])
