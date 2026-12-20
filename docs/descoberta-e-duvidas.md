# Descoberta e Dúvidas — Inquilino Certo

- **Status:** `[Aprovado]` (decisões da Fase 1 fechadas em 2026-12-20)

| # | Pergunta | Decisão aprovada | Impacto no escopo |
|---|---|---|---|
| 1 | Frontend na Fase 1 | React + TypeScript + Vite desde já | Habilita `openapi-typescript` travado no CI |
| 2 | Banco na Fase 1 | SQLite em modo WAL | Zero container extra; `foreign_keys` + constraints + idempotência |
| 3 | Auth na Fase 1 | Sem login (simulações anônimas) | Mantém `T2`; auth forte (`Argon2id`) + RIPD entram na Fase 2 (`T3`) |
| 4 | Regras matemáticas/legais | Padrão mercado + Lei 8.245/91 e Código Civil | `Decimal`, `ROUND_HALF_UP`, composto 12m, multa pro-rata die, juros simples 1% a.m. |
| 5 | Provedor LLM futuro (Fase 2) | Groq ou Ollama local | Registrado em ADR; zero dependência LLM na Fase 1 |
| 6 | Visibilidade e deploy | Repo público + PaaS gerenciado | Sem `vigia` nem runner self-hosted; Dockerfile único non-root |
| 7 | Marca e idioma | `Inquilino Certo` (PT-BR) | Veredito neutro `Confere / Diverge / Dados insuficientes` |

## Glossário (linguagem ubíqua)
- **Confere:** o valor cobrado bate com o cálculo determinístico a partir dos parâmetros informados (ou simulação puramente informativa sem divergência).
- **Diverge:** o valor cobrado difere do cálculo determinístico (exibe a diferença exata em reais).
- **Dados insuficientes:** falta informação obrigatória no snapshot de índices (ex.: competência ausente) — o sistema **não** estima nem inventa números.
