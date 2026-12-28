# Relatório de Validação Sintética Automatizada (`v1.2.1` — `staging`)

> **Limite de honestidade (inegociável):** este documento registra uma **`validação sintética automatizada (não substitui teste com usuários humanos leigos)`**. Ele **não** prova compreensão leiga, confiança emocional ou usabilidade real, e **`docs/roteiro-usabilidade.md` permanece pendente** para sessões reais com 3–5 pessoas humanas.

- **Data:** 2026-12-28
- **Ambiente testado:** `https://inquilino-certo-staging.fly.dev` (`APP_ENV=staging`, `LLM_PROVIDER=stub`, `LLM_MODE=on`, `EMBED_PROVIDER=hash`, Fly.io `iad`, `512mb`, volume isolado `ic_data_staging`)
- **Commit em `staging`:** `e950b56` (`main` pós-PR #14)
- **Produção tocada?** **Não.** `scripts/synthetic_users.py` bloqueia explicitamente `inquilino-certo.fly.dev` (`exit 2`).
- **Higiene LGPD:** `6/6` contas `synth+<run_id>+<persona>@example.invalid` criadas e **100% removidas** via `DELETE /api/v1/auth/me` com verificação pós-exclusão (`GET /api/v1/auth/me -> 401`). A conta do script de screenshots também foi excluída (`DELETE /api/v1/auth/me -> 204`).

---

## 1. Cobertura das 6 Personas Sintéticas (`[Medido]`)

Das **17 operações** declaradas em `openapi.json`, a bateria `scripts/synthetic_users.py` cobriu **15 operações** (ficaram fora apenas `GET /health/live` e `POST /api/v1/auth/logout`, já exercitadas por testes de integração).

| Persona | Escopo exercitado | Tempo | Resultado |
| --- | --- | ---: | --- |
| **P1 — Inquilino apressado** | `/health/ready`, `/status`, `/api/v1/indices`, `register`, `login`, `reajuste`, `multa-rescisao`, `atraso`, paginação por cursor (`limit=2`) | `811.4 ms` + `3583.5 ms` | ✅ `PASS` (`env=staging`, `sha=e950b56`, `6` IDs em `3` páginas, zero duplicata/perda, todos `*_cents` inteiros) |
| **P2 — Contrato problemático** | `contratos/extrair` (PDF nativo + CPF), `contratos/auditar` (`confirmado_pelo_usuario=false` → `422` RFC 9457; `Diverge` + `minuta`; negação sem falso positivo), `rag/buscar` (`hybrid`, `bm25`, `dense`) | `2188.6 ms` | ✅ `PASS` (`5` steps, citações 100% nas evidências, `0` PII em `steps[]`, `0` promessas de causa ganha) |
| **P3 — Vistoria multimodal** | `vistoria/comparar` (`multipart/form-data`: `ambiente`, `observacao`, `entrada`, `saida`), JPEG/WebP com EXIF/GPS sintético, `.jpg` falso, imagem `> 4 MB`, par incompleto | `2555.8 ms` | ✅ `PASS` (`60 B` EXIF removidos, `0` marcadores vazados, todos `4xx` em `application/problem+json`) |
| **P4 — Atacante / Adversarial** | Idempotência (`200` replay + `409 Conflict`), IDOR (`P4a` vs `P4b`), delete isolado, prompt injection PT/EN + PII sintética, SQLi em `q`, Unicode, `*_cents` inválidos, datas invertidas | `4274.8 ms` | ✅ `PASS` (`0` vazamentos cross-account, `0` PII bruta, `0` HTTP `500`, `0` stack trace) |
| **P5 — Carga leve & Degradação** | `k6 smoke` em `staging`, disparo rápido de `POST /api/v1/auth/login` para validar `429` RFC 9457, degradação local `LLM_MODE=off` / `LLM_STUB_DELAY_MS=400` | `3219.0 ms` (probe `429`) | ✅ `PASS` (`429` RFC 9457 na tentativa `8`, somada às `7` chamadas auth de `P1–P6`, batendo `_AUTH_RATE_LIMIT = 15/min`) |
| **P6 — Ciclo LGPD** | `DELETE /api/v1/auth/me` → `GET /me` (`401`) → `POST /login` (`401`) + Playwright E2E completo | `1726.6 ms` | ✅ `PASS` (`6/6` contas limpas e verificadas `401`) |

### `k6 smoke` em `staging` (`BR → Fly.io iad`) e degradação local
- **`k6 smoke` (`https://inquilino-certo-staging.fly.dev`, `10 VUs / 20s`):**
  - `checks`: **`100.00%` (`256/256`)** · `http_req_failed`: **`0.00%` (`0/256`)** · `12.57 req/s` · `1.4 MB` recebidos.
  - `http_req_duration`: `min=180.98 ms | med=195.24 ms | avg=194.4 ms | P90=200.52 ms | P95=201.3 ms | P99=204.38 ms | max=220.52 ms`.
  - Leitura: `P99 < 400 ms` ✅ e `rate < 1%` ✅; `P95 < 150 ms` (calibrado para localhost) ultrapassado apenas pelo **RTT Brasil → `iad` (`~181 ms`)** — jitter real do servidor foi `~20 ms` (`181 → 201 ms`).
- **Degradação local (sem alterar env de `staging`):**
  - `LLM_MODE=off`: HTTP `200`, `veredito=Diverge`, `provider=deterministic_fallback`, `duration_ms=50.4 ms`, `steps=5`.
  - `LLM_STUB_DELAY_MS=400`: HTTP `200`, `veredito=Diverge`, `provider=stub`, `duration_ms=469.17 ms`, `steps=5`.
- **Playwright E2E + `axe-core` WCAG 2.2 AA direto em `staging`:** **`10 passed (37.7s)`** (`desktop` + `mobile`, claro + escuro, Auth → HITL → Vistoria → Cursor → LGPD; usando Chrome do sistema via `PW_CHROME_PATH`).

---

## 2. Bugs e achados técnicos reais

1. **Contrato OpenAPI incompleto em `POST /api/v1/vistoria/comparar` (confirmado em `openapi.json`):**
   - Chaves atuais da operação: `['operationId', 'responses', 'summary', 'tags']` — **`has requestBody: False`**.
   - Causa: a rota lê `await request.form()` manualmente após adquirir `BoundedSemaphore` (correto para anti-OOM pré-body), mas não declara `openapi_extra={"requestBody": ...}` descrevendo os campos `multipart/form-data` (`ambiente`, `observacao`, `entrada`, `saida`).
   - Impacto: consumidores de `openapi.json` e ferramentas como `Schemathesis` não descobrem o schema de upload da vistoria.
2. **Telemetria confusa na trilha multiagente (`validador_neutralidade`):**
   - O revisor *Goldfish* observou no screenshot `03-desktop-dark-auditoria-minuta.png`: **`cit_ok=0; blk=0; neut=False`** exibido logo após 6 citações legais e rótulo de "síntese neutra". Precisa ser inspecionado e corrigido/rotulado em PR `fix/*` separado.
3. **Instrução de desenvolvedor vazando no fallback da Vistoria:**
   - Em modo `stub`, o texto retornado ao usuário cita **`Configure Ollama com modelo de visão (ex.: qwen2.5vl:3b)`** — além de confuso para leigos, menciona o modelo de licença não comercial `qwen2.5vl:3b` na UI pública.
4. **Cobertura de `openapi.json` em `test:e2e` local:** Playwright em `apps/web` pedia `chromium_headless_shell-1260` (versão local instalada era `1248`), exigindo `PW_CHROME_PATH` apontando para o Chrome do sistema.

---

## 3. Achados da Revisão Fria *Goldfish* (8 screenshots, zero contexto do código)

Um subagente isolado avaliou exclusivamente 8 screenshots reais de `staging` (desktop `1280×800` e mobile `390×844`, temas claro e escuro, sem ler nenhum arquivo do repo). Principais achados:

### Top 5 melhorias de UX/microcopy (ranqueadas por impacto)
1. **Evitar falso `CONFERE` no reajuste sem boleto:** quando `Valor cobrado no boleto` está vazio, exibir selo neutro (`CÁLCULO INFORMATIVO`), nunca `CONFERE` verde. Dar cores semânticas consistentes às pílulas de status no Histórico em dark mode.
2. **Remover vazamento técnico/dev da UI do usuário:** ocultar `v1.2 • T3 + Multimodal`, `SQLite (modo WAL)`, `SHA-256`, `BCB 433`, `stub`, `Ollama / qwen2.5vl:3b`, `PII`, `HITL`, `EXIF/GPS/XMP 61 B` e recolher a trilha técnica multiagente (`triador_guardrail`, `cit_ok=0`, `neut=False`) atrás de um painel técnico opcional.
3. **Inverter hierarquia da Vistoria:** promover **`Imprimir / Salvar PDF`** para botão primário (mover `Markdown`/`JSON` para secundário "Exportar dados") e colocar `Adicionar ambiente (1/5)` **antes** de `Comparar vistoria`.
4. **Higienizar UX de erro, ação destrutiva e pluralização:** borda/erro inline no campo inválido em vez de botão `Tentar novamente`; ocultar `Limpar resultado` quando não houver resultado; separar e estilizar `Excluir conta` longe de `Sair`; corrigir `item(ns)`, `par(es)`, `mês(es)`, `->` → `→` e espaço inseparável `R$\u00a0` no mobile.
5. **Enxugar citações legais e polir responsividade:** filtrar citações irrelevantes na auditoria (apareceram `art. 1.333` de condomínio e `art. 21` de sublocação em caso de caução + fiador; `art. 43` sem contexto), ajustar badge do topo (`width: fit-content` no mobile), revisar `sticky` da sidebar em telas longas e adicionar affordance de clique nos cards do Histórico.

### Outros pontos observados no *Goldfish*
- **Nota honesta sobre prévia de imagem na Vistoria (`04`):** os ícones de imagem quebrada ocorreram porque a fixture sintética JPEG/WebP (`~35 B`) não contém pixels decodificáveis — **não** representa bug comprovado com fotos reais. Ainda assim, vale testar manualmente com JPEG/WebP real e exibir fallback amigável em `onError`.
- **Contradição privacidade × conta (`05`/`08`):** texto diz *"Simulações anônimas salvas localmente no SQLite..."* mesmo com sessão autenticada.
- **Deflação aparentemente inconsistente (`02`):** checkbox de deflação desmarcado, porém a tabela mensal exibe `-0,11%` com redução do fator acumulado sem explicação clara.
- **Contraste/estilo pontuais no dark mode:** placeholder discreto em `07` e botão nativo `Escolher arquivo` destoando do tema.

---

## 4. Pontos que ainda parecem frágeis

- **Lacuna lexical em consultas leigas (`leigo: 2/12` offline):** ainda sem dados humanos reais para guiar expansão de consulta vs. embedding multilíngue (`bge-m3`).
- **Rate limit de autenticação em memória por instância:** adequado em T3 single-machine, mas perde estado em restart e não escala para múltiplas réplicas.
- **Latência geográfica `BR → iad` (`~181 ms` RTT):** inevitável enquanto o Fly.io não reativar região na América do Sul.
- **Observabilidade OTLP ainda desligada em runtime:** `OTEL_EXPORTER_OTLP_ENDPOINT` segue vazia (pronta para ligar quando houver tráfego real).

---

## 5. O que NÃO foi validado (fora do alcance de automação)

- Compreensão real de pessoas leigas sobre `Confere` / `Diverge` / `Dados insuficientes`, memória de cálculo e minuta extrajudicial.
- Confiança emocional, sensação de segurança e propensão real de uso antes de assinar ou contestar um contrato.
- Documentos reais complexos (PDFs escaneados, contratos de 15 páginas com formatação irregular, fotos reais de celular em baixa luz).
- Fluxo real com **LLM generativa ativa** (todos os testes em `staging` rodaram com `LLM_PROVIDER=stub`).
