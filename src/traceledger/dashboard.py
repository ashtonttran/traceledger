"""Read-side dataset API, bounded source uploads, mapping preview and confirmation."""

import os
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from traceledger.import_jobs import data_dir
from traceledger.provenance import canonical_json, digest, file_digest
from traceledger.source_files import preview_file

router = APIRouter(prefix="/api/v1")
SCHEMA_REVISION = "0008"
Page = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
JOB_COLUMNS = """id,filename,origin,row_limit,uploaded_bytes,status,stage,processed_rows,
    total_rows,accepted_rows,quarantined_rows,snapshot_id,reused_snapshot,error_message,
    attempts,created_at,started_at,finished_at,updated_at,column_mapping,file_sha256,confirmed_at"""


def response(value, status=200):
    # Money and bigint quantities stay exact on the wire; never encode Decimal as float.
    return JSONResponse(jsonable_encoder(value, custom_encoder={Decimal: str}), status_code=status)


def escaped_search(value: str) -> str:
    return "%" + value.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


def require_snapshot(connection, snapshot_id: str):
    result = (
        connection.execute(
            text("SELECT * FROM dataset_snapshot WHERE id=:id AND sealed"), {"id": snapshot_id}
        )
        .mappings()
        .first()
    )
    if result is None:
        raise HTTPException(404, "Dataset not found")
    return dict(result)


