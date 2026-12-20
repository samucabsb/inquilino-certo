# ADR 0001 — Tier T2 e Stack da Fase 1

- **Status:** `[Aprovado]`
- **Data:** 2026-12-20

## Contexto
O **Inquilino Certo** é um projeto solo em evolução incremental (Fase 1 determinística → Fase 2 RAG/LLM → Fase 3 vistoria multimodal), em repositório público, com deploy futuro em PaaS gerenciado.

## Decisão
1. **Iniciar em `T2` (App Web / API Enxuta)** — sem LLM, Airflow, MLflow, Redis, Kafka, Kubernetes ou stack Prometheus/Grafana/Jaeger na Fase 1.
2. **Backend:** Python 3.12+ / `uv` / FastAPI + Clean Architecture mínima (`domain`, `application`, `infrastructure`, `api`) enforçada por `import-linter`.
3. **Banco:** SQLite em modo `WAL` com `PRAGMA foreign_keys = ON`, constraints explícitas e queries parametrizadas.
4. **Frontend:** React + TypeScript + Vite com design tokens em CSS puro (zero framework pesado de componentes) e tipos gerados automaticamente do `openapi.json`.
5. **Empacotamento:** `Dockerfile` multi-stage único (build Vite → build Python `--no-dev` → runtime non-root UID 10001).
6. **Direção registrada para Fase 2 (`T3`):** provedor LLM previsto **Groq** ou **Ollama local** atrás de um `AI Gateway` *fail-closed* (ainda **não** adicionado às dependências da Fase 1).

## Consequências
- **Positivas:** setup simples, CI rápido e offline, custo ~\$0 na Fase 1, contrato Python ↔ TS travado desde o dia 1, zero over-engineering.
- **Trade-offs:** SQLite não atende escrita concorrente distribuída em múltiplas réplicas; se a Fase 2/3 exigir escala horizontal ou `pgvector`, migrar para PostgreSQL em novo ADR.
