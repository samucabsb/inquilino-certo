"""Autenticação forte (Argon2id + sessões SHA-256 + anti-IDOR) em SQLite WAL."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_AUTH_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_sha256 TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires_at_utc TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id);
"""


@dataclass(frozen=True, slots=True)
class AuthUser:
    id: str
    email: str


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class AuthRepository:
    def __init__(self, db_path: Path, *, busy_timeout_ms: int = 5000) -> None:
        self._lock = threading.Lock()
        self._hasher = PasswordHasher()
        # Hash dummy aleatório para mitigar timing oracle quando e-mail não existe no login.
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(32))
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
            self._conn.executescript(_AUTH_SCHEMA)

    def create_user(self, *, email: str, password: str) -> AuthUser:
        norm_email = email.strip().lower()
        if "@" not in norm_email or len(norm_email) < 5:
            raise ValueError("E-mail inválido.")
        if len(password) < 8:
            raise ValueError("Senha deve ter pelo menos 8 caracteres.")

        user_id = str(uuid.uuid4())
        pw_hash = self._hasher.hash(password)
        now = datetime.now(UTC).isoformat()
        with self._lock, self._conn:
            try:
                self._conn.execute(
                    "INSERT INTO users (id, email, password_hash, created_at_utc) "
                    "VALUES (?, ?, ?, ?)",
                    (user_id, norm_email, pw_hash, now),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("E-mail já cadastrado.") from exc
        return AuthUser(id=user_id, email=norm_email)

    def authenticate(self, *, email: str, password: str) -> AuthUser | None:
        norm_email = email.strip().lower()
        with self._lock:
            row = self._conn.execute(
                "SELECT id, email, password_hash FROM users WHERE email = ?",
                (norm_email,),
            ).fetchone()
        if row is None:
            try:
                self._hasher.verify(self._dummy_hash, password)
            except VerifyMismatchError:
                return None
            return None
        stored_hash = str(row["password_hash"])
        try:
            self._hasher.verify(stored_hash, password)
        except VerifyMismatchError:
            return None
        if self._hasher.check_needs_rehash(stored_hash):
            new_hash = self._hasher.hash(password)
            with self._lock, self._conn:
                self._conn.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (new_hash, str(row["id"])),
                )
        return AuthUser(id=str(row["id"]), email=str(row["email"]))

    def create_session(self, *, user_id: str, ttl_hours: int = 24) -> str:
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
        now = datetime.now(UTC)
        expires = now + timedelta(hours=ttl_hours)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO sessions (token_sha256, user_id, expires_at_utc, created_at_utc) "
                "VALUES (?, ?, ?, ?)",
                (token_hash, user_id, expires.isoformat(), now.isoformat()),
            )
        return raw_token

    def get_user_by_session(self, raw_token: str | None) -> AuthUser | None:
        if not raw_token:
            return None
        token_hash = _hash_token(raw_token)
        with self._lock:
            row = self._conn.execute(
                "SELECT s.token_sha256, s.expires_at_utc, u.id, u.email "
                "FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.token_sha256 = ?",
                (token_hash,),
            ).fetchone()
        if row is None:
            return None
        if not hmac.compare_digest(str(row["token_sha256"]), token_hash):
            return None
        expires = datetime.fromisoformat(str(row["expires_at_utc"]))
        if datetime.now(UTC) >= expires:
            self.revoke_session(raw_token)
            return None
        return AuthUser(id=str(row["id"]), email=str(row["email"]))

    def revoke_session(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM sessions WHERE token_sha256 = ?",
                (_hash_token(raw_token),),
            )

    def delete_user(self, user_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

    def close(self) -> None:
        with self._lock:
            self._conn.close()
