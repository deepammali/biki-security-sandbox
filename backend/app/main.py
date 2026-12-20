"""BIKI security sandbox API.

Layers (DESIGN_DECISIONS 3.2), each calling only the one below:
    api/          HTTP: routes, schemas, cookies, status codes
    services/     business rules; owns transactions; no HTTP, no SQL
    repositories/ database queries only
    models.py     tables (ORM)
    core/         shared helpers: config, db engine, clock, passwords
"""

from fastapi import Depends, FastAPI

from app.api import auth
from app.api.deps import require_csrf_header
from app.api.headers import NoStoreMiddleware
from app.core import config
from app.core.db import init_engine

app = FastAPI(title="BIKI security sandbox", dependencies=[Depends(require_csrf_header)])
app.add_middleware(NoStoreMiddleware)
app.include_router(auth.router)

init_engine(config.app_db_url())
