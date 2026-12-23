# Runbook — Backup, Restore & Observabilidade OTLP (`T3`)

Este runbook cobre operação **Day 2** do **Inquilino Certo** em Fly.io (`iad`, 1 máquina por ambiente, volume persistente `/data`, SQLite em modo WAL).

- **RPO alvo:** `<= 24h` (snapshots diários nativos do volume Fly.io + backup lógico sob demanda).
- **RTO alvo:** `<= 15 min` (restore de snapshot ou arquivo `.db` verificado + smoke check).
- **Política LGPD / AppSec:** **zero backup em claro no Git ou em GitHub Artifacts públicos**. Ao copiar backup para fora do volume, criptografe sempre com `age` ou GPG.

---

## 1. Snapshots nativos de volume (Fly.io)

```powershell
# Listar snapshots existentes
flyctl volumes list -a inquilino-certo
flyctl volumes snapshots list <VOLUME_ID>

# Criar snapshot manual antes de migração ou manutenção
flyctl volumes snapshots create <VOLUME_ID>
```

---

## 2. Backup lógico consistente (`sqlite3.Connection.backup()` + SHA-256)

Nunca use `cp` / `shutil.copy2` em banco SQLite WAL ativo. Use sempre `scripts/backup_sqlite.py`:

```bash
# Enviar o utilitário (se não estiver presente em /app/scripts/) e executar via SSH:
# flyctl sftp put scripts/backup_sqlite.py /tmp/backup_sqlite.py -a inquilino-certo
python /tmp/backup_sqlite.py \
  --source /data/inquilino_certo.db \
  --output-dir /data/backups \
  --keep-days 14
```

### Cópia off-host criptografada (opcional antes de R2/B2)

```bash
age -r <SUA_CHAVE_PUBLICA_AGE> \
  -o /tmp/ic-backup-YYYYMMDDTHHMMSSZ.db.age \
  /data/backups/ic-backup-YYYYMMDDTHHMMSSZ.db
```

> **Gatilho para evoluir backup:** quando houver usuários reais persistindo dados em produção, adicionar upload diário automático do `.db.age` para **Cloudflare R2** ou **Backblaze B2** (bucket privado, retenção 30 dias).

---

## 3. Verificação em banco descartável (`--verify-only`)

```bash
python /tmp/backup_sqlite.py --verify-only /data/backups/ic-backup-YYYYMMDDTHHMMSSZ.db
```

O comando valida:
1. Hash SHA-256 idêntico ao sidecar `.sha256`.
2. Restore completo via `sqlite3.Connection.backup()` para diretório temporário descartável.
3. `PRAGMA integrity_check == "ok"`.
4. Presença e contagem das tabelas `users`, `sessions` e `simulations`.

---

## 4. Restore em produção (incidente)

1. Identifique a imagem e o backup alvo validado (`--verify-only` OK).
2. Pare a escrita (escale a máquina para 0 ou pause via `flyctl machine stop <ID> -a inquilino-certo`).
3. Para **snapshot Fly.io**: crie volume restaurado com `flyctl volumes create ic_data --snapshot-id <SNAP_ID> --region iad --size 1` e redeploy com `--ha=false`.
4. Para **arquivo lógico `.db`**: substitua `/data/inquilino_certo.db` (remova `-wal` e `-shm` antigos), garanta permissão do usuário `appuser`:
   ```bash
   chown 10001:10001 /data/inquilino_certo.db
   chmod 600 /data/inquilino_certo.db
   ```
5. Suba a máquina e valide com o smoke check:
   ```bash
   python scripts/smoke_deploy.py \
     --base-url https://inquilino-certo.fly.dev \
     --expected-env production \
     --timeout-s 60
   ```
6. Registre data, duração (MTTR real), causa raiz e ação preventiva em `docs/drills/`.

---

## 5. Observabilidade OTLP opcional (Grafana Cloud Tempo free tier)

Por padrão `OTEL_EXPORTER_OTLP_ENDPOINT` fica vazia (spans apenas em memória, **zero rede offline**). Para exportar spans reais (`http.request`, `rag.search`, `agent.*`, `ai.complete_json`):

```powershell
flyctl secrets set -a inquilino-certo-staging `
  OTEL_EXPORTER_OTLP_ENDPOINT="https://otlp-gateway-prod-sa-east-1.grafana.net/otlp/v1/traces" `
  OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic <TOKEN_BASE64>"
```

Nunca commite tokens OTLP no Git nem no `fly.toml`.
