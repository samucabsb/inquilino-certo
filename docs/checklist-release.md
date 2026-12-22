# Checklist de Release Readiness (`v1.2.1`) — Inquilino Certo

- **Tier final:** `T3` + Condicional Multimodal (PRs 6–10 concluídos)
- **Por que NÃO há `T4`:** sem gatilho medido para Airflow 3, MLflow server, Redis/Celery, Qdrant/pgvector, Kafka ou Kubernetes (regras de `core/01` e `specs/adr/0004-rag-hibrido-e-multiagentes.md`).
- **Data:** 2026-12-22

## 1. Engenharia de Repositório / CI (`[Medido]`)
- [x] **Corpus oficial & RAG Híbrido coerente:** `data/legal_corpus.json` (`108` artigos compilados do Planalto: `60` Lei nº 8.245/1991 + `48` Código Civil incl. Condomínio Edilício `1.331–1.358`, `88.148 B`, SHA-256 `3593a76bb3147cdc2fe5e88857f4890bbe380271e966ba260656e072aea0ffb0`). `LegalRagIndex` thread-safe (`threading.Lock`), offload `asyncio.to_thread` em `/api/v1/rag/buscar`, fallback vetorial `1024-d` coerente + cooldown `30s` e recuperação automática no `OllamaEmbedder`.
- [x] **Benchmark RAG discriminativo (`42` queries, `3` fora de escopo):**
  - `BM25`: `32/42 (76.2%) | MRR=0.694 | OOS=100%` (`artigo_exato=13/13`, `semantica_legal=17/17`, `leigo=2/12`).
  - `hash-ngram` (lexical offline): `28/42 (66.7%) | MRR=0.625 | OOS=100%` (`artigo_exato=13/13`, `semantica_legal=15/17`, `leigo=0/12`).
  - `RRF (BM25 + hash-ngram)` *(default offline/CI)*: **`32/42 (76.2%) | MRR=0.734 | OOS=100%`** (`leigo=2/12`).
  - `nomic-embed-text` (Ollama Apache-2.0): `27/42 (64.3%) | MRR=0.595 | OOS=100%` (`leigo=2/12`).
  - `RRF (BM25 + nomic-embed-text)`: `31/42 (73.8%) | MRR=0.698 | OOS=100%` (**`leigo=3/12`**).
- [x] **Grafo multiagente paralelo & ML calibrado (costura tipada):** `ClauseRiskTopic` `Literal` compartilhado entre `audit_types.py`, `clause_classifier.py` e `audit_graph.py` (`286 LOC ≤ 300`), roteando queries reais para os 4 tópicos de risco + `fin_queries`. Classificador (`49,5 KB`, `.sha256` fail-closed, `~0,2 ms`): **`Acc=33/36 (±2.8%/caso) | F1=0.91 | Brier=0.100 | Shortcut=11/12 | HC_Err=0`**.
- [x] **Evals Nível 1 & Nível 2:** `evals/run_evals.py` (**`50/60`**, `piso_conhecido: 83.33%`, `10` consultas leigas em `FALHAS_CONHECIDAS`); `evals/run_level2_ollama.py` (métricas inspiradas no RAGAS, separando determinísticas vs juiz LLM com disclosure de *self-preference bias* e licença não comercial de `qwen2.5vl:3b`).
- [x] **Property-Based (`Hypothesis`) & Fuzzing (`Schemathesis`):** `6` suítes `Hypothesis` + `Schemathesis` (`provider="stub"`, `0` HTTP `500`, RFC 9457 em todos os `4xx`; risco residual de `/api/v1/vistoria/comparar` documentado em `docs/plano-de-testes.md`).
- [x] **QA E2E & Lighthouse CI (`v1.2.0` → `v1.2.1`, SPA inalterado em comportamento):** Playwright **`10/10`** (`24.4s`, desktop + mobile, `axe-core` claro/escuro WCAG 2.2 AA, Auth → HITL → Vistoria → Cursor → LGPD); Lighthouse CI **Público** `100/100/96/100` • **Autenticado (sintético)** `100/100/96/100`.
- [x] **Performance & degradação (`k6`, 8 queries híbridas rotativas + fallback):** `smoke` 1w `P95=12.99 ms` (`0%` erro), `load` 2w `P95=32.07 ms` (`138.4 RPS`, `0%` erro), `spike` 2w `P95=169.09 ms` (`157.4 RPS`, `0%` erro), `degraded_off` `P95=23.97 ms` (`100%` fallback), `degraded_slow` `P95=207.44 ms` (`100%` fallback).
- [x] **Lint, tipos, arquitetura, segurança & cobertura por módulo:** `ruff` (`0`, `85` arquivos), `mypy --strict` (`0`, `63` arquivos), `import-linter` (`3 kept, 0 broken`), `bandit -r src` (`0`), `pytest --cov-fail-under=85` (**`111 passed`**, **`94.47%` global** — `ai_gateway 96%`, `pdf_extractor 97%`, `auth_repo 98%`, `auth_routes 93%`, `audit_graph 97%`, `clause_classifier 97%`, `legal_rag 93%`, `embeddings 90%`), `vitest` (`5 passed`), `npm audit --omit=dev --audit-level=high` (`0`), `SMOKE NO-DEV OK`, `openapi.json` (`1.2.1`, `54.239 B`) ↔ `schema.d.ts` sincronizados.

## 2. Maturação Operacional (Day 2 — ainda fora deste ambiente solo)
- [ ] Abrir e fazer merge do PR #10 (`fix/audit-v121-seams-fallback-coverage`) validando os 4/4 jobs do CI e criar tag `v1.2.1`.
- [ ] Subir `staging` + produção no PaaS gerenciado (`Cloud Run` / `Fly` / `Railway`) com volume persistente SQLite WAL, `APP_ENV=production`, `CORS_ORIGINS` explícito e segredos separados.
- [ ] Configurar collector **OTLP** real (ex.: Grafana Cloud / Tempo) e exercitar *rollback* real + restore de backup automatizado em ambiente de `staging`.
- [ ] Evoluir busca semântica para consultas leigas em PT-BR (expansão de consulta ou embedding multilíngue como `bge-m3`) quando houver gatilho real de tráfego.
