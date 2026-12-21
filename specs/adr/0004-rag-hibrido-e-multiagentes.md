# ADR 0004 — RAG Híbrido em Memória, Grafo Multiagente Tipado & Evals em 2 Níveis (`v1.2.0`)

- **Status:** `[Aprovado]`
- **Data:** 2026-12-21

## Contexto
Após a `v1.1.0` (`ab2b842`, `9,1/10` no benchmark de 30 projetos), o sistema já possui motor determinístico, RAG FTS5 com SHA-256, AI Gateway *fail-closed*, vistoria multimodal e CI `4/4` verde. A evolução para `v1.2.0` fecha os 5 pilares de Engenharia de IA e Testes Avançados mantendo `T3` + Condicional Multimodal e respeitando o ambiente local medido (`15,9 GB RAM`, CPU sem GPU dedicada, **`3,77 GB` livres em `C:`**).

## Decisões
1. **RAG Híbrido sem Vector DB (`numpy` + SQLite FTS5 + RRF):**
   - Com `< 5.000` chunks legais (`~70–95` chunks em `data/legal_corpus.json`), busca vetorial densa via multiplicação matricial `numpy` (`float32` L2-normalizado) roda em `< 1 ms` com ~15 MB de dependência, evitando subir Qdrant/Chroma/pgvector.
   - `HashNgramEmbedder` (`blake2b`, 1024 dimensões) é rotulado explicitamente como **baseline lexical/subword offline (não semântico)** para testes determinísticos (`HF_HUB_OFFLINE=1`) e fallback seguro.
   - `OllamaEmbedder` usa **`nomic-embed-text`** (**Apache-2.0**, uso comercial permitido, `~274 MB`) — preferido a `bge-m3` (`~1,2 GB`) pelo espaço livre em `C:`.
   - Avaliação científica mede **4 vias**: `BM25` vs `hash-ngram` vs `nomic-embed-text` vs `RRF (k=60)`.
2. **Corpus oficial verificável (Planalto apenas no PR 6):**
   - Amplia Lei nº 8.245/1991 e Código Civil (`389–413`, `565–578`, Condomínio Edilício `1.331–1.358`) a partir dos HTMLs compilados do Planalto (`l8245compilado.htm` e `l10406compilada.htm`), removendo `<strike>`/`<s>`/`<del>` e validando `SHA-256` canônico (`LF`).
   - Súmulas do STJ ficam **explicitamente adiadas**: `scon.stj.jus.br/SCON/sumstj/` retornou HTTP `403` e `dadosabertos.web.stj.jus.br` retornou `0` datasets de súmulas. Nunca inventar texto legal.
3. **Grafo Multiagente Nativo (`application/audit_graph.py` ≤ 300 LOC):**
   - Orquestrador tipado em Python/`asyncio.gather` sem adicionar `langgraph` ao runtime: controle direto sobre paralelismo (`pesquisador_legal` + `agente_financeiro`), orçamento (`max_steps`), timeout global (alinhado ao `AbortController` do front), spans OTel por nó, `steps[]` sem PII e conformidade imediata com `import-linter` (`application` sem `fastapi`/`sqlite3`/`uvicorn`/`httpx`).
   - `prompts/redator_minuta.md` segue ordem **estático → variável** sem timestamp no prefixo (preserva *prefix cache*) e gera `minuta_notificacao` apenas em `Diverge` (ou em chamada única).
4. **Classificador ML Leve (treino `scikit-learn` em `evals/`, inferência `numpy` no runtime):**
   - `scikit-learn` fica **isolado em `evals/pyproject.toml` + `evals/uv.lock`** (zero `scipy` na imagem Docker de produção).
   - Runtime valida `.sha256` na subida (*fail-closed*) e faz inferência `TF-IDF + LogReg` calibrada em `numpy` puro (`≤ 500 KB`, `< 1 ms` CPU).
