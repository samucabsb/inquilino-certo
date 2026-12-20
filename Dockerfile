# Multi-stage Dockerfile v1.1.0 (T3 + Condicional Multimodal) — 1 container para PaaS gerenciado
# Nota supply-chain: pine digests @sha256: reais em ambiente com acesso ao Docker Hub/GHCR.
# Stage 1: build React + TypeScript (Vite)
FROM node:22-slim AS web-builder
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web ./
RUN npm run build

# Stage 2: instala dependências Python de runtime travadas (uv --no-dev)
FROM python:3.12-slim AS py-builder
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

# Stage 3: runtime mínimo non-root
FROM python:3.12-slim AS runtime
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser --shell /usr/sbin/nologin --create-home appuser

WORKDIR /app
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 \
    APP_ENV=production \
    SQLITE_DB_PATH=/tmp/inquilino_certo.db \
    INDICES_SNAPSHOT_PATH=/app/data/indices_snapshot.json \
    STATIC_WEB_DIR=/app/static

COPY --from=py-builder --chown=appuser:appuser /app /app
COPY --from=web-builder --chown=appuser:appuser /web/dist /app/static
COPY --chown=appuser:appuser data/indices_snapshot.json /app/data/indices_snapshot.json
COPY --chown=appuser:appuser data/legal_corpus.json /app/data/legal_corpus.json
COPY --chown=appuser:appuser prompts /app/prompts

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=3)" || exit 1

CMD ["uvicorn", "inquilino_certo.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
