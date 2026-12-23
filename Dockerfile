# Multi-stage Dockerfile v1.2.1 (T3 + Condicional Multimodal) — digests @sha256: reais pinados.
# Stage 1: build React + TypeScript (Vite)
FROM node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS web-builder
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web ./
RUN npm run build

# Stage 2: instala dependências Python de runtime travadas (uv --no-dev)
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS py-builder
COPY --from=ghcr.io/astral-sh/uv:latest@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /uvx /bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

# Stage 3: runtime mínimo non-root
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS runtime
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 appuser \
    && useradd --uid 10001 --gid appuser --shell /usr/sbin/nologin --create-home appuser \
    && mkdir -p /data \
    && chown -R 10001:10001 /data \
    && chmod 700 /data

WORKDIR /app
ARG APP_COMMIT_SHA=dev
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 \
    APP_ENV=production \
    APP_COMMIT_SHA=${APP_COMMIT_SHA} \
    LLM_PROVIDER=stub \
    EMBED_PROVIDER=hash \
    LLM_MODE=on \
    SQLITE_DB_PATH=/data/inquilino_certo.db \
    INDICES_SNAPSHOT_PATH=/app/data/indices_snapshot.json \
    STATIC_WEB_DIR=/app/static

COPY --from=py-builder --chown=appuser:appuser /app /app
COPY --from=web-builder --chown=appuser:appuser /web/dist /app/static
COPY --chown=appuser:appuser data/indices_snapshot.json /app/data/indices_snapshot.json
COPY --chown=appuser:appuser data/legal_corpus.json /app/data/legal_corpus.json
COPY --chown=appuser:appuser data/clause_classifier.json /app/data/clause_classifier.json
COPY --chown=appuser:appuser data/clause_classifier.sha256 /app/data/clause_classifier.sha256
COPY --chown=appuser:appuser prompts /app/prompts

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=3)" || exit 1

CMD ["uvicorn", "inquilino_certo.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
