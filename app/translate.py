"""Thai translation of the council's own words (persona reasons, summary, headlines) when the site is in Thai.

The council writes in English. When the viewer picks Thai, the texts on the page are sent in one batch to the AI
provider whose key is in the sidebar, and the answers are kept (in memory and in the runs folder) so the same text
is never paid for twice. Without a key the English stays and a one-line hint says how to get Thai.
Nothing here touches the ledger, and the key is never shown or logged: a failure shows a generic message.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
from pathlib import Path

import streamlit as st
from pydantic import BaseModel

from app.i18n import lang

BATCH = 20
_THAI = re.compile(r"[฀-๿]")
_LOCK = threading.Lock()

SYSTEM_PROMPT = (
    "You translate stock-market commentary from English into natural, clear Thai for retail investors. "
    "Keep tickers, company names, numbers, percentages and units exactly as written. Keep each item's meaning and "
    "tone; do not add or drop claims. Return exactly one Thai string per input item, in the same order."
)


class Translations(BaseModel):
    items: list[str]


def _file() -> Path:
    from app import runs
    return runs.runs_dir() / "translations_th.json"


@st.cache_resource(show_spinner=False)
def _store() -> dict[str, str]:
    """English -> Thai, shared by every viewer of this app process (the texts are public council output)."""
    try:
        return dict(json.loads(_file().read_text(encoding="utf-8")))
    except Exception:
        return {}


def _save(store: dict[str, str]) -> None:
    try:
        p = _file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def needs_translation(text: str) -> bool:
    return bool(text and text.strip()) and not _THAI.search(text)


async def _translate_async(texts: list[str], provider: str, model: str, key: str, base_url: str | None,
                           client_factory=None) -> list[str]:
    if client_factory is None:
        from trading_sim.council.llm_client import create_llm_client as client_factory
    out: list[str] = []
    client = client_factory(provider=provider, model_name=model, api_key=key or None, base_url=base_url or None)
    async with client:
        for i in range(0, len(texts), BATCH):
            chunk = texts[i:i + BATCH]
            numbered = "\n".join(f"{n + 1}. {json.dumps(x, ensure_ascii=False)}" for n, x in enumerate(chunk))
            res = await client.generate_structured(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=f"Translate these {len(chunk)} items into Thai:\n{numbered}",
                response_schema=Translations, temperature=0.1)
            items = list(res.items)
            if len(items) != len(chunk):
                raise ValueError("translation count mismatch")
            out += [str(x).strip() for x in items]
    return out


def translate(texts: list[str], provider: str, model: str, key: str, base_url: str | None = None,
              client_factory=None) -> list[str]:
    return asyncio.run(_translate_async(texts, provider, model, key, base_url, client_factory))


def prefetch(texts) -> None:
    """Translate every text on the page that is not cached yet, in one go. Call before rendering."""
    if lang() != "th":
        return
    store = _store()
    todo = [x for x in dict.fromkeys(str(t) for t in texts if t) if needs_translation(x) and x not in store]
    if not todo:
        return
    from app.views.keys_panel import current
    k = current()
    if not k["ready"]:
        st.caption("🔑 แสดงเหตุผลและบทสรุปเป็นภาษาอังกฤษ ใส่ API key ที่แถบซ้ายเพื่อให้ AI แปลเป็นไทยให้อัตโนมัติ")
        return
    with st.spinner("กำลังแปลเป็นภาษาไทย…"):
        try:
            done = translate(todo, k["provider"], k["model"], k["key"], k["base_url"] or None)
        except Exception:  # never show the error text: it could carry the key
            st.caption("แปลเป็นไทยไม่สำเร็จ ตอนนี้แสดงเป็นภาษาอังกฤษไปก่อน (ลองเปลี่ยนโมเดลหรือ key ที่แถบซ้าย)")
            return
    with _LOCK:
        store.update(zip(todo, done))
        _save(store)


def th(text) -> str:
    """The Thai version when the site is in Thai and a translation exists, else the text as is."""
    s = "" if text is None else str(text)
    if lang() != "th":
        return s
    return _store().get(s, s)


def council_texts(meta: dict | None) -> list[str]:
    """Everything a council result shows in its own words."""
    m = meta or {}
    out = [str(v.get("reason", "")) for v in (m.get("votes") or [])]
    out += [str(m.get("summary") or "")]
    out += [str(h) for h in (m.get("headlines") or [])]
    return [x for x in out if x]
