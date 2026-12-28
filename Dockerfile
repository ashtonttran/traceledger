FROM python:3.12.10-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --frozen --no-dev
COPY alembic.ini ./
COPY migrations ./migrations
RUN useradd --create-home app
ENV PATH="/app/.venv/bin:$PATH"

FROM base AS checks
RUN uv sync --frozen
COPY tests ./tests
COPY scripts ./scripts
RUN mkdir -p /app/artifacts && chown app:app /app/artifacts
ENV RUFF_CACHE_DIR=/tmp/traceledger-ruff UV_CACHE_DIR=/tmp/traceledger-uv
USER app
CMD ["python", "scripts/check_phase1.py"]

FROM base AS runtime
USER app
EXPOSE 8000
CMD ["uvicorn", "traceledger.api:app", "--host", "0.0.0.0", "--port", "8000"]
