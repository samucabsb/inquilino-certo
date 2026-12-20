# Política de Segurança — Inquilino Certo

## Como reportar vulnerabilidades
Se encontrar uma vulnerabilidade de segurança neste repositório público, **não abra issue pública**. Envie os detalhes (passos de reprodução e impacto) diretamente ao mantenedor via Security Advisory privado no GitHub (`Security -> Advisories -> Report a vulnerability`).

- **SLA de confirmação:** até 3 dias úteis.
- **SLA de triagem e correção crítica:** até 7 dias úteis.

## Controles ativos (`T3`)
- Hash de senhas com **Argon2id** e tokens de sessão armazenados apenas como **SHA-256**.
- Cookies `HttpOnly; SameSite=Strict` (`Secure` em produção).
- Verificação de *ownership* no servidor em todos os recursos privados (anti-IDOR).
- Redaction de CPF, e-mail e telefone antes do envio de texto ao provedor LLM.
- Política **fail-closed** para provedores externos (`ALLOW_EXTERNAL_LLM=true` + `LLM_ZDR_CONFIRMED=true`).
- Validação de magic bytes (`%PDF-`) e limite de tamanho em uploads PDF.
- Checksum **SHA-256** verificado na subida para `data/indices_snapshot.json` e `data/legal_corpus.json`.
- GitHub Actions pinadas por SHA completo (40 caracteres), `gitleaks`, `bandit` e `trivy` (`@sha256:`) no CI.

## Exceções de scan
Nenhuma exceção ativa no momento. Qualquer ignore futuro deve registrar: `ID/CVE`, `data`, `justificativa técnica`, `prazo de revisão` e `dono`.
