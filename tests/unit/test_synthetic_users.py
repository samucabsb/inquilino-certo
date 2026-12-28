"""Testes unitarios leves dos helpers da bateria sintetica (scripts/synthetic_users.py)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

from inquilino_certo.infrastructure.image_sanitizer import sanitize_image_bytes
from inquilino_certo.infrastructure.pdf_extractor import extract_text_from_pdf_bytes

_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str) -> object:
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_FIX = _load("synthetic_fixtures")
_MOD = _load("synthetic_users")


def test_blocks_production_and_allows_staging_dry_run() -> None:
    assert _MOD.main(["--base-url", "https://inquilino-certo.fly.dev", "--dry-run"]) == 2  # type: ignore[attr-defined]
    assert _MOD.main(["--base-url", "https://inquilino-certo-staging.fly.dev", "--dry-run"]) == 0  # type: ignore[attr-defined]


def test_synthetic_artifacts_are_valid_and_contain_strippable_metadata() -> None:
    pdf_bytes = _FIX.minimal_text_pdf("Aluguel R$ 2500,00 prazo 30 meses")  # type: ignore[attr-defined]
    extracted = extract_text_from_pdf_bytes(pdf_bytes)
    assert "Aluguel" in extracted and "2500,00" in extracted

    san_jpg = sanitize_image_bytes(_FIX.synthetic_jpeg_with_exif())  # type: ignore[attr-defined]
    assert san_jpg.metadata_bytes_removed > 0
    assert b"GPS-FAKE" not in san_jpg.data

    san_webp = sanitize_image_bytes(_FIX.synthetic_webp_with_exif())  # type: ignore[attr-defined]
    assert san_webp.metadata_bytes_removed > 0
    assert b"GPS-FAKE" not in san_webp.data


def test_assertion_helpers_reject_bad_errors_and_promises() -> None:
    bad_html = httpx.Response(422, headers={"content-type": "text/html"}, text="<html>err</html>")
    with pytest.raises(_FIX.SyntheticCheckError, match="content-type"):  # type: ignore[attr-defined]
        _FIX.assert_problem_json(bad_html, 422, "bad_html")  # type: ignore[attr-defined]

    good_rfc = httpx.Response(
        422,
        headers={"content-type": "application/problem+json"},
        json={
            "type": "about:blank",
            "title": "Erro",
            "status": 422,
            "detail": "Invalido",
            "instance": "/x",
        },
    )
    _FIX.assert_problem_json(good_rfc, 422, "good_rfc")  # type: ignore[attr-defined]

    with pytest.raises(_FIX.SyntheticCheckError, match="promessa vedada"):  # type: ignore[attr-defined]
        _FIX.assert_no_forbidden_promises("Isso é causa ganha no tribunal", "promise")  # type: ignore[attr-defined]
