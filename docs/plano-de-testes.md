# Plano de Testes — Inquilino Certo (`v1.2.1`, `T3` + Multimodal)

## Escopo testado
- Regras determinísticas (`Decimal` / centavos / `ROUND_HALF_UP`, formatação monetária PT-BR) + invariantes **property-based (`Hypothesis`)**.
- Carregamento e validação SHA-256 de `data/indices_snapshot.json`, `data/legal_corpus.json` (`108` artigos compilados vigentes), `data/clause_classifier.json` (`49,5 KB`, `.sha256` obrigatório) e `prompts/versao_congelada.json`.
- Busca **RAG Híbrida (`BM25` + `numpy` denso + `RRF`)** thread-safe (`threading.Lock`), preservação de números curtos de artigo (`art 4`, `art 1336`), negações anti-falso-positivo e filtro de `citacoes_ids`.
- Grafo multiagente paralelo (`application/audit_graph.py`, 4 nós, `asyncio.gather`, orçamento `max_steps`, timeout global, PII-free trace, minuta neutra apenas em `Diverge`).
- Classificador ML clássico calibrado (`TF-IDF + LogReg` treinado em `evals/` isolado, inferência `numpy` pura `< 1 ms`, holdout anti-leakage + teste *shortcut learning* formal vs. WhatsApp).
- Persistência SQLite WAL, `Idempotency-Key` escopada por usuário (`409 Conflict`), paginação por cursor (API + UI `"Carregar mais"`) e drill real de Backup & Restore (`sqlite3.Connection.backup()` + SHA-256).
- Auth `Argon2id` (fora do event loop via `asyncio.to_thread`, hash dummy contra *timing oracle*), rate limit `429`, cookies `HttpOnly; SameSite=Strict`, anti-IDOR e `DELETE /api/v1/auth/me`.
- Segurança multimodal: magic bytes, limite `Content-Length` (`413`), `BoundedSemaphore` pré-body (`503 Retry-After: 5`), EXIF/GPS/XMP/VP8X stripper em bytes (idempotente via `Hypothesis`).
- AI Gateway: cache LRU+TTL limitado, circuit breaker `half-open`, `LLM_MODE=off|shadow|on`, `LLM_STUB_DELAY_MS`, *fail-closed* Groq sem ZDR e spans OpenTelemetry por etapa.
- Fuzzing de contrato OpenAPI (**`Schemathesis`**, estritamente com `provider="stub"`, zero HTTP `500`, RFC 9457 nos `4xx`).
- Interface React/TS: 4 estados (`loading`, `empty`, `error`, `success`), tema claro/escuro, exclusão LGPD com confirmação, **Playwright E2E completo (10 testes desktop + mobile)** + **`axe-core` WCAG 2.2 AA** e **Lighthouse CI (público e autenticado, `≥ 90`)**.

## Matriz requisito -> teste -> comando

| Área | Tipo | Arquivo | Comando |
|---|---|---|---|
| Domínio, RAG híbrido & ML | Unidade | `tests/unit/test_*.py` | `uv run pytest tests/unit` |
| Property-based (Decimal + bytes) | Hypothesis | `tests/unit/test_property_based.py` | `uv run pytest tests/unit/test_property_based.py` |
| Fuzzing OpenAPI (stub) | Schemathesis | `tests/integration/test_contract_fuzz.py` | `uv run pytest tests/integration/test_contract_fuzz.py` |
| Multiagente, PR 1/2 & API | Integração | `tests/integration/test_*.py` | `uv run pytest tests/integration` |
| AppSec / Hardening | Segurança | `tests/security/test_*.py` | `uv run pytest tests/security` |
| Evals Nível 1 (`50/60`, piso `83.33%`) | Eval offline | `evals/run_evals.py` | `make evals` |
| Evals Nível 2 (RAGAS-inspired) | Eval semântico | `evals/run_level2_ollama.py` | `uv run python evals/run_level2_ollama.py --mode deterministic\|ollama` |
| Clean Arch | Fitness function | `pyproject.toml` | `uv run lint-imports` |
| UI (4 estados + cursor) | Componente | `apps/web/src/App.test.tsx` | `npm --prefix apps/web test` |
| E2E completo + WCAG 2.2 AA | Browser | `apps/web/e2e/app.spec.ts` | `npm --prefix apps/web run test:e2e` |
| Performance & UX Web | Lighthouse CI | `apps/web/scripts/run-lighthouse.mjs` | `npm --prefix apps/web run test:lhci` |
| Container + CVE | CI | `.github/workflows/ci.yml` | Job `docker-trivy` |
| Performance & degradação | Carga/Spike/Fallback | `scripts/k6-load-test.js` | `make perf PROFILE=smoke\|load\|spike\|degraded_off\|degraded_slow` |

