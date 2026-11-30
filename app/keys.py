"""Which API keys the project knows about, and whether each one is set.

Only presence is ever reported: values are never read into the page.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Key:
    name: str
    group: str          # "llm"
    service: str
    used_by: str        # where in trading-sim it is read
    get_url: str
    required: bool = False
    secret: bool = True


KEYS: list[Key] = [
    Key("GEMINI_API_KEY", "llm", "Google Gemini", "council (daily run)",
        "https://aistudio.google.com/apikey", required=True),
    Key("OPENAI_API_KEY", "llm", "OpenAI", "council (optional provider in llm_client)", "https://platform.openai.com/api-keys"),
    Key("ANTHROPIC_API_KEY", "llm", "Anthropic Claude", "council (optional provider in llm_client)",
        "https://console.anthropic.com/settings/keys"),
    Key("OLLAMA_BASE_URL", "llm", "Ollama (local models)", "council (optional provider in llm_client)",
        "https://ollama.com/download", secret=False),
]


def is_set(name: str, secrets: dict | None = None) -> bool:
    if os.environ.get(name, "").strip():
        return True
    try:
        return bool(secrets and str(secrets.get(name, "")).strip())
    except Exception:
        return False
