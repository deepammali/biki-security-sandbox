"""Write the API reference from the running code's OpenAPI schema:

    docker compose run --rm tools python -m app.tools.api_docs > docs/API.md

Every route, its method, summary (the route's docstring), request body and
responses come from FastAPI itself, so the document cannot drift from the code.
"""

import json

from app.main import app

ROLES_NOTE = """Authorisation is decided on the server for every call (`services/policy.py`,
[PERMISSIONS.md](PERMISSIONS.md)); the client never chooses its role or school.
A record the caller may not see answers **404** (the same as a missing one) and
is recorded as an `access_denied` security event; an action the role may never
take answers **403**."""


def ref_name(schema: dict | None) -> str:
    if not schema:
        return "—"
    if "$ref" in schema:
        return f"`{schema['$ref'].rsplit('/', 1)[-1]}`"
    if schema.get("type") == "array":
        return f"list of {ref_name(schema.get('items'))}"
    return f"`{schema.get('type', 'object')}`"


def main() -> str:
    spec = app.openapi()
    out = ["# API reference", "",
           "Generated from the FastAPI OpenAPI schema by `app/tools/api_docs.py`; the live, interactive",
           "version is at `http://localhost:8000/docs` (`/openapi.json`). Through the frontend the same",
           "routes are reached at `/api/...` (same-origin proxy).", "",
           "## Conventions", "",
           "- **Session:** `POST /auth/login` sets an HttpOnly, Secure, SameSite=Strict cookie; the token",
           "  is stored only as a SHA-256 hash on the server.",
           "- **CSRF:** every `POST`/`PUT` needs the header `X-BIKI-CSRF: 1`.",
           "- **Bodies:** JSON, unknown fields refused (422), size-limited (413); errors never echo input.",
           "- **Caching:** every API response is `Cache-Control: no-store`.",
           "- **Status codes:** 400 bad input · 401 not signed in · 403 role may never do this ·",
           "  404 missing *or not yours* · 409 conflict (stale version, retry-key misuse) · 413 too large ·",
           "  422 validation · 429 rate limited / cooling down · 500 opaque error with an id.", "",
           ROLES_NOTE, "", "## Endpoints", ""]
    by_tag: dict[str, list] = {}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            by_tag.setdefault((op.get("tags") or ["other"])[0], []).append((path, method.upper(), op))
    for tag in sorted(by_tag):
        out += [f"### {tag}", "", "| Method | Path | What it does | Body | Success response |", "|---|---|---|---|---|"]
        for path, method, op in sorted(by_tag[tag], key=lambda r: (r[0], r[1])):
            body = op.get("requestBody", {}).get("content", {})
            body_schema = next(iter(body.values()), {}).get("schema") if body else None
            ok = next((c for c in op.get("responses", {}) if c.startswith("2")), "200")
            ok_schema = next(iter(op["responses"].get(ok, {}).get("content", {}).values()), {}).get("schema")
            summary = (op.get("description") or op.get("summary") or "").strip().splitlines()[0]
            out.append(f"| {method} | `{path}` | {summary.replace('|', '/')} | {ref_name(body_schema)} | "
                       f"{ok} {ref_name(ok_schema) if ok_schema else ''} |")
        out.append("")
    out += ["## Schemas", "", "Field-level definitions of every request and response model:", "",
            "<details><summary>OpenAPI components (JSON)</summary>", "", "```json",
            json.dumps(spec.get("components", {}), indent=1), "```", "", "</details>", ""]
    return "\n".join(out)


if __name__ == "__main__":
    print(main())
