# AGENTS.md — Inquilino Certo

Projeto solo de auditoria neutra de contratos de aluguel e encargos locatícios (PT-BR).
**Tier atual:** `T3` + condicional Multimodal (`v1.2.1` + Day 2 — motor determinístico + RAG híbrido BM25/numpy/RRF sobre `108` arts SHA-256 + grafo multiagente paralelo 4 nós com `ClauseRiskTopic` `Literal` + classificador ML calibrado `numpy`/`.sha256` + AI Gateway fail-closed com guarda `qwen2.5vl*` e `LLM_MODE=off|shadow|on` + Auth Argon2id + Vistoria EXIF-stripper/BoundedSemaphore + OTel spans/`/metrics`/OTLP opcional + CD GHCR→Fly.io `iad` + rollback/backup SQLite WAL + evals Nível 1/2 + React/TS + SQLite WAL).
**Vereditos neutros:** `Confere` | `Diverge` | `Dados insuficientes`. Nunca promete causa ganha nem substitui advogado.

## Comandos exatos
- `make lint` — ruff check/format + mypy --strict + import-linter + bandit + tsc + eslint
- `make test` — pytest (offline: `HF_HUB_OFFLINE=1`) + vitest
- `make openapi-sync` — regenera `openapi.json` e `apps/web/src/api/schema.d.ts` e falha se houver drift
- `make smoke` — importa `inquilino_certo.api.app` sem dev-deps (`--no-dev`)
- `make evals` — executa evals isolados com Golden Set sintético + verificação `holdouts.sha256.json`
- `make check` — gate completo pré-PR (mesma ordem do CI)

## Regras inegociáveis
- **Dinheiro:** sempre `Decimal` ou centavos (`int`), `ROUND_HALF_UP`. Zero `float`.
- **Datas:** timestamps em UTC (`timezone.utc`); datas civis/competências como `date` (`YYYY-MM-DD`).
- **Erros HTTP:** RFC 9457 (`application/problem+json`) via handler global. Zero stack trace cru.
- **Arquitetura:** `domain` não importa framework/infra; `application` usa apenas `domain` e `ports`. Verificado por `import-linter`.
- **Código limpo:** zero `except: pass`, zero `sys.path.insert`, zero `demo*.py` em `src/`, módulos <= 500 LOC.
- **Git & segurança:** nenhum arquivo > 1 MB, `.env` fora do Git, SQL parametrizado, Pydantic `frozen=True, extra="forbid"`.
- **Anti-doc-drift:** mudou stack, contrato, comando ou fase -> atualize `README.md`, `AGENTS.md` e ADR no mesmo PR.

## Mapa rápido
- Specs & ADRs: [`specs/`](specs/)
- Descoberta & plano de testes: [`docs/`](docs/)
- Backend: [`src/inquilino_certo/`](src/inquilino_certo/)
- Frontend: [`apps/web/`](apps/web/)
- Snapshot de índices (SHA-256): [`data/indices_snapshot.json`](data/indices_snapshot.json)
