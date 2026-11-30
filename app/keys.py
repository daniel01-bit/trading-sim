"""Which API keys the project knows about, and whether each one is set.

Only presence is ever reported: values are never read into the page.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Key:
    name: str
    group: str          # "llm" | "broker"
    service: str
    used_by: str        # where in trading-sim it is read
    get_url: str
    required: bool = False
    secret: bool = True


KEYS: list[Key] = [
    Key("GEMINI_API_KEY", "llm", "Google Gemini", "council (default provider)",
        "https://aistudio.google.com/apikey", required=True),
    Key("OPENAI_API_KEY", "llm", "OpenAI", "council (optional provider)", "https://platform.openai.com/api-keys"),
    Key("ANTHROPIC_API_KEY", "llm", "Anthropic Claude", "council (optional provider)",
        "https://console.anthropic.com/settings/keys"),
    Key("OLLAMA_BASE_URL", "llm", "Ollama (local models)", "council (optional provider)",
        "https://ollama.com/download", secret=False),
    Key("ALPACA_API_KEY", "broker", "Alpaca (US stocks)", "broker (planned, from Quant Workbench)",
        "https://app.alpaca.markets/paper/dashboard/overview"),
    Key("ALPACA_API_SECRET", "broker", "Alpaca (US stocks)", "broker (planned, from Quant Workbench)",
        "https://app.alpaca.markets/paper/dashboard/overview"),
    Key("ALPACA_ENV", "broker", "Alpaca (US stocks)", "paper | live (default paper)",
        "https://docs.alpaca.markets/docs/paper-trading", secret=False),
    Key("BINANCE_API_KEY", "broker", "Binance (crypto)", "broker (planned, from Quant Workbench)",
        "https://testnet.binance.vision/"),
    Key("BINANCE_API_SECRET", "broker", "Binance (crypto)", "broker (planned, from Quant Workbench)",
        "https://testnet.binance.vision/"),
    Key("BINANCE_ENV", "broker", "Binance (crypto)", "testnet | live (default testnet)",
        "https://testnet.binance.vision/", secret=False),
]


def is_set(name: str, secrets: dict | None = None) -> bool:
    if os.environ.get(name, "").strip():
        return True
    try:
        return bool(secrets and str(secrets.get(name, "")).strip())
    except Exception:
        return False
