"""Repositório SQLite em modo WAL com constraints, transações e idempotência."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from inquilino_certo.domain.models import SimulationKind, SimulationRecord, Verdict

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS simulations (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (
        kind IN ('reajuste', 'multa_rescisao', 'atraso', 'auditoria_contrato', 'vistoria')
    ),
    veredito TEXT NOT NULL CHECK (veredito IN ('Confere', 'Diverge', 'Dados insuficientes')),
    summary TEXT NOT NULL CHECK (length(summary) > 0),
    payload_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    user_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_simulations_created_at
    ON simulations (created_at_utc DESC);
"""


class SqliteSimulationRepository:
    def __init__(self, db_path: Path, *, busy_timeout_ms: int = 5000) -> None:
        self._lock = threading.Lock()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(db_path),
            timeout=busy_timeout_ms / 1000.0,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock, self._conn:
            self._conn.execute("PRAGMA journal_mode = WAL;")
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)};")
            self._conn.executescript(_SCHEMA_SQL)
            # Expand-only migration para bancos criados na Fase 1 sem user_id
            cols = {
                str(r["name"])
                for r in self._conn.execute("PRAGMA table_info(simulations)").fetchall()
            }
            if "user_id" not in cols:
                self._conn.execute("ALTER TABLE simulations ADD COLUMN user_id TEXT;")
            # Garante CHECK atualizado caso banco venha de Fase 2 sem 'vistoria'
            table_sql_row = self._conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='simulations'"
            ).fetchone()
            if table_sql_row is not None and "'vistoria'" not in str(table_sql_row["sql"]):
                self._conn.executescript(
                    "CREATE TABLE simulations_new ("
                    "id TEXT PRIMARY KEY, "
                    "kind TEXT NOT NULL CHECK (kind IN "
                    "('reajuste','multa_rescisao','atraso','auditoria_contrato','vistoria')), "
                    "veredito TEXT NOT NULL CHECK (veredito IN "
                    "('Confere','Diverge','Dados insuficientes')), "
                    "summary TEXT NOT NULL CHECK (length(summary) > 0), "
                    "payload_json TEXT NOT NULL, "
                    "result_json TEXT NOT NULL, "
                    "created_at_utc TEXT NOT NULL, "
                    "idempotency_key TEXT UNIQUE, "
                    "user_id TEXT);"
                    "INSERT INTO simulations_new SELECT * FROM simulations;"
                    "DROP TABLE simulations;"
                    "ALTER TABLE simulations_new RENAME TO simulations;"
                    "CREATE INDEX IF NOT EXISTS idx_simulations_created_at "
                    "ON simulations (created_at_utc DESC);"
                )

    def ping(self) -> bool:
        try:
            with self._lock:
                row = self._conn.execute("SELECT 1").fetchone()
            return row is not None
        except sqlite3.Error:
            return False

    def get_by_idempotency_key(self, key: str) -> SimulationRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, kind, veredito, summary, payload_json, result_json, "
                "created_at_utc, idempotency_key, user_id FROM simulations "
                "WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
        return _row_to_record(row) if row is not None else None

    def save(self, record: SimulationRecord) -> SimulationRecord:
        with self._lock, self._conn:
            try:
                self._conn.execute(
                    "INSERT INTO simulations "
                    "(id, kind, veredito, summary, payload_json, result_json, "
                    "created_at_utc, idempotency_key, user_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        record.id,
                        record.kind.value,
                        record.veredito.value,
                        record.summary,
                        record.payload_json,
                        record.result_json,
                        record.created_at_utc,
                        record.idempotency_key,
                        record.user_id,
                    ),
                )
            except sqlite3.IntegrityError:
                if record.idempotency_key is not None:
                    existing = self._conn.execute(
                        "SELECT id, kind, veredito, summary, payload_json, result_json, "
                        "created_at_utc, idempotency_key, user_id FROM simulations "
                        "WHERE idempotency_key = ?",
                        (record.idempotency_key,),
                    ).fetchone()
                    if existing is not None:
                        return _row_to_record(existing)
                raise
        return record

    def list_recent(self, *, limit: int = 20, user_id: str | None = None) -> list[SimulationRecord]:
        safe_limit = max(1, min(limit, 50))
        with self._lock:
            if user_id is not None:
                rows = self._conn.execute(
                    "SELECT id, kind, veredito, summary, payload_json, result_json, "
                    "created_at_utc, idempotency_key, user_id FROM simulations "
                    "WHERE user_id = ? ORDER BY created_at_utc DESC LIMIT ?",
                    (user_id, safe_limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT id, kind, veredito, summary, payload_json, result_json, "
                    "created_at_utc, idempotency_key, user_id FROM simulations "
                    "WHERE user_id IS NULL ORDER BY created_at_utc DESC LIMIT ?",
                    (safe_limit,),
                ).fetchall()
        return [_row_to_record(row) for row in rows]

    def delete_by_user(self, user_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM simulations WHERE user_id = ?", (user_id,))

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def _row_to_record(row: sqlite3.Row) -> SimulationRecord:
    return SimulationRecord(
        id=str(row["id"]),
        kind=SimulationKind(str(row["kind"])),
        veredito=Verdict(str(row["veredito"])),
        summary=str(row["summary"]),
        payload_json=str(row["payload_json"]),
        result_json=str(row["result_json"]),
        created_at_utc=str(row["created_at_utc"]),
        idempotency_key=str(row["idempotency_key"]) if row["idempotency_key"] is not None else None,
        user_id=str(row["user_id"]) if row["user_id"] is not None else None,
    )
