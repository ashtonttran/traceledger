from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from traceledger.db import make_engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.engine = make_engine()
    yield
    app.state.engine.dispose()


app = FastAPI(title="TraceLedger", version="0.1.0", lifespan=lifespan)


@app.get("/health/live")
def live():
    return {"status": "alive", "phase": 1}


@app.get("/health/ready")
def ready():
    try:
        with app.state.engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
            if revision != "0001":
                raise HTTPException(503, "Database migration required")
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable or migration required") from None
    return {"status": "ready", "schema_revision": revision}
