"""AI Gateway fail-closed (Ollama local, Groq nuvem, Stub determinístico)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from inquilino_certo.infrastructure.metrics import (
    AI_CACHE_HITS_TOTAL,
    AI_GUARDRAIL_BLOCKS_TOTAL,
    AI_TOKENS_TOTAL,
)


class AIGatewayError(RuntimeError):
    """Erro controlado do AI Gateway."""


class ExternalLLMForbiddenError(AIGatewayError):
    """Bloqueio fail-closed: provedor externo sem consentimento/ZDR explícito."""


@dataclass(frozen=True, slots=True)
class AIGatewayConfig:
    provider: str
    model: str
    env: str
    ollama_base_url: str
    groq_api_key: str | None
    allow_external_llm: bool
    zdr_confirmed: bool
    timeout_seconds: float
    max_input_tokens: int
    max_output_tokens: int
    daily_global_quota: int
    kill_switch: bool
    vision_model: str = "qwen2.5vl:3b"
    vision_timeout_seconds: float = 30.0

    @classmethod
    def from_env(cls, *, env: str) -> AIGatewayConfig:
        default_provider = "ollama" if env == "local" else "stub"
        provider = os.getenv("LLM_PROVIDER", default_provider).strip().lower()
        default_model = "llama3.2:3b" if provider == "ollama" else "llama-3.1-8b-instant"
        return cls(
            provider=provider,
            model=os.getenv("LLM_MODEL", default_model).strip(),
            env=env,
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/"),
            groq_api_key=os.getenv("GROQ_API_KEY") or None,
            allow_external_llm=os.getenv("ALLOW_EXTERNAL_LLM", "false").lower() == "true",
            zdr_confirmed=os.getenv("LLM_ZDR_CONFIRMED", "false").lower() == "true",
            timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "8.0")),
            max_input_tokens=int(os.getenv("LLM_MAX_INPUT_TOKENS", "4000")),
            max_output_tokens=int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "700")),
            daily_global_quota=int(os.getenv("RATE_LIMIT_AI_GLOBAL_PER_DAY", "500")),
            kill_switch=os.getenv("LLM_KILL_SWITCH", "false").lower() == "true",
            vision_model=os.getenv("LLM_VISION_MODEL", "qwen2.5vl:3b").strip(),
            vision_timeout_seconds=float(os.getenv("LLM_VISION_TIMEOUT_SECONDS", "30.0")),
        )


@dataclass(frozen=True, slots=True)
class GatewayResult:
    content: str
    provider: str
    cached: bool
    tokens_in: int
    tokens_out: int


def load_prompt(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text, digest


class AIGateway:
    def __init__(self, config: AIGatewayConfig) -> None:
        self.config = config
        self._client = httpx.AsyncClient(timeout=config.timeout_seconds)
        self._cache: dict[str, GatewayResult] = {}
        self._quota_day = datetime.now(UTC).date().isoformat()
        self._quota_used = 0
        self._consecutive_failures = 0
        self.validate_startup_policy()

    def validate_startup_policy(self) -> None:
        if (
            self.config.provider == "groq"
            and self.config.env != "local"
            and not (self.config.allow_external_llm and self.config.zdr_confirmed)
        ):
            AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="fail_closed_policy").inc()
            raise ExternalLLMForbiddenError(
                "Provedor externo 'groq' bloqueado (fail-closed) fora de ambiente local "
                "sem ALLOW_EXTERNAL_LLM=true e LLM_ZDR_CONFIRMED=true."
            )

    def _check_quota_and_circuit(self) -> None:
        if self.config.kill_switch:
            AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="kill_switch").inc()
            raise AIGatewayError("AI Gateway temporariamente desativado (kill switch).")
        today = datetime.now(UTC).date().isoformat()
        if today != self._quota_day:
            self._quota_day = today
            self._quota_used = 0
        if self._quota_used >= self.config.daily_global_quota:
            AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="daily_quota").inc()
            raise AIGatewayError("Cota diária global de IA atingida.")
        if self._consecutive_failures >= 5:
            AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="circuit_open").inc()
            raise AIGatewayError("Provedor de IA em circuit breaker; use fallback determinístico.")

    def _cache_key(self, prompt_sha: str, user_payload: str) -> str:
        raw = f"{self.config.provider}|{self.config.model}|{prompt_sha}|{user_payload}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    async def complete_json(
        self,
        *,
        system_prompt: str,
        prompt_sha: str,
        user_payload: str,
    ) -> GatewayResult:
        # Prefix cache: system_prompt estático primeiro; conteúdo variável no final.
        max_chars = self.config.max_input_tokens * 4
        safe_payload = user_payload[:max_chars]

        key = self._cache_key(prompt_sha, safe_payload)
        if key in self._cache:
            AI_CACHE_HITS_TOTAL.inc()
            hit = self._cache[key]
            return GatewayResult(
                content=hit.content,
                provider=hit.provider,
                cached=True,
                tokens_in=0,
                tokens_out=0,
            )

        self._check_quota_and_circuit()
        self._quota_used += 1

        if self.config.provider == "stub":
            stub_json = json.dumps(
                {
                    "resumo": (
                        "Síntese informativa gerada em modo determinístico (stub). "
                        "Confira os achados objetivos e artigos legais listados abaixo."
                    ),
                    "pontos_verificados": ["Regras determinísticas executadas com sucesso."],
                    "citacoes_ids": [],
                },
                ensure_ascii=False,
            )
            tokens_in = max(1, len(system_prompt + safe_payload) // 4)
            tokens_out = max(1, len(stub_json) // 4)
            res = GatewayResult(
                content=stub_json,
                provider="stub",
                cached=False,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
            self._cache[key] = res
            AI_TOKENS_TOTAL.labels(provider="stub", direction="in").inc(tokens_in)
            AI_TOKENS_TOTAL.labels(provider="stub", direction="out").inc(tokens_out)
            return res

        if self.config.provider == "ollama":
            url = f"{self.config.ollama_base_url}/api/chat"
            body: dict[str, Any] = {
                "model": self.config.model,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0, "num_predict": self.config.max_output_tokens},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": safe_payload},
                ],
            }
            headers: dict[str, str] = {}
        elif self.config.provider == "groq":
            if not self.config.groq_api_key:
                raise AIGatewayError("GROQ_API_KEY ausente para provedor groq.")
            url = "https://api.groq.com/openai/v1/chat/completions"
            body = {
                "model": self.config.model,
                "temperature": 0,
                "max_tokens": self.config.max_output_tokens,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": safe_payload},
                ],
            }
            headers = {"Authorization": f"Bearer {self.config.groq_api_key}"}
        else:
            raise AIGatewayError(f"Provedor LLM não suportado: {self.config.provider}")

        last_err: Exception | None = None
        for attempt in range(2):
            try:
                resp = await self._client.post(url, json=body, headers=headers)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    await asyncio.sleep(0.2 + (secrets.randbelow(150) / 1000.0))
                    continue
                resp.raise_for_status()
                data = resp.json()
                if self.config.provider == "ollama":
                    content = str(data.get("message", {}).get("content", "{}"))
                    tokens_in = int(data.get("prompt_eval_count", 0))
                    tokens_out = int(data.get("eval_count", 0))
                else:
                    content = str(
                        data.get("choices", [{}])[0].get("message", {}).get("content", "{}")
                    )
                    usage = data.get("usage", {})
                    tokens_in = int(usage.get("prompt_tokens", 0))
                    tokens_out = int(usage.get("completion_tokens", 0))

                self._consecutive_failures = 0
                AI_TOKENS_TOTAL.labels(provider=self.config.provider, direction="in").inc(tokens_in)
                AI_TOKENS_TOTAL.labels(provider=self.config.provider, direction="out").inc(
                    tokens_out
                )
                result = GatewayResult(
                    content=content,
                    provider=self.config.provider,
                    cached=False,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                )
                self._cache[key] = result
                return result
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                last_err = exc
                self._consecutive_failures += 1

        raise AIGatewayError(f"Falha ao consultar provedor {self.config.provider}.") from last_err

    async def compare_images_json(
        self,
        *,
        system_prompt: str,
        prompt_sha: str,
        ambiente: str,
        observacao_usuario: str,
        entrada_bytes: bytes,
        saida_bytes: bytes,
        entrada_sha256: str,
        saida_sha256: str,
    ) -> GatewayResult:
        """Compara par de fotos sanitizadas via Ollama visão (ou stub determinístico)."""
        cache_input = f"vision|{self.config.vision_model}|{entrada_sha256}|{saida_sha256}"
        key = self._cache_key(prompt_sha, f"{cache_input}|{observacao_usuario[:200]}")
        if key in self._cache:
            AI_CACHE_HITS_TOTAL.inc()
            hit = self._cache[key]
            return GatewayResult(
                content=hit.content,
                provider=hit.provider,
                cached=True,
                tokens_in=0,
                tokens_out=0,
            )

        self._check_quota_and_circuit()
        self._quota_used += 1

        if self.config.provider == "stub":
            stub_json = json.dumps(
                {
                    "veredito": "Dados insuficientes",
                    "classificacao": "inconclusivo",
                    "descricao": (
                        f"Comparação em modo stub para '{ambiente}'. "
                        "Configure Ollama com modelo de visão (ex.: qwen2.5vl:3b) para "
                        "avaliação visual automática; revise manualmente as evidências."
                    ),
                },
                ensure_ascii=False,
            )
            tokens_in = 120
            tokens_out = max(1, len(stub_json) // 4)
            res = GatewayResult(
                content=stub_json,
                provider="stub",
                cached=False,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
            self._cache[key] = res
            AI_TOKENS_TOTAL.labels(provider="stub", direction="in").inc(tokens_in)
            AI_TOKENS_TOTAL.labels(provider="stub", direction="out").inc(tokens_out)
            return res

        if self.config.provider != "ollama":
            raise AIGatewayError(
                "Comparação visual suporta apenas provedor local 'ollama' (privacidade) ou 'stub'."
            )

        url = f"{self.config.ollama_base_url}/api/chat"
        user_msg = (
            f"Ambiente: {ambiente}\n"
            f"<observacao_usuario>{observacao_usuario[:500]}</observacao_usuario>\n"
            "Compare a imagem 1 (entrada) com a imagem 2 (saída)."
        )
        body: dict[str, Any] = {
            "model": self.config.vision_model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "num_predict": 450},
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": user_msg,
                    "images": [
                        base64.b64encode(entrada_bytes).decode("ascii"),
                        base64.b64encode(saida_bytes).decode("ascii"),
                    ],
                },
            ],
        }
        try:
            resp = await self._client.post(
                url,
                json=body,
                timeout=self.config.vision_timeout_seconds,
            )
            resp.raise_for_status()
            data = resp.json()
            content = str(data.get("message", {}).get("content", "{}"))
            tokens_in = int(data.get("prompt_eval_count", 0))
            tokens_out = int(data.get("eval_count", 0))
            self._consecutive_failures = 0
            AI_TOKENS_TOTAL.labels(provider="ollama", direction="in").inc(tokens_in)
            AI_TOKENS_TOTAL.labels(provider="ollama", direction="out").inc(tokens_out)
            result = GatewayResult(
                content=content,
                provider="ollama",
                cached=False,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
            self._cache[key] = result
            return result
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            self._consecutive_failures += 1
            raise AIGatewayError("Falha ao consultar modelo de visão local (Ollama).") from exc

    async def aclose(self) -> None:
        await self._client.aclose()
