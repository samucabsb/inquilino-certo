# Drill Real Day 2 — Deploy, `k6 smoke`, Rollback & Backup/Restore (`2026-12-23`)

Evidências reais medidas após promoção do **Inquilino Certo** (`v1.2.1`, commit `e6d71f41e5946d88cf168c971135b7a6392a819b`) em **Fly.io (`iad`)** usando **Build Once, Promote Many** via GHCR (`LLM_PROVIDER=stub`, `EMBED_PROVIDER=hash`).

## 1. Ambientes no ar (`[Medido]`)

| Ambiente | URL | Máquina / Região | Volume `/data` | Imagem GHCR ativa | Smoke pós-deploy |
| --- | --- | --- | --- | --- | --- |
| **Staging** | https://inquilino-certo-staging.fly.dev | `82d4460a00d748` (`iad`) | `ic_data_staging` (`vol_42ogkg1gkpmngm8r`, `1 GB`, criptografado) | `sha-e6d71f41e5946d88cf168c971135b7a6392a819b` | `OK` (CI run [`51382607008`](https://github.com/samucabsb/inquilino-certo/actions/runs/51382607008), `23s`) |
| **Produção** | https://inquilino-certo.fly.dev | `8656705fe4d518` (`iad`) | `ic_data` (`vol_vzgk8k9e8d2m0ger`, `1 GB`, criptografado) | `sha-e6d71f41e5946d88cf168c971135b7a6392a819b` | `SMOKE OK` (`/health/ready`, `/status`, `reajuste`, `rag/buscar`, `/docs == 404`) |

## 2. `k6 smoke` contra produção real (`https://inquilino-certo.fly.dev`)

Comando executado após warm-up (`/health/ready` → `{"status":"ready"}`):

```powershell
k6 run -e BASE_URL=https://inquilino-certo.fly.dev -e PROFILE=smoke scripts/k6-load-test.js
```

| Métrica | Valor real medido | Threshold (`smoke` localhost) | Leitura técnica |
| --- | --- | --- | --- |
| Requisições | `249` (`12.17 req/s`) | — | 10 VUs por `20s`, 8 queries híbridas rotativas |
| `http_req_failed` | **`0.00%`** (`0/249`) | `< 1%` ✅ | Zero erros HTTP/timeout |
| `checks` | **`100.00%`** (`249/249`) | `100%` ✅ | Todas as respostas retornaram `200` |
| `min` / `med (P50)` / `avg` | `183.77 ms` / `197.86 ms` / `204.19 ms` | — | Piso de `183.77 ms` = RTT rede Brasil → `iad` (EUA) |
| `P90` / `P95` | `215.83 ms` / **`222.01 ms`** | `P95 < 150 ms` ⚠️ (exit `99`) | Processamento servidor ≈ `~13–38 ms` + RTT `~184 ms` |
| `P99` / `max` | **`306.86 ms`** / `509.05 ms` | `P99 < 400 ms` ✅ | Estável sem fila longa |

> **Conclusão honesta:** o threshold `P95 < 150 ms` foi calibrado para localhost (`12.99 ms`). Como o Fly.io removeu a região `gru` (São Paulo), o RTT Brasil → `iad` (Ashburn, VA) sozinho é `~170–185 ms`. Não relaxamos o threshold sem necessidade; para reduzir RTT no futuro, seria preciso região sul-americana (gatilho registrado no [`ADR-0005`](../../specs/adr/0005-day2-producao-t3.md)).

## 3. Drill real de Rollback (`staging`)

| Etapa | Run GitHub Actions | Transição | Tempo job | MTTR total (disparo → smoke OK) | Status |
| --- | --- | --- | --- | --- | --- |
| Dry-run (listar 10 tags GHCR) | [`51383396516`](https://github.com/samucabsb/inquilino-certo/actions/runs/51383396516) | Inspeção | — | — | ✅ `success` |
| **Rollback (revert)** | [`51383543206`](https://github.com/samucabsb/inquilino-certo/actions/runs/51383543206) | `sha-e6d71f4` → `sha-7dd3595` | `24s` | **`32.7s`** | ✅ `success` + smoke OK |
| **Recuperação (forward)** | [`51383657496`](https://github.com/samucabsb/inquilino-certo/actions/runs/51383657496) | `sha-7dd3595` → `sha-e6d71f4` | `31s` | **`40.1s`** | ✅ `success` + smoke OK |

**RTO observado:** **`~33s`** (muito abaixo da meta `RTO <= 15 min`).

## 4. Drill real de Backup & Restore (SQLite WAL + Snapshot Fly.io)

- **Snapshot nativo Fly.io (`vol_42ogkg1gkpmngm8r`):** ID **`vs_LG2pBAQn9N3TgJ3ab8ZZ`**, status **`created`**, tamanho armazenado **`33 MiB`** (`vol size 1.0 GiB`, retenção **`5 dias`**).
- **Workflow `backup-drill.yml` (SHA-256 + `sqlite3.Connection.backup()` + restore descartável):** run [`51383390322`](https://github.com/samucabsb/inquilino-certo/actions/runs/51383390322) — **`success`** (zero upload de artifact em repositório público).

## 5. Pós-mortem rápido (blameless) — 2 falhas operacionais corrigidas no dia

1. **Falha:** `Error: region gru not found` ao criar volumes no Fly.io.
   - **Causa:** Fly.io descontinuou `gru` (não consta mais em `flyctl platform regions`).
   - **Correção:** PR #13 ([`6f56262`](https://github.com/samucabsb/inquilino-certo/commit/6f56262)) migrou `fly.toml`, `fly.staging.toml`, `deploy.yml` e runbook para `iad`.
2. **Falha:** `Authenticate: token validation error` no job `Deploy Staging` ([`51382607008`](https://github.com/samucabsb/inquilino-certo/actions/runs/51382607008)).
   - **Causa:** pipe de string no Windows PowerShell 5.1 para `gh secret set` via stdin alterou o encoding/quebra do token `FlyV1 `.
   - **Correção:** regenerados tokens com `flyctl tokens create deploy -j`, validados localmente com `flyctl status -t <token>` e gravados com `gh secret set --body <token>`; re-run da `51382607008` passou verde em `23s`.
