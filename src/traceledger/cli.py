import argparse
import sys
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from traceledger.db import make_engine
from traceledger.fixtures import make_fixture
from traceledger.ingestion import ingest
from traceledger.provenance import canonical_json, file_digest

UCI_DOWNLOAD = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"


def fetch_public(destination: Path, expected_sha256: str | None = None):
    if destination.exists():
        raise ValueError("Destination exists; source downloads are never overwritten")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory:
        archive = Path(directory) / "source.zip"
        with (
            urllib.request.urlopen(UCI_DOWNLOAD, timeout=120) as source,
            archive.open("wb") as target,
        ):
            import shutil

            shutil.copyfileobj(source, target)
        with ZipFile(archive) as book:
            names = [n for n in book.namelist() if Path(n).name == "online_retail_II.xlsx"]
            if len(names) != 1:
                raise ValueError("Official archive did not contain the expected workbook")
            workbook = Path(directory) / "book.xlsx"
            workbook.write_bytes(book.read(names[0]))
        sha = file_digest(workbook)
        if expected_sha256 and sha != expected_sha256:
            raise ValueError("Source SHA-256 does not match pinned digest")
        with destination.open("xb") as target, workbook.open("rb") as source:
            import shutil

            shutil.copyfileobj(source, target)
        return sha


def main():
    parser = argparse.ArgumentParser(description="TraceLedger developer data tasks (Phase 1)")
    tasks = parser.add_subparsers(dest="task", required=True)
    fixture = tasks.add_parser("fixture", help="Generate labeled synthetic XLSX")
    fixture.add_argument("path", type=Path)
    fixture.add_argument("--seed", type=int, default=42)
    fetch = tasks.add_parser("fetch-public", help="Fetch official UCI workbook with attribution")
    fetch.add_argument("path", type=Path)
    fetch.add_argument("--expected-sha256")
    load = tasks.add_parser("ingest")
    load.add_argument("path", type=Path)
    load.add_argument("--origin", choices=["PUBLIC", "SYNTHETIC"], required=True)
    scope = load.add_mutually_exclusive_group(required=True)
    scope.add_argument(
        "--limit", type=int, help="Select exactly this many raw rows before validation"
    )
    scope.add_argument("--full", action="store_true")
    load.add_argument("--archive", type=Path, default=Path("data/raw/archive"))
    args = parser.parse_args()
    try:
        if args.task == "fixture":
            if args.path.exists():
                raise ValueError("Fixture destination exists; choose a new path")
            make_fixture(args.path, args.seed)
            print(canonical_json({"origin": "SYNTHETIC", "sha256": file_digest(args.path)}))
        elif args.task == "fetch-public":
            print(
                canonical_json(
                    {"origin": "PUBLIC", "sha256": fetch_public(args.path, args.expected_sha256)}
                )
            )
        else:
            engine = make_engine()
            try:
                print(
                    canonical_json(
                        ingest(
                            engine,
                            args.path,
                            origin=args.origin,
                            limit=args.limit,
                            archive=args.archive,
                        )
                    )
                )
            finally:
                engine.dispose()
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    except Exception:
        # Database URLs can contain credentials. Keep diagnostics out of ordinary task output.
        print(
            "Task failed; check local configuration, migrations and input format.", file=sys.stderr
        )
        raise SystemExit(1) from None
