"""Safe error responses (feature 32; brief F: reject bad requests without
revealing secrets or internal details).

- 422: FastAPI's default validation error echoes the submitted value
  ("input"), which can be a password. Only the field location, a short
  message and the error type are returned.
- 500: a generic message with a random error id; the details go to the
  server log under the same id, never to the client.
- Record-level denials are 404 and role-level 403 (DESIGN_DECISIONS 3.5),
  handled in main.py.
"""

import logging
import uuid

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

log = logging.getLogger("biki.errors")


def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    safe = [{"loc": list(e.get("loc", [])), "msg": e.get("msg", "invalid"), "type": e.get("type", "")}
            for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": safe})


def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    error_id = uuid.uuid4().hex[:12]
    log.error("unhandled error id=%s on %s %s: %s", error_id, request.method, request.url.path,
              type(exc).__name__, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "internal error", "error_id": error_id})
