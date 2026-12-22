# Política de Segurança — Inquilino Certo (`v1.2.1`, `T3`)

## Como reportar vulnerabilidades
Se encontrar uma vulnerabilidade neste repositório público, **não abra issue pública**. Use o Security Advisory privado do GitHub (`Security -> Advisories -> Report a vulnerability`).

- **SLA de confirmação:** até 3 dias úteis.
- **SLA de triagem e correção crítica:** até 7 dias úteis.

## Controles ativos
- **Auth & Sessões:** senhas com **Argon2id** (fora do event loop via `asyncio.to_thread`), mitigação de *timing oracle* com hash dummy, sessões opacas salvas apenas como **SHA-256** (`hmac.compare_digest`), cookies `HttpOnly; SameSite=Strict` (`Secure` em produção), exclusão de conta/dados (`DELETE /api/v1/auth/me`) e rate limit `15 req/min/IP` com poda de chaves expiradas.
- **Anti-IDOR & Idempotência:** isolamento estrito por `user_id` vindo da sessão no servidor; `Idempotency-Key` escopada por usuário retornando `409 Conflict` se reutilizada com payload diferente.
- **IA, ML & Privacidade (LGPD):** redaction pré-LLM (CPF/CNPJ/e-mail/telefone), política *fail-closed* para provedores externos (`ALLOW_EXTERNAL_LLM=true` + `LLM_ZDR_CONFIRMED=true`), `LLM_MODE=off|shadow|on`, validação de `citacoes_ids` contra evidências recuperadas, verificação `.sha256` fail-closed de `data/clause_classifier.json` e `evals/holdouts.sha256.json`, texto integral, minuta e fotos **não persistidos** em disco/DB.
- **Uploads & Anti-OOM:** magic bytes (`%PDF-`, `JPEG`/`PNG`/`WebP`), leitura limitada `MAX + 1`, teto de `Content-Length` (`413`) e `BoundedSemaphore` pré-body (`503 Retry-After: 5`) na vistoria; stripper EXIF/GPS/XMP e limpeza de flags `VP8X` em bytes (stdlib puro).
- **Cabeçalhos & Supply Chain:** `Content-Security-Policy`, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`; GitHub Actions pinadas por SHA-40, imagens Docker/Trivy por `@sha256:`, `gitleaks`, `bandit`, `pip-audit`, `npm audit` e Dependabot semanal.

## Exceções de scan
Nenhuma exceção ativa. Qualquer ignore futuro deve registrar: `ID/CVE`, `data`, `justificativa técnica`, `prazo de revisão` e `dono`.
