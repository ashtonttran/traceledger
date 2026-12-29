FROM python:3.12.10-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --frozen --no-dev
COPY alembic.ini ./
COPY migrations ./migrations
COPY checks ./checks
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

FROM node:24-bookworm-slim AS uat-node
WORKDIR /browser
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

FROM python:3.12.10-slim AS uat-browser-runtime
USER root
COPY --from=uat-node /usr/local/bin/node /usr/local/bin/node
COPY --from=uat-node /browser/node_modules /app/browser/node_modules
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN node /app/browser/node_modules/playwright/cli.js install --with-deps chromium && chmod -R a+rX /ms-playwright && useradd --create-home app

FROM uat-browser-runtime AS uat-worker
COPY --from=base /usr/local/bin/uv /usr/local/bin/uv
COPY --from=base /app /app
COPY frontend/uat /app/browser
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH"
USER app
CMD ["python", "-m", "traceledger.uat_worker"]

FROM uat-worker AS uat-checks
USER root
RUN uv sync --frozen
COPY tests ./tests
USER app
CMD ["pytest", "-m", "uat_e2e", "tests/test_uat_runtime.py", "-o", "cache_dir=/tmp/traceledger-uat-pytest", "-ra", "--junitxml=/app/artifacts/phase3-uat-runtime.xml"]

FROM base AS runtime
USER app
EXPOSE 8000
CMD ["uvicorn", "traceledger.api:app", "--host", "0.0.0.0", "--port", "8000"]
