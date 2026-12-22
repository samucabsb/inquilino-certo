"""Testes de ciclo de vida de autenticação (login, logout, rehash Argon2id, expiração)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from inquilino_certo.api import auth_routes
from inquilino_certo.api.app import create_app
from inquilino_certo.infrastructure.ai_gateway import AIGatewayConfig
from inquilino_certo.infrastructure.auth_repo import AuthRepository


def _stub_cfg() -> AIGatewayConfig:
    return AIGatewayConfig(
        provider="stub",
        model="stub",
        env="local",
        ollama_base_url="http://127.0.0.1:11434",
        groq_api_key=None,
        allow_external_llm=False,
        zdr_confirmed=False,
        timeout_seconds=2.0,
        max_input_tokens=4000,
        max_output_tokens=700,
        daily_global_quota=100,
        kill_switch=False,
    )


def test_auth_login_logout_wrong_password_and_duplicate(tmp_path: Path) -> None:
    auth_routes._auth_attempts.clear()
    app = create_app(
        env="local",
        db_path=tmp_path / "auth.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_cfg(),
    )
    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": "maria@exemplo.com", "password": "SenhaForte123!"},
        )
        assert reg.status_code == 201

        dup = client.post(
            "/api/v1/auth/register",
            json={"email": "maria@exemplo.com", "password": "SenhaForte123!"},
        )
        assert dup.status_code == 422

        out = client.post("/api/v1/auth/logout")
        assert out.status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401

        bad_pw = client.post(
            "/api/v1/auth/login",
            json={"email": "maria@exemplo.com", "password": "SenhaErrada999!"},
        )
        assert bad_pw.status_code == 401

        missing_user = client.post(
            "/api/v1/auth/login",
            json={"email": "naoexiste@exemplo.com", "password": "SenhaForte123!"},
        )
        assert missing_user.status_code == 401

        ok = client.post(
            "/api/v1/auth/login",
            json={"email": "maria@exemplo.com", "password": "SenhaForte123!"},
        )
        assert ok.status_code == 200
        cookie = ok.headers.get("set-cookie", "").lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == "maria@exemplo.com"
    auth_routes._auth_attempts.clear()


def test_auth_repo_validation_rehash_and_expired_session(tmp_path: Path) -> None:
    db_path = tmp_path / "repo_auth.db"
    repo = AuthRepository(db_path)
    try:
        with pytest.raises(ValueError, match="E-mail"):
            repo.create_user(email="abc", password="Password123!")
        with pytest.raises(ValueError, match="8 caracteres"):
            repo.create_user(email="ok@exemplo.com", password="short")

        user = repo.create_user(email="rehash@exemplo.com", password="Password123!")
        weak_hasher = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1)
        weak_hash = weak_hasher.hash("Password123!")
        conn = sqlite3.connect(db_path)
        try:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (weak_hash, user.id))
            conn.commit()
        finally:
            conn.close()

        authed = repo.authenticate(email="rehash@exemplo.com", password="Password123!")
        assert authed is not None and authed.id == user.id

        conn2 = sqlite3.connect(db_path)
        try:
            new_hash = conn2.execute(
                "SELECT password_hash FROM users WHERE id = ?", (user.id,)
            ).fetchone()[0]
        finally:
            conn2.close()
        assert new_hash != weak_hash

        # Sessão expirada é revogada automaticamente e retorna None.
        expired_token = repo.create_session(user_id=user.id, ttl_hours=-1)
        assert repo.get_user_by_session(expired_token) is None
        assert repo.get_user_by_session("token-inexistente") is None
        repo.revoke_session(None)
    finally:
        repo.close()
