"""Developer ingestion task. No source filtering before deterministic selection."""

import os
import shutil
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile

from psycopg.types.json import Jsonb
from sqlalchemy import text

from traceledger.parsing import ALIASES, HEADERS, normalize, raw_cell
from traceledger.provenance import (
    RULES_VERSION,
    SYNTHETIC_CITATION,
    TRANSFORMATION_NOTICE,
    UCI_CITATION,
    UCI_LICENSE,
    canonical_json,
    digest,
    file_digest,
    line_id,
)
from traceledger.source_files import (
    MAPPING_VERSION,
    header_names,
    mapping_errors,
    normalize_mapped,
    open_source,
)

RAW_COLUMNS = (
    "snapshot_id",
    "id",
    "sheet_name",
    "sheet_ordinal",
    "row_ordinal",
    "selection_ordinal",
    "raw_values",
    "payload_sha256",
    "disposition",
    "flags",
)
LINE_COLUMNS = (
    "snapshot_id",
    "source_row_id",
    "invoice_number",
    "stock_code",
    "description",
    "quantity",
    "unit_price",
    "amount_gbp",
    "invoice_at",
    "customer_id",
    "customer_status",
    "country",
    "currency",
)


def copy_rows(connection, table: str, columns: tuple, rows: list):
    # Identifiers are fixed module constants, never supplied by imported data.
    if rows:
        with connection.connection.driver_connection.cursor() as cursor:
            with cursor.copy(f"COPY {table} ({','.join(columns)}) FROM STDIN") as writer:
                for row in rows:
                    writer.write_row(row)


def archive_input(path: Path, archive: Path) -> tuple[Path, str]:
    sha = file_digest(path)
    archive.mkdir(parents=True, exist_ok=True)
    destination = archive / f"{sha}{path.suffix.lower()}"
    if destination.exists():
        if file_digest(destination) != sha:
            raise ValueError("Archived source digest mismatch; restore trusted source")
    else:
        # Publish a complete file atomically; concurrent readers never see partial bytes.
        with NamedTemporaryFile(dir=archive, suffix=".pending", delete=False) as temporary:
            pending = Path(temporary.name)
        try:
            with pending.open("wb") as target, path.open("rb") as source:
                shutil.copyfileobj(source, target)
            if file_digest(pending) != sha:
                raise ValueError("Source changed during archiving")
            os.link(pending, destination)
        except FileExistsError:
            if file_digest(destination) != sha:
                raise ValueError("Concurrent archive digest mismatch") from None
        finally:
            pending.unlink()
    return destination, sha


