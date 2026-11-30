"""OpenAI, Anthropic and local Ollama structured-output clients (stdlib HTTP, no SDKs)."""
from __future__ import annotations

import asyncio
import json
import random


from trading_sim.council.config import (
    ANTHROPIC_API_KEY,
    LLM_MAX_RETRIES,
    LLM_TIMEOUT_SECONDS,
    OLLAMA_BASE_URL,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
)

from trading_sim.council.llm_base import (
    ProviderName,
    LLMGenerationError,
    MissingAPIKeyError,
    TModel,
    _format_exc,
    _is_retryable_error,
    _post_json_sync,
    _strip_json_fences,
)


class OpenAILLMClient:
    """Async OpenAI (and OpenAI-compatible) client enforcing Pydantic JSON outputs."""

    provider: ProviderName = "openai"

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str = "gpt-4o-mini",
        base_url: str = OPENAI_BASE_URL,
        timeout_seconds: float = LLM_TIMEOUT_SECONDS,
        max_retries: int = LLM_MAX_RETRIES,
    ) -> None:
        resolved_key = (api_key if api_key is not None else OPENAI_API_KEY).strip()
        if not resolved_key or resolved_key.startswith("your_"):
            raise MissingAPIKeyError(
                "OPENAI_API_KEY is not configured. Add it to `.env` or enter a session key in the sidebar."
            )
        self.api_key = resolved_key
        self.model_name = model_name.strip() or "gpt-4o-mini"
        self.base_url = (base_url or OPENAI_BASE_URL).strip().rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[TModel],
        temperature: float = 0.4,
    ) -> TModel:
        schema_json = json.dumps(response_schema.model_json_schema(), ensure_ascii=False)
        enforced_system = (
            f"{system_prompt}\n\n"
            "OUTPUT FORMAT REQUIREMENT:\n"
            "Return ONLY a single valid JSON object conforming strictly to this JSON Schema "
            "(no markdown fences, no commentary):\n"
            f"{schema_json}"
        )
        payload = {
            "model": self.model_name,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": enforced_system},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        url = f"{self.base_url}/chat/completions"

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                data = await asyncio.to_thread(
                    _post_json_sync, url, payload, headers, self.timeout_seconds
                )
                choices = data.get("choices") or []
                content = choices[0]["message"]["content"] if choices else ""
                if not isinstance(content, str) or not content.strip():
                    raise LLMGenerationError("OpenAI returned an empty message content.")
                return response_schema.model_validate_json(_strip_json_fences(content))
            except Exception as exc:
                last_error = exc
                if attempt >= self.max_retries or not _is_retryable_error(exc):
                    break
                delay = (0.75 * (2**attempt)) + random.uniform(0.0, 0.35)
                await asyncio.sleep(delay)

        raise LLMGenerationError(
            f"OpenAI call failed for model '{self.model_name}' "
            f"(schema={response_schema.__name__}): {_format_exc(last_error, self.timeout_seconds)}"
        ) from last_error

    async def aclose(self) -> None:
        return None

    async def __aenter__(self) -> OpenAILLMClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()


class AnthropicLLMClient:
    """Async Anthropic Claude client enforcing Pydantic outputs via forced tool schema."""

    provider: ProviderName = "anthropic"

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str = "claude-3-5-sonnet-latest",
        timeout_seconds: float = LLM_TIMEOUT_SECONDS,
        max_retries: int = LLM_MAX_RETRIES,
    ) -> None:
        resolved_key = (api_key if api_key is not None else ANTHROPIC_API_KEY).strip()
        if not resolved_key or resolved_key.startswith("your_"):
            raise MissingAPIKeyError(
                "ANTHROPIC_API_KEY is not configured. Add it to `.env` or enter a session key in the sidebar."
            )
        self.api_key = resolved_key
        self.model_name = model_name.strip() or "claude-3-5-sonnet-latest"
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[TModel],
        temperature: float = 0.4,
    ) -> TModel:
        tool_name = "emit_structured_output"
        payload = {
            "model": self.model_name,
            "max_tokens": 2048,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
            "tools": [
                {
                    "name": tool_name,
                    "description": f"Return structured {response_schema.__name__} JSON.",
                    "input_schema": response_schema.model_json_schema(),
                }
            ],
            "tool_choice": {"type": "tool", "name": tool_name},
        }
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }
        url = "https://api.anthropic.com/v1/messages"

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                data = await asyncio.to_thread(
                    _post_json_sync, url, payload, headers, self.timeout_seconds
                )
                content_blocks = data.get("content") or []
                for block in content_blocks:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        return response_schema.model_validate(block.get("input", {}))
                raise LLMGenerationError("Anthropic response did not include a tool_use block.")
            except Exception as exc:
                last_error = exc
                if attempt >= self.max_retries or not _is_retryable_error(exc):
                    break
                delay = (0.75 * (2**attempt)) + random.uniform(0.0, 0.35)
                await asyncio.sleep(delay)

        raise LLMGenerationError(
            f"Anthropic call failed for model '{self.model_name}' "
            f"(schema={response_schema.__name__}): {_format_exc(last_error, self.timeout_seconds)}"
        ) from last_error

    async def aclose(self) -> None:
        return None

    async def __aenter__(self) -> AnthropicLLMClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()


class OllamaLLMClient:
    """Async Local Ollama client using native JSON Schema structured outputs."""

    provider: ProviderName = "ollama"

    def __init__(
        self,
        model_name: str = "qwen3.5:4b",
        base_url: str = OLLAMA_BASE_URL,
        timeout_seconds: float = max(LLM_TIMEOUT_SECONDS, 120.0),
        max_retries: int = LLM_MAX_RETRIES,
    ) -> None:
        self.model_name = model_name.strip() or "qwen3.5:4b"
        self.base_url = (base_url or OLLAMA_BASE_URL).strip().rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[TModel],
        temperature: float = 0.4,
    ) -> TModel:
        payload = {
            "model": self.model_name,
            "stream": False,
            "format": response_schema.model_json_schema(),
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        url = f"{self.base_url}/api/chat"

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                data = await asyncio.to_thread(
                    _post_json_sync, url, payload, {}, self.timeout_seconds
                )
                content = (data.get("message") or {}).get("content", "")
                if not isinstance(content, str) or not content.strip():
                    raise LLMGenerationError("Ollama returned an empty message content.")
                return response_schema.model_validate_json(_strip_json_fences(content))
            except Exception as exc:
                last_error = exc
                if attempt >= self.max_retries or not _is_retryable_error(exc):
                    break
                delay = (0.75 * (2**attempt)) + random.uniform(0.0, 0.35)
                await asyncio.sleep(delay)

        raise LLMGenerationError(
            f"Ollama call failed for model '{self.model_name}' at {self.base_url} "
            f"(schema={response_schema.__name__}): {_format_exc(last_error, self.timeout_seconds)}"
        ) from last_error

    async def aclose(self) -> None:
        return None

    async def __aenter__(self) -> OllamaLLMClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()
