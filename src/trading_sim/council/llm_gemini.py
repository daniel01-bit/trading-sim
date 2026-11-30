"""Gemini structured-output client (google-genai SDK) with fallback models and pacing."""
from __future__ import annotations

import asyncio
import random
import time

from google import genai
from google.genai import types

from trading_sim.council.config import (
    DEFAULT_MODEL,
    GEMINI_API_KEY,
    GEMINI_MAX_CONCURRENT_PER_MODEL,
    GEMINI_MIN_CALL_INTERVAL_SEC,
    LLM_MAX_RETRIES,
    LLM_TIMEOUT_SECONDS,
)

from trading_sim.council.llm_base import (
    ProviderName,
    LLMGenerationError,
    MissingAPIKeyError,
    TModel,
    _extract_retry_delay_seconds,
    _extract_validated_model,
    _format_exc,
    _is_rate_limit_error,
    _is_retryable_error,
)


DEFAULT_GEMINI_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
)


class GeminiLLMClient:
    """Production async client over `google-genai` with structured Pydantic output enforcement."""

    provider: ProviderName = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str = DEFAULT_MODEL,
        timeout_seconds: float = LLM_TIMEOUT_SECONDS,
        max_retries: int = LLM_MAX_RETRIES,
        fallback_models: tuple[str, ...] | None = None,
    ) -> None:
        resolved_key = (api_key if api_key is not None else GEMINI_API_KEY).strip()
        if not resolved_key or resolved_key == "your_gemini_api_key_here":
            raise MissingAPIKeyError(
                "GEMINI_API_KEY is not configured. Add it to `.env` or enter a session key in the sidebar."
            )

        self.model_name = model_name.strip() or DEFAULT_MODEL
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        raw_fallbacks = DEFAULT_GEMINI_FALLBACK_MODELS if fallback_models is None else fallback_models
        self.fallback_models = tuple(m for m in raw_fallbacks if m and m != self.model_name)
        self._max_concurrent = max(1, GEMINI_MAX_CONCURRENT_PER_MODEL)
        self._min_call_interval = max(0.0, GEMINI_MIN_CALL_INTERVAL_SEC)
        self._semaphore: asyncio.Semaphore | None = None
        self._pace_lock: asyncio.Lock | None = None
        self._last_call_monotonic: float = 0.0
        self._client = genai.Client(api_key=resolved_key)
        # running totals of successful calls, read by the daily run to log cost per council session
        self.usage: dict[str, int] = {"calls": 0, "prompt_tokens": 0, "output_tokens": 0}

    def _count_usage(self, response) -> None:
        meta = getattr(response, "usage_metadata", None)
        self.usage["calls"] += 1
        if meta is None:
            return
        self.usage["prompt_tokens"] += int(getattr(meta, "prompt_token_count", 0) or 0)
        self.usage["output_tokens"] += int(getattr(meta, "candidates_token_count", 0) or 0) + int(
            getattr(meta, "thoughts_token_count", 0) or 0
        )

    async def _pace_call(self) -> None:
        if self._min_call_interval <= 0.0:
            return
        if self._pace_lock is None:
            self._pace_lock = asyncio.Lock()
        async with self._pace_lock:
            now = time.monotonic()
            wait = self._min_call_interval - (now - self._last_call_monotonic)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_call_monotonic = time.monotonic()

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[TModel],
        temperature: float = 0.4,
    ) -> TModel:
        """Execute one async Gemini call returning a validated Pydantic model instance."""
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=response_schema,
        )

        last_error: Exception | None = None
        models_to_try = (self.model_name, *self.fallback_models)

        for model_idx, active_model in enumerate(models_to_try):
            is_primary = model_idx == 0
            # Primary gets full retries; fallback models get 1 fast retry on 429/503.
            base_retries = self.max_retries if is_primary else min(1, self.max_retries)
            max_attempts = (max(base_retries, 3) if is_primary else base_retries) + 1

            for attempt in range(max_attempts):
                try:
                    if self._semaphore is None:
                        self._semaphore = asyncio.Semaphore(self._max_concurrent)
                    async with self._semaphore:
                        await self._pace_call()
                        response = await asyncio.wait_for(
                            self._client.aio.models.generate_content(
                                model=active_model,
                                contents=user_prompt,
                                config=config,
                            ),
                            timeout=self.timeout_seconds,
                        )
                    self._count_usage(response)
                    return _extract_validated_model(response, response_schema)
                except Exception as exc:
                    last_error = exc
                    is_429 = _is_rate_limit_error(exc)
                    if not _is_retryable_error(exc):
                        break
                    allowed_retries = (max(base_retries, 3) if is_primary else base_retries) if is_429 else base_retries
                    if attempt >= allowed_retries:
                        break
                    if is_429:
                        server_delay = _extract_retry_delay_seconds(exc)
                        base_delay = server_delay if server_delay is not None else min(15.0, 4.0 * (attempt + 1))
                        delay = base_delay + random.uniform(0.6, 1.8)
                    else:
                        delay = (0.75 * (2**attempt)) + random.uniform(0.0, 0.35)
                    await asyncio.sleep(delay)

            # Only fail over to another Gemini Flash model on transient availability/quota/timeout errors.
            if last_error is None or not _is_retryable_error(last_error):
                break

        raise LLMGenerationError(
            f"Gemini call failed for model '{self.model_name}' "
            f"(schema={response_schema.__name__}): {_format_exc(last_error, self.timeout_seconds)}"
        ) from last_error

    async def aclose(self) -> None:
        aio_client = getattr(self._client, "aio", None)
        if aio_client is not None and hasattr(aio_client, "aclose"):
            await aio_client.aclose()
        if hasattr(self._client, "close"):
            self._client.close()

    async def __aenter__(self) -> GeminiLLMClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()
