# Inquilino Certo

Ferramenta web em português (BR) para conferir **reajuste anual de aluguel**, **multa proporcional de rescisão**, **juros/encargos de atraso**, **contratos (texto/PDF nativo com confirmação humana HITL)** e **vistoria de entrada/saída** com linguagem neutra (`Confere` | `Diverge` | `Dados insuficientes`).

> **Aviso legal:** o **Inquilino Certo** oferece apoio informativo com base na Lei do Inquilinato (Lei nº 8.245/1991, texto compilado vigente) e no Código Civil. **Não promete causa ganha, não emite laudo pericial nem substitui advogado.**

- **Versão atual:** **`1.1.0`** — Tier **`T3` + Condicional Multimodal** (Fases 1, 2 e 3 concluídas).
- **LLM local recomendada (15,9 GB RAM, CPU integrada):** `qwen2.5vl:3b` (Ollama); `groq` opcional com travas *fail-closed*; `stub` determinístico em CI/`k6`.

## Arquitetura (runtime `v1.1.0` — Fase 3)

```mermaid
flowchart LR
    WEB["React 19 + TypeScript (Vite)<br/>Workspace editorial claro/escuro<br/>WCAG 2.2 AA • Playwright + axe-core"] -->|"JSON / RFC 9457<br/>openapi-typescript"| API["FastAPI (v1.1.0)<br/>DTOs frozen • CSP • /metrics • OTel<br/>BoundedSemaphore pré-body"]
    API --> APP["application/<br/>Casos de uso + Ports"]
    APP --> DOM["domain/<br/>Decimal/centavos • Zero framework"]
    APP --> DB["infrastructure/sqlite_repo.py<br/>SQLite WAL + Idempotência + Cursor"]
    APP --> RAG["infrastructure/legal_rag.py<br/>SQLite FTS5 (30 arts compilados SHA-256)"]
    APP --> AUTH["infrastructure/auth_repo.py<br/>Argon2id + Sessões SHA-256"]
    APP --> IMG["infrastructure/image_sanitizer.py<br/>Magic bytes + EXIF/GPS/VP8X stripper"]
    APP --> GW["infrastructure/ai_gateway.py<br/>LRU+TTL • Half-open breaker • LLM_MODE"]
    GW --> LLM["Ollama local / Groq (fail-closed) / Stub"]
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
cp .env.example .env
# Terminal 1 — API FastAPI (http://127.0.0.1:8000, /docs ativo em APP_ENV=local)
uv run uvicorn inquilino_certo.api.app:app --reload --port 8000

# Terminal 2 — Frontend React/TS (http://127.0.0.1:5173)
npm --prefix apps/web run dev
```

### 3. Verificar qualidade (mesma ordem do CI)
```bash
make check
npm --prefix apps/web run test:e2e   # requer servidor ativo em http://127.0.0.1:8000
```

## Variáveis de ambiente
Veja [`.env.example`](.env.example). Em produção (`APP_ENV=production`), `/docs`, `/redoc` e `/openapi.json` ficam fechados, `CORS_ORIGINS` deve listar apenas origens explícitas e `LLM_PROVIDER=groq` exige `ALLOW_EXTERNAL_LLM=true` + `LLM_ZDR_CONFIRMED=true` (*fail-closed*). Use `LLM_MODE=off|shadow|on` para controle seguro de IA.

## Documentação e governança (Diátaxis)
- **Specs & ADRs:** [`specs/proposal.md`](specs/proposal.md), [`specs/spec.md`](specs/spec.md), [`specs/phase2-spec.md`](specs/phase2-spec.md), [`specs/phase3-spec.md`](specs/phase3-spec.md), [`specs/adr/`](specs/adr/)
- **Segurança & LGPD:** [`SECURITY.md`](SECURITY.md), [`CODEOWNERS`](CODEOWNERS), [`docs/ripd.md`](docs/ripd.md)
- **QA & Release:** [`docs/plano-de-testes.md`](docs/plano-de-testes.md), [`docs/checklist-release.md`](docs/checklist-release.md), [`CHANGELOG.md`](CHANGELOG.md)
- **Snapshots verificados (SHA-256):** [`data/indices_snapshot.json`](data/indices_snapshot.json) e [`data/legal_corpus.json`](data/legal_corpus.json) (`30` artigos compilados vigentes do Planalto)
