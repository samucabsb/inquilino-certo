# RIPD — Relatório de Impacto à Proteção de Dados (Enxuto — T3)

- **Produto:** Inquilino Certo
- **Versão / Fase:** `v1.2.1` — `T3` + Condicional Multimodal — Atualizado em 2026-12-22
- **Controlador:** Projeto solo de treino (`samucabsb`), sem finalidade comercial ativa.

## 1. Dados tratados e finalidade
| Dado | Finalidade | Retenção |
|---|---|---|
| E-mail e hash `Argon2id` da senha | Autenticação e isolamento de histórico por usuário | Enquanto a conta existir |
| Hash `SHA-256` de token de sessão | Validação de sessão via cookie `HttpOnly` | Até logout ou expiração (24h) |
| Texto/PDF enviado para auditoria | Extração estruturada temporária em memória | **Não persistido** em disco nem banco |
| Fotos de vistoria (entrada/saída) | Comparação visual temporária em memória após strip EXIF/GPS | **Não persistidas** em disco nem banco |
| Resumo da auditoria/vistoria (veredito + hashes SHA-256) | Histórico privado do usuário autenticado | Até exclusão pelo usuário |

## 2. Medidas técnicas de proteção (LGPD — art. 46)
- **Minimização:** arquivo PDF bruto e texto integral do contrato não são gravados no SQLite nem em logs.
- **Redaction pré-LLM:** CPF, CNPJ, e-mail e telefone são mascarados (`[CPF]`, `[EMAIL]`, `[TELEFONE]`) antes de qualquer chamada a provedor LLM.
- **Fail-closed:** em produção, o provedor externo (`groq`) não é acionado sem confirmação explícita `ALLOW_EXTERNAL_LLM=true` e `LLM_ZDR_CONFIRMED=true`.
- **Logs sem PII:** logger JSON por allowlist de metadados (`request_id`, rota, status, duração); em produção usar `--no-access-log`.
- **Anti-IDOR:** toda leitura/gravação autenticada filtra por `user_id` da sessão validada no servidor.

## 3. Riscos residuais e mitigação
- **Reidentificação por contexto livre do contrato:** avisar o usuário antes do envio para não incluir documentos pessoais desnecessários e preferir execução local (`ollama`).
- **Direitos do titular (art. 18):** exclusão da conta e histórico disponível diretamente na interface (**Excluir conta** -> `DELETE /api/v1/auth/me`, com confirmação explícita).
