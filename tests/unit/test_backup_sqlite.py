"""Testes unitários do script de backup/restore SQLite WAL (scripts/backup_sqlite.py)."""

from __future__ import annotations

import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest

from inquilino_certo.domain.models import SimulationKind, SimulationRecord, Verdict
from inquilino_certo.infrastructure.auth_repo import AuthRepository
from inquilino_certo.infrastructure.sqlite_repo import SqliteSimulationRepository

_SPEC = importlib.util.spec_from_file_location(
    "backup_sqlite", Path(__file__).resolve().parents[2] / "scripts" / "backup_sqlite.py"
)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules["backup_sqlite"] = _MOD
_SPEC.loader.exec_module(_MOD)
BackupVerificationError = _MOD.BackupVerificationError
create_backup = _MOD.create_backup
verify_backup = _MOD.verify_backup


def _seed_db(db_path: Path) -> None:
    sim_repo = SqliteSimulationRepository(db_path)
    auth_repo = AuthRepository(db_path)
    try:
        user = auth_repo.create_user(email="backup@exemplo.com", password="SenhaBackup123!")
        auth_repo.create_session(user_id=user.id)
        sim_repo.save(
            SimulationRecord(
                id="bak-sim-1",
                kind=SimulationKind.REAJUSTE,
                veredito=Verdict.CONFERE,
                summary="Registro para teste de backup",
                payload_json="{}",
                result_json="{}",
                created_at_utc="2026-12-23T00:00:00+00:00",
                idempotency_key="bak-key-1",
                user_id=user.id,
                payload_sha256="0" * 64,
            )
        )
    finally:
        auth_repo.close()
        sim_repo.close()


def test_create_and_verify_backup_and_retention(tmp_path: Path) -> None:
    src = tmp_path / "src.db"
    out_dir = tmp_path / "backups"
    out_dir.mkdir()
    _seed_db(src)

    old_db = out_dir / "ic-backup-20200101T000000Z.db"
    old_sha = out_dir / "ic-backup-20200101T000000Z.db.sha256"
    old_db.write_bytes(b"old-backup")
    old_sha.write_text("0" * 64 + "  ic-backup-20200101T000000Z.db\n", encoding="utf-8")
    old_ts = time.time() - (30 * 86400)
    os.utime(old_db, (old_ts, old_ts))
    os.utime(old_sha, (old_ts, old_ts))

    res = create_backup(src, out_dir, keep_days=14)
    assert res.backup_path.is_file()
    assert res.sha256_path.is_file()
    assert len(res.sha256) == 64
    assert res.pruned_count == 1
    assert not old_db.exists()
    assert not old_sha.exists()

    verified = verify_backup(res.backup_path)
    assert verified.integrity_ok is True
    assert verified.sha256 == res.sha256
    assert verified.table_counts == {"users": 1, "sessions": 1, "simulations": 1}


def test_verify_backup_detects_tampering(tmp_path: Path) -> None:
    src = tmp_path / "src.db"
    out_dir = tmp_path / "backups"
    _seed_db(src)

    res = create_backup(src, out_dir, keep_days=14)
    corrupted = bytearray(res.backup_path.read_bytes())
    corrupted[0] ^= 0xFF
    res.backup_path.write_bytes(bytes(corrupted))

    with pytest.raises(BackupVerificationError, match="SHA-256"):
        verify_backup(res.backup_path)
