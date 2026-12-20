"""BIKI security sandbox API.

Layers (DESIGN_DECISIONS 3.2), each calling only the one below:
    api/          HTTP: routes, schemas, cookies, status codes
    services/     business rules; owns transactions; no HTTP, no SQL
    repositories/ database queries only
    models.py     tables (ORM)
    core/         shared helpers: config, db engine, clock, passwords
"""

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import admin, assessments, auth, consent, exports, records
from app.api.deps import require_csrf_header
from app.api.headers import AccessLogMiddleware, NoStoreMiddleware
from app.core import config, logging_setup
from app.core.db import init_engine
from app.services import authz_service

logging_setup.configure()

app = FastAPI(title="BIKI security sandbox", dependencies=[Depends(require_csrf_header)])
app.add_middleware(NoStoreMiddleware)
app.add_middleware(AccessLogMiddleware)
app.include_router(auth.router)
app.include_router(records.router)
app.include_router(admin.router)
app.include_router(consent.router)
app.include_router(assessments.router)
app.include_router(exports.router)


@app.exception_handler(authz_service.RecordNotFound)
def record_not_found(_request: Request, _exc: authz_service.RecordNotFound) -> JSONResponse:
    """Missing and forbidden records look identical (DESIGN_DECISIONS 3.5)."""
    return JSONResponse(status_code=404, content={"detail": "not found"})


@app.exception_handler(authz_service.Forbidden)
def forbidden(_request: Request, _exc: authz_service.Forbidden) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": "not allowed"})

init_engine(config.app_db_url())
