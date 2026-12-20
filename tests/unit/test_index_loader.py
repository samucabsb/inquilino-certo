import json
from pathlib import Path

import pytest

from inquilino_certo.infrastructure.index_loader import (
    SnapshotIntegrityError,
    load_index_snapshot,
)


def test_load_real_snapshot_verifies_sha256() -> None:
    path = Path("data/indices_snapshot.json")
    snap = load_index_snapshot(path)
    assert snap.version == "2026-11"
    assert len(snap.sha256) == 64
    assert len(snap.series) == 2


def test_tampered_snapshot_fails_closed(tmp_path: Path) -> None:
    original = json.loads(Path("data/indices_snapshot.json").read_text(encoding="utf-8"))
    original["series"]["IPCA"]["2025-01"] = "99.99"
    tampered = tmp_path / "tampered.json"
    tampered.write_text(json.dumps(original), encoding="utf-8")

    with pytest.raises(SnapshotIntegrityError):
        load_index_snapshot(tampered)
