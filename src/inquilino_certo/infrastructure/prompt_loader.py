"""Carregamento e validação SHA-256 de prompts congelados no startup."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


class PromptIntegrityError(RuntimeError):
    """Prompt divergente do hash SHA-256 congelado em versao_congelada.json."""


def load_prompt(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text, digest


def load_verified_prompts(manifest_path: Path) -> dict[str, tuple[str, str]]:
    """Carrega prompts 1× no lifespan e valida SHA-256 contra versao_congelada.json."""
    if not manifest_path.is_file():
        raise PromptIntegrityError(f"Manifesto de prompts não encontrado: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get("prompts", {})
    loaded: dict[str, tuple[str, str]] = {}
    for name, meta in entries.items():
        prompt_path = Path(str(meta["file"]))
        if not prompt_path.is_file():
            raise PromptIntegrityError(f"Prompt ausente: {prompt_path}")
        text, actual_sha = load_prompt(prompt_path)
        expected_sha = str(meta["sha256"])
        if actual_sha != expected_sha:
            raise PromptIntegrityError(
                f"Hash SHA-256 inválido para prompt '{name}': {actual_sha} != {expected_sha}"
            )
        loaded[str(name)] = (text, actual_sha)
    return loaded
