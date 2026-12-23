"""Backup e verificação de restore SQLite WAL via sqlite3.Connection.backup() + SHA-256."""

from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

REQUIRED_TABLES: tuple[str, ...] = ("users", "sessions", "simulations")
_CHUNK_SIZE = 65_536


class BackupVerificationError(RuntimeError):
    """Falha na verificação de integridade, hash SHA-256 ou schema do backup SQLite."""


@dataclass(frozen=True, slots=True)
class BackupResult:
    backup_path: Path
    sha256_path: Path
    sha256: str
    size_bytes: int
    pruned_count: int


@dataclass(frozen=True, slots=True)
class VerifyResult:
    sha256: str
    integrity_ok: bool
    table_counts: dict[str, int]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_backup(source: Path, dest: Path) -> None:
    src_conn = sqlite3.connect(source)
    dst_conn = sqlite3.connect(dest)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


def _check_integrity(db_path: Path) -> bool:
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
    finally:
        conn.close()
    return bool(row is not None and row[0] == "ok")


def _prune_old_backups(output_dir: Path, *, keep_days: int, protect: Path) -> int:
    if keep_days < 0:
        return 0
    cutoff = time.time() - (keep_days * 86_400)
    pruned = 0
    for candidate in sorted(output_dir.glob("ic-backup-*.db")):
        if candidate.resolve() == protect.resolve():
            continue
        if candidate.stat().st_mtime < cutoff:
            candidate.unlink(missing_ok=True)
            sidecar = candidate.with_suffix(candidate.suffix + ".sha256")
            sidecar.unlink(missing_ok=True)
            pruned += 1
    return pruned


def create_backup(
    source_db: Path,
    output_dir: Path,
    *,
    keep_days: int = 14,
) -> BackupResult:
    if not source_db.is_file():
        raise FileNotFoundError(f"Banco SQLite de origem não encontrado: {source_db}")
    output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    backup_path = output_dir / f"ic-backup-{now.strftime('%Y%m%dT%H%M%SZ')}.db"
    if backup_path.exists():
        backup_path = output_dir / f"ic-backup-{now.strftime('%Y%m%dT%H%M%S%fZ')}.db"

    _sqlite_backup(source_db, backup_path)
    if not _check_integrity(backup_path):
        backup_path.unlink(missing_ok=True)
        raise BackupVerificationError(f"PRAGMA integrity_check falhou em {backup_path}")

    digest = _sha256_file(backup_path)
    sha256_path = backup_path.with_suffix(backup_path.suffix + ".sha256")
    sha256_path.write_text(f"{digest}  {backup_path.name}\n", encoding="utf-8")
    if _sha256_file(backup_path) != digest:
        raise BackupVerificationError(f"Falha ao revalidar SHA-256 de {backup_path}")

    pruned = _prune_old_backups(output_dir, keep_days=keep_days, protect=backup_path)
    return BackupResult(
        backup_path=backup_path,
        sha256_path=sha256_path,
        sha256=digest,
        size_bytes=backup_path.stat().st_size,
        pruned_count=pruned,
    )


def verify_backup(backup_path: Path, *, sha256_path: Path | None = None) -> VerifyResult:
    if not backup_path.is_file():
        raise FileNotFoundError(f"Arquivo de backup não encontrado: {backup_path}")
    sidecar = sha256_path or backup_path.with_suffix(backup_path.suffix + ".sha256")
    if not sidecar.is_file():
        raise BackupVerificationError(f"Checksum SHA-256 ausente: {sidecar}")

    expected = sidecar.read_text(encoding="utf-8").strip().split()[0]
    actual = _sha256_file(backup_path)
    if actual != expected:
        raise BackupVerificationError(
            f"SHA-256 divergente para {backup_path.name}: esperado={expected}, obtido={actual}"
        )

    table_counts: dict[str, int] = {}
    with tempfile.TemporaryDirectory() as tmp_dir:
        restored = Path(tmp_dir) / "restored.db"
        _sqlite_backup(backup_path, restored)
        integrity_ok = _check_integrity(restored)
        if not integrity_ok:
            raise BackupVerificationError(
                f"PRAGMA integrity_check falhou no restore de {backup_path}"
            )
        conn = sqlite3.connect(restored)
        try:
            rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            existing = {str(r[0]) for r in rows}
            missing = [t for t in REQUIRED_TABLES if t not in existing]
            if missing:
                raise BackupVerificationError(f"Tabelas obrigatórias ausentes: {missing}")
            table_counts = {
                "users": int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]),
                "sessions": int(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]),
                "simulations": int(conn.execute("SELECT COUNT(*) FROM simulations").fetchone()[0]),
            }
        finally:
            conn.close()

    return VerifyResult(sha256=actual, integrity_ok=True, table_counts=table_counts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backup e restore drill SQLite WAL.")
    parser.add_argument("--source", type=Path, default=None, help="Caminho do SQLite de origem.")
    parser.add_argument("--output-dir", type=Path, default=Path("/data/backups"))
    parser.add_argument("--keep-days", type=int, default=14)
    parser.add_argument("--verify-only", type=Path, default=None, help="Valida backup existente.")
    parser.add_argument("--sha256-file", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        if args.verify_only is not None:
            vr = verify_backup(args.verify_only, sha256_path=args.sha256_file)
            print(f"VERIFY OK: sha256={vr.sha256} counts={vr.table_counts}")
            return 0
        if args.source is None:
            print("ERRO: informe --source ou --verify-only.", file=sys.stderr)
            return 2
        br = create_backup(args.source, args.output_dir, keep_days=args.keep_days)
        print(
            f"BACKUP OK: file={br.backup_path.name} size={br.size_bytes} "
            f"sha256={br.sha256} pruned={br.pruned_count}"
        )
        return 0
    except (BackupVerificationError, FileNotFoundError, sqlite3.Error) as exc:
        print(f"BACKUP FAIL: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
