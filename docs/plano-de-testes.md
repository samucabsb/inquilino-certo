# Plano de Testes — Inquilino Certo (`v1.1.0`, `T3` + Multimodal)

## Escopo testado
- Regras determinísticas (`Decimal` / centavos / `ROUND_HALF_UP`, formatação monetária PT-BR).
- Carregamento e validação SHA-256 de `data/indices_snapshot.json`, `data/legal_corpus.json` (30 artigos compilados vigentes) e `prompts/versao_congelada.json`.
- Busca RAG FTS5 (incluindo preservação de números curtos de artigo: `art 4`, `art 38`), negações anti-falso-positivo e filtro de `citacoes_ids`.
- Persistência SQLite WAL, `Idempotency-Key` escopada por usuário (`409 Conflict`), paginação por cursor e drill real de Backup & Restore (`sqlite3.Connection.backup()` + SHA-256).
- Auth `Argon2id` (fora do event loop via `asyncio.to_thread`, hash dummy contra *timing oracle*), rate limit `429`, cookies `HttpOnly; SameSite=Strict`, anti-IDOR e `DELETE /api/v1/auth/me`.
- Segurança multimodal: magic bytes, limite `Content-Length` (`413`), `BoundedSemaphore` pré-body (`503 Retry-After: 5`), EXIF/GPS/XMP/VP8X stripper em bytes.
- AI Gateway: cache LRU+TTL limitado, circuit breaker com cooldown + `half-open`, `LLM_MODE=off|shadow|on`, *fail-closed* Groq sem ZDR e spans OpenTelemetry.
- Interface React/TS: 4 estados (`loading`, `empty`, `error`, `success`), tema claro/escuro, exclusão LGPD com confirmação e **Playwright + `axe-core` WCAG 2.2 AA** em desktop e mobile.

## Matriz requisito -> teste -> comando

| Área | Tipo | Arquivo | Comando |
|---|---|---|---|
| Domínio & snapshot | Unidade | `tests/unit/test_*.py` | `uv run pytest tests/unit` |
| Regressões PR 1/PR 2 | Unidade + Integração | `tests/unit/test_pr1_regressions.py`, `tests/integration/test_pr1_api_regressions.py`, `tests/unit/test_pr2_controls.py` | `uv run pytest` |
| AppSec / Hardening | Segurança | `tests/security/test_*.py` | `uv run pytest tests/security` |
| Evals (29 checks) | Eval isolado | `evals/run_evals.py` | `make evals` |
| Clean Arch | Fitness function | `pyproject.toml` | `uv run lint-imports` |
| UI (4 estados) | Componente | `apps/web/src/App.test.tsx` | `npm --prefix apps/web test` |
| E2E + WCAG 2.2 AA | Browser | `apps/web/e2e/app.spec.ts` | `npm --prefix apps/web run test:e2e` |
| Container + CVE | CI | `.github/workflows/ci.yml` | Job `docker-trivy` |
| Performance | Carga/Spike | `scripts/k6-load-test.js` | `make perf PROFILE=smoke` |

## Critérios objetivos de aprovação
- `ruff check`, `ruff format --check`, `mypy --strict`, `lint-imports`, `bandit` (`0 issues`), `gitleaks` (`0 leaks`), `tsc` e `eslint` verdes.
- `pytest` com **`fail_under = 85%`** (offline: `HF_HUB_OFFLINE=1`).
- `evals` com **`29/29`** e checksum `holdouts.sha256.json` íntegro.
- Playwright + `axe-core` sem violações `critical`/`serious` em tema claro e escuro (desktop e mobile).
- `git diff --exit-code openapi.json apps/web/src/api/schema.d.ts` limpo e `SMOKE NO-DEV OK`.
