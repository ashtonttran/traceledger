"""Verify the actual assurance login independently from the application owner role."""

import json
import os

from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from traceledger.db import database_url


def verify(url):
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            user = c.execute(text("SELECT current_user")).scalar_one()
            assert user == "traceledger_reader"
            for schema, table in [
                ("legacy", "invoice"),
                ("staging", "record"),
                ("erp", "invoice"),
                ("ar", "entry"),
                ("gl", "journal"),
                ("integration", "event"),
                ("assurance", "reconciliation"),
            ]:
                c.execute(text(f"SELECT count(*) FROM {schema}.{table}")).scalar_one()
            denied = []
        for statement in [
            "UPDATE erp.invoice SET amount=amount",
            "DELETE FROM ar.entry",
            "CREATE TABLE public.forbidden_assurance_table(id integer)",
        ]:
            try:
                with engine.begin() as c:
                    # Verify grants themselves, beyond the convenient read-only session default.
                    c.execute(text("SET TRANSACTION READ WRITE"))
                    c.execute(text(statement))
            except DBAPIError as error:
                assert error.orig.sqlstate == "42501"
                denied.append(statement.split()[0])
            else:
                raise AssertionError("Assurance role unexpectedly allowed a write")
        return {"login": user, "schemas_readable": 7, "denied_operations": denied, "passed": True}
    finally:
        engine.dispose()


def main():
    url = database_url().set(
        username="traceledger_reader", password=os.environ["ASSURANCE_PASSWORD"]
    )
    print(json.dumps(verify(url)))


if __name__ == "__main__":
    main()
