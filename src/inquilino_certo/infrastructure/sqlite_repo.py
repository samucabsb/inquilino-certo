"""Repositório SQLite em modo WAL com constraints, idempotência por usuário e cursor."""

from __future__ import annotations

import base64
import binascii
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
    idempotency_key TEXT,
    user_id TEXT,
    payload_sha256 TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_simulations_created_at
    ON simulations (created_at_utc DESC, id DESC);
"""

_SELECT_BY_IDEM_SQL = (
    "SELECT id, kind, veredito, summary, payload_json, result_json, "
    "created_at_utc, idempotency_key, user_id, payload_sha256 FROM simulations "
    "WHERE COALESCE(user_id, '') = ? AND idempotency_key = ?"
)

_INSERT_SQL = (
    "INSERT INTO simulations "
    "(id, kind, veredito, summary, payload_json, result_json, "
    "created_at_utc, idempotency_key, user_id, payload_sha256) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

_SELECT_PAGE_USER_SQL = (
    "SELECT id, kind, veredito, summary, payload_json, result_json, "
    "created_at_utc, idempotency_key, user_id, payload_sha256 FROM simulations "
    "WHERE user_id = ? ORDER BY created_at_utc DESC, id DESC LIMIT ?"
)

_SELECT_PAGE_USER_CURSOR_SQL = (
    "SELECT id, kind, veredito, summary, payload_json, result_json, "
    "created_at_utc, idempotency_key, user_id, payload_sha256 FROM simulations "
    "WHERE user_id = ? AND (created_at_utc < ? OR (created_at_utc = ? AND id < ?)) "
    "ORDER BY created_at_utc DESC, id DESC LIMIT ?"
)

_SELECT_PAGE_ANON_SQL = (
    "SELECT id, kind, veredito, summary, payload_json, result_json, "
    "created_at_utc, idempotency_key, user_id, payload_sha256 FROM simulations "
    "WHERE user_id IS NULL ORDER BY created_at_utc DESC, id DESC LIMIT ?"
)

_SELECT_PAGE_ANON_CURSOR_SQL = (
    "SELECT id, kind, veredito, summary, payload_json, result_json, "
    "created_at_utc, idempotency_key, user_id, payload_sha256 FROM simulations "
    "WHERE user_id IS NULL AND (created_at_utc < ? OR (created_at_utc = ? AND id < ?)) "
    "ORDER BY created_at_utc DESC, id DESC LIMIT ?"
)

_REBUILD_V2_SQL = """
CREATE TABLE simulations_new (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (
        kind IN ('reajuste','multa_rescisao','atraso','auditoria_contrato','vistoria')
    ),
    veredito TEXT NOT NULL CHECK (veredito IN ('Confere','Diverge','Dados insuficientes')),
    summary TEXT NOT NULL CHECK (length(summary) > 0),
    payload_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    idempotency_key TEXT,
    user_id TEXT,
    payload_sha256 TEXT NOT NULL DEFAULT ''
);
INSERT INTO simulations_new (
    id, kind, veredito, summary, payload_json, result_json,
    created_at_utc, idempotency_key, user_id, payload_sha256
)
SELECT
    id, kind, veredito, summary, payload_json, result_json,
    created_at_utc, idempotency_key, user_id, ''
