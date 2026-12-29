"""Requirements, versioned allowlisted cases, queued execution and immutable evidence."""

import hashlib
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from traceledger.dashboard import Page, PageSize, escaped_search, response
from traceledger.uat_models import DefinitionError, Plan
from traceledger.uat_o2c import FORMS, TEMPLATES, validate
from traceledger.uat_store import encode, evidence_root, query, records


def local_write(request: Request):
    if request.method not in ("GET", "HEAD"):
        if request.headers.get("origin") and request.headers["origin"] != str(
            request.base_url
        ).rstrip("/"):
            raise HTTPException(403, "Use this workspace to change UAT definitions")
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "Send a JSON request")


router = APIRouter(prefix="/api/v1/uat", dependencies=[Depends(local_write)])
Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,59}$")]


class Requirement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Code
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    acceptance_criteria: str = Field(min_length=1, max_length=4000)


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Code
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    requirement_ids: list[Code] = Field(min_length=1, max_length=20)
    definition: Plan


class Execution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: Code
    idempotency_key: uuid.UUID


def require(c, table, id_):
    found = records(c, f"SELECT * FROM assurance.{table} WHERE id=:id", {"id": id_})
    if not found:
        raise HTTPException(404, "UAT record not found")
    return found[0]


@router.get("/status")
def status(request: Request):
    with request.app.state.engine.connect() as c:
        seen = query(c, "SELECT max(last_seen_at) FROM assurance.uat_worker").scalar_one_or_none()
    return response(
        {
            "worker": "online"
            if seen and (datetime.now(UTC) - seen).total_seconds() < 20
            else "unavailable",
            "last_seen_at": seen,
            "engine_version": "uat-v1",
        }
    )


@router.get("/catalog")
def catalog():
    return response(
        {
            "browser_actions": {
                **{k: list(v) for k, v in FORMS.items()},
                **{k: ["order_id"] for k in ("approve", "fulfill", "invoice")},
            },
            "sql_assertions": TEMPLATES,
        }
    )


@router.post("/requirements", status_code=201)
def add_requirement(request: Request, body: Requirement):
    with request.app.state.engine.begin() as c:
        if query(
            c, "SELECT 1 FROM assurance.uat_requirement WHERE id=:id", {"id": body.id}
        ).first():
            raise DefinitionError("Requirement identifier already exists")
        query(
            c,
            """INSERT INTO assurance.uat_requirement(id,title,description,acceptance_criteria)
            VALUES (:id,:title,:description,:acceptance_criteria)""",
            body.model_dump(),
        )
        return response(require(c, "uat_requirement", body.id), 201)


@router.put("/requirements/{id_}")
def edit_requirement(request: Request, id_: str, body: Requirement):
    if id_ != body.id:
        raise DefinitionError("Requirement identifier cannot change")
    with request.app.state.engine.begin() as c:
        require(c, "uat_requirement", id_)
        query(
            c,
            """UPDATE assurance.uat_requirement SET title=:title,description=:description,
            acceptance_criteria=:acceptance_criteria,updated_at=clock_timestamp()
            WHERE id=:id""",
            body.model_dump(),
        )
        return response(require(c, "uat_requirement", id_))


def save_case(c, body, editing):
    validate(body.definition)
    existing = records(
        c, "SELECT * FROM assurance.uat_case WHERE id=:id FOR UPDATE", {"id": body.id}
    )
    if editing and not existing:
        raise HTTPException(404, "Test case not found")
    if not editing and existing:
        raise DefinitionError("Test case identifier already exists")
    for id_ in body.requirement_ids:
        require(c, "uat_requirement", id_)
    revision = existing[0]["current_revision"] + 1 if existing else 1
    params = {
        **body.model_dump(),
        "revision": revision,
        "definition": encode(body.definition.model_dump()),
    }
    query(
        c,
        """INSERT INTO assurance.uat_case(id,title,description,current_revision)
        VALUES (:id,:title,:description,:revision) ON CONFLICT(id) DO UPDATE SET
        title=EXCLUDED.title,description=EXCLUDED.description,current_revision=EXCLUDED.current_revision,
        updated_at=clock_timestamp()""",
        params,
    )
    query(
        c,
        """INSERT INTO assurance.uat_case_version(case_id,revision,definition)
        VALUES (:id,:revision,CAST(:definition AS jsonb))""",
        params,
    )
    query(c, "DELETE FROM assurance.uat_case_requirement WHERE case_id=:id", {"id": body.id})
    for id_ in sorted(set(body.requirement_ids)):
        query(
            c,
            """INSERT INTO assurance.uat_case_requirement(case_id,requirement_id)
            VALUES (:case,:requirement)""",
            {"case": body.id, "requirement": id_},
        )
    return {"id": body.id, "revision": revision}


@router.post("/cases", status_code=201)
def add_case(request: Request, body: Case):
    with request.app.state.engine.begin() as c:
        return response(save_case(c, body, False), 201)


@router.put("/cases/{id_}")
def edit_case(request: Request, id_: str, body: Case):
    if id_ != body.id:
        raise DefinitionError("Test case identifier cannot change")
    with request.app.state.engine.begin() as c:
        return response(save_case(c, body, True))


@router.get("/cases/{id_}")
def case_detail(request: Request, id_: str):
    with request.app.state.engine.connect() as c:
        item = require(c, "uat_case", id_)
        item["definition"] = query(
            c,
            """SELECT definition FROM assurance.uat_case_version
            WHERE case_id=:id AND revision=:revision""",
            {"id": id_, "revision": item["current_revision"]},
        ).scalar_one()
        item["requirement_ids"] = [
            r["requirement_id"]
            for r in records(
                c,
                (
                    "SELECT requirement_id FROM assurance.uat_case_requirement WHERE "
                    "case_id=:id ORDER BY requirement_id"
                ),
                {"id": id_},
            )
        ]
    return response(item)


