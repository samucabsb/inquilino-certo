# Inquilino Certo

Ferramenta web em português (BR) para conferir **reajuste anual de aluguel**, **multa proporcional de rescisão** e **juros/encargos de atraso** com cálculo 100% determinístico e linguagem neutra (`Confere` / `Diverge` / `Dados insuficientes`).

> **Aviso legal:** o **Inquilino Certo** oferece apoio informativo com base em parâmetros públicos e na Lei do Inquilinato (Lei nº 8.245/1991) e no Código Civil. **Não promete causa ganha, não emite parecer jurídico definitivo e não substitui advogado.**

- **Status atual:** Fase 3 (`T3` + Condicional Multimodal — motor determinístico + RAG oficial FTS5 SHA-256 + AI Gateway *fail-closed* `Ollama`/`Groq`/`Stub` + Auth `Argon2id` + Vistoria entrada/saída com EXIF stripper em bytes e `BoundedSemaphore` pré-body + OTel/`/metrics`).
- **Modelos Ollama locais recomendados (15,9 GB RAM, CPU integrada, ~14,7 GB livres):** texto `llama3.2:3b` (~2 GB); visão `qwen2.5vl:3b` (~3,2 GB, melhor precisão) ou `moondream` (~1,7 GB, ultraleve).

## Arquitetura (Fase 1 em runtime)

```mermaid
flowchart LR
    WEB["React + TypeScript (Vite)<br/>4 estados • WCAG 2.2 AA"] -->|"JSON / RFC 9457"| API["FastAPI<br/>DTOs frozen • /health/* • /status"]
    API --> APP["application/<br/>Casos de uso + Ports"]
    APP --> DOM["domain/<br/>Decimal • ROUND_HALF_UP • Zero framework"]
    APP --> INF["infrastructure/<br/>SQLite WAL + Snapshot SHA-256"]
```

## Quickstart local

### Pré-requisitos
- Python 3.12+ e [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ e `npm`

### 1. Instalar dependências travadas
```bash
uv sync --frozen --group dev
npm --prefix apps/web ci
```

### 2. Executar em desenvolvimento
```bash
# Terminal 1 — API FastAPI (http://127.0.0.1:8000, /docs ativo em APP_ENV=local)
cp .env.example .env
uv run uvicorn inquilino_certo.api.app:app --reload --port 8000

# Terminal 2 — Frontend React/TS (http://127.0.0.1:5173)
npm --prefix apps/web run dev
```

### 3. Verificar qualidade (mesma ordem do CI)
```bash
make check
```

## Variáveis de ambiente

Veja [`.env.example`](.env.example). Em produção (`APP_ENV=production`), `/docs`, `/redoc` e `/openapi.json` ficam desabilitados automaticamente e `CORS_ORIGINS` deve listar apenas origens explícitas.

## Documentação e governança (Diátaxis)
- **Especificações & ADRs:** [`specs/proposal.md`](specs/proposal.md), [`specs/spec.md`](specs/spec.md), [`specs/tasks.md`](specs/tasks.md), [`specs/adr/0001-tier-t2-e-stack.md`](specs/adr/0001-tier-t2-e-stack.md)
- **Descoberta & decisões:** [`docs/descoberta-e-duvidas.md`](docs/descoberta-e-duvidas.md)
- **Plano de testes & QA:** [`docs/plano-de-testes.md`](docs/plano-de-testes.md)
- **Snapshot de índices (IPCA/IGP-M):** [`data/indices_snapshot.json`](data/indices_snapshot.json) (verificado por SHA-256 na subida da API)
