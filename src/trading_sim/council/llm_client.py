"""Multi-provider async Structured Output clients (Gemini, OpenAI, Anthropic, Ollama).

- Gemini uses the official `google-genai` SDK (`response_schema`).
- OpenAI, Anthropic, and local Ollama use stdlib `urllib.request` via `asyncio.to_thread`
  so zero extra heavyweight SDK dependencies are required.
"""

from __future__ import annotations

from trading_sim.council.config import (
    LLM_MAX_RETRIES,
    LLM_TIMEOUT_SECONDS,
    OLLAMA_BASE_URL,
    OPENAI_BASE_URL,
)
from trading_sim.council.llm_base import (  # noqa: F401  (re-exported)
    MODEL_BY_SLOT,
    MODEL_TIERS,
    PROVIDER_LABELS,
    LLMGenerationError,
    MissingAPIKeyError,
    ModelSpec,
    ProviderName,
    StructuredLLMClient,
    _extract_retry_delay_seconds,
    _format_exc,
    _is_rate_limit_error,
    _is_retryable_error,
    _strip_json_fences,
    find_default_slot_label,
)
from trading_sim.council.llm_gemini import DEFAULT_GEMINI_FALLBACK_MODELS, GeminiLLMClient  # noqa: F401
from trading_sim.council.llm_http import AnthropicLLMClient, OllamaLLMClient, OpenAILLMClient  # noqa: F401


def create_llm_client(
    *,
    provider: ProviderName,
    model_name: str,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout_seconds: float = LLM_TIMEOUT_SECONDS,
    max_retries: int = LLM_MAX_RETRIES,
    fallback_models: tuple[str, ...] | None = None,
) -> GeminiLLMClient | OpenAILLMClient | AnthropicLLMClient | OllamaLLMClient:
    """Instantiate the appropriate structured LLM client for the chosen provider."""
    norm = provider.strip().lower()
    if norm == "gemini":
        return GeminiLLMClient(
            api_key=api_key,
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            fallback_models=fallback_models,
        )
    if norm == "openai":
        return OpenAILLMClient(
            api_key=api_key,
            model_name=model_name,
            base_url=base_url or OPENAI_BASE_URL,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
    if norm == "anthropic":
        return AnthropicLLMClient(
            api_key=api_key,
            model_name=model_name,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
    if norm == "ollama":
        return OllamaLLMClient(
            model_name=model_name,
            base_url=base_url or OLLAMA_BASE_URL,
            timeout_seconds=max(timeout_seconds, 120.0),
            max_retries=max_retries,
        )
    raise ValueError(f"Unsupported LLM provider: '{provider}'")
