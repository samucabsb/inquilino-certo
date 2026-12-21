# Especificação — Fase 4 (`v1.2.0`): RAG Híbrido, Multiagentes, ML Leve, Evals 2 Níveis & QA Avançado

- **Status:** `[Aprovado]`
- **Data:** 2026-12-21
- **Base:** `v1.1.0` (`ab2b842`)
- **Tier mantido:** `T3` + Condicional Multimodal (`core/01`–`core/12`). **Zero `T4`.**

## Escopo e PRs Atômicos
- **PR 6 (`feat/hybrid-rag-corpus`):** esta spec, `ADR-0004`, corpus oficial ampliado (Planalto compilado: Lei nº 8.245/1991 + Código Civil arts. 389–413, 565–578 e Condomínio Edilício 1.331–1.358), busca híbrida (`SQLite FTS5/BM25` + vetorial denso `numpy` + `RRF`), modo de busca na API e benchmark comparativo de 4 vias.
- **PR 7 (`feat/multiagent-audit-graph`):** grafo multiagente tipado em `application/audit_graph.py` (`≤ 300 LOC`, paralelismo via `asyncio.gather`, spans OTel por nó, orçamento de passos, timeout global, minuta neutra opcional) e UI (`ContratoAuditForm.tsx ≤ 250 LOC` + `AuditTracePanel.tsx` + `DraftNoticeCard.tsx`).
- **PR 8 (`feat/ml-classifier-evals-v2`):** ambiente `evals/` isolado com `uv.lock` próprio, classificador clássico (`TF-IDF + LogisticRegression` calibrada em `scikit-learn`), inferência leve em `numpy` (`≤ 500 KB`, `.sha256` validado no startup), `evals/holdouts.sha256.json` + regra anti-leakage + negações explícitas + teste *shortcut learning*, e `eval.yml` Nível 2.
- **PR 9 (`test/advanced-qa-v120`):** `hypothesis`, `schemathesis` (estritamente com LLM `stub`), Playwright E2E ponta a ponta (claro + escuro), Lighthouse CI `≥ 90` (incluindo tela autenticada com dados sintéticos), `k6` (`smoke`/`load`/`spike` + `LLM_MODE=off` + cenário de stub lento) e anti-doc-drift `v1.2.0`.

## O que NÃO FAZ
- **Sem ferramentas `T4`:** Airflow, MLflow server, Redis/Celery, Qdrant/Chroma/pgvector ou Kubernetes.
- **Sem promessa de causa ganha** e sem substituir orientação jurídica profissional (`Confere | Diverge | Dados insuficientes`).
- **Sem persistência de contrato integral, fotos brutas ou PII** em logs/DB/trilha `steps[]`.
- **Sem Súmulas do STJ inventadas:** no PR 6, `scon.stj.jus.br/SCON/sumstj/` retornou HTTP `403` e `dadosabertos.web.stj.jus.br` retornou `0` pacotes de súmulas; inclusão adiada até existir fonte oficial automatizável e verificável.

## Licenças de Modelos & Rotulagem Honesta
| Modelo | Licença | Uso comercial | Tamanho aprox. | Papel |
|---|---|---|---|---|
| `nomic-embed-text` | **Apache-2.0** | Permitido | ~274 MB | Embeddings densos semânticos locais via Ollama |
| `qwen2.5vl:3b` | **Qwen Research License** | **Restrito (não comercial / pesquisa e avaliação)** | ~2,98 GB | Modelo local de chat/visão apenas em dev/eval |

- **Exigência para produção comercial:** substituir `qwen2.5vl:3b` por alternativa permissiva (ex.: `Qwen2.5-VL-7B-Instruct` Apache-2.0, `Llama-3.2-3B-Instruct` sob Llama Community ou API comercial com ZDR confirmado via `ALLOW_EXTERNAL_LLM=true` + `LLM_ZDR_CONFIRMED=true`).
- **`HashNgramEmbedder`:** explicitamente rotulado como **baseline lexical/subword offline (não semântico)** (`provider_kind="lexical_subword_offline"`). Nunca deve ser apresentado como embedding semântico.

## Requisitos Funcionais (`Dado / Quando / Então`)

### RF-15 — RAG Híbrido Real & Corpus Oficial Ampliado (PR 6)
- **Dado** `data/legal_corpus.json` extraído de `l8245compilado.htm` e `l10406compilada.htm` (incl. Condomínio Edilício `arts. 1.331–1.358`) com `SHA-256` canônico (`LF`), sem `[...]` nem ruído `SEÇÃO`/`CAPÍTULO`,
- **Quando** usuário consulta `GET /api/v1/rag/buscar?q=...&mode=hybrid|bm25|dense`,
- **Então** executa SQLite FTS5 (`BM25`), busca vetorial densa em memória (`numpy`) e `Reciprocal Rank Fusion (RRF, k=60)` com boost exato para números de artigo (`art 1336` e `art. 1.336`).
- **E** consultas fora de escopo retornam `[]` em todos os modos.
- **E** o benchmark em `evals/` compara explicitamente **4 vias**: **`BM25`** vs **`hash-ngram` (baseline lexical/subword offline)** vs **`nomic-embed-text` (denso semântico Ollama)** vs **`RRF`**, reportando `Context Recall@5`, `MRR` e taxa de rejeição fora de escopo.