@router.get("/system")
def system(request: Request):
    started = time.perf_counter()
    state = {
        "api": "online",
        "database": "unavailable",
        "schema_revision": None,
        "expected_schema_revision": SCHEMA_REVISION,
        "worker": "unknown",
        "worker_last_seen": None,
        "financial_worker": "unknown",
        "financial_worker_last_seen": None,
        "database_latency_ms": None,
        "checked_at": datetime.now(UTC).isoformat(),
    }
    try:
        with request.app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            state["database_latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
            state["schema_revision"] = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
            state["database"] = "online"
            if state["schema_revision"] == SCHEMA_REVISION:
                seen = connection.execute(text("SELECT max(last_seen_at) FROM ingestion_worker"))
                last_seen = seen.scalar_one_or_none()
                state["worker_last_seen"] = last_seen
                state["worker"] = (
                    "online"
                    if last_seen and (datetime.now(UTC) - last_seen).total_seconds() < 20
                    else "unavailable"
                )
                seen = connection.execute(
                    text("SELECT max(last_seen_at) FROM integration.worker")
                ).scalar_one_or_none()
                state["financial_worker_last_seen"] = seen
                state["financial_worker"] = (
                    "online"
                    if seen and (datetime.now(UTC) - seen).total_seconds() < 20
                    else "unavailable"
                )
    except SQLAlchemyError:
        return response(state, 503)
    return response(state, 200 if state["schema_revision"] == SCHEMA_REVISION else 503)


@router.get("/datasets")
def datasets(
    request: Request,
    page: Page = 1,
    page_size: PageSize = 25,
    q: Annotated[str, Query(max_length=100)] = "",
):
    with request.app.state.engine.connect() as connection:
        params = {"q": escaped_search(q), "size": page_size, "offset": (page - 1) * page_size}
        where = "sealed AND (input_filename ILIKE :q OR origin ILIKE :q OR id ILIKE :q)"
        total = connection.execute(
            text(f"SELECT count(*) FROM dataset_snapshot WHERE {where}"), params
        ).scalar_one()
        rows = (
            connection.execute(
                text(f"""
            SELECT id,input_filename,origin,source_count,accepted_count,quarantined_count,
                excluded_count,created_at,rules_version,
                (manifest->>'accepted_unique_invoices')::bigint AS accepted_unique_invoices
            FROM dataset_snapshot WHERE {where} ORDER BY created_at DESC,id
            LIMIT :size OFFSET :offset
        """),
                params,
            )
            .mappings()
            .all()
        )
    return response(
        {"items": [dict(row) for row in rows], "total": total, "page": page, "page_size": page_size}
    )


@router.get("/datasets/{snapshot_id}")
def dataset(request: Request, snapshot_id: str):
    with request.app.state.engine.connect() as connection:
        item = require_snapshot(connection, snapshot_id)
        totals = (
            connection.execute(
                text("""
            SELECT COALESCE(sum(amount_gbp),0) amount_gbp,
                count(*) FILTER (WHERE customer_status='UNKNOWN') unknown_customer_lines
            FROM normalized_line WHERE snapshot_id=:id
        """),
                {"id": snapshot_id},
            )
            .mappings()
            .one()
        )
    item.update(dict(totals))
    item["accepted_unique_invoices"] = item["manifest"]["accepted_unique_invoices"]
    item["manifest_verified"] = digest(item["manifest"]) == item["manifest_sha256"]
    return response(item)


@router.get("/datasets/{snapshot_id}/validation")
def validation(request: Request, snapshot_id: str):
    with request.app.state.engine.connect() as connection:
        item = require_snapshot(connection, snapshot_id)
        reasons = (
            connection.execute(
                text("""
            SELECT reason,count(*) count FROM quarantine_record
            CROSS JOIN LATERAL jsonb_array_elements_text(reasons) reason
            WHERE snapshot_id=:id GROUP BY reason ORDER BY count(*) DESC,reason
        """),
                {"id": snapshot_id},
            )
            .mappings()
            .all()
        )
    return response(
        {
            "source_count": item["source_count"],
            "accepted_count": item["accepted_count"],
            "quarantined_count": item["quarantined_count"],
            "excluded_count": item["excluded_count"],
            "profile": item["profile"],
            "reasons": [dict(row) for row in reasons],
            "counts_balance": item["source_count"]
            == item["accepted_count"] + item["quarantined_count"] + item["excluded_count"],
        }
    )


@router.get("/datasets/{snapshot_id}/transactions")
def transactions(
    request: Request,
    snapshot_id: str,
    page: Page = 1,
    page_size: PageSize = 25,
    q: Annotated[str, Query(max_length=100)] = "",
    disposition: Literal["ALL", "ACCEPTED", "QUARANTINED", "EXCLUDED"] = "ALL",
    reason: Annotated[str, Query(max_length=100)] = "",
):
    where = """r.snapshot_id=:id AND (:status='ALL' OR r.disposition=:status)
        AND (:reason='' OR jsonb_exists(qr.reasons,:reason))
        AND (r.id ILIKE :q OR r.canonical_values->'Invoice'->>'value' ILIKE :q
             OR r.canonical_values->'StockCode'->>'value' ILIKE :q
             OR r.canonical_values->'Description'->>'value' ILIKE :q
             OR r.canonical_values->'Customer ID'->>'value' ILIKE :q
             OR r.canonical_values->'Country'->>'value' ILIKE :q)"""
    joins = """FROM source_row_canonical r
        LEFT JOIN normalized_line l ON (l.snapshot_id,l.source_row_id)=(r.snapshot_id,r.id)
        LEFT JOIN quarantine_record qr ON (qr.snapshot_id,qr.source_row_id)=(r.snapshot_id,r.id)"""
    with request.app.state.engine.connect() as connection:
        require_snapshot(connection, snapshot_id)
        params = {
            "id": snapshot_id,
            "q": escaped_search(q),
            "status": disposition,
            "reason": reason,
            "size": page_size,
            "offset": (page - 1) * page_size,
        }
        total = connection.execute(
            text(f"SELECT count(*) {joins} WHERE {where}"), params
        ).scalar_one()
        rows = (
            connection.execute(
                text(f"""
            SELECT r.id,r.sheet_name,r.row_ordinal,r.selection_ordinal,r.disposition,r.flags,
                r.canonical_values->'Invoice'->>'value' invoice_number,
                r.canonical_values->'StockCode'->>'value' stock_code,
                r.canonical_values->'Description'->>'value' description,
                r.canonical_values->'Quantity'->>'value' quantity,
                r.canonical_values->'Price'->>'value' source_price,
                r.canonical_values->'InvoiceDate'->>'value' invoice_at,
                r.canonical_values->'Customer ID'->>'value' customer_id,
                r.canonical_values->'Country'->>'value' country,
                l.amount_gbp,COALESCE(qr.reasons,'[]'::jsonb) reasons
            {joins} WHERE {where} ORDER BY r.selection_ordinal LIMIT :size OFFSET :offset
        """),
                params,
            )
            .mappings()
            .all()
        )
    return response(
        {"items": [dict(row) for row in rows], "total": total, "page": page, "page_size": page_size}
    )


@router.get("/datasets/{snapshot_id}/rows/{row_id}")
def row_detail(request: Request, snapshot_id: str, row_id: str):
    with request.app.state.engine.connect() as connection:
        require_snapshot(connection, snapshot_id)
        row = (
            connection.execute(
                text("""
            SELECT r.*,l.amount_gbp,l.unit_price,l.customer_status,
                COALESCE(q.reasons,'[]'::jsonb) reasons
            FROM source_row r LEFT JOIN normalized_line l
                ON (r.snapshot_id,r.id)=(l.snapshot_id,l.source_row_id)
            LEFT JOIN quarantine_record q ON (r.snapshot_id,r.id)=(q.snapshot_id,q.source_row_id)
            WHERE r.snapshot_id=:sid AND r.id=:rid
        """),
                {"sid": snapshot_id, "rid": row_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise HTTPException(404, "Source row not found in this dataset")
    detail = dict(row)
    # Keep numeric source values exact in JavaScript without losing their original type label.
    for cell in detail["raw_values"].values():
        if cell["type"] in {"int", "float"}:
            cell["value"] = str(cell["value"])
    return response(detail)


@router.get("/datasets/{snapshot_id}/manifest")
def manifest_download(request: Request, snapshot_id: str):
    with request.app.state.engine.connect() as connection:
        item = require_snapshot(connection, snapshot_id)
    if digest(item["manifest"]) != item["manifest_sha256"]:
        raise HTTPException(409, "The stored manifest does not match its trusted fingerprint")
    return Response(
        canonical_json(item["manifest"]),
        media_type="application/json",
        headers={
            "Content-Disposition": (
                f'attachment; filename="traceledger-{snapshot_id[:8]}-manifest.json"'
            )
        },
    )


@router.get("/imports")
def imports(request: Request, page: Page = 1, page_size: PageSize = 10):
    with request.app.state.engine.connect() as connection:
        total = connection.execute(text("SELECT count(*) FROM dataset_import")).scalar_one()
        rows = (
            connection.execute(
                text(f"""
            SELECT {JOB_COLUMNS} FROM dataset_import ORDER BY created_at DESC,id
            LIMIT :size OFFSET :offset
        """),
                {"size": page_size, "offset": (page - 1) * page_size},
            )
            .mappings()
            .all()
        )
    return response(
        {"items": [dict(row) for row in rows], "total": total, "page": page, "page_size": page_size}
    )


@router.get("/imports/{job_id}")
def import_detail(request: Request, job_id: uuid.UUID):
    with request.app.state.engine.connect() as connection:
        row = (
            connection.execute(
                text(f"SELECT {JOB_COLUMNS} FROM dataset_import WHERE id=:id"), {"id": job_id}
            )
            .mappings()
            .first()
        )
        if row is None:
            raise HTTPException(404, "Import not found")
    return response(dict(row))


def validate_workbook_container(path):
    try:
        with ZipFile(path) as book:
            files = book.infolist()
            if {"xl/workbook.xml", "[Content_Types].xml"} - set(book.namelist()):
                raise ValueError
            if len(files) > 2000 or sum(f.file_size for f in files) > 1_073_741_824:
                raise HTTPException(413, "Workbook expands beyond the supported size")
            if any(f.flag_bits & 1 for f in files):
                raise ValueError
    except (BadZipFile, ValueError):
        raise HTTPException(400, "Upload a valid, unencrypted .xlsx workbook") from None


@router.post("/imports", status_code=202)
async def upload(
    request: Request,
    filename: Annotated[str, Query(min_length=1, max_length=180)],
    origin: Literal["PUBLIC", "SYNTHETIC"],
    limit: Annotated[int | None, Query(gt=0, le=2_000_000)] = None,
):
    # Non-simple content type + same-origin enforcement protects local browser writes.
    if request.headers.get("origin") and request.headers["origin"] != str(request.base_url).rstrip(
        "/"
    ):
        raise HTTPException(403, "Import requests must come from this workspace")
    if request.headers.get("content-type", "").split(";")[0] not in {
        "application/octet-stream",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "text/csv",
    }:
        raise HTTPException(415, "Send a .csv or .xlsx file as binary data")
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    extension = ".csv" if filename.lower().endswith(".csv") else ".xlsx"
    if (
        not filename.lower().endswith((".csv", ".xlsx"))
        or len(filename) <= len(extension)
        or "\x00" in filename
    ):
        raise HTTPException(400, "Choose a .csv or .xlsx file")
    maximum = int(os.getenv("TRACELEDGER_MAX_UPLOAD_BYTES", str(80 * 1024 * 1024)))
    if int(request.headers.get("content-length", "0")) > maximum:
        raise HTTPException(413, "Workbook exceeds the upload size limit")
    upload_dir = data_dir() / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    job_id = uuid.uuid4()
    path = upload_dir / f"{job_id.hex}{extension}"
    saved = False
    size = 0
    try:
        with path.open("xb") as stream:
            async for chunk in request.stream():
                size += len(chunk)
                if size > maximum:
                    raise HTTPException(413, "Workbook exceeds the upload size limit")
                stream.write(chunk)
        if extension == ".xlsx":
            validate_workbook_container(path)
        try:
            preview = await run_in_threadpool(preview_file, path)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        sha = await run_in_threadpool(file_digest, path)
        with request.app.state.engine.begin() as connection:
            row = (
                connection.execute(
                    text(f"""
                INSERT INTO dataset_import(id,filename,storage_name,origin,row_limit,uploaded_bytes,
                    status,stage,file_sha256)
                VALUES (:id,:filename,:storage,:origin,:limit,:size,
                    'AWAITING_CONFIRMATION','awaiting_confirmation',:sha) RETURNING {JOB_COLUMNS}
            """),
                    {
                        "id": job_id,
                        "filename": filename,
                        "storage": path.name,
                        "origin": origin,
                        "limit": limit,
                        "size": size,
                        "sha": sha,
                    },
                )
                .mappings()
                .one()
            )
        saved = True
        return response({**dict(row), "preview": preview}, 202)
    finally:
        if not saved:
            path.unlink(missing_ok=True)


class ImportMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    column_mapping: dict[
        Annotated[str, Field(max_length=200)],
        Annotated[
            dict[
                Annotated[str, Field(max_length=200)], Annotated[str, Field(max_length=200)] | None
            ],
            Field(max_length=8),
        ],
    ] = Field(max_length=32)


class ImportConfirmation(ImportMapping):
    mapping_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def workspace_write(request):
    if request.headers.get("origin") and request.headers["origin"] != str(request.base_url).rstrip(
        "/"
    ):
        raise HTTPException(403, "Import requests must come from this workspace")


def draft_row(connection, job_id):
    row = (
        connection.execute(text("SELECT * FROM dataset_import WHERE id=:id"), {"id": job_id})
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(404, "Import not found")
    return row


def import_preview(row, mapping=None):
    path = data_dir() / "uploads" / row["storage_name"]
    try:
        if file_digest(path) != row["file_sha256"]:
            raise HTTPException(409, "Uploaded file fingerprint changed; upload the original again")
        return preview_file(path, mapping)
    except OSError:
        raise HTTPException(409, "Uploaded file is unavailable; upload it again") from None
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.get("/imports/{job_id}/preview")
def preview_import(request: Request, job_id: uuid.UUID):
    with request.app.state.engine.connect() as connection:
        row = draft_row(connection, job_id)
        return response(import_preview(row, row["column_mapping"]))


@router.post("/imports/{job_id}/preview")
def map_import(request: Request, job_id: uuid.UUID, body: ImportMapping):
    workspace_write(request)
    with request.app.state.engine.connect() as connection:
        row = draft_row(connection, job_id)
        return response(import_preview(row, body.column_mapping))


@router.post("/imports/{job_id}/confirm", status_code=202)
def confirm_import(request: Request, job_id: uuid.UUID, body: ImportConfirmation):
    workspace_write(request)
    with request.app.state.engine.begin() as connection:
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:id,61))"), {"id": str(job_id)}
        )
        row = draft_row(connection, job_id)
        if row["status"] != "AWAITING_CONFIRMATION":
            if (
                row["column_mapping"] == body.column_mapping
                and digest(body.column_mapping) == body.mapping_digest
            ):
                return import_detail(request, job_id)
            raise HTTPException(
                409, "This import is already confirmed; upload again to use another mapping"
            )
        preview = import_preview(row, body.column_mapping)
        if preview["mapping_errors"]:
            raise HTTPException(422, "; ".join(preview["mapping_errors"]))
        if preview["mapping_digest"] != body.mapping_digest:
            raise HTTPException(409, "Mapping changed; refresh the preview before confirming")
        result = (
            connection.execute(
                text(f"""
            UPDATE dataset_import SET column_mapping=CAST(:mapping AS jsonb),status='QUEUED',
                stage='queued',confirmed_at=now(),updated_at=now()
            WHERE id=:id RETURNING {JOB_COLUMNS}
        """),
                {"id": job_id, "mapping": canonical_json(preview["column_mapping"])},
            )
            .mappings()
            .one()
        )
        return response(dict(result), 202)