5. **Evals em 2 níveis com métricas inspiradas no RAGAS:**
   - Em vez de instalar `ragas` (+`langchain`/`pyarrow`/`datasets`), implementa as **fórmulas inspiradas no RAGAS** (`Faithfulness`, `Answer Relevancy`, `Context Recall@5`, `MRR`) diretamente via Ollama Judge estruturado em `evals/`, separando métricas determinísticas das métricas de juiz e documentando **self-preference bias**.
   - `eval.yml` executa Ollama real **localmente ou em runner self-hosted**; em runner GitHub-hosted sem GPU, roda apenas o modo determinístico/fallback explícito.
6. **Licenças de modelos registradas:**
   - `nomic-embed-text`: **Apache-2.0** (uso comercial permitido).
   - `qwen2.5vl:3b`: **Qwen Research License** (**uso não comercial / apenas pesquisa e avaliação**). Para uso comercial em produção, trocar por `Qwen2.5-VL-7B-Instruct` (Apache-2.0), `Llama-3.2-3B-Instruct` (Llama Community) ou API comercial com ZDR.

## Novas Dependências Justificadas
| Onde | Biblioteca | Motivo |
|---|---|---|
| Runtime (`pyproject.toml`) | `numpy>=2.0,<3.0` | Busca vetorial em memória (`< 5k` chunks) + inferência ML calibrada no PR 8 |
| `dev` (`pyproject.toml`, PR 9) | `hypothesis`, `schemathesis` | Property-based testing (`Decimal`/bytes) e fuzzing de contrato OpenAPI (LLM `stub`) |
| `evals/` isolado (PR 8) | `scikit-learn`, `numpy`, `httpx`, `pytest` | Treino reprodutível, calibração, Brier/ECE e testes anti-*shortcut learning* sem inflar Docker |
| Ollama local (opcional runtime) | `nomic-embed-text` (`~274 MB`, Apache-2.0) | Embeddings semânticos densos locais |

## Gatilhos `T4` NÃO Atingidos (Anti-Overengineering)
- **Qdrant / pgvector / Chroma:** apenas se corpus `> 5.000` chunks ou `P95 > 150 ms` na busca em memória.
- **Redis / Celery:** apenas se surgirem filas duráveis/jobs assíncronos fora da janela HTTP.
- **Airflow / MLflow server:** apenas com múltiplos pipelines/experimentos concorrentes de treino contínuo.
- **Kubernetes:** apenas com múltiplos serviços independentes exigindo autoscaling horizontal.

## Benchmark Medido no PR 6 (108 artigos Planalto, 30 consultas RAG + 3 OOS)

| Modo | Context Recall@5 | MRR | Rejeição fora de escopo (`OOS_Reject`) |
|---|---:|---:|---:|
| `BM25` (SQLite FTS5) | `100,00%` | `0.9056` | `100,00%` |
| `hash-ngram` (baseline lexical/subword offline) | `93,33%` | `0.8750` | `100,00%` |
| **`RRF (BM25 + hash-ngram)`** *(padrão offline/CI)* | **`100,00%`** | **`0.9778`** | **`100,00%`** |
| `nomic-embed-text` (denso semântico Ollama, `min_sim=0.60`) | `83,33%` | `0.7833` | `100,00%` |
| `RRF (BM25 + nomic-embed-text)` | `93,33%` | `0.9167` | `100,00%` |

- **Decisão baseada em evidência:** `EMBED_PROVIDER=hash` permanece como padrão em runtime e CI porque, no corpus legal estatutário em PT-BR, o `nomic-embed-text` (mais centrado em inglês) ficou abaixo do `RRF (BM25 + hash-ngram)` em `Recall@5` (`93,33%` vs. `100,00%`) e `MRR` (`0.9167` vs. `0.9778`). `EMBED_PROVIDER=ollama` segue totalmente suportado (opt-in) com fallback automático para `hash-ngram`.

## Consequências
- **Positivas:** zero infra externa nova, Docker enxuto (sem `scipy`/`langchain`), rastreabilidade científica completa e licenciamento transparente.
- **Trade-offs:** `qwen2.5vl:3b` exige troca antes de qualquer operação comercial; `eval.yml` semântico exige Ollama local/self-hosted.
