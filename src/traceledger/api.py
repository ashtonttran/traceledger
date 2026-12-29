from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from traceledger.dashboard import SCHEMA_REVISION, router
from traceledger.db import make_engine
from traceledger.finance import BusinessError
from traceledger.finance_api import router as finance_router
from traceledger.investigation_api import router as investigation_router
from traceledger.uat_api import router as uat_router
from traceledger.uat_models import DefinitionError


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.engine = make_engine()
    yield
    app.state.engine.dispose()


app = FastAPI(title="TraceLedger", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["127.0.0.1", "localhost", "api", "web", "testserver"],
)
app.include_router(router)
app.include_router(finance_router)
app.include_router(uat_router)
app.include_router(investigation_router)


@app.exception_handler(DefinitionError)
async def invalid_definition(request: Request, error: DefinitionError):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(BusinessError)
async def business_error(request: Request, error: BusinessError):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, error: SQLAlchemyError):
    return JSONResponse(
        {"detail": "Database unavailable. Try again when connectivity returns."}, status_code=503
    )


@app.get("/health/live")
def live():
    return {"status": "alive", "phase": 2}


@app.get("/health/ready")
def ready():
    try:
        with app.state.engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
            if revision != SCHEMA_REVISION:
                raise HTTPException(503, "Database migration required")
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable or migration required") from None
    return {"status": "ready", "schema_revision": revision}