FROM simulations;
DROP TABLE simulations;
ALTER TABLE simulations_new RENAME TO simulations;
CREATE INDEX IF NOT EXISTS idx_simulations_created_at
    ON simulations (created_at_utc DESC, id DESC);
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
            self._ensure_schema_migrated()
            self._conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_simulations_idem_user "
                "ON simulations (COALESCE(user_id, ''), idempotency_key) "
                "WHERE idempotency_key IS NOT NULL;"
            )

    def _ensure_schema_migrated(self) -> None:
        table_sql_row = self._conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='simulations'"
        ).fetchone()
        table_sql = str(table_sql_row["sql"]) if table_sql_row is not None else ""
        cols = {
            str(r["name"]) for r in self._conn.execute("PRAGMA table_info(simulations)").fetchall()
        }
        needs_rebuild = (
            "'vistoria'" not in table_sql
            or "idempotency_key TEXT UNIQUE" in table_sql
            or "payload_sha256" not in cols
        )
        if not needs_rebuild:
            return
        if "user_id" not in cols:
            self._conn.execute("ALTER TABLE simulations ADD COLUMN user_id TEXT;")
        self._conn.executescript(_REBUILD_V2_SQL)

    def ping(self) -> bool:
        try:
            with self._lock:
                row = self._conn.execute("SELECT 1").fetchone()
            return row is not None
        except sqlite3.Error:
            return False

    def get_by_idempotency_key(
        self, key: str, *, user_id: str | None = None
    ) -> SimulationRecord | None:
        with self._lock:
            row = self._conn.execute(_SELECT_BY_IDEM_SQL, (user_id or "", key)).fetchone()
        return _row_to_record(row) if row is not None else None

    def save(self, record: SimulationRecord) -> SimulationRecord:
        with self._lock, self._conn:
            try:
                self._conn.execute(
                    _INSERT_SQL,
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
                        record.payload_sha256,
                    ),
                )
            except sqlite3.IntegrityError:
                if record.idempotency_key is not None:
                    existing = self._conn.execute(
                        _SELECT_BY_IDEM_SQL,
                        (record.user_id or "", record.idempotency_key),
                    ).fetchone()
                    if existing is not None:
                        return _row_to_record(existing)
                raise
        return record

    def list_recent(self, *, limit: int = 20, user_id: str | None = None) -> list[SimulationRecord]:
        items, _ = self.list_page(limit=limit, user_id=user_id, cursor=None)
        return items

    def list_page(
        self,
        *,
        limit: int = 20,
        user_id: str | None = None,
        cursor: str | None = None,
    ) -> tuple[list[SimulationRecord], str | None]:
        safe_limit = max(1, min(limit, 50))
        fetch_limit = safe_limit + 1
        with self._lock:
            if cursor:
                cur_ts, cur_id = _decode_cursor(cursor)
                if user_id is not None:
                    rows = self._conn.execute(
                        _SELECT_PAGE_USER_CURSOR_SQL,
                        (user_id, cur_ts, cur_ts, cur_id, fetch_limit),
                    ).fetchall()
                else:
                    rows = self._conn.execute(
                        _SELECT_PAGE_ANON_CURSOR_SQL,
                        (cur_ts, cur_ts, cur_id, fetch_limit),
                    ).fetchall()
            elif user_id is not None:
                rows = self._conn.execute(_SELECT_PAGE_USER_SQL, (user_id, fetch_limit)).fetchall()
            else:
                rows = self._conn.execute(_SELECT_PAGE_ANON_SQL, (fetch_limit,)).fetchall()

        records = [_row_to_record(row) for row in rows]
        has_more = len(records) > safe_limit
        page = records[:safe_limit]
        next_cursor: str | None = None
        if has_more and page:
            last = page[-1]
            next_cursor = _encode_cursor(last.created_at_utc, last.id)
        return page, next_cursor

    def delete_by_user(self, user_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM simulations WHERE user_id = ?", (user_id,))

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def _encode_cursor(created_at_utc: str, record_id: str) -> str:
    raw = f"{created_at_utc}|{record_id}".encode()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    padded = cursor + "=" * (-len(cursor) % 4)
    try:
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Cursor de paginação inválido.") from exc
    if "|" not in decoded:
        raise ValueError("Cursor de paginação inválido.")
    cur_ts, cur_id = decoded.split("|", 1)
    if not cur_ts or not cur_id:
        raise ValueError("Cursor de paginação inválido.")
    return cur_ts, cur_id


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
        payload_sha256=str(row["payload_sha256"]),
    )
