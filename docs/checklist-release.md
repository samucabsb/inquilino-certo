# Checklist de Release Readiness (`v1.1.0`) — Inquilino Certo

- **Tier final:** `T3` + Condicional Multimodal (PR 1 + PR 2 de auditoria pós-`v1.0.0` concluídos)
- **Por que NÃO há `T4`:** sem gatilho medido para Airflow 3, MLflow, Redis/Fila, Kafka ou Kubernetes (regras de `core/01`).
- **Data:** 2026-12-20

## Go / No-Go (`[Medido]`)
- [x] **Lint, formatação & tipos:** `ruff check`, `ruff format --check` (66 arquivos), `mypy --strict` (47 arquivos) — **0 erros**.
- [x] **Arquitetura verificada por código:** `import-linter` (64 arquivos, 196 dependências) — **`3 kept, 0 broken`**.
- [x] **AppSec estático & segredos:** `bandit -r src` (**0 issues**, zero `#nosec`), `gitleaks` no CI (`fetch-depth: 0`, SHA-40 verificado), `Content-Security-Policy` ativo, `TRUST_FLY_CLIENT_IP` opt-in (`false` por padrão), `LLM_MODE=off|shadow|on` em texto e visão, Dependabot `uv`, e GitHub Actions + imagens base do `Dockerfile` (`node:22-slim`, `python:3.12-slim`, `ghcr.io/astral-sh/uv:latest`) pinadas por `@sha256:` reais.
- [x] **Testes offline (`HF_HUB_OFFLINE=1`):** `pytest --cov-fail-under=85` (**62 passed**, **87.56%** cobertura), `vitest` (**4 passed**).
- [x] **Evals isolados (lock SHA-256 + catraca):** `evals/run_evals.py` — **`29/29 (100.00%)`** (`26` casos no Golden Set cobrindo busca por artigo `4/17/18/22/23/37/38/406`, semântica, `3` fora de escopo, negações anti-falso-positivo, *prompt injection* PT/EN, `audit-dados-insuficientes`, EXIF strip JPEG/WebP VP8X e allowlist de `citacoes_ids`).
- [x] **Smoke produção sem dev-deps:** `uv run --frozen --no-dev` — **`SMOKE NO-DEV OK`**.
- [x] **Contrato OpenAPI ↔ TS:** `openapi.json` (`1.1.0`, `51.172 bytes`) → `apps/web/src/api/schema.d.ts` sincronizado e travado no CI.
- [x] **Observabilidade real & AI Gateway:** spans OpenTelemetry (`http.request`, `rag.search`, `ai.complete_json`), Prometheus `/metrics` por template de rota (sem explosão de cardinalidade), `LLM_MODE=off|shadow|on`, cache LRU+TTL e circuit breaker `half-open`.
- [x] **Backup & Restore drill (SQLite WAL real + SHA-256):** **`DRILL OK`** via `sqlite3.Connection.backup()` exercitando `SqliteSimulationRepository` + `AuthRepository` (`sha256: a71c3330529e4a50bb3a2e11f2d99b2df32b752d8db3b0ab19fece1672ea7c4c`).
- [x] **Performance & estresse (`k6`, stub determinístico):**
  - `smoke` (`/health/ready`, `10 VUs / 30s`): `494/494` (`0.00%` erro), `med = 3.33ms`, `P95 = 8.71ms`, `P99 = 17.43ms`.
  - `spike` (`/api/v1/rag/buscar?q=multa`, `120 VUs / 1m40s`, 1 worker local): `12.834/12.834` (`0.00%` erro, `128.1 req/s`), `med = 18.45ms`, `P95 = 156.68ms`, `P99 = 232.12ms`.
- [x] **QA E2E & Acessibilidade (`apps/web/e2e/app.spec.ts`):** Playwright + `@axe-core/playwright` (WCAG 2.2 AA) configurado para temas **claro e escuro**, fluxo de erro (`role="alert"`), fluxo de sucesso e troca de abas principais.

## Pendências conscientes (fora deste ambiente local)
- [ ] Abrir e fazer merge do PR 1 (`fix/p0-p1-corpus-runtime-ux`) e depois do PR 2 (`chore/evals-ci-t3-anti-drift`) para validar os 4/4 jobs do CI (incluindo `docker-trivy`).
- [ ] No local, o daemon do Docker Desktop retornou `Docker Desktop is unable to start` (CLI/imagetools funcionaram para coletar os digests `@sha256:`); ao iniciar o daemon, rodar `docker build` + smoke non-root (`uid=10001`) + scan Trivy local.
- [ ] Configurar `staging` + deploy no PaaS gerenciado escolhido (`Cloud Run` / `Fly` / `Railway`) com `APP_ENV=production`, `CORS_ORIGINS` explícito e segredos separados.
