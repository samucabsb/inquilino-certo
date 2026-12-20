# Checklist de Release Readiness (`v1.0.0`) — Inquilino Certo

- **Tier final:** `T3` + Condicional Multimodal (Fases 1, 2 e 3 concluídas)
- **Por que NÃO há Fase 4 (`T4`):** sem gatilho medido para Airflow 3, MLflow, Redis/Fila, Kafka ou Kubernetes (regras de `core/01`).
- **Data:** 2026-12-20

## Go / No-Go (`[Medido]`)
- [x] **Lint, formatação & tipos:** `ruff check`, `ruff format --check`, `mypy --strict` (43 arquivos) — **0 erros**.
- [x] **Arquitetura verificada por código:** `import-linter` (62 arquivos, 177 dependências) — **`3 kept, 0 broken`**.
- [x] **AppSec estático & segredos:** `bandit -r src` (**0 issues**), `gitleaks` (**0 leaks**), `npm audit --omit=dev` (**0 vulnerabilities**), GitHub Actions pinadas por SHA-40.
- [x] **Testes offline (`HF_HUB_OFFLINE=1`):** `pytest` (**46 passed**, **86%** cobertura), `vitest` (**4 passed**).
- [x] **Evals isolados (lock SHA-256 + catraca):** `evals/run_evals.py` — **`7/7 (100.00%)`** (RAG legal, dupla garantia, *prompt injection*, EXIF strip sintético).
- [x] **Smoke produção sem dev-deps:** `uv run --frozen --no-dev` — **`SMOKE NO-DEV OK`**.
- [x] **Contrato OpenAPI ↔ TS:** `openapi.json` → `apps/web/src/api/schema.d.ts` sincronizado e travado no CI.
- [x] **Higiene do repositório:** `100` arquivos rastreados, **`730,9 KB` no total** (`< 1 MB`/arquivo), maior módulo manual `331 LOC`, zero `except: pass`, zero `sys.path.insert`, zero `demo*.py` em `src/`.
- [x] **Backup & Restore drill (SQLite WAL + SHA-256):** **`DRILL OK`** (`sha256: 7325644dc942be531d827c5b42f50fa704ad064c5c18fd6a9df1516c91d120b8`).
- [x] **Performance & estresse (`k6`, stub determinístico):**
  - `smoke` (`/health/ready`, `10 VUs / 30s`): `494/494` (`0.00%` erro), `med = 3.33ms`, `P95 = 8.71ms`, `P99 = 17.43ms`.
  - `spike` (`/api/v1/rag/buscar?q=multa`, `120 VUs / 1m40s`, 1 worker local): `12.834/12.834` (`0.00%` erro, `128.1 req/s`), `med = 18.45ms`, **`P95 = 156.68ms`** *(+6,68ms acima do alvo estrito de `150ms` do script genérico, mas muito abaixo do alvo de `500ms` para busca RAG sem LLM em `core/05`)*, `P99 = 232.12ms`.
- [x] **QA visual (6 abas):** `Reajuste`, `Multa de rescisão`, `Atraso`, `Auditar contrato`, `Vistoria` e `Histórico` verificados no navegador sem erros de console nem overflow horizontal; badge compacto (`68,8 × 28 px`).

## Pendências conscientes (fora deste ambiente local)
- [ ] Executar `docker build` / scan `trivy` (`@sha256:`) em ambiente com Docker instalado (CI ou máquina Linux).
- [ ] Configurar `staging` + deploy no PaaS gerenciado escolhido (`Cloud Run` / `Fly` / `Railway`) com `APP_ENV=production`, `CORS_ORIGINS` explícito e segredos separados.
- [ ] Opcional (local): rodar `ollama pull qwen2.5vl:3b` (~3,2 GB) e definir `LLM_PROVIDER=ollama` no `.env` para ligar inferência real em CPU (atualmente `14,7 GB` livres em disco).
- [ ] Opcional (futuro): adicionar Playwright + `axe-core` + Lighthouse autenticado no CI quando houver `staging` no ar.
