# Changelog — Inquilino Certo

Todas as mudanças relevantes do projeto estão documentadas neste arquivo (SemVer).

## [1.2.1] — 2026-12-22

Correções cirúrgicas da auditoria pós-`v1.2.0` e alinhamento com `samucabsb/development_guidelines` (`56529ce`, PR #11).

### PR #10 — `fix/audit-v121-seams-fallback-coverage`
- **Costura ML ↔ Grafo (`ClauseRiskTopic` `Literal`):** tipo literal compartilhado entre `application/audit_types.py`, `infrastructure/clause_classifier.py` (validação fail-closed de rótulos) e `application/audit_graph.py` (`286 LOC ≤ 300`), ativando roteamento real de queries para `dupla_garantia`, `condominio_extra`, `indexacao_proibida` e `multa_abusiva` + mesclagem das `fin_queries` de `audit_contract_deterministic`. Teste de costura real adicionado.
- **Fallback vetorial coerente & cooldown (`embeddings.py` + `legal_rag.py`):** `OllamaEmbedder` agora preserva dimensão estabelecida na subida, levanta `TransientEmbeddingError` em falha de runtime (evitando comparar `1024-d` contra `768-d`), entra em cooldown (`30s`) e tenta recuperação automática. `LegalRagIndex._search_dense` mantém espaço de fallback `1024-d` coerente sob demanda.
- **Event loop limpo (`audit_routes.py`):** `GET /api/v1/rag/buscar` passou a usar `await asyncio.to_thread(rag.search, ...)`.
- **Cobertura por módulo crítico (`95 → 111 passed`, `89.45% → 94.47%`):** `ai_gateway.py` (`66% → 96%`), `pdf_extractor.py` (`42% → 97%`), `auth_repo.py` (`80% → 98%`), `auth_routes.py` (`89% → 93%`), `embeddings.py` (`82% → 90%`), `audit_graph.py` (`97%`), `clause_classifier.py` (`97%`).
- **Evals discriminativos & holdout pequeno (`golden_dataset.json`, `55` casos):** `12` novas perguntas leigas (`subtipo: "leigo"`) expuseram honestamente o limite lexical (`BM25`/`RRF+hash`: `2/12`, `hash-ngram`: `0/12`, `RRF+nomic-embed-text`: `3/12`), travadas na catraca `FALHAS_CONHECIDAS` / `PISO_CONHECIDO = 50/60 (83.33%)`. Holdout ML agora reporta `Acc=33/36 (±2.8%/caso) | F1=0.91 | Shortcut=11/12`.
- **Docs & Day 2:** risco residual de `Schemathesis` (`/api/v1/vistoria/comparar`) documentado em `docs/plano-de-testes.md` e separação explícita **Repositório/CI vs Operação Day 2** em `docs/checklist-release.md`.

## [1.2.0] — 2026-12-21

Evolução de Engenharia de IA e Testes Avançados mantendo o Tier **`T3` + Condicional Multimodal** (zero `T4`: sem Airflow, MLflow server, Redis/Celery, Qdrant nem Kubernetes).

### PR 6 — `feat/hybrid-rag-corpus` (`959471a`)
- **Corpus oficial ampliado (`108` artigos, `88.148 bytes`):** re-extraído do Planalto compilado (`60` Lei nº 8.245/1991 + `48` Código Civil incluindo Condomínio Edilício `1.331–1.358`), zero `[...]` e SHA-256 atualizado (`3593a76b...`).
- **RAG Híbrido Real (`BM25` + `numpy` denso + `RRF`):** `infrastructure/embeddings.py` (`HashNgramEmbedder` explicitamente rotulado como baseline `lexical_subword_offline` + `OllamaEmbedder` com `nomic-embed-text` Apache-2.0, `batch_size=16`, `min_similarity=0.60`) e `GET /api/v1/rag/buscar?mode=hybrid|bm25|dense`.
- **Benchmark comparativo 4 vias:** `BM25` `MRR=0.9056` → `RRF (BM25 + hash-ngram)` **`Recall@5=100.00% | MRR=0.9778 | OOS_Reject=100.00%`**.

### PR 7 — `feat/multiagent-audit-graph` (`d5b9a58`)
- **Grafo multiagente tipado (`application/audit_graph.py`, `291 LOC ≤ 300`):** 4 nós (`triador_guardrail`, `pesquisador_legal` + `agente_financeiro` em paralelo via `asyncio.gather`, `redator_neutro` em chamada única apenas em `Diverge`, e `validador_neutralidade`), spans OTel `agent.<nome>`, orçamento `max_steps`, timeout global (`50s` alinhado ao `AbortController` de `55s`) e fallback determinístico.
- **Domínio, prompts e UI:** `detect_caucao_excessiva()`, `enforce_neutral_language()`, `prompts/redator_minuta.md` (estático→variável sem timestamp no prefixo), `AuditTracePanel.tsx`, `DraftNoticeCard.tsx` e `ContratoAuditForm.tsx` (`247 LOC ≤ 250`).

### PR 8 — `feat/ml-classifier-evals-v2` (`652a460`)
- **Classificador ML clássico calibrado (`numpy` puro, `.sha256` fail-closed):** treinado no projeto isolado `evals/` (`uv.lock` próprio com `scikit-learn`/`scipy` fora da imagem Docker) sobre `clause_dataset.json` (com negações explícitas e `12` pares formal/WhatsApp travados em `evals/holdouts.sha256.json`). Artefato `data/clause_classifier.json` (`49,5 KB`, `0,089–0,098 ms`, `F1=0.9060`, `Brier=0.1004`, `ECE=0.0539`, `ShortcutAgree=91,67%`, `HC_Err=0`).
- **Evals em 2 níveis:** Nível 1 (`evals/run_evals.py`, `48/48`) + Nível 2 (`evals/run_level2_ollama.py` + `.github/workflows/eval.yml`, métricas inspiradas no RAGAS separando métricas determinísticas vs. juiz LLM com disclosure de *self-preference bias* e licença não comercial do `qwen2.5vl:3b`).
- **Correção de concorrência SQLite (pega pelo CI):** `threading.Lock` em `LegalRagIndex` (`legal_rag.py`) protegendo a conexão `:memory:` FTS5 durante fan-out paralelo + teste de regressão `test_hybrid_rag_concurrent_searches_are_thread_safe`.

### PR 9 — `test/advanced-qa-v120`
- **Property-based & Contract Fuzzing:** `tests/unit/test_property_based.py` (`Hypothesis` sobre `reajuste`, `multa_rescisao`, `atraso` e stripper EXIF/WebP `VP8X` em bytes) + `tests/integration/test_contract_fuzz.py` (`Schemathesis` estritamente em `stub`, zero HTTP `500`, RFC 9457 em todos os `4xx`).
- **E2E completo, UX mobile & Lighthouse CI:** paginação por cursor na UI (`HistoricoPanel.tsx` `"Carregar mais"` + teste Vitest), correção de estouro horizontal mobile (`minmax(0, 1fr)` + `overflow-wrap: anywhere` em `.auth-row .field-hint`), Playwright **`10/10`** (desktop + mobile cobrindo Auth → HITL multiagente → Vistoria JPEG/WebP → Histórico por cursor → exclusão LGPD + `axe-core` claro/escuro) e Lighthouse CI (`apps/web/scripts/run-lighthouse.mjs`) em **público e autenticado** (`≥ 90` nas 4 categorias).
- **Resiliência `k6` & anti-doc-drift:** `LLM_STUB_DELAY_MS` para simulação de timeout/fallback no `stub`, `scripts/k6-load-test.js` com 8 queries híbridas rotativas + perfis `smoke`, `load`, `spike`, `degraded_off` e `degraded_slow`, e alinhamento integral para `1.2.0`.

## [1.1.0] — 2026-12-20

### PR 1 — `fix/p0-p1-corpus-runtime-ux` (`b9dafb3`)
- **Corpus legal vigente:** re-extraído de `l8245compilado.htm` (`30` artigos, `Art. 4º` Lei nº 12.744/2012 com parágrafo único de transferência, `Art. 22` e `Art. 23` completos sem `[...]`, adicionado `Art. 38`, zero ruído de `SEÇÃO`/`CAPÍTULO`).
- **Resiliência & Runtime:** cache LRU+TTL limitado e circuit breaker com cooldown/`half-open` em `ai_gateway.py`; Prometheus `/metrics` usando template de rota; `Argon2id` e `pypdf` movidos para `asyncio.to_thread`; prompts carregados 1× no `lifespan` com verificação SHA-256 (`prompts/extrair_contrato.md` removido).
- **AppSec, HITL & Contratos:** texto redigido completo no fluxo HITL (com flag `texto_truncado`), validação de `citacoes_ids` contra `<evidencias_legais>`, poda de IPs expirados em `_auth_attempts`, hash dummy contra *timing oracle* no login, teto `Content-Length` (`413`) na vistoria, limpeza de flags `VP8X` em WebP, `Idempotency-Key` escopada por usuário (`409 Conflict`) e paginação por cursor em `/api/v1/simulacoes`.
- **Domínio, RAG & Arquitetura:** preservação de números curtos de artigo (`art 4`, `art 38`), filtro de negações anti-falso-positivo, substituição de `except Exception` por `InvalidOperation`, formatação BRL PT-BR no domínio, orquestração extraída para `application/audit_use_cases.py`, `tokens.css` dividido (`tokens.css` + `base.css` + `components.css`), `VistoriaPairCard.tsx` extraído e botão de exclusão LGPD em `AuthBar.tsx`.

### PR 2 — `chore/evals-ci-t3-anti-drift`
- **Evals:** Golden Set expandido para `26` casos (`29` checks totais com JPEG EXIF, WebP `VP8X` e allowlist de citações) + `holdouts.sha256.json` atualizado + catraca `piso_conhecido`/`FALHAS_CONHECIDAS`.
- **Observabilidade & Controles:** spans OpenTelemetry reais (`http.request`, `rag.search`, `ai.complete_json`), `LLM_MODE=off|shadow|on`, cabeçalho `Content-Security-Policy` e `fail_under = 85` no `pytest`.
- **CI T3 & Anti-Drift:** drill real com `sqlite3.Connection.backup()` sobre os repositórios reais, `gitleaks`, `docker build` + `trivy` (`@sha256:`), Dependabot semanal, Playwright + `axe-core` em claro/escuro + fluxo de erro, e alinhamento documental para `1.1.0`.

## [1.0.0] — 2026-12-20

Conclusão da jornada planejada (Fases 1, 2 e 3 — Tier `T3` + Condicional Multimodal). **Não há Fase 4 (`T4`):** Airflow, MLflow, Redis/Fila, Kafka e Kubernetes permanecem intencionalmente fora do escopo até existir gatilho numérico real.

### Fase 3 — Vistoria Inteligente Multimodal (`036a1c3`)
- Validação de magic bytes (`JPEG`, `PNG`, `WebP`, máx. `4 MB`) e remoção de metadados **EXIF/GPS/XMP/COM** em nível de bytes (stdlib puro, zero `Pillow`/`libvips`).
- `asyncio.BoundedSemaphore` adquirido **antes** de ler multipart (`503 Retry-After: 5` em RFC 9457).
- Short-circuit `SHA-256` para fotos idênticas (`Confere` sem acionar LLM de visão).
- Relatório objetivo de contestação (Lei nº 8.245/1991, art. 23, III) com cópia em Markdown, download JSON e impressão nativa A4 (`@media print`).
- Aba **Vistoria** no frontend React/TS com até 5 pares de fotos e preview seguro (`revokeObjectURL`).

### Fase 2 — Promoção `T2` → `T3` (`89f75a1`)
- Base legal oficial **SQLite FTS5/BM25** verificada por SHA-256 (`29` artigos do Planalto: Lei nº 8.245/1991 + Código Civil).
- **AI Gateway *fail-closed*** (`ollama`, `groq` travado por `ALLOW_EXTERNAL_LLM` + `LLM_ZDR_CONFIRMED`, e `stub` determinístico) com cache exato SHA-256, cotas, circuit breaker e kill switch.
- Fluxo de auditoria de contrato (texto ou PDF nativo `%PDF-`) com redaction de PII, isolamento anti-*prompt-injection* e **confirmação humana obrigatória (HITL)**.
- Autenticação forte (`Argon2id`, sessões opacas SHA-256, cookies `HttpOnly; SameSite=Strict`, anti-IDOR, exclusão LGPD).
- Observabilidade real no runtime (`opentelemetry-sdk` + `prometheus-client` em `/metrics`), `evals/` isolados com lock SHA-256, `bandit`, `SECURITY.md`, `CODEOWNERS` e `docs/ripd.md`.

### Fase 1 — MVP Determinístico `T2` (`2f3c6be`, `f2ff355`)
- Motor determinístico (`Decimal` + `ROUND_HALF_UP`, zero `float`): reajuste anual (snapshot BCB IPCA/IGP-M com SHA-256), multa proporcional de rescisão (art. 4º) e encargos de atraso.
- API FastAPI com DTOs `frozen=True, extra="forbid"`, RFC 9457, SQLite WAL, idempotência, logs JSON sem PII, `/health/live`, `/health/ready`, `/status`.
- Frontend React + TypeScript + Vite com tipos gerados do OpenAPI (`openapi-typescript`), 4 estados de UI e `WCAG 2.2 AA`.
