import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

from traceledger.fixtures import make_fixture


@pytest.fixture(scope="session")
def pg_engine():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        if os.getenv("TRACELEDGER_REQUIRE_POSTGRES") == "1":
            pytest.fail("TEST_DATABASE_URL required for integration gate")
        pytest.skip("Set TEST_DATABASE_URL to an isolated PostgreSQL test database")
    original = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    try:
        command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
        engine = create_engine(url)
        yield engine
        engine.dispose()
    finally:
        if original is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = original


@pytest.fixture
def workbook(tmp_path, request):
    # Different cases don't mutate or delete one another's sealed populations.
    path = tmp_path / "SYNTHETIC.xlsx"
    seed = sum(request.node.nodeid.encode())
    make_fixture(path, seed)
    return path
