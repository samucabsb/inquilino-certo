# Inquilino Certo

Ferramenta web em português (BR) para conferir **reajuste anual de aluguel**, **multa proporcional de rescisão**, **juros/encargos de atraso**, **contratos (texto/PDF nativo com grafo multiagente paralelo e confirmação humana HITL)** e **vistoria de entrada/saída** com linguagem neutra (`Confere` | `Diverge` | `Dados insuficientes`).

> **Aviso legal:** o **Inquilino Certo** oferece apoio informativo com base na Lei do Inquilinato (Lei nº 8.245/1991, texto compilado vigente) e no Código Civil (incluindo Condomínio Edilício arts. 1.331–1.358). **Não promete causa ganha, não emite laudo pericial nem substitui advogado.**

- **Versão atual:** **`1.2.1`** — Tier **`T3` + Condicional Multimodal** (Day 2 em produção real no Fly.io `iad`: [`https://inquilino-certo.fly.dev`](https://inquilino-certo.fly.dev)).
- **Modelos & licenças locais:** `nomic-embed-text` (~274 MB, **Apache-2.0**, uso comercial permitido) e `qwen2.5vl:3b` (~2,98 GB, **Qwen Research License**, apenas pesquisa/eval local); `groq` opcional *fail-closed*; `stub` determinístico em CI/`k6`/fuzzing.

## Arquitetura (runtime `v1.2.1`)

```mermaid
flowchart LR
    WEB["React 19 + TypeScript (Vite)<br/>Workspace claro/escuro • Cursor UI<br/>WCAG 2.2 AA • Playwright + Lighthouse"] -->|"JSON / RFC 9457<br/>openapi-typescript"| API["FastAPI (v1.2.1)<br/>DTOs frozen • CSP • /metrics • OTel<br/>BoundedSemaphore pré-body"]
    API --> APP["application/<br/>audit_graph.py (4 nós paralelos)<br/>Casos de uso + Ports"]
    APP --> DOM["domain/<br/>Decimal/centavos • Zero framework"]
    APP --> DB["infrastructure/sqlite_repo.py<br/>SQLite WAL + Idempotência + Cursor"]
    APP --> RAG["infrastructure/legal_rag.py<br/>Híbrido BM25 + numpy + RRF<br/>108 arts Planalto SHA-256 (Lock)"]
    APP --> ML["infrastructure/clause_classifier.py<br/>TF-IDF + LogReg cal. (numpy/.sha256)"]
    APP --> AUTH["infrastructure/auth_repo.py<br/>Argon2id + Sessões SHA-256"]
    APP --> IMG["infrastructure/image_sanitizer.py<br/>Magic bytes + EXIF/GPS/VP8X stripper"]
    APP --> GW["infrastructure/ai_gateway.py<br/>LRU+TTL • Half-open • LLM_MODE"]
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
npm --prefix apps/web run test:e2e   # requer servidor ativo em http://localhost:8000
npm --prefix apps/web run test:lhci  # Lighthouse CI (público + autenticado)
uv run python evals/run_level2_ollama.py --mode deterministic
```

## Variáveis de ambiente
Veja [`.env.example`](.env.example). Em produção (`APP_ENV=production`), `/docs`, `/redoc` e `/openapi.json` ficam fechados, `CORS_ORIGINS` deve listar apenas origens explícitas e `LLM_PROVIDER=groq` exige `ALLOW_EXTERNAL_LLM=true` + `LLM_ZDR_CONFIRMED=true` (*fail-closed*). Use `LLM_MODE=off|shadow|on`, `EMBED_PROVIDER=hash|ollama` e `LLM_STUB_DELAY_MS` (somente para testes de degradação com `stub`).

## Documentação e governança (Diátaxis)
- **Specs & ADRs:** [`specs/proposal.md`](specs/proposal.md), [`specs/spec.md`](specs/spec.md), [`specs/phase2-spec.md`](specs/phase2-spec.md), [`specs/phase3-spec.md`](specs/phase3-spec.md), [`specs/phase4-spec.md`](specs/phase4-spec.md), [`specs/adr/`](specs/adr/)
- **Segurança & LGPD:** [`SECURITY.md`](SECURITY.md), [`CODEOWNERS`](CODEOWNERS), [`docs/ripd.md`](docs/ripd.md)
- **QA, Day 2 & Release:** [`docs/plano-de-testes.md`](docs/plano-de-testes.md), [`docs/checklist-release.md`](docs/checklist-release.md), [`docs/runbook-backup-restore.md`](docs/runbook-backup-restore.md), [`docs/drills/2026-12-rollback-restore-drill.md`](docs/drills/2026-12-rollback-restore-drill.md), [`docs/roteiro-usabilidade.md`](docs/roteiro-usabilidade.md), [`CHANGELOG.md`](CHANGELOG.md)
- **Snapshots verificados (SHA-256):** [`data/indices_snapshot.json`](data/indices_snapshot.json), [`data/legal_corpus.json`](data/legal_corpus.json) (`108` artigos compilados vigentes do Planalto) e [`data/clause_classifier.json`](data/clause_classifier.json) (`49,5 KB` com `.sha256` obrigatório)
