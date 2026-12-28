"""Apply migrations and provision the separate read-only SQL login without logging secrets."""

import os

from alembic import command
from alembic.config import Config
from psycopg import sql

from traceledger.db import make_engine


def main():
    command.upgrade(Config("alembic.ini"), "head")
    password = os.environ.get("ASSURANCE_PASSWORD")
    if not password or password == "replace-with-a-separate-local-password":
        raise RuntimeError("Configure ASSURANCE_PASSWORD for the read-only database login")
    engine = make_engine()
    try:
        with engine.begin() as connection:
            with connection.connection.driver_connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM pg_roles WHERE rolname='traceledger_reader'")
                if not cursor.fetchone():
                    cursor.execute(
                        "CREATE ROLE traceledger_reader LOGIN NOSUPERUSER "
                        "NOCREATEDB NOCREATEROLE INHERIT"
                    )
                cursor.execute(
                    sql.SQL("ALTER ROLE traceledger_reader PASSWORD {}").format(
                        sql.Literal(password)
                    )
                )
                cursor.execute("GRANT traceledger_assurance TO traceledger_reader")
                cursor.execute("ALTER ROLE traceledger_reader SET default_transaction_read_only=on")
        print("Database migrations and read-only login configuration completed")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
