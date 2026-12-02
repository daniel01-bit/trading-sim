"""Run the LLM council on demand from the dashboard.

Keys typed on the page live only in this browser session's memory (Streamlit session state). They are
never written to disk, the ledger, logs or the page. A run started here is a one-off preview: it is
NOT written to the ledger, so it never touches the pre-registered forward test (that only counts the
scheduled daily run, one council call per ticker per day).

On a public deployment a server-side key (env var / Streamlit secret) is NOT used unless the owner opts in
with TRADING_SIM_ALLOW_SERVER_KEY=1, so strangers cannot spend the owner's quota. Locally (localhost) the
`.env` key is used when nothing is typed.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from datetime import UTC, datetime
from typing import Any

PROVIDERS: dict[str, dict[str, str]] = {
    # provider -> key env var, default model
    "gemini": {"env": "GEMINI_API_KEY", "model": "gemini-3.5-flash-lite", "label": "Google Gemini"},
    "openai": {"env": "OPENAI_API_KEY", "model": "gpt-4.1-mini", "label": "OpenAI"},
    "anthropic": {"env": "ANTHROPIC_API_KEY", "model": "claude-haiku-5-5", "label": "Anthropic Claude"},
    "ollama": {"env": "", "model": "llama3.1", "label": "Ollama"},
}
ALLOW_SERVER_KEY_ENV = "TRADING_SIM_ALLOW_SERVER_KEY"
MAX_TICKERS = 5


def on_streamlit_cloud() -> bool:
    # Community Cloud checks the repo out under /mount/src; its proxy may forward Host as localhost
    return Path("/mount/src").is_dir()


def is_local(host: str | None) -> bool:
    if on_streamlit_cloud():
        return False
    h = (host or "").split(":")[0].strip().lower()
    return h in {"localhost", "127.0.0.1", "[::1]", "::1"} or h.endswith(".localhost")


def server_key_allowed(host: str | None) -> bool:
    flag = os.environ.get(ALLOW_SERVER_KEY_ENV, "").strip().lower() in {"1", "true", "yes"}
    return flag or is_local(host)


def server_key(provider: str) -> str:
    env = PROVIDERS.get(provider, {}).get("env", "")
    return os.environ.get(env, "").strip() if env else ""


def ollama_allowed(host: str | None) -> bool:
    """Ollama takes a URL the viewer types and the server then calls it. On a public deployment that lets anyone
    point the server at any address and feed back whatever text they like, so it is only offered on localhost or
    when the owner opts in with TRADING_SIM_ALLOW_SERVER_KEY=1 (a private deployment)."""
    return server_key_allowed(host)


def providers_for(host: str | None) -> list[str]:
    return [p for p in PROVIDERS if p != "ollama" or ollama_allowed(host)]


def resolve_key(provider: str, typed: str | None, host: str | None) -> tuple[str, str]:
    """(key, where) — where is 'typed', 'server' or '' when no key is usable."""
    typed = (typed or "").strip()
    if typed:
        return typed, "typed"
    if provider == "ollama":
        return "", "none-needed"
    if server_key_allowed(host) and server_key(provider):
        return server_key(provider), "server"
    return "", ""


def default_model(provider: str) -> str:
    if provider == "gemini":
        return os.environ.get("DEFAULT_MODEL", "").strip() or PROVIDERS["gemini"]["model"]
    return PROVIDERS[provider]["model"]


def parse_tickers(raw: str) -> list[str]:
    out: list[str] = []
    for t in raw.replace(" ", ",").split(","):
        t = t.strip().upper()
        if t and t not in out and t.replace(".", "").replace("-", "").isalnum() and len(t) <= 10:
            out.append(t)
    return out[:MAX_TICKERS]


@dataclass
class RunResult:
    ticker: str
    ok: bool
    signal: dict[str, Any] = field(default_factory=dict)   # prob_up, confidence, meta (same shape as the ledger)
    record_json: str = ""
    error: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    finished_utc: str = ""


def _signal_dict(record) -> dict[str, Any]:
    from trading_sim.daily import council_signal

    s = council_signal(record, datetime.now(UTC).date())
    return {"prob_up": float(s.prob_up), "confidence": float(s.confidence), "meta": dict(s.meta)}


ProgressFn = Callable[[str, str], None]


async def _run_async(provider: str, model: str, key: str, tickers: list[str], rounds: int,
                     on_progress: ProgressFn | None, base_url: str | None,
                     client_factory=None, orchestrator_cls=None) -> list[RunResult]:
    if client_factory is None:
        from trading_sim.council.llm_client import create_llm_client as client_factory
    if orchestrator_cls is None:
        from trading_sim.council.orchestrator import (
            CouncilOrchestrator as orchestrator_cls,
        )

    results: list[RunResult] = []
    client = client_factory(provider=provider, model_name=model, api_key=key or None, base_url=base_url or None)
    async with client:
        orch = orchestrator_cls(llm_client=client)
        for t in tickers:
            before = dict(getattr(client, "usage", {}) or {})
            try:
                rec = await orch.run_simulation(ticker=t, debate_rounds=rounds, enable_counterfactual_lab=False,
                                                on_progress=on_progress, save_to_disk=False)
                after = dict(getattr(client, "usage", {}) or {})
                used = {k: int(after.get(k, 0)) - int(before.get(k, 0)) for k in after}
                sig = _signal_dict(rec)
                if used:
                    sig["meta"]["llm_usage"] = used
                results.append(RunResult(t, True, sig, rec.model_dump_json(indent=2), usage=used,
                                         finished_utc=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")))
            except Exception as exc:  # show the error, keep going with the next ticker
                msg = str(exc)
                if key:
                    msg = msg.replace(key, "•••")   # never echo the key back
                results.append(RunResult(t, False, error=f"{type(exc).__name__}: {msg[:400]}"))
    return results


def run(provider: str, model: str, key: str, tickers: list[str], rounds: int = 1,
        on_progress: ProgressFn | None = None, base_url: str | None = None, **kw) -> list[RunResult]:
    return asyncio.run(_run_async(provider, model, key, tickers, rounds, on_progress, base_url, **kw))


# ---- what to do -----------------------------------------------------------------------------

ACTIONS = ("BUY", "HOLD", "SELL", "WAIT")
BUY_AT = 0.58     # mean council prob_up at or above this, with agreement and confidence -> BUY
SELL_AT = 0.42    # at or below -> SELL
MIN_CONF = 0.5    # mean confidence (0-1) below this -> WAIT
MIN_AGREE = 0.6   # share of personas on the majority side below this -> WAIT


def recommend(prob_up: float, confidence: float, votes: list[dict] | None = None) -> tuple[str, str]:
    """One plain action from a signal: (action, reason code).

    BUY / SELL need a clear probability, enough confidence and most personas on the same side.
    WAIT = the signal is too weak or the council is split, so do nothing new.
    HOLD = leaning but not strong: keep what you have, do not add.
    """
    votes = votes or []
    dirs = [str(v.get("vote", "flat")) for v in votes]
    agree = max((dirs.count(d) for d in ("up", "down", "flat")), default=0) / len(dirs) if dirs else 1.0
    if confidence < MIN_CONF:
        return "WAIT", "low_conf"
    if dirs and agree < MIN_AGREE:
        return "WAIT", "split"
    if prob_up >= BUY_AT:
        return "BUY", "strong_up"
    if prob_up <= SELL_AT:
        return "SELL", "strong_down"
    return "HOLD", "lean"
