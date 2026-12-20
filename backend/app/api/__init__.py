"""HTTP layer: routes, request/response schemas, cookies, status codes.

No business rules and no SQL here: routes validate input, call a service,
and translate its result or exception into an HTTP response.
"""
