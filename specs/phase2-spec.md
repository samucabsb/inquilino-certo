# Especificação — Fase 2 (`T3`): RAG Legal, Auditoria HITL, AI Gateway & Auth

- **Status:** `[Aprovado]`
- **Tier:** `T3` (Núcleo + condicionais **IA/LLM** e **LGPD/Dados sensíveis**)

## Requisitos Funcionais (`Dado / Quando / Então`)

### RF-06 — Busca legal verificável (`SQLite FTS5` + SHA-256)
- **Dado** `data/legal_corpus.json` com artigos oficiais do Planalto (Lei 8.245/91 + Código Civil) e SHA-256 válido,
- **Quando** consultar `GET /api/v1/rag/buscar?q=...`,
- **Então** retorna os trechos mais relevantes com citação exata (`Lei nº 8.245/1991, art. X` ou `Código Civil, art. Y`); se não houver resultado relevante, retorna `veredito: "Dados insuficientes"`.

### RF-07 — Extração de contrato (texto/PDF nativo) + Confirmação Humana (HITL)
- **Dado** texto colado ou upload de PDF nativo (`<= 5 MB`, magic bytes `%PDF-`),
- **Quando** chamar `POST /api/v1/contratos/extrair`,
- **Então** o sistema mascara PII (CPF/CNPJ/e-mail/telefone), extrai os campos candidatos via AI Gateway (com fallback determinístico se LLM indisponível/falhar) e retorna `exige_confirmacao_humana: true` **sem** emitir veredito final nem gravar o PDF bruto.

### RF-08 — Auditoria de contrato confirmada pelo usuário
- **Dado** os campos confirmados/editados pelo usuário + cláusulas ou dúvidas opcionais,
- **Quando** chamar `POST /api/v1/contratos/auditar`,
- **Então** executa verificações determinísticas (multa base, prazo, reajuste anual, aviso legal), recupera artigos legais via FTS5, gera parecer neutro (`Confere` | `Diverge` | `Dados insuficientes`) **somente com citações presentes no corpus** e mascara tentativas de *prompt injection* indireto dentro de `<documento>`.

### RF-09 — Autenticação forte (`Argon2id`) & isolamento anti-IDOR
- **Dado** `POST /api/v1/auth/register` e `POST /api/v1/auth/login`,
- **Quando** credenciais válidas forem enviadas,
- **Então** senha é verificada via `Argon2id`, sessão opaca (`secrets.token_urlsafe`) tem apenas o **SHA-256** salvo no SQLite e retorna cookie `HttpOnly; SameSite=Strict` (`Secure` fora de `local`).
- **Dado** um usuário autenticado,
- **Quando** consultar `/api/v1/simulacoes` ou `/api/v1/contratos/auditar`,
- **Então** só acessa seus próprios registros (`user_id` vindo exclusivamente da sessão no servidor). Simulações anônimas da Fase 1 continuam funcionando nas calculadoras determinísticas públicas.

### RF-10 — AI Gateway *fail-closed*, cache, cotas & observabilidade
- **Dado** `APP_ENV=production` e `LLM_PROVIDER=groq` sem `ALLOW_EXTERNAL_LLM=true` ou sem `LLM_ZDR_CONFIRMED=true`,
- **Quando** inicializar ou acionar o gateway,
- **Então** recusa chamada externa (*fail-closed*) e retorna erro controlado RFC 9457 / fallback determinístico.
- **Métricas & Tracing:** endpoint `/metrics` (Prometheus) ativo no runtime com contadores de requisições, latência e uso de IA (`tokens_in`, `tokens_out`, `cache_hits`, `guardrail_blocks`) + OpenTelemetry SDK configurado.
