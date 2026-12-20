FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5.9 /uv /usr/local/bin/uv

WORKDIR /backend
ENV UV_PROJECT_ENVIRONMENT=/venv PATH="/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1

# Dependencies first (cached layer), exactly as pinned in uv.lock.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

COPY . .

# Run as an unprivileged user.
RUN useradd --create-home --uid 10001 app && mkdir /uploads /journal && chown app /uploads /journal
USER app

# --no-access-log: our own access log (app/api/headers.py) omits query strings.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
