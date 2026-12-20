# Changelog — Inquilino Certo

Todas as mudanças relevantes do projeto estão documentadas neste arquivo (SemVer).

## [1.1.0] — 2026-12-20

### PR 1 — `fix/p0-p1-corpus-runtime-ux` (`b9dafb3`)
- **Corpus legal vigente:** re-extraído de `l8245compilado.htm` (`30` artigos, `Art. 4º` Lei nº 12.744/2012 com parágrafo único de transferência, `Art. 22` e `Art. 23` completos sem `[...]`, adicionado `Art. 38`, zero ruído de `SEÇÃO`/`CAPÍTULO`).
- **Resiliência & Runtime:** cache LRU+TTL limitado e circuit breaker com cooldown/`half-open` em `ai_gateway.py`; Prometheus `/metrics` usando template de rota; `Argon2id` e `pypdf` movidos para `asyncio.to_thread`; prompts carregados 1× no `lifespan` com verificação SHA-256 (`prompts/extrair_contrato.md` removido).
- **AppSec, HITL & Contratos:** texto redigido completo no fluxo HITL (com flag `texto_truncado`), validação de `citacoes_ids` contra `<evidencias_legais>`, poda de IPs expirados em `_auth_attempts`, hash dummy contra *timing oracle* no login, teto `Content-Length` (`413`) na vistoria, limpeza de flags `VP8X` em WebP, `Idempotency-Key` escopada por usuário (`409 Conflict`) e paginação por cursor em `/api/v1/simulacoes`.
- **Domínio, RAG & Arquitetura:** preservação de números curtos de artigo (`art 4`, `art 38`), filtro de negações anti-falso-positivo, substituição de `except Exception` por `InvalidOperation`, formatação BRL PT-BR no domínio, orquestração extraída para `application/audit_use_cases.py`, `tokens.css` dividido (`tokens.css` + `base.css` + `components.css`), `VistoriaPairCard.tsx` extraído e botão de exclusão LGPD em `AuthBar.tsx`.

### PR 2 — `chore/evals-ci-t3-anti-drift`
- **Evals:** Golden Set expandido para `26` casos (`29` checks totais com JPEG EXIF, WebP `VP8X` e allowlist de citações) + `holdouts.sha256.json` atualizado + catraca `piso_conhecido`/`FALHAS_CONHECIDAS`.
- **Observabilidade & Controles:** spans OpenTelemetry reais (`http.request`, `rag.search`, `ai.complete_json`), `LLM_MODE=off|shadow|on`, cabeçalho `Content-Security-Policy` e `fail_under = 85` no `pytest`.
- **CI T3 & Anti-Drift:** drill real com `sqlite3.Connection.backup()` sobre os repositórios reais, `gitleaks`, `docker build` + `trivy` (`@sha256:`), Dependabot semanal, Playwright + `axe-core` em claro/escuro + fluxo de erro, e alinhamento documental para `1.1.0`.

## [1.0.0] — 2026-12-20

Conclusão da jornada planejada (Fases 1, 2 e 3 — Tier `T3` + Condicional Multimodal). **Não há Fase 4 (`T4`):** Airflow, MLflow, Redis/Fila, Kafka e Kubernetes permanecem intencionalmente fora do escopo até existir gatilho numérico real.

### Fase 3 — Vistoria Inteligente Multimodal (`036a1c3`)
- Validação de magic bytes (`JPEG`, `PNG`, `WebP`, máx. `4 MB`) e remoção de metadados **EXIF/GPS/XMP/COM** em nível de bytes (stdlib puro, zero `Pillow`/`libvips`).
- `asyncio.BoundedSemaphore` adquirido **antes** de ler multipart (`503 Retry-After: 5` em RFC 9457).
- Short-circuit `SHA-256` para fotos idênticas (`Confere` sem acionar LLM de visão).
- Relatório objetivo de contestação (Lei nº 8.245/1991, art. 23, III) com cópia em Markdown, download JSON e impressão nativa A4 (`@media print`).
- Aba **Vistoria** no frontend React/TS com até 5 pares de fotos e preview seguro (`revokeObjectURL`).

### Fase 2 — Promoção `T2` → `T3` (`89f75a1`)
- Base legal oficial **SQLite FTS5/BM25** verificada por SHA-256 (`29` artigos do Planalto: Lei nº 8.245/1991 + Código Civil).
- **AI Gateway *fail-closed*** (`ollama`, `groq` travado por `ALLOW_EXTERNAL_LLM` + `LLM_ZDR_CONFIRMED`, e `stub` determinístico) com cache exato SHA-256, cotas, circuit breaker e kill switch.
- Fluxo de auditoria de contrato (texto ou PDF nativo `%PDF-`) com redaction de PII, isolamento anti-*prompt-injection* e **confirmação humana obrigatória (HITL)**.
- Autenticação forte (`Argon2id`, sessões opacas SHA-256, cookies `HttpOnly; SameSite=Strict`, anti-IDOR, exclusão LGPD).
- Observabilidade real no runtime (`opentelemetry-sdk` + `prometheus-client` em `/metrics`), `evals/` isolados com lock SHA-256, `bandit`, `SECURITY.md`, `CODEOWNERS` e `docs/ripd.md`.

### Fase 1 — MVP Determinístico `T2` (`2f3c6be`, `f2ff355`)
- Motor determinístico (`Decimal` + `ROUND_HALF_UP`, zero `float`): reajuste anual (snapshot BCB IPCA/IGP-M com SHA-256), multa proporcional de rescisão (art. 4º) e encargos de atraso.
- API FastAPI com DTOs `frozen=True, extra="forbid"`, RFC 9457, SQLite WAL, idempotência, logs JSON sem PII, `/health/live`, `/health/ready`, `/status`.
- Frontend React + TypeScript + Vite com tipos gerados do OpenAPI (`openapi-typescript`), 4 estados de UI e `WCAG 2.2 AA`.
