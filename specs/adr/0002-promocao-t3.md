# ADR 0002 — Promoção para T3 (RAG FTS5, AI Gateway, Auth Argon2id & OTel)

- **Status:** `[Aprovado]`
- **Data:** 2026-12-20
- **Substitui parcialmente:** `specs/adr/0001-tier-t2-e-stack.md` (atualiza Tier `T2` → `T3`).

## Contexto
A Fase 2 adiciona: (a) base legal oficial pesquisável (Lei nº 8.245/1991 + Código Civil), (b) extração e auditoria de contratos em texto/PDF nativo com LLM, e (c) autenticação de usuários e conformidade LGPD. Conforme `core/01`, qualquer chamada a LLM em produção e tratamento de dados pessoais promovem o projeto para **`T3`**.

## Decisão
1. **RAG legal sem Vector DB dedicado:** usar **SQLite FTS5/BM25** sobre `data/legal_corpus.json` (texto compilado vigente do Planalto, `30` artigos incluindo `Art. 4º` Lei 12.744/2012 e `Art. 38`, verificado por SHA-256). Migrar para `pgvector`/Qdrant apenas se o corpus crescer ou o recall medido em `evals/` ficar insuficiente.
2. **AI Gateway *fail-closed*:** adaptador único (`infrastructure/ai_gateway.py`) sobre `httpx.AsyncClient` com timeout, retry com backoff/jitter, circuit breaker, cache exato SHA-256, `max_tokens`, cotas diárias e kill switch. Provedores: **`ollama`** (padrão local), **`groq`** (nuvem, exigindo `ALLOW_EXTERNAL_LLM=true` e `LLM_ZDR_CONFIRMED=true` fora de `local`), e **`stub`** determinístico para CI/`k6`.
3. **Confirmação humana obrigatória (HITL):** extração estruturada de contrato nunca emite veredito final sem confirmação explícita dos campos pelo usuário.
4. **Auth & LGPD:** hash **`Argon2id`** (`argon2-cffi`), sessões opacas (`secrets.token_urlsafe`, apenas SHA-256 salvo no banco, `hmac.compare_digest`), cookies `HttpOnly; SameSite=Strict` (`Secure` fora de `local`), checagem de *ownership* anti-IDOR, redaction de PII (CPF/e-mail/telefone) antes de enviar texto ao LLM, e processamento do texto do contrato **sem persistir o arquivo bruto** em disco/SQLite.
5. **Observabilidade no runtime real:** `opentelemetry-api` + `opentelemetry-sdk` + `prometheus-client` nas dependências de runtime com endpoint `/metrics`.
6. **Evals isolados:** diretório `evals/` com `uv.lock` próprio, Golden Set sintético, `holdouts.sha256.json` e catraca `piso_conhecido`/`falha_conhecida`.

## O que permanece fora
Airflow 3, MLflow, Redis/Celery, Kafka, Kubernetes, Terraform, `vigia` e fotos/OCR *air-gapped* (Fase 3).
