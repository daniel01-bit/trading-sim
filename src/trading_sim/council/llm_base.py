"""Shared LLM client pieces: model tiers, errors, the client protocol and retry helpers."""
from __future__ import annotations

import asyncio
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar

from google.genai import types
from pydantic import BaseModel


TModel = TypeVar("TModel", bound=BaseModel)
ProviderName = Literal["gemini", "openai", "anthropic", "ollama"]

@dataclass(frozen=True)
class ModelSpec:
    """Curated model slot metadata for the UI Tier Slider Slot."""

    slot_label: str
    provider: ProviderName
    model_id: str
    tier: str
    speed: str
    cost_tier: str
    stability: str
    summary: str


PROVIDER_LABELS: dict[ProviderName, str] = {
    "gemini": "Google Gemini",
    "openai": "OpenAI",
    "anthropic": "Anthropic Claude",
    "ollama": "Local Ollama",
}

# Ordered left-to-right on the Tier Slider: Local/Fast -> Balanced -> Deep Reasoning
MODEL_TIERS: tuple[ModelSpec, ...] = (
    ModelSpec(
        slot_label="Ollama · Qwen 4B",
        provider="ollama",
        model_id="qwen3.5:4b",
        tier="Tier 1 · Local",
        speed="Local GPU/CPU",
        cost_tier="$0 Local",
        stability="Local",
        summary="Runs offline via Ollama with native JSON schema output. Zero API cost.",
    ),
    ModelSpec(
        slot_label="Ollama · Qwen 7B",
        provider="ollama",
        model_id="qwen2.5:7b",
        tier="Tier 1 · Local+",
        speed="Local GPU",
        cost_tier="$0 Local",
        stability="Local",
        summary="Stronger local reasoning & instruction following for multi-round debate.",
    ),
    ModelSpec(
        slot_label="Gemini · 3.5 Lite",
        provider="gemini",
        model_id="gemini-3.5-flash-lite",
        tier="Tier 2 · Fast",
        speed="~45s / 2 rounds",
        cost_tier="$ Low",
        stability="Verified",
        summary="Live-verified default. Fast, stable structured outputs with low latency.",
    ),
    ModelSpec(
        slot_label="OpenAI · 4o Mini",
        provider="openai",
        model_id="gpt-4o-mini",
        tier="Tier 2 · Fast",
        speed="~40s / 2 rounds",
        cost_tier="$ Low",
        stability="Stable",
        summary="Reliable JSON adherence and crisp debate personas at low token cost.",
    ),
    ModelSpec(
        slot_label="Gemini · 3.7 Flash",
        provider="gemini",
        model_id="gemini-3.7-flash",
        tier="Tier 3 · Balanced",
        speed="~55s / 2 rounds",
        cost_tier="$$ Mid",
        stability="Watch 503",
        summary="Richer financial nuance; may occasionally hit 503 during peak demand.",
    ),
    ModelSpec(
        slot_label="Claude · 3.5 Haiku",
        provider="anthropic",
        model_id="claude-3-5-haiku-latest",
        tier="Tier 3 · Balanced",
        speed="~50s / 2 rounds",
        cost_tier="$$ Mid",
        stability="Stable",
        summary="Fast Anthropic model with sharp persona contrast via forced tool schema.",
    ),
    ModelSpec(
        slot_label="OpenAI · GPT-4o",
        provider="openai",
        model_id="gpt-4o",
        tier="Tier 4 · Deep",
        speed="~75s / 2 rounds",
        cost_tier="$$$ High",
        stability="Stable",
        summary="High-conviction multi-turn argumentation and nuanced risk synthesis.",
    ),
    ModelSpec(
        slot_label="Claude · 3.5 Sonnet",
        provider="anthropic",
        model_id="claude-3-5-sonnet-latest",
        tier="Tier 4 · Deep",
        speed="~80s / 2 rounds",
        cost_tier="$$$ High",
        stability="Stable",
        summary="Flagship editorial writing quality and disciplined behavioral debate.",
    ),
)

