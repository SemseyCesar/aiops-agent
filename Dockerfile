FROM ghcr.io/astral-sh/uv:0.13.6 AS uv

FROM python:3.12-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
RUN groupadd --gid 10001 aiops && useradd --uid 10001 --gid aiops --no-create-home aiops
COPY --from=builder /app/.venv /app/.venv
COPY app ./app
COPY config.yaml ./config.yaml
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; from app.config import Settings; urllib.request.urlopen(f\"http://127.0.0.1:{Settings.from_yaml().server.port}/health\", timeout=2)"]
CMD ["python", "-m", "app.main"]
