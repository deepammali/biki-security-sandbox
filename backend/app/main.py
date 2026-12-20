"""BIKI security sandbox API.

Layers (DESIGN_DECISIONS 3.2), each calling only the one below:
    api/          HTTP: routes, schemas, cookies, status codes
    services/     business rules; owns transactions; no HTTP, no SQL
    repositories/ database queries only
    models.py     tables (ORM)
    core/         shared helpers: config, db engine, clock, passwords
"""

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import admin, assessments, auth, consent, exports, incidents, lessons, messages, records, tutor
from app.api import errors
from app.api.deps import require_csrf_header
from app.api.limits import BodySizeLimit, RateLimit
from app.api.headers import AccessLogMiddleware, NoStoreMiddleware, SecurityHeadersMiddleware
from app.core import config, logging_setup
from app.core.db import init_engine
from app.services import authz_service

logging_setup.configure()

app = FastAPI(title="BIKI security sandbox", dependencies=[Depends(require_csrf_header)])
app.add_middleware(NoStoreMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(AccessLogMiddleware)
# CORS (feature 28): only the React app's origin, with cookies; the CSRF
# header must be allowed for it, and is therefore refused for anyone else.
app.add_middleware(CORSMiddleware, allow_origins=[config.FRONTEND_ORIGIN], allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT"], allow_headers=["Content-Type", "X-BIKI-CSRF"])
# Outermost: refuse floods and oversized bodies before any other work (feature 31).
app.add_middleware(BodySizeLimit)
app.add_middleware(RateLimit)
app.include_router(auth.router)
app.include_router(records.router)
app.include_router(admin.router)
app.include_router(consent.router)
app.include_router(assessments.router)
app.include_router(exports.router)
app.include_router(lessons.router)
app.include_router(tutor.router)
app.include_router(messages.router)
app.include_router(incidents.router)


app.add_exception_handler(RequestValidationError, errors.validation_error)
app.add_exception_handler(Exception, errors.unexpected_error)


@app.exception_handler(authz_service.RecordNotFound)
def record_not_found(_request: Request, _exc: authz_service.RecordNotFound) -> JSONResponse:
    """Missing and forbidden records look identical (DESIGN_DECISIONS 3.5)."""
    return JSONResponse(status_code=404, content={"detail": "not found"})


@app.exception_handler(authz_service.Forbidden)
def forbidden(_request: Request, _exc: authz_service.Forbidden) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": "not allowed"})

init_engine(config.app_db_url())