MODEL_BY_SLOT: dict[str, ModelSpec] = {spec.slot_label: spec for spec in MODEL_TIERS}


def find_default_slot_label(provider: str, model_id: str) -> str:
    """Resolve the best matching Tier Slider slot for a configured provider/model."""
    norm_provider = provider.strip().lower()
    norm_model = model_id.strip()
    for spec in MODEL_TIERS:
        if spec.provider == norm_provider and spec.model_id == norm_model:
            return spec.slot_label
    for spec in MODEL_TIERS:
        if spec.model_id == norm_model:
            return spec.slot_label
    for spec in MODEL_TIERS:
        if spec.provider == norm_provider:
            return spec.slot_label
    return "Gemini · 3.5 Lite"


class MissingAPIKeyError(ValueError):
    """Raised when a required provider API key is missing or still a placeholder."""


class LLMGenerationError(RuntimeError):
    """Raised when a structured LLM call fails after retries."""


class StructuredLLMClient(Protocol):
    """Minimal protocol enabling deterministic unit-test fakes without mocking SDK internals."""

    model_name: str

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[TModel],
        temperature: float = 0.4,
    ) -> TModel:
        ...


_RETRY_IN_RE = re.compile(r"retry\s+in\s+([0-9]+(?:\.[0-9]+)?)s", re.IGNORECASE)
_RETRY_DELAY_RE = re.compile(r"['\"]retryDelay['\"]\s*:\s*['\"]([0-9]+(?:\.[0-9]+)?)s['\"]", re.IGNORECASE)


def _is_rate_limit_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    if "limit: 0" in msg or "'quotavalue': '0'" in msg or '"quotavalue": "0"' in msg:
        return False
    return any(sig in msg for sig in ("429", "resource_exhausted", "resource exhausted", "rate limit"))


def _extract_retry_delay_seconds(exc: Exception) -> float | None:
    """Parse Google Gemini 429 retry hint (e.g. 'Please retry in 3.41s' or 'retryDelay': '3s')."""
    text = str(exc)
    for pattern in (_RETRY_IN_RE, _RETRY_DELAY_RE):
        match = pattern.search(text)
        if match:
            try:
                return max(0.5, min(65.0, float(match.group(1))))
            except ValueError:
                pass
    return None


def _is_retryable_error(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError)):
        return True
    msg = str(exc).lower()
    if "limit: 0" in msg or "'quotavalue': '0'" in msg or '"quotavalue": "0"' in msg:
        return False
    retry_signals = (
        "429",
        "500",
        "502",
        "503",
        "504",
        "rate limit",
        "resource exhausted",
        "unavailable",
        "overloaded",
        "timeout",
    )
    return any(signal in msg for signal in retry_signals)


def _format_exc(exc: Exception | None, timeout_seconds: float) -> str:
    """Always produce a non-empty diagnostic message (asyncio.TimeoutError stringifies to '')."""
    if exc is None:
        return "Unknown error"
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return f"Timed out after {timeout_seconds:.0f}s"
    detail = str(exc).strip()
    return detail or type(exc).__name__


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _post_json_sync(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_seconds: float,
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {exc.code}: {err_body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise ConnectionError(f"Connection failed to {url}: {exc.reason}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Non-JSON response from {url}: {raw[:240]}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"Unexpected JSON root type from {url}: {type(data).__name__}")
    return data


def _extract_validated_model(response: types.GenerateContentResponse, response_schema: type[TModel]) -> TModel:
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, response_schema):
        return parsed
    if isinstance(parsed, dict):
        return response_schema.model_validate(parsed)

    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return response_schema.model_validate_json(_strip_json_fences(text))

    raise LLMGenerationError(
        f"Model returned an empty or unparseable response for schema {response_schema.__name__}."
    )


