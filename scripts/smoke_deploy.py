"""Smoke check pós-deploy (stdlib-only) para staging e produção."""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class SmokeCheckError(RuntimeError):
    """Falha em uma verificação obrigatória de smoke pós-deploy."""


def _http_request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout_s: float = 10.0,
) -> tuple[int, bytes]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read()


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout_s: float = 10.0,
) -> tuple[int, dict[str, Any]]:
    status, raw = _http_request(url, method=method, payload=payload, timeout_s=timeout_s)
    parsed = json.loads(raw.decode("utf-8")) if raw else {}
    if not isinstance(parsed, dict):
        raise SmokeCheckError(f"Resposta JSON inesperada em {url}: esperado objeto.")
    return status, parsed


def _wait_ready(base_url: str, *, timeout_s: float, poll_interval_s: float) -> None:
    deadline = time.monotonic() + max(0.5, timeout_s)
    last_error = "sem resposta"
    while time.monotonic() < deadline:
        try:
            code, body = _http_json(f"{base_url}/health/ready", timeout_s=min(10.0, timeout_s))
            if code == 200 and body.get("status") == "ready":
                return
            last_error = f"HTTP {code}: {body}"
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last_error = str(exc)
        time.sleep(poll_interval_s)
    raise SmokeCheckError(f"/health/ready não ficou pronto em {timeout_s:.1f}s ({last_error}).")


def run_smoke(
    *,
    base_url: str,
    expected_sha: str | None = None,
    expected_env: str | None = None,
    timeout_s: float = 60.0,
    poll_interval_s: float = 2.0,
) -> dict[str, Any]:
    normalized = base_url.strip().rstrip("/")
    if not (normalized.startswith("http://") or normalized.startswith("https://")):
        raise SmokeCheckError(f"base_url inválida (exige http:// ou https://): {base_url}")

    _wait_ready(normalized, timeout_s=timeout_s, poll_interval_s=poll_interval_s)

    code, status_body = _http_json(f"{normalized}/status")
    if code != 200 or status_body.get("status") != "ok":
        raise SmokeCheckError(f"/status inválido: HTTP {code} {status_body}")
    if expected_sha and status_body.get("commit_sha") != expected_sha:
        got_sha = status_body.get("commit_sha")
        raise SmokeCheckError(f"commit_sha divergente: esperado={expected_sha}, obtido={got_sha}")
    if expected_env and status_body.get("env") != expected_env:
        raise SmokeCheckError(
            f"env divergente: esperado={expected_env}, obtido={status_body.get('env')}"
        )

    reajuste_payload = {
        "aluguel_atual_cents": 250000,
        "indice": "IPCA",
        "competencia_inicio": "2025-01",
        "competencia_fim": "2025-12",
        "valor_cobrado_cents": None,
        "aplicar_deflacao": False,
    }
    code, reajuste_body = _http_json(
        f"{normalized}/api/v1/calculos/reajuste",
        method="POST",
        payload=reajuste_payload,
    )
    if code != 200 or reajuste_body.get("veredito") != "Confere":
        raise SmokeCheckError(f"reajuste falhou: HTTP {code} {reajuste_body}")

    query = urllib.parse.urlencode({"q": "multa rescisao", "mode": "hybrid", "limit": "3"})
    code, rag_body = _http_json(f"{normalized}/api/v1/rag/buscar?{query}")
    resultados = rag_body.get("resultados")
    if code != 200 or rag_body.get("veredito") != "Confere" or not resultados:
        raise SmokeCheckError(f"rag/buscar falhou: HTTP {code} {rag_body}")

    if expected_env != "local":
        docs_code, _ = _http_request(f"{normalized}/docs")
        if docs_code != 404:
            raise SmokeCheckError(
                f"/docs deveria retornar 404 fora de local, retornou HTTP {docs_code}."
            )

    return status_body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke check pós-deploy Inquilino Certo.")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--expected-sha", default=None)
    parser.add_argument("--expected-env", default=None)
    parser.add_argument("--timeout-s", type=float, default=60.0)
    args = parser.parse_args(argv)
    try:
        info = run_smoke(
            base_url=args.base_url,
            expected_sha=args.expected_sha,
            expected_env=args.expected_env,
            timeout_s=args.timeout_s,
        )
    except SmokeCheckError as exc:
        print(f"SMOKE FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"SMOKE OK: env={info.get('env')} commit_sha={info.get('commit_sha')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
