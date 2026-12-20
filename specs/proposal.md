# Proposta — Inquilino Certo (Fase 1)

- **Status:** `[Aprovado]`
- **Tier:** `T2` (App Web / API Enxuta — MVP Real)
- **Data:** 2026-12-20

## Problema
Locatários e proprietários frequentemente assinam ou contestam reajustes de aluguel, multas de rescisão e cobranças de atraso sem conseguir conferir a matemática com transparência — e sem acesso a uma ferramenta neutra que não prometa causa ganha nem substitua advogado.

## Escopo da Fase 1 (FAZ)
1. **Motor determinístico (`Decimal` / centavos, zero LLM):**
   - Reajuste anual acumulado em 12 meses usando snapshot versionado IPCA/IGP-M (SHA-256).
   - Multa proporcional de rescisão (art. 4º da Lei nº 8.245/1991, pro-rata die) com flag informativa de transferência de emprego.
   - Encargos de atraso (multa moratória configurável, juros simples pro-rata die e correção monetária opcional pelo snapshot).
2. **Persistência enxuta (SQLite WAL):** histórico anônimo de simulações com `Idempotency-Key`, constraints e queries parametrizadas.
3. **API FastAPI:** DTOs frozen (`extra="forbid"`), RFC 9457 (`application/problem+json`), logs JSON estruturados, `/health/live`, `/health/ready`, `/status`, `/docs` fechado fora de `local`.
4. **Frontend React + TypeScript + Vite:** mobile-first, `WCAG 2.2 AA`, 4 estados obrigatórios (`loading`, `empty` c/ CTA, `error` acionável, `success`), tipos TS gerados do OpenAPI.
5. **Linguagem neutra:** veredito `Confere` | `Diverge` | `Dados insuficientes` + aviso legal fixo.

## Fora do escopo da Fase 1 (NÃO FAZ)
- LLM/RAG/upload de PDF ou foto (entra na **Fase 2 — `T3`** com Groq/Ollama).
- Vistoria multimodal entrada/saída (entra na **Fase 3 — `T3`**).
- Login/contas/2FA (entra junto com upload de contratos pessoais na Fase 2).
- Airflow, MLflow, Redis/Celery, Kafka, Kubernetes, Vector DB dedicado, Prometheus/Grafana/Jaeger.

## Riscos e mitigações
- **Interpretação jurídica ambígua:** deixar cada taxa/premissa explícita na memória de cálculo e exibir aviso legal permanente.
- **Índice desatualizado ou adulterado:** validar checksum SHA-256 na subida e retornar `Dados insuficientes` quando faltar competência.
- **Deriva de contrato Python ↔ TS:** travar `openapi.json` e `schema.d.ts` no CI (`git diff --exit-code`).
