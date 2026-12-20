# Tarefas Atômicas (TDD) — Fase 1 (T2)

- [x] Definir Tier (`T2`), exclusões e aprovar planejamento (`specs/proposal.md`, `spec.md`, `adr/0001`).
- [x] Scaffold Python (`pyproject.toml`, `uv.lock`, `import-linter`, `ruff`, `mypy --strict`) + `data/indices_snapshot.json` com SHA-256 (dados oficiais BCB SGS 433/189).
- [x] TDD `domain/money.py` (`Decimal`, centavos, `ROUND_HALF_UP`, rejeitar `float`/`NaN`).
- [x] TDD `infrastructure/index_loader.py` (validação SHA-256, carregamento único no `lifespan`, falha fechada).
- [x] TDD `domain/reajuste.py` (composto 12m, comparação cobrado, deflação, competência ausente).
- [x] TDD `domain/multa_rescisao.py` (pro-rata die, prazo cumprido, isenção transferência).
- [x] TDD `domain/atraso.py` (sem atraso, multa moratória, juros simples pro-rata die, correção opcional).
- [x] TDD `infrastructure/sqlite_repo.py` (WAL, `foreign_keys`, constraints, `Idempotency-Key`, paginação).
- [x] TDD `api/` (DTOs frozen, RFC 9457, `/health/live`, `/health/ready`, `/status`, `/docs` off em prod, logs JSON sem PII).
- [x] Exportar `openapi.json` e gerar `apps/web/src/api/schema.d.ts` (`openapi-typescript`).
- [x] Frontend React + TypeScript + Vite (design tokens, 4 estados, 3 calculadoras + histórico, testes Vitest + a11y).
- [x] Verificação completa: `ruff`, `mypy --strict`, `import-linter`, `pytest` (92% cov), `vitest`, `tsc`, `eslint`, `vite build`, smoke `--no-dev`, checagem de LOC e tamanho de arquivos.