def ingest(
    engine,
    path: Path,
    *,
    origin: str,
    limit: int | None = None,
    archive: Path = Path("data/raw/archive"),
    progress: Callable[[dict], None] | None = None,
    input_filename: str | None = None,
    column_mapping: dict | None = None,
) -> dict:
    if origin not in {"PUBLIC", "SYNTHETIC"}:
        raise ValueError("Explicit origin PUBLIC or SYNTHETIC is required")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0):
        raise ValueError("Selection limit must be a positive integer, or None for full dataset")

    def report(**values):
        if progress is not None:
            progress(values)

    report(stage="checking_file")
    source, sha = archive_input(path, archive)
    selection = {
        "mode": "FULL" if limit is None else "EXACT_PREFIX",
        "limit": limit,
        "order": "workbook sheet ordinal, then physical row ordinal; header row excluded",
    }
    identity = {
        "file_sha256": sha,
        "origin": origin,
        "rules_version": RULES_VERSION,
        "selection": selection,
    }
    if column_mapping is not None:
        identity.update(
            file_format=path.suffix.lower()[1:],
            column_mapping=column_mapping,
            column_mapping_version=MAPPING_VERSION,
        )
    if path.suffix.lower() == ".csv":
        selection["order"] = (
            "CSV logical record ordinal; header excluded; quoted newlines stay within a record"
        )
    workbook_context = open_source(source)
    workbook = workbook_context.__enter__()
    try:
        if column_mapping is not None and set(column_mapping) != {
            sheet.title for sheet in workbook.worksheets
        }:
            raise ValueError("Mappings must identify every worksheet exactly once")
        total_rows = (
            limit
            if limit is not None
            else (
                None
                if path.suffix.lower() == ".csv"
                else sum(max((sheet.max_row or 1) - 1, 0) for sheet in workbook.worksheets)
            )
        )
        report(stage="reading_workbook", total_rows=total_rows)
        metadata = {prop.name: prop.value for prop in workbook.custom_doc_props}
        fixture = None
        if "TraceLedgerFixtureVersion" in metadata:
            if origin != "SYNTHETIC":
                raise ValueError("Labeled synthetic fixture cannot be imported as PUBLIC")
            fixture = {
                "version": metadata["TraceLedgerFixtureVersion"],
                "seed": int(metadata["TraceLedgerFixtureSeed"]),
            }
        identity["synthetic_fixture"] = fixture
        snapshot_id = digest(identity)
        with engine.begin() as connection:
            # Serialize identical requests; advisory-key collision only reduces concurrency.
            connection.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": int(snapshot_id[:15], 16)}
            )
            existing = connection.execute(
                text("SELECT manifest FROM dataset_snapshot WHERE id=:id AND sealed"),
                {"id": snapshot_id},
            ).scalar_one_or_none()
            if existing is not None:
                report(
                    stage="reusing_snapshot",
                    processed_rows=existing["source_count"],
                    total_rows=existing["source_count"],
                    accepted_rows=existing["accepted_count"],
                    quarantined_rows=existing["quarantined_count"],
                    reused_snapshot=True,
                )
                return existing
            citation = UCI_CITATION if origin == "PUBLIC" else SYNTHETIC_CITATION
            license_name = UCI_LICENSE if origin == "PUBLIC" else "CC0-1.0 (synthetic fixture)"
            if origin == "PUBLIC" and column_mapping is not None:
                citation = (
                    "User-declared public dataset; publisher and source license "
                    "not independently verified"
                )
                license_name = (
                    "Not supplied; verify the original source license before redistribution"
                )
            # Temporary counters remain invisible outside this transaction; sealing validates them.
            connection.execute(
                text("""
                INSERT INTO dataset_snapshot
                (id,file_sha256,input_filename,origin,citation,license,rules_version,selection,
                 source_count,accepted_count,quarantined_count,excluded_count,profile,manifest,
                 manifest_sha256)
                VALUES (:id,:sha,:filename,:origin,:citation,:license,:rules,
                        CAST(:selection AS jsonb),
                        1,1,0,0,'{}','{}',:placeholder)
            """),
                {
                    "id": snapshot_id,
                    "sha": sha,
                    "filename": input_filename or path.name,
                    "origin": origin,
                    "citation": citation,
                    "license": license_name,
                    "rules": RULES_VERSION,
                    "selection": canonical_json(selection),
                    "placeholder": "0" * 64,
                },
            )
            raw_rows, lines, quarantines = [], [], []
            count = accepted = quarantined = 0
            profile = Counter()
            selected_sheets = []

            def flush():
                copy_rows(connection, "source_row", RAW_COLUMNS, raw_rows)
                copy_rows(connection, "normalized_line", LINE_COLUMNS, lines)
                copy_rows(
                    connection,
                    "quarantine_record",
                    ("snapshot_id", "source_row_id", "reasons"),
                    quarantines,
                )
                raw_rows.clear()
                lines.clear()
                quarantines.clear()
                report(
                    stage="loading_rows",
                    processed_rows=count,
                    accepted_rows=accepted,
                    quarantined_rows=quarantined,
                )

            for sheet_index, sheet in enumerate(workbook.worksheets, start=1):
                if limit is not None and count == limit:
                    break
                rows = sheet.iter_rows(values_only=True)
                header = next(rows, None)
                if header is None:
                    raise ValueError(f"Missing header in sheet {sheet.title}")
                if column_mapping is None:
                    names = [ALIASES.get(str(v).strip(), str(v).strip()) for v in header]
                    if len(set(names)) != len(names) or set(names) != set(HEADERS):
                        raise ValueError(f"Unexpected or duplicate columns in sheet {sheet.title}")
                    mapping = None
                else:
                    names = header_names(header)
                    mapping = column_mapping.get(sheet.title, {})
                    errors = mapping_errors(names, mapping)
                    if errors:
                        raise ValueError(f"{sheet.title}: {'; '.join(errors)}")
                sheet_count = 0
                for row_index, values in enumerate(rows, start=2):
                    if limit is not None and count == limit:
                        break
                    row = dict(zip(names, values, strict=True))
                    raw = {k: raw_cell(v) for k, v in row.items()}
                    parsed = (
                        normalize_mapped(row, mapping) if mapping is not None else normalize(row)
                    )
                    row_id = line_id(sha, sheet.title, row_index)
                    count += 1
                    sheet_count += 1
                    profile.update(parsed.flags)
                    disposition = "QUARANTINED" if parsed.reasons else "ACCEPTED"
                    raw_rows.append(
                        (
                            snapshot_id,
                            row_id,
                            sheet.title,
                            sheet_index,
                            row_index,
                            count,
                            Jsonb(raw),
                            digest(raw),
                            disposition,
                            Jsonb(parsed.flags),
                        )
                    )
                    if parsed.values is not None:
                        accepted += 1
                        fields = {
                            "snapshot_id": snapshot_id,
                            "source_row_id": row_id,
                            **parsed.values,
                        }
                        lines.append(tuple(fields[c] for c in LINE_COLUMNS))
                    else:
                        quarantined += 1
                        quarantines.append((snapshot_id, row_id, Jsonb(parsed.reasons)))
                    if len(raw_rows) >= 2000:
                        flush()
                selected_sheets.append(
                    {"name": sheet.title, "ordinal": sheet_index, "selected_rows": sheet_count}
                )
            flush()
            if count == 0 or (limit is not None and count != limit):
                raise ValueError(f"Requested {limit or 'full nonempty'} raw rows; found {count}")
            report(stage="checking_totals")
            repeated = connection.execute(
                text("""
                SELECT COALESCE(sum(n-1),0) FROM
                  (SELECT count(*) n FROM source_row WHERE snapshot_id=:id
                   GROUP BY payload_sha256 HAVING count(*)>1) repeated
            """),
                {"id": snapshot_id},
            ).scalar_one()
            profile["repeated_line_occurrences_beyond_first"] = int(repeated)
            unique_invoices = connection.execute(
                text("""
                SELECT count(DISTINCT invoice_number) FROM normalized_line WHERE snapshot_id=:id
            """),
                {"id": snapshot_id},
            ).scalar_one()
            manifest = {
                "snapshot_id": snapshot_id,
                **identity,
                "citation": citation,
                "license": license_name,
                "transformation_notice": TRANSFORMATION_NOTICE,
                "source_count": count,
                "accepted_count": accepted,
                "quarantined_count": quarantined,
                "excluded_count": 0,
                "accepted_unique_invoices": unique_invoices,
                "sheets": selected_sheets,
                "profile": dict(sorted(profile.items())),
            }
            connection.execute(
                text("""
                UPDATE dataset_snapshot SET source_count=:n,accepted_count=:a,quarantined_count=:q,
                profile=CAST(:profile AS jsonb),manifest=CAST(:manifest AS jsonb),
                manifest_sha256=:manifest_sha,sealed=true WHERE id=:id
            """),
                {
                    "n": count,
                    "a": accepted,
                    "q": quarantined,
                    "profile": canonical_json(dict(profile)),
                    "manifest": canonical_json(manifest),
                    "manifest_sha": digest(manifest),
                    "id": snapshot_id,
                },
            )
            return manifest
    finally:
        workbook_context.__exit__(None, None, None)
