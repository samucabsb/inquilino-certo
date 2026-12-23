# Checklist de Release Readiness (`v1.2.1` + Day 2) — Inquilino Certo

- **Tier final:** `T3` + Condicional Multimodal (PRs #1–#13 + Day 2 em produção real)
- **Por que NÃO há `T4`:** sem gatilho medido para Airflow 3, MLflow server, Redis/Celery, Qdrant/pgvector, Kafka ou Kubernetes (regras de `core/01`, [`ADR-0004`](../specs/adr/0004-rag-hibrido-e-multiagentes.md) e [`ADR-0005`](../specs/adr/0005-day2-producao-t3.md)).
- **Data:** 2026-12-23
- **Status Go/No-Go:** **GO** (staging + produção ativos em `LLM_PROVIDER=stub` com smoke, rollback e backup verificados).

## 1. Engenharia de Repositório / CI (`[Medido]`)
- [x] **Corpus oficial & RAG Híbrido coerente:** `data/legal_corpus.json` (`108` artigos compilados do Planalto: `60` Lei nº 8.245/1991 + `48` Código Civil incl. Condomínio Edilício `1.331–1.358`, `88.148 B`, SHA-256 `3593a76bb3147cdc2fe5e88857f4890bbe380271e966ba260656e072aea0ffb0`). `LegalRagIndex` thread-safe (`threading.Lock`), offload `asyncio.to_thread` em `/api/v1/rag/buscar`, fallback vetorial `1024-d` coerente + cooldown `30s` e recuperação automática no `OllamaEmbedder`.
- [x] **Benchmark RAG discriminativo (`42` queries, `3` fora de escopo):**
  - `BM25`: `32/42 (76.2%) | MRR=0.694 | OOS=100%` (`artigo_exato=13/13`, `semantica_legal=17/17`, `leigo=2/12`).
  - `hash-ngram` (lexical offline): `28/42 (66.7%) | MRR=0.625 | OOS=100%` (`artigo_exato=13/13`, `semantica_legal=15/17`, `leigo=0/12`).
  - `RRF (BM25 + hash-ngram)` *(default offline/CI)*: **`32/42 (76.2%) | MRR=0.734 | OOS=100%`** (`leigo=2/12`).
  - `nomic-embed-text` (Ollama Apache-2.0): `27/42 (64.3%) | MRR=0.595 | OOS=100%` (`leigo=2/12`).
  - `RRF (BM25 + nomic-embed-text)`: `31/42 (73.8%) | MRR=0.698 | OOS=100%` (**`leigo=3/12`**).
- [x] **Grafo multiagente paralelo & ML calibrado (costura tipada):** `ClauseRiskTopic` `Literal` compartilhado entre `audit_types.py`, `clause_classifier.py` e `audit_graph.py` (`286 LOC ≤ 300`). Classificador (`49,5 KB`, `.sha256` fail-closed, `~0,2 ms`): **`Acc=33/36 (±2.8%/caso) | F1=0.91 | Brier=0.100 | Shortcut=11/12 | HC_Err=0`**.
- [x] **Evals Nível 1 & Nível 2:** `evals/run_evals.py` (**`50/60`**, `piso_conhecido: 83.33%`, `10` consultas leigas em `FALHAS_CONHECIDAS`); `evals/run_level2_ollama.py` (métricas inspiradas no RAGAS com disclosure de *self-preference bias* e licença não comercial de `qwen2.5vl:3b`).
- [x] **Property-Based (`Hypothesis`) & Fuzzing (`Schemathesis`):** `6` suítes `Hypothesis` + `Schemathesis` (`provider="stub"`, `0` HTTP `500`, RFC 9457 em todos os `4xx`).
- [x] **QA E2E & Lighthouse CI:** Playwright **`10/10`** (`24.4s`, desktop + mobile, `axe-core` claro/escuro WCAG 2.2 AA, Auth → HITL → Vistoria → Cursor → LGPD); Lighthouse CI **Público** `100/100/96/100` • **Autenticado (sintético)** `100/100/96/100`.
- [x] **Performance local (`k6`, 8 queries híbridas rotativas + fallback):** `smoke` 1w `P95=12.99 ms` (`0%` erro), `load` 2w `P95=32.07 ms` (`138.4 RPS`, `0%` erro), `spike` 2w `P95=169.09 ms` (`157.4 RPS`, `0%` erro), `degraded_off` `P95=23.97 ms` (`100%` fallback), `degraded_slow` `P95=207.44 ms` (`100%` fallback).
- [x] **Lint, tipos, arquitetura, segurança & cobertura (`PR #11–#12`):** `ruff` (`0`, `93` arquivos), `mypy --strict` (`0`, `70` arquivos), `import-linter` (`3 kept, 0 broken`), `bandit -r src` (`0`), `pip-audit` (`0`), `pytest --cov-fail-under=85` (**`125 passed`**, **`94.91%` global** — `metrics 100%`, `prompt_loader 100%`, `app 98%`, `ai_gateway 96%`), `SMOKE NO-DEV OK`, `openapi.json` (`1.2.1`, `54.239 B`) ↔ `schema.d.ts` sincronizados.

## 2. Maturação Operacional (Day 2 — `[Medido]` em produção real)
- [x] **Deploy `staging` + `produção` (Build Once, Promote Many):** Fly.io `iad`, volumes criptografados `ic_data_staging`/`ic_data` em `/data` (`UID 10001`), guarda *fail-closed* bloqueando `qwen2.5vl*` fora de `local`, Environment `production` com *Required Reviewer*. CD verde em [`51382607008`](https://github.com/samucabsb/inquilino-certo/actions/runs/51382607008) (`staging`: https://inquilino-certo-staging.fly.dev · `produção`: https://inquilino-certo.fly.dev).
- [x] **Drill real de Rollback (`staging`):** dry-run [`51383396516`](https://github.com/samucabsb/inquilino-certo/actions/runs/51383396516), revert `sha-e6d71f4 → sha-7dd3595` em **`32.7s`** ([`51383543206`](https://github.com/samucabsb/inquilino-certo/actions/runs/51383543206)) e recuperação em **`40.1s`** ([`51383657496`](https://github.com/samucabsb/inquilino-certo/actions/runs/51383657496)) — ambos com `smoke_deploy.py` OK.
- [x] **Drill real de Backup & Restore:** snapshot nativo Fly.io `vs_LG2pBAQn9N3TgJ3ab8ZZ` (`33 MiB`, retenção 5d) + `backup-drill.yml` ([`51383390322`](https://github.com/samucabsb/inquilino-certo/actions/runs/51383390322)) validando `sqlite3.Connection.backup()`, SHA-256 e restore descartável (zero artifact público). Runbook em [`docs/runbook-backup-restore.md`](runbook-backup-restore.md).
- [x] **`k6 smoke` real em produção (`BR → iad`):** `249/249` checks (`100%`), `0.00%` erro, `12.17 req/s`, `min=183.77 ms | med=197.86 ms | P95=222.01 ms | P99=306.86 ms` ([relatório completo](drills/2026-12-rollback-restore-drill.md)).
- [x] **Roteiro de usabilidade preparado:** [`docs/roteiro-usabilidade.md`](roteiro-usabilidade.md) pronto para aplicar com 3–5 pessoas leigas (dados sintéticos).
- [ ] *(Futuro — gatilho de tráfego real)* Ligar `OTEL_EXPORTER_OTLP_ENDPOINT` em collector real (ex.: Grafana Cloud Tempo free tier) — código e dependência já prontos no PR #12.
- [ ] *(Futuro — pós-coleta de usabilidade)* Evoluir busca semântica para consultas leigas (`leigo: 2/12`) com frases reais coletadas e/ou embedding multilíngue (`bge-m3`).
- [ ] *(Futuro — usuários reais)* Upload automático criptografado (`age`) de backup para Cloudflare R2 / Backblaze B2.
