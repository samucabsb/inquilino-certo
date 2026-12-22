"""AI Gateway fail-closed (Ollama local, Groq nuvem, Stub determinístico)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from opentelemetry import trace

from inquilino_certo.infrastructure.metrics import (
    AI_CACHE_HITS_TOTAL,
    AI_GUARDRAIL_BLOCKS_TOTAL,
    AI_TOKENS_TOTAL,
)

_tracer = trace.get_tracer("inquilino_certo.ai_gateway")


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
    mode: str = "on"  # off | shadow | on
    stub_delay_ms: int = 0

    @classmethod
    def from_env(cls, *, env: str) -> AIGatewayConfig:
        default_provider = "ollama" if env == "local" else "stub"
        provider = os.getenv("LLM_PROVIDER", default_provider).strip().lower()
        default_model = "llama3.2:3b" if provider == "ollama" else "llama-3.1-8b-instant"
        mode = os.getenv("LLM_MODE", "on").strip().lower()
        if mode not in {"off", "shadow", "on"}:
            mode = "on"
        raw_stub_delay = max(0, min(15_000, int(os.getenv("LLM_STUB_DELAY_MS", "0"))))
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
            mode=mode,
            stub_delay_ms=raw_stub_delay,
        )


@dataclass(frozen=True, slots=True)
class GatewayResult:
    content: str
    provider: str
    cached: bool
    tokens_in: int
    tokens_out: int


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


class AIGateway:
    def __init__(
        self,
        config: AIGatewayConfig,
        *,
        cache_max_entries: int = 256,
        cache_ttl_seconds: float = 3600.0,
        breaker_cooldown_seconds: float = 60.0,
    ) -> None:
        self.config = config
        self._client = httpx.AsyncClient(timeout=config.timeout_seconds)
        self._cache: OrderedDict[str, tuple[float, GatewayResult]] = OrderedDict()
        self._cache_max_entries = max(1, cache_max_entries)
        self._cache_ttl_seconds = max(1.0, cache_ttl_seconds)
        self._breaker_cooldown_seconds = max(1.0, breaker_cooldown_seconds)
        self._breaker_opened_at: float | None = None
        self._quota_day = datetime.now(UTC).date().isoformat()
        self._quota_used = 0
        self._consecutive_failures = 0
        self.validate_startup_policy()

    def _cache_get(self, key: str) -> GatewayResult | None:
        entry = self._cache.get(key)
        if entry is None:
            return None
        expires_at, result = entry
        if time.monotonic() >= expires_at:
            self._cache.pop(key, None)
            return None
        self._cache.move_to_end(key)
        return result

    def _cache_set(self, key: str, result: GatewayResult) -> None:
        expires_at = time.monotonic() + self._cache_ttl_seconds
        self._cache[key] = (expires_at, result)
        self._cache.move_to_end(key)
        while len(self._cache) > self._cache_max_entries:
            self._cache.popitem(last=False)

    def _record_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= 5:
            self._breaker_opened_at = time.monotonic()

    def _record_success(self) -> None:
        self._consecutive_failures = 0
        self._breaker_opened_at = None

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
            now = time.monotonic()
            if self._breaker_opened_at is None:
                self._breaker_opened_at = now
            if now - self._breaker_opened_at < self._breaker_cooldown_seconds:
                AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="circuit_open").inc()
                raise AIGatewayError(
                    "Provedor de IA em circuit breaker; use fallback determinístico."
                )
            # Cooldown expirado -> estado half-open permite 1 sondagem de recuperação.
            self._consecutive_failures = 4
            self._breaker_opened_at = None

    def _cache_key(self, prompt_sha: str, user_payload: str) -> str:
        raw = f"{self.config.provider}|{self.config.model}|{prompt_sha}|{user_payload}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _store_result(
        self, key: str, provider: str, content: str, tokens_in: int, tokens_out: int
    ) -> GatewayResult:
        res = GatewayResult(
            content=content,
            provider=provider,
            cached=False,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )
        self._cache_set(key, res)
        AI_TOKENS_TOTAL.labels(provider=provider, direction="in").inc(tokens_in)
        AI_TOKENS_TOTAL.labels(provider=provider, direction="out").inc(tokens_out)
        return res

    async def _run_with_mode(
        self,
        span_name: str,
        coro_fn: Any,
    ) -> GatewayResult:
        with _tracer.start_as_current_span(span_name) as span:
            span.set_attribute("ai.provider", self.config.provider)
            span.set_attribute("ai.mode", self.config.mode)
            if self.config.mode == "off":
                AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="mode_off").inc()
                raise AIGatewayError("AI Gateway desativado via LLM_MODE=off.")
            result: GatewayResult = await coro_fn()
            span.set_attribute("ai.cached", result.cached)
            if self.config.mode == "shadow":
                return GatewayResult(
                    content="{}",
                    provider=f"shadow:{result.provider}",
                    cached=result.cached,
                    tokens_in=result.tokens_in,
                    tokens_out=result.tokens_out,
                )
            return result

    async def complete_json(
        self, *, system_prompt: str, prompt_sha: str, user_payload: str
    ) -> GatewayResult:
        return await self._run_with_mode(
            "ai.complete_json",
            lambda: self._complete_json_inner(
                system_prompt=system_prompt, prompt_sha=prompt_sha, user_payload=user_payload
            ),
        )

    async def _complete_json_inner(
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
        cached_hit = self._cache_get(key)
        if cached_hit is not None:
            AI_CACHE_HITS_TOTAL.inc()
            return GatewayResult(
                content=cached_hit.content,
                provider=cached_hit.provider,
                cached=True,
                tokens_in=0,
                tokens_out=0,
            )

        self._check_quota_and_circuit()
        self._quota_used += 1

        if self.config.provider == "stub":
            if self.config.stub_delay_ms > 0:
                delay_s = self.config.stub_delay_ms / 1000.0
                await asyncio.sleep(min(delay_s, self.config.timeout_seconds + 0.05))
                if delay_s > self.config.timeout_seconds:
                    AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="stub_timeout").inc()
                    raise AIGatewayError(
                        "Tempo limite excedido no provedor stub (latência simulada)."
                    )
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
            return self._store_result(
                key, "stub", stub_json, tokens_in, max(1, len(stub_json) // 4)
            )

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

                self._record_success()
                return self._store_result(key, self.config.provider, content, tokens_in, tokens_out)
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                last_err = exc
                self._record_failure()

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
        return await self._run_with_mode(
            "ai.compare_images_json",
            lambda: self._compare_images_inner(
                system_prompt=system_prompt,
                prompt_sha=prompt_sha,
                ambiente=ambiente,
                observacao_usuario=observacao_usuario,
                entrada_bytes=entrada_bytes,
                saida_bytes=saida_bytes,
                entrada_sha256=entrada_sha256,
                saida_sha256=saida_sha256,
            ),
        )

    async def _compare_images_inner(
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
        cache_input = f"vision|{self.config.vision_model}|{entrada_sha256}|{saida_sha256}"
        key = self._cache_key(prompt_sha, f"{cache_input}|{observacao_usuario[:200]}")
        cached_hit = self._cache_get(key)
        if cached_hit is not None:
            AI_CACHE_HITS_TOTAL.inc()
            return GatewayResult(
                content=cached_hit.content,
                provider=cached_hit.provider,
                cached=True,
                tokens_in=0,
                tokens_out=0,
            )

        self._check_quota_and_circuit()
        self._quota_used += 1

        if self.config.provider == "stub":
            if self.config.stub_delay_ms > 0:
                delay_s = self.config.stub_delay_ms / 1000.0
                await asyncio.sleep(min(delay_s, self.config.timeout_seconds + 0.05))
                if delay_s > self.config.timeout_seconds:
                    AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="stub_timeout").inc()
                    raise AIGatewayError(
                        "Tempo limite excedido no provedor stub (latência simulada)."
                    )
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
            return self._store_result(key, "stub", stub_json, 120, max(1, len(stub_json) // 4))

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
            self._record_success()
            return self._store_result(key, "ollama", content, tokens_in, tokens_out)
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            self._record_failure()
            raise AIGatewayError("Falha ao consultar modelo de visão local (Ollama).") from exc

    async def aclose(self) -> None:
        await self._client.aclose()
