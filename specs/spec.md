# Especificação — Inquilino Certo (Fase 1, T2)

- **Status:** `[Aprovado]`
- **Linguagem ubíqua:** `Confere` | `Diverge` | `Dados insuficientes`

## Requisitos Funcionais (`Dado / Quando / Então`)

### RF-01 — Reajuste anual de aluguel (Lei nº 8.245/1991, arts. 17–18)
- **Dado** `aluguel_atual_cents > 0`, `indice` (`IPCA` ou `IGP-M`) e `competencia_inicio`..`competencia_fim` (12 meses) presentes no snapshot com SHA-256 válido,
- **Quando** enviar `POST /api/v1/calculos/reajuste`,
- **Então** o sistema calcula o fator acumulado composto $\prod_{i=1}^{12} (1 + r_i) - 1$ em `Decimal`, arredonda o novo aluguel para centavos com `ROUND_HALF_UP`, retorna a memória mês a mês, versão/hash do snapshot e:
  - se `valor_cobrado_cents` for informado e igual ao calculado (tolerância de R$ 0,01 configurable, default `0`), veredito **`Confere`**;
  - se diferente, veredito **`Diverge`** com diferença em centavos;
  - se não informado, veredito **`Confere`** informativo (memória pronta para conferência).
- **Caso de borda (deflação):** se o acumulado for `< 0`, respeita `aplicar_deflacao` (`true` aplica redução; `false` mantém piso `0%`) e informa explicitamente na memória.
- **Caso de borda (dados ausentes):** se qualquer competência da janela não estiver no snapshot, retorna HTTP `200` com veredito **`Dados insuficientes`**, explicando quais competências faltam (nunca interpola nem inventa índice).

### RF-02 — Multa proporcional de rescisão (Lei nº 8.245/1991, art. 4º)
- **Dado** `aluguel_cents > 0`, `multa_base_alugueis >= 0` (padrão de mercado: `3`), `data_inicio_contrato`, `data_fim_contrato` e `data_saida`,
- **Quando** enviar `POST /api/v1/calculos/multa-rescisao`,
- **Então** calcula proporcionalmente em **dias corridos**: `multa_base * (dias_restantes / dias_totais)` em `Decimal` (`ROUND_HALF_UP`).
- **Caso de borda (prazo cumprido):** se `data_saida >= data_fim_contrato`, `dias_restantes = 0` e multa devida = `0`.
- **Caso de borda (transferência de emprego — art. 4º, parágrafo único):** se `isencao_transferencia_emprego = true`, multa calculada = `0` com aviso neutro exigindo comprovação e notificação prévia mínima de 30 dias.

### RF-03 — Juros, multa e correção de atraso (Código Civil, art. 406 / mercado locatício)
- **Dado** `valor_original_cents > 0`, `data_vencimento`, `data_pagamento`, `multa_moratoria_percentual` (padrão `10`, preset `2`) e `juros_mensal_percentual` (padrão `1`),
- **Quando** enviar `POST /api/v1/calculos/atraso`,
- **Então** se `data_pagamento <= data_vencimento`, encargos = `0`; caso contrário calcula multa moratória + juros simples pro-rata die (`valor * taxa_mensal * (dias_atraso / 30)`).
- **Correção monetária opcional:** se `indice_correcao` for informado (`IPCA` ou `IGP-M`), aplica os meses completos entre vencimento e pagamento usando o snapshot; se algum mês faltar no snapshot, retorna veredito **`Dados insuficientes`** sem inventar correção.

### RF-04 — Histórico anônimo com idempotência
- **Dado** cabeçalho opcional `Idempotency-Key` em uma requisição de cálculo,
- **Quando** a mesma chave for reenviada,
- **Então** o SQLite devolve o registro persistido sem duplicar linha.
- **Dado** `GET /api/v1/simulacoes`,
- **Quando** consultado,
- **Então** retorna as simulações recentes em ordem decrescente com paginação por limite seguro (`<= 50`).

### RF-05 — Interface Web (Product Craft — 4 estados)
- **Dado** o acesso à aplicação em viewport `360px` (mobile) ou desktop,
- **Quando** o usuário navega entre *Reajuste*, *Multa de rescisão*, *Atraso* e *Histórico*,
- **Então** cada fluxo implementa `Empty` (com CTA), `Loading` (botão desabilitado), `Error` (mensagem humana RFC 9457 + *Tentar novamente*) e `Success` (veredito destacado + memória de cálculo).

## Requisitos Não-Funcionais (RNFs)
- **Precisão:** zero `float` em regras financeiras (`Decimal` + `ROUND_HALF_UP`).
- **Latência:** cálculo `P95 < 150ms` em teste `smoke` (snapshot carregado 1× no `lifespan`).
- **Acessibilidade:** `WCAG 2.2 AA` (contraste >= 4.5:1, áreas de toque >= 44×44 px, labels semânticos e `:focus-visible`).
- **Segurança:** `/docs`, `/redoc` e `/openapi.json` fechados quando `APP_ENV != "local"`; CORS explícito; zero stack trace em erro; SQL 100% parametrizado.
- **Higiene:** arquivos <= 1 MB no Git, módulos <= 500 LOC, CI 100% offline (`HF_HUB_OFFLINE=1`).
