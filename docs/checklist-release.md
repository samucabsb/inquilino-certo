# Checklist de Release Readiness (`v1.2.0`) — Inquilino Certo

- **Tier final:** `T3` + Condicional Multimodal (PRs 6, 7, 8 e 9 concluídos)
- **Por que NÃO há `T4`:** sem gatilho medido para Airflow 3, MLflow server, Redis/Celery, Qdrant/pgvector, Kafka ou Kubernetes (regras de `core/01` e `specs/adr/0004-rag-hibrido-e-multiagentes.md`).
- **Data:** 2026-12-22

## Go / No-Go (`[Medido]`)
- [x] **Corpus oficial & RAG Híbrido:** `data/legal_corpus.json` (`108` artigos compilados do Planalto: `60` Lei nº 8.245/1991 + `48` Código Civil incl. Condomínio Edilício `1.331–1.358`, `88.148 B`, SHA-256 `3593a76bb3147cdc2fe5e88857f4890bbe380271e966ba260656e072aea0ffb0`). Busca híbrida `BM25 + numpy + RRF` com `threading.Lock`: **`Recall@5=100.00% | MRR=0.9778 | OOS_Reject=100.00%`** (vs `BM25` puro `MRR=0.9056` e `hash-ngram` lexical/subword offline `MRR=0.8750`; `nomic-embed-text` Apache-2.0 `RRF MRR=0.9167`).
- [x] **Grafo multiagente paralelo & ML calibrado:** `application/audit_graph.py` (`291 LOC ≤ 300`, 4 nós com `asyncio.gather`, spans OTel `agent.<nome>`, `max_steps`, timeout `50s` alinhado ao `AbortController` de `55s`, minuta neutra apenas em `Diverge`); `data/clause_classifier.json` (`49,5 KB` / `50.703 B`, `.sha256` obrigatório fail-closed, `0,09 ms`, `F1=0.9060`, `Brier=0.1004`, `ECE=0.0539`, `ShortcutAgree=91,67%`, `HC_Err=0`).
- [x] **Evals Nível 1 & Nível 2:** `evals/run_evals.py` (**`48/48 (100.00%)`**, holdouts LF SHA-256 travados); `evals/run_level2_ollama.py` (métricas inspiradas no RAGAS, separando determinísticas vs juiz LLM com disclosure de *self-preference bias* e licença não comercial de `qwen2.5vl:3b`): determinístico **PASS**, Ollama local real (`2` casos, `0` erros, `faithfulness=1.0`, `answer_relevancy=1.0`, `noise_floor stability=1.0`, `P50=15,3 s`, `P95=33,6 s`).
- [x] **Property-Based (`Hypothesis`) & Fuzzing (`Schemathesis`):** `6` suítes `Hypothesis` (`reajuste`, `multa_rescisao`, `atraso`, bytes arbitrários + idempotência JPEG EXIF / WebP `VP8X`) e fuzzing `Schemathesis` (`provider="stub"`, **`0` HTTP `500`**, RFC 9457 em todos os `4xx`).
- [x] **QA E2E & Lighthouse CI:** Playwright **`10/10`** (`24.4s`, desktop + mobile, `axe-core` claro/escuro WCAG 2.2 AA, Auth → HITL multiagente → Vistoria JPEG/WebP → Histórico por cursor → exclusão LGPD, bug de estouro mobile corrigido com `minmax(0, 1fr)` + `overflow-wrap: anywhere`). Lighthouse CI (`≥ 90` em todas as 4 categorias): **Público** `Perf=100 / A11y=100 / BP=96 / SEO=100` • **Autenticado (sintético)** `Perf=100 / A11y=100 / BP=96 / SEO=100`.
- [x] **Performance & degradação (`k6`, 8 queries híbridas rotativas + fallback):**
  - `smoke` (1 worker, `10 VU / 20s`): `487/487` (`0.00%` erro), `med=5.24 ms`, **`P95=12.99 ms`**, `P99=29.37 ms`.
  - `load` (2 workers, `50 VU / 70s`): `9.711/9.711` (`138.4 RPS`, `0.00%` erro), `med=4.91 ms`, **`P95=32.07 ms`**, `P99=152.22 ms` *(baseline 1 worker satura em `116.8 RPS`, `P95=202.37 ms`, `P99=501.98 ms`)*.
  - `spike` (2 workers, `100 VU / 50s`): `7.884/7.884` (`157.4 RPS`, `0.00%` erro), `med=16.90 ms`, **`P95=169.09 ms`**, `P99=304.66 ms`.
  - `degraded_off` (`LLM_MODE=off`, `10 VU / 15s`): `350/350` (`1.050/1.050` checks `100%`, `0.00%` erro), `P95=23.97 ms`, `provider_usado=deterministic_fallback`.
  - `degraded_slow` (`LLM_STUB_DELAY_MS=300`, `timeout=0.10s`, `5 VU / 15s`): `100/100` (`300/300` checks `100%`, `0.00%` erro), `P95=207.44 ms`, `provider_usado=deterministic_fallback`.
- [x] **Lint, tipos, arquitetura, segurança & testes offline:** `ruff check` / `ruff format --check` (**0 erros**), `mypy --strict` (**0 erros**, 60 arquivos), `import-linter` (**`3 kept, 0 broken`**), `bandit -r src` (**0 issues**), `pytest --cov-fail-under=85` (**95 passed**, **89.45%** cobertura), `vitest` (**5 passed**), `npm audit --omit=dev --audit-level=high` (**0 vulnerabilities**), `SMOKE NO-DEV OK`, `openapi.json` (`54.239 B`, `1.2.0`) ↔ `schema.d.ts` sincronizados.

## Pendências conscientes (fora deste ambiente local)
- [ ] Abrir e fazer merge do PR 9 (`test/advanced-qa-v120`) validando os jobs do CI (`backend`, `frontend`, `e2e-a11y` com Lighthouse CI e `docker-trivy`).
- [ ] Criar tag anotada `v1.2.0` após o merge na `main`.
- [ ] Configurar `staging` + deploy no PaaS gerenciado (`Cloud Run` / `Fly` / `Railway`) com `APP_ENV=production`, `CORS_ORIGINS` explícito e segredos separados.