## Cobertura por módulo crítico (`[Medido]` `v1.2.1`, global `94.47%`)
| Módulo | Cobertura | Observação |
|---|---|---|
| `infrastructure/ai_gateway.py` | **`96%`** | HTTP Ollama/Groq mockado, LRU/TTL, breaker `half-open`, cota, kill switch e erros de `load_verified_prompts` |
| `infrastructure/pdf_extractor.py` | **`97%`** | Vazio, `> 5 MB`, magic `%PDF-`, corrompido, PDF nativo válido e PDF em branco (scan) |
| `infrastructure/auth_repo.py` | **`98%`** | Login, senha errada, e-mail inexistente (dummy hash), rehash Argon2id e sessão expirada |
| `api/auth_routes.py` | **`93%`** | `/register`, duplicado (`422`), `/login`, `/logout`, `/me`, `DELETE /me` e opt-in `Fly-Client-IP` |
| `application/audit_graph.py` | **`97%`** | Costura `ClauseRiskTopic` `Literal`, paralelismo, `fin_queries`, timeout, orçamento e fallback |
| `infrastructure/clause_classifier.py` | **`97%`** | Validação `.sha256`, rótulos válidos, negações e roteamento real no grafo |
| `infrastructure/legal_rag.py` | **`93%`** | `threading.Lock`, busca híbrida, fallback vetorial coerente `1024-d` e recuperação pós-cooldown |
| `infrastructure/embeddings.py` | **`90%`** | `HashNgramEmbedder`, `OllamaEmbedder`, `TransientEmbeddingError` e cooldown |

## Risco residual conhecido do fuzzing (`Schemathesis`)
- `/api/v1/vistoria/comparar` (upload multipart de imagens) é ignorado no loop automático do `Schemathesis` porque o schema de `multipart/form-data` com até 5 pares de arquivos gera payloads binários incompatíveis com o modo `positive`. **Mitigação compensatória:** coberto por `tests/security/test_phase3_security.py`, `tests/unit/test_property_based.py` (fuzzing de bytes arbitrários em `sanitize_image_bytes` + idempotência JPEG/WebP `VP8X`) e Playwright E2E (upload sintético JPEG/WebP real).

## Critérios objetivos de aprovação
- `ruff check`, `ruff format --check`, `mypy --strict`, `lint-imports`, `bandit` (`0 issues`), `gitleaks` (`0 leaks`), `tsc` e `eslint` verdes.
- `pytest` com **`fail_under = 85%`** (offline: `HF_HUB_OFFLINE=1`).
- `evals` Nível 1 com **`50/60`** (`piso_conhecido: 83.33%`; `10` consultas leigas sem overlap lexical registradas em `FALHAS_CONHECIDAS`) e checksum `evals/holdouts.sha256.json` íntegro.
- `Schemathesis` (stub) sem HTTP `500` e com RFC 9457 (`title`, `status`, `detail`) em todo `4xx`.
- Playwright + `axe-core` **`10/10`** sem violações `critical`/`serious` em tema claro e escuro (desktop e mobile).
- Lighthouse CI **`≥ 90`** em Performance, Accessibility, Best Practices e SEO nas telas pública e autenticada.
- `git diff --exit-code openapi.json apps/web/src/api/schema.d.ts` limpo e `SMOKE NO-DEV OK`.
