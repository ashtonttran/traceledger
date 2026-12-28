import os

from sqlalchemy import URL, create_engine


def database_url() -> str | URL:
    # URL.create safely handles passwords containing URL-reserved characters.
    if value := os.getenv("DATABASE_URL"):
        return value
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "traceledger"),
        password=os.getenv("PGPASSWORD"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=os.getenv("PGDATABASE", "traceledger"),
    )


def make_engine():
    return create_engine(database_url(), pool_pre_ping=True)
