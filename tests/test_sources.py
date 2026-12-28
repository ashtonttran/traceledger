from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from traceledger.api import app
from traceledger.cli import fetch_public
from traceledger.fixtures import make_fixture
from traceledger.ingestion import archive_input
from traceledger.provenance import file_digest


def test_fixture_is_seeded_labeled_and_byte_reproducible(tmp_path):
    a, b, c = (tmp_path / name for name in ("a.xlsx", "b.xlsx", "c.xlsx"))
    make_fixture(a, 42)
    make_fixture(b, 42)
    make_fixture(c, 43)
    assert file_digest(a) == file_digest(b)
    assert file_digest(a) != file_digest(c)
    book = load_workbook(a, read_only=True)
    try:
        assert book.sheetnames == ["SYNTHETIC_A", "SYNTHETIC_B"]
        assert book.worksheets[0]["A2"].value == "SYN-0001"
    finally:
        book.close()


def test_archive_is_content_addressed_and_tampering_detected(tmp_path):
    source = tmp_path / "a.xlsx"
    make_fixture(source)
    archived, sha = archive_input(source, tmp_path / "archive")
    assert archived.name == f"{sha}.xlsx"
    assert archive_input(source, tmp_path / "archive") == (archived, sha)
    archived.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="digest mismatch"):
        archive_input(source, tmp_path / "archive")


def test_concurrent_archive_publication(tmp_path):
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"SYNTHETIC archive test bytes" * 100000)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(archive_input, source, tmp_path / "archive") for _ in range(2)]
        results = [job.result() for job in jobs]
    assert results[0] == results[1]
    assert file_digest(results[0][0]) == file_digest(source)
    assert not list((tmp_path / "archive").glob("*.pending"))


def test_public_fetch_pin_and_no_overwrite(tmp_path, monkeypatch):
    source = tmp_path / "source.xlsx"
    make_fixture(source)  # transport fixture, never claimed to be a public source test result
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("online_retail_II.xlsx", source.read_bytes())
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: BytesIO(buffer.getvalue()))
    target = tmp_path / "download.xlsx"
    with pytest.raises(ValueError, match="pinned digest"):
        fetch_public(target, "0" * 64)
    assert not target.exists()
    assert fetch_public(target, file_digest(source)) == file_digest(source)
    with pytest.raises(ValueError, match="exists"):
        fetch_public(target)


def test_liveness_does_not_require_database():
    with TestClient(app) as client:
        response = client.get("/health/live")
        assert response.status_code == 200
        assert response.json() == {"status": "alive", "phase": 1}


def test_unavailable_readiness_does_not_leak_configuration(monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    class Unavailable:
        def connect(self):
            raise SQLAlchemyError("secret-connection-details")

        def dispose(self):
            pass

    monkeypatch.setattr("traceledger.api.make_engine", Unavailable)
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert "secret" not in response.text