def queue_run(c, case_id, idempotency_key):
    # Serialize a retried client request before creating any run or step records.
    query(
        c,
        "SELECT pg_advisory_xact_lock(hashtextextended(:key,57))",
        {"key": str(idempotency_key)},
    )
    existing = records(
        c,
        "SELECT * FROM assurance.uat_run WHERE idempotency_key=:key",
        {"key": idempotency_key},
    )
    if existing:
        if existing[0]["case_id"] != case_id:
            raise DefinitionError("Execution key belongs to another test case")
        return {"id": existing[0]["id"], "status": existing[0]["status"]}
    locked = records(c, "SELECT * FROM assurance.uat_case WHERE id=:id FOR SHARE", {"id": case_id})
    if not locked:
        raise HTTPException(404, "Test case not found")
    case = locked[0]
    definition = query(
        c,
        """SELECT definition FROM assurance.uat_case_version
        WHERE case_id=:id AND revision=:revision""",
        {"id": case_id, "revision": case["current_revision"]},
    ).scalar_one()
    validate(Plan.model_validate(definition))
    requirements = records(
        c,
        """SELECT r.* FROM assurance.uat_requirement r
        JOIN assurance.uat_case_requirement l ON l.requirement_id=r.id
        WHERE l.case_id=:id ORDER BY r.id""",
        {"id": case_id},
    )
    id_ = uuid.uuid4()
    query(
        c,
        """INSERT INTO assurance.uat_run
        (id,idempotency_key,case_id,revision,definition,requirement_snapshot)
        VALUES (:id,:key,:case,:revision,CAST(:definition AS jsonb),CAST(:requirements
        AS jsonb))""",
        {
            "id": id_,
            "key": idempotency_key,
            "case": case_id,
            "revision": case["current_revision"],
            "definition": encode(definition),
            "requirements": encode(requirements),
        },
    )
    for ordinal, step in enumerate(definition["steps"], 1):
        query(
            c,
            """INSERT INTO assurance.uat_step_result(run_id,ordinal,title,kind,action,expected)
            VALUES (:id,:ordinal,:title,:kind,:action,CAST(:expected AS jsonb))""",
            {**step, "id": id_, "ordinal": ordinal, "expected": encode(step["expected"])},
        )
    return {"id": id_, "status": "QUEUED"}


@router.post("/runs", status_code=202)
def enqueue(request: Request, body: Execution):
    with request.app.state.engine.begin() as c:
        return response(queue_run(c, body.case_id, body.idempotency_key), 202)


@router.get("/runs/{id_}")
def run_detail(request: Request, id_: uuid.UUID):
    with request.app.state.engine.connect() as c:
        item = require(c, "uat_run", id_)
        item.pop("lease_token", None)
        item.pop("lease_expires_at", None)
        item["steps"] = records(
            c,
            "SELECT * FROM assurance.uat_step_result WHERE run_id=:id ORDER BY ordinal",
            {"id": id_},
        )
        item["evidence"] = records(
            c,
            """SELECT id,run_id,ordinal,kind,payload,sha256,created_at
            FROM assurance.uat_evidence WHERE run_id=:id ORDER BY ordinal,kind""",
            {"id": id_},
        )
        item["investigation"] = records(
            c, "SELECT id,status FROM assurance.investigation WHERE source_run_id=:id", {"id": id_}
        )
        if item["started_at"] and not item["finished_at"]:
            item["elapsed_ms"] = (datetime.now(UTC) - item["started_at"]).total_seconds() * 1000
        else:
            item["elapsed_ms"] = item["duration_ms"]
    return response(item)


@router.get("/evidence/{id_}")
def evidence(request: Request, id_: uuid.UUID):
    with request.app.state.engine.connect() as c:
        item = require(c, "uat_evidence", id_)
    if item["kind"] == "SQL":
        return response(item["payload"])
    path = (evidence_root() / item["storage_name"]).resolve()
    if not path.is_relative_to(evidence_root()) or not path.is_file():
        raise HTTPException(404, "Screenshot is unavailable")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise HTTPException(409, "Screenshot fingerprint does not match the saved evidence")
    return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/{resource}")
def listing(
    request: Request,
    resource: str,
    page: Page = 1,
    page_size: PageSize = 25,
    q: Annotated[str, Query(max_length=100)] = "",
    status: str = "",
):
    tables = {
        "requirements": ("uat_requirement", "id||title"),
        "cases": ("uat_case", "id||title"),
        "runs": ("uat_run", "id::text||case_id"),
    }
    if resource not in tables:
        raise HTTPException(404, "Unknown UAT resource")
    table, search = tables[resource]
    where = f"({search}) ILIKE :q" + (
        " AND (:status='' OR status=:status)" if resource == "runs" else ""
    )
    p = {
        "q": escaped_search(q),
        "status": status,
        "size": page_size,
        "offset": (page - 1) * page_size,
    }
    columns = (
        "id,case_id,revision,status,duration_ms,failure_message,created_at,started_at,finished_at"
        if resource == "runs"
        else "*"
    )
    with request.app.state.engine.connect() as c:
        total = query(c, f"SELECT count(*) FROM assurance.{table} WHERE {where}", p).scalar_one()
        items = records(
            c,
            f"SELECT {columns} FROM assurance.{table} WHERE {where} "
            "ORDER BY created_at DESC,id LIMIT :size OFFSET :offset",
            p,
        )
    return response({"items": items, "total": total, "page": page, "page_size": page_size})
