# Plano de Testes — Inquilino Certo (Fase 1, T2)

## Escopo testado
- Regras determinísticas de dinheiro (`Decimal` / centavos / `ROUND_HALF_UP`).
- Carregamento e validação criptográfica (SHA-256) do snapshot IPCA/IGP-M.
- Cálculos de reajuste anual, multa proporcional de rescisão e encargos de atraso (incluindo edge cases).
- Persistência SQLite WAL, constraints, idempotência e paginação.
- Contrato HTTP FastAPI, RFC 9457, `/health/live`, `/health/ready`, `/status`, `/docs` fechado fora de `local`, CORS e entradas maliciosas (`extra="forbid"`).
- Interface React/TS: 4 estados (`loading`, `empty`, `error`, `success`), acessibilidade básica (roles/labels/foco) e tipagem estrita.

## Fora do escopo (risco residual da Fase 1)
- E2E Playwright autenticado e Lighthouse autenticado (entram na Fase 2 com `T3`).
- Evals de LLM / testes adversariais de *prompt injection* (entram na Fase 2 quando houver LLM).
- Execução real de `docker build` e `k6` em ambiente local sem Docker/k6 instalados (arquivos prontos para CI/ambiente compatível).

## Matriz requisito -> teste -> comando

| Requisito | Tipo | Arquivo | Comando |
|---|---|---|---|
| RF-01 (Reajuste) | Unidade (TDD) | `tests/unit/test_reajuste.py` | `uv run pytest tests/unit/test_reajuste.py` |
| RF-02 (Multa) | Unidade (TDD) | `tests/unit/test_multa_rescisao.py` | `uv run pytest tests/unit/test_multa_rescisao.py` |
| RF-03 (Atraso) | Unidade (TDD) | `tests/unit/test_atraso.py` | `uv run pytest tests/unit/test_atraso.py` |
| RF-04 (SQLite + idempotência) | Integração | `tests/integration/test_api.py` | `uv run pytest tests/integration/test_api.py` |
| SHA-256 snapshot | Unidade | `tests/unit/test_index_loader.py` | `uv run pytest tests/unit/test_index_loader.py` |
| AppSec / RFC 9457 / `/docs` | Segurança | `tests/security/test_hardening.py` | `uv run pytest tests/security/test_hardening.py` |
| RF-05 (UI 4 estados + a11y) | Componente | `apps/web/src/App.test.tsx` | `npm --prefix apps/web test` |
| Clean Arch | Fitness function | `pyproject.toml` (`import-linter`) | `uv run lint-imports` |
| Smoke produção | Runtime | — | `make smoke` |

## Critérios objetivos de aprovação
- 100% dos testes verdes em modo offline (`HF_HUB_OFFLINE=1`).
- `ruff check`, `ruff format --check`, `mypy --strict`, `lint-imports`, `tsc` e `eslint` com zero erros.
- `git diff --exit-code openapi.json apps/web/src/api/schema.d.ts` limpo.
- Smoke `--no-dev` bem-sucedido e nenhum arquivo > 1 MB no repositório.
