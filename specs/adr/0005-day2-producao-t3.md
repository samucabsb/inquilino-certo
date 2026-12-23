# ADR-0005 — Day 2 em Produção Real (`T3` no Fly.io `iad`, GHCR, Backup & OTLP)

- **Status:** Aceito
- **Data:** 2026-12-23
- **Escopo:** Empacotamento, CD (*Build Once, Promote Many*), rollback, backup SQLite WAL, guarda de licença e observabilidade OTLP opcional (`PR #11`, `PR #12`, `PR #13` e PR C).

## Contexto

Com a `v1.2.1` concluída em CI e QA local (`ADR-0004`), faltava fechar a maturação operacional **Day 2** em ambiente real (`staging` + `produção`) sem promover o sistema para `T4` (sem Kubernetes, Airflow, MLflow server, Redis/Celery ou Qdrant).

Durante o provisionamento real no Fly.io foram descobertos e corrigidos dois fatos operacionais:
1. A região **`gru` (São Paulo)** não existe mais em `flyctl platform regions` (apenas `iad`, `sjc`, `fra`, `lhr`, `sin`, `nrt`); `iad` (Ashburn, VA) é a região ativa mais próxima do Brasil.
2. O pipe de stdin no Windows PowerShell 5.1 adicionou encoding/quebra incompatível ao salvar `FLY_API_TOKEN`; a criação passou a usar `--json` + validação local + `gh secret set --body`.

## Decisão

1. **Plataforma & topologia (`T3`):** Fly.io (`iad`, `shared-cpu-1x`, `512 MB`), dois apps isolados (`inquilino-certo-staging` e `inquilino-certo`) com volumes criptografados separados (`ic_data_staging` e `ic_data` montados em `/data` com dono `UID 10001`, `chmod 700`).
2. **SQLite WAL em máquina única:** `--ha=false` e `[deploy] strategy = "immediate"` com `kill_timeout = "15s"` (um volume ext4 do Fly.io não pode ser anexado a duas máquinas simultaneamente). `TRUST_FLY_CLIENT_IP = "true"` ativa rate limit seguro atrás da borda Fly.io.
3. **Build Once, Promote Many:** [`.github/workflows/deploy.yml`](../../.github/workflows/deploy.yml) constrói uma única imagem `ghcr.io/samucabsb/inquilino-certo:sha-<commit>`, valida `UID 10001` e escrita em `/data`, executa Trivy (`CRITICAL,HIGH`, `ignore-unfixed: true`) antes do push e promove a **mesma imagem** de `staging` para `production` (com *Required Reviewer* humano).
4. **Política de IA e licença em produção pública:** default `LLM_PROVIDER=stub`, `EMBED_PROVIDER=hash`, `LLM_MODE=on`. Além do bloqueio *fail-closed* de `groq` sem `ALLOW_EXTERNAL_LLM=true` + `LLM_ZDR_CONFIRMED=true`, `AIGateway.validate_startup_policy()` bloqueia **`qwen2.5vl*`** com `ollama` fora de `local` (licença não comercial Qwen Research License).
5. **Rollback & Backup (`RPO <= 24h`, `RTO <= 15 min`):**
   - [`.github/workflows/rollback.yml`](../../.github/workflows/rollback.yml) lista as últimas 10 tags `sha-*`/`v*` do GHCR (`dry_run=true` por padrão), aplica rollback com `--ha=false` e valida `scripts/smoke_deploy.py`.
   - Snapshots automáticos nativos de volume Fly.io (retenção 5) + [`scripts/backup_sqlite.py`](../../scripts/backup_sqlite.py) (`sqlite3.Connection.backup()`, `PRAGMA integrity_check`, `.sha256` revalidado, `--verify-only` em banco descartável) + drill mensal [`.github/workflows/backup-drill.yml`](../../.github/workflows/backup-drill.yml). **Zero upload de backups em claro em GitHub Artifacts públicos.**
6. **Observabilidade OTLP opcional:** `opentelemetry-exporter-otlp-proto-http` incluído nas dependências de runtime, mas ativado **apenas** quando `OTEL_EXPORTER_OTLP_ENDPOINT` está definida (zero rede offline/CI). `flush_otel()` (`force_flush`) roda no shutdown sem matar o `TracerProvider` global de testes.

## Consequências

- **Positivas:** deploy reproduzível entre ambientes, persistência comprovada em `/data` após restart, rollback rápido e auditável, zero exposição de segredos ou backups em repositório público, zero custo fixo de infraestrutura `T4`.
- **Trade-offs medidos:** latência de rede Brasil → `iad` adiciona `~170–185 ms` de RTT sobre os `~13 ms` locais (`k6 smoke` real registrado em [`docs/drills/2026-12-rollback-restore-drill.md`](../../docs/drills/2026-12-rollback-restore-drill.md)).

## Gatilhos explícitos para evoluir para `T4`

- **Postgres gerenciado:** > 1 réplica necessária, escrita concorrente causando `SQLITE_BUSY` ou banco > 5 GB.
- **Backup off-host criptografado (Cloudflare R2 / Backblaze B2):** entrada de usuários reais persistindo dados pessoais em produção.
- **Collector OTLP ativo (ex.: Grafana Cloud Tempo):** necessidade de investigar latência/spans de LLM real em produção.
- **Embeddings multilíngues (`bge-m3`) / região sul-americana:** quando o roteiro de usabilidade e o tráfego justificarem custo maior para melhorar `leigo: 2/12` e reduzir RTT.
