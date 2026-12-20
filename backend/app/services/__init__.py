"""Business-rule layer: no HTTP (FastAPI) and no SQL.

Services call repositories for data, apply the rules, and own the
transaction (commit). They signal failures with plain exceptions that the
API layer turns into HTTP responses.
"""