### RF-16 — Grafo Multiagente Tipado com Estado & Paralelismo (PR 7)
- **Dado** cláusulas confirmadas em etapa HITL (`confirmado_pelo_usuario=true`),
- **Quando** `POST /api/v1/contratos/auditar` executa `application/audit_graph.py` (`≤ 300 LOC`, sem imports HTTP/SQLite),
- **Então**:
  1. `triador_guardrail` mascara PII, detecta *prompt injection* e classifica risco/tema (*fast-path* antes do LLM).
  2. `pesquisador_legal` (Tool RAG Híbrido) e `agente_financeiro` (Tool Determinística em `domain/`) rodam **em paralelo** via `asyncio.gather`.
  3. `validador_neutralidade` garante 100% dos `citacoes_ids` em `<evidencias_legais>`, bloqueia promessas de causa ganha e preserva veredito neutro.
  4. `redator_neutro` usa ordem **estático → variável** em `prompts/redator_minuta.md` (**sem timestamp no prefixo** para preservar *prefix cache*) e gera `minuta_notificacao` apenas em `Diverge` (ou em chamada única), sempre revisável (HITL).
- **E** retorna `steps[]` (agente, status, duração ms, tokens — **zero PII**), abre span OTel `agent.<nome>`, respeita `max_steps` e `global_timeout_s` (alinhado ao `AbortController` do frontend) e degrada para `deterministic_fallback` (HTTP `200`) se o LLM falhar.
- **E** `ContratoAuditForm.tsx` permanece **`≤ 250 LOC`** ao extrair `AuditTracePanel.tsx` e `DraftNoticeCard.tsx`.

### RF-17 — Classificador ML Clássico Calibrado & Anti-Atalho (PR 8)
- **Dado** `evals/clause_dataset.json` (incluindo **casos com negação explícita** e pares paralelos formal × informal) com split treino/holdout travado em `evals/holdouts.sha256.json` (**regra anti-leakage**: proibido ajustar hiperparâmetros/prompt lendo o holdout),
- **Quando** `evals/train_clause_classifier.py` treina `TF-IDF + LogisticRegression` calibrada (`scikit-learn` isolado em `evals/`) e exporta artefato `≤ 500 KB` + `.sha256`,
- **Então** o runtime carrega e valida o `.sha256` (*fail-closed* se adulterado) e executa inferência em **`numpy` puro (`< 1 ms` CPU)** no nó `triador_guardrail`.

### RF-18 — Evals em 2 Níveis Isolados (PR 8)
- **Nível 1 (`ci.yml`, offline, `HF_HUB_OFFLINE=1`):** holdouts SHA-256 (`LF`), benchmark RAG (`Recall@5`/`MRR`), grafo multiagente em modo `stub`, calibração/Brier e *shortcut learning* do classificador.
- **Nível 2 (`eval.yml`, `workflow_dispatch` ou mudança em `prompts/`/`data/`/`evals/`):**
  - Métricas explicitamente denominadas **métricas inspiradas no RAGAS** (`Faithfulness`, `Answer Relevancy`, `Context Recall@5`, `MRR`), **separando métricas determinísticas das métricas do LLM juiz**.
  - Documentação explícita de **self-preference bias** quando o juiz pertence à mesma família de modelo do gerador.
  - **Onde executa:** Ollama real roda **localmente ou em runner self-hosted** (com GPU/CPU dedicada); no runner GitHub-hosted sem GPU o `eval.yml` executa apenas o caminho determinístico/fallback explícito sem fingir resultado semântico.
  - Preserva relatórios históricos (`evals/reports/<timestamp>-<sha>.json`) como artefatos sem mascarar falhas.

### RF-19 — Testes Avançados, Lighthouse & `k6` (PR 9)
- **`hypothesis`:** propriedades de `Decimal`/centavos (`reajuste`, `multa_rescisao`, `atraso`) e fuzz de bytes em `image_sanitizer.py`.
- **`schemathesis`:** fuzzing de `openapi.json` **estritamente com LLM `stub`** (zero HTTP `500`, RFC 9457 em erros).
- **Playwright E2E + `axe-core` (claro e escuro):** Auth → Auditoria HITL + trilha multiagente + minuta → Vistoria com JPEG/WebP sintético → Histórico paginado por cursor → `DELETE /me`.
- **Lighthouse CI (`≥ 90`):** inclui também **tela autenticada com dados sintéticos**.
- **`k6` (`smoke`, `load`, `spike`):** valida `P95 < 150 ms` na busca híbrida + resiliência sob **`LLM_MODE=off`** e sob **stub lento** (simulando latência/timeout de provedor IA).
- **Pré-checagem de disco:** verificar espaço livre em `C:` antes de instalar pacotes pesados ou puxar modelos/browsers no ambiente local.
