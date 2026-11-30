"""Run council: type an API key, pick tickers, run the LLM council now and see the votes.

The key stays in this browser session only. Results here are a preview and are not written to the
ledger, so the forward test (the scheduled daily run) stays clean.
"""

from __future__ import annotations

import streamlit as st

from app import council_run as cr
from app import theme
from app.i18n import lang
from app.views.common import bar_color

DAILY_WORKFLOW = "https://github.com/daniel01-bit/trading-sim/actions/workflows/daily.yml"
DEFAULT_TICKERS = "NVDA, AAPL, MSFT, AMD, TSLA"


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def _host() -> str:
    try:
        return st.context.headers.get("Host", "") or ""
    except Exception:
        return ""


host = _host()
ss = st.session_state
ss.setdefault("run_results", [])

st.title(t("Run the council", "รัน Council"))
st.caption(t(
    "Type an API key, pick up to 5 tickers and run the five-persona council now. The key stays in this "
    "browser session only: it is not saved, logged or shown. These runs are a preview and are not added "
    "to the ledger, so they never change the scoreboard.",
    "ใส่ API key เลือกหุ้นได้สูงสุด 5 ตัว แล้วรัน council 5 คนได้ทันที key จะอยู่แค่ใน session ของเบราว์เซอร์นี้ "
    "ไม่ถูกบันทึก ไม่ขึ้น log และไม่แสดงบนหน้า ผลที่รันจากหน้านี้เป็นแค่ตัวอย่าง ไม่ถูกเขียนลง ledger "
    "จึงไม่กระทบ scoreboard",
))

# ---- keys -----------------------------------------------------------------------------------
with st.container(key="sheet_keys"):
    theme.sheet_head(t("API keys", "API key"), t("this session only", "เฉพาะ session นี้"))
    provider = st.segmented_control(
        t("Provider", "ผู้ให้บริการ"), list(cr.PROVIDERS), default="gemini", key="run_provider",
        format_func={p: v["label"] for p, v in cr.PROVIDERS.items()}.get,
    ) or "gemini"
    info = cr.PROVIDERS[provider]
    c1, c2 = st.columns([3, 2])
    with c1:
        if provider == "ollama":
            base_url = st.text_input("OLLAMA_BASE_URL", key="key_ollama_url",
                                     placeholder="http://localhost:11434")
            typed = ""
        else:
            base_url = ""
            typed = st.text_input(info["env"], type="password", key=f"key_{provider}",
                                  placeholder=t("paste your key", "วาง key ที่นี่"), autocomplete="off")
    with c2:
        model = st.text_input(t("Model", "โมเดล"), value=cr.default_model(provider), key=f"model_{provider}")

    key, where = cr.resolve_key(provider, typed, host)
    if where == "typed":
        st.caption("✅ " + t("Using the key you typed (kept in this session only).",
                             "ใช้ key ที่คุณใส่ (เก็บแค่ใน session นี้)"))
    elif where == "server":
        st.caption("✅ " + t(f"Using {info['env']} from this computer's .env / settings.",
                             f"ใช้ {info['env']} จาก .env หรือ settings ของเครื่องนี้"))
    elif where == "none-needed":
        st.caption(t("Ollama runs on your own machine and needs no key. A cloud deployment cannot reach "
                     "your localhost, so use this from run_dashboard on your computer.",
                     "Ollama รันบนเครื่องคุณเองและไม่ต้องใช้ key แต่แอปบน cloud เข้าถึง localhost ของคุณไม่ได้ "
                     "จึงควรใช้ผ่าน run_dashboard บนเครื่อง"))
    else:
        st.caption("⚠️ " + t("No key yet. Get one at ", "ยังไม่มี key ขอได้ที่ ")
                   + {"gemini": "https://aistudio.google.com/apikey",
                      "openai": "https://platform.openai.com/api-keys",
                      "anthropic": "https://console.anthropic.com/settings/keys"}.get(provider, ""))
    if any(ss.get(f"key_{p}") for p in cr.PROVIDERS if p != "ollama"):
        if st.button(t("Forget typed keys", "ลบ key ที่ใส่ไว้"), icon=":material/delete:", type="tertiary"):
            for p in cr.PROVIDERS:
                ss.pop(f"key_{p}", None)
            st.rerun()

# ---- run ------------------------------------------------------------------------------------
with st.container(key="sheet_run"):
    theme.sheet_head(t("Run", "รัน"), t("about 15–25 LLM calls per ticker", "ประมาณ 15–25 ครั้งต่อหุ้น 1 ตัว"))
    c1, c2 = st.columns([3, 1])
    with c1:
        raw = st.text_input(t("Tickers (comma separated, max 5)", "หุ้น (คั่นด้วย , สูงสุด 5 ตัว)"),
                            value=DEFAULT_TICKERS, key="run_tickers")
    with c2:
        rounds = st.number_input(t("Debate rounds", "รอบดีเบต"), min_value=1, max_value=3, value=1, key="run_rounds")
    tickers = cr.parse_tickers(raw)
    ready = bool(tickers) and (bool(key) or provider == "ollama")
    go = st.button(t("Run council", "รัน Council") + (f" ({len(tickers)})" if tickers else ""),
                   type="primary", icon=":material/play_arrow:", disabled=not ready, use_container_width=True)
    st.caption(t(
        f"Need a run that counts? The official run is the scheduled GitHub Action. You can start it by hand "
        f"from [Actions → daily → Run workflow]({DAILY_WORKFLOW}).",
        f"อยากได้รอบที่นับคะแนนจริง ให้ใช้รอบทางการบน GitHub Actions กดรันเองได้ที่ "
        f"[Actions → daily → Run workflow]({DAILY_WORKFLOW})",
    ))

if go and ready:
    with st.status(t("Council is meeting…", "Council กำลังประชุม…"), expanded=True) as status:
        log = st.empty()
        lines: list[str] = []

        def on_progress(stage: str, detail: str) -> None:
            lines.append(f"**{stage}** · {detail}")
            log.markdown("\n\n".join(lines[-6:]))

        try:
            results = cr.run(provider, model, key, tickers, int(rounds), on_progress=on_progress, base_url=base_url)
        except Exception as exc:  # client could not start (bad provider, network)
            msg = str(exc).replace(key, "•••") if key else str(exc)
            results = [cr.RunResult(tk, False, error=f"{type(exc).__name__}: {msg[:400]}") for tk in tickers]
        ok = sum(r.ok for r in results)
        status.update(label=t(f"Done: {ok}/{len(results)} tickers", f"เสร็จแล้ว {ok}/{len(results)} ตัว"),
                      state="complete" if ok else "error", expanded=False)
    ss["run_results"] = [r.__dict__ for r in results]

# ---- results --------------------------------------------------------------------------------
res = ss.get("run_results") or []
if res:
    with st.container(key="sheet_results"):
        theme.sheet_head(t("Latest run", "ผลรอบล่าสุด"), t("preview · not scored", "ตัวอย่าง · ไม่นับคะแนน"))
        items = []
        for r in res:
            if not r["ok"]:
                items.append(theme.row_html(r["ticker"], theme.esc(r["error"]), t("failed", "ล้มเหลว"), "down",
                                            None, "", ""))
                continue
            p = r["signal"]["prob_up"]
            d = "up" if p > 0.5 else ("down" if p < 0.5 else "flat")
            meta = r["signal"]["meta"]
            u = r.get("usage") or {}
            tok = int(u.get("prompt_tokens", 0)) + int(u.get("output_tokens", 0))
            sub = theme.esc(f"{meta.get('verdict', '')} · conf {r['signal']['confidence']:.2f}"
                            + (f" · {u.get('calls', 0)} calls · {tok:,} tokens" if u else "")
                            + f" · {r['finished_utc']}")
            items.append(theme.row_html(r["ticker"], sub, f"{p:.2f}", {"up": "up", "down": "down"}.get(d, ""),
                                        p, bar_color(d), f"{p:.0%}"))
        theme.rows(items)

    for r in res:
        if not r["ok"]:
            continue
        meta = r["signal"]["meta"]
        with st.expander(f"{r['ticker']} · " + t("votes, headlines and summary", "โหวต ข่าว และสรุป")):
            for v in meta.get("votes", []):
                st.markdown(f"**{v['persona']}** · {v['vote']} · {v['prob_up']:.2f}  \n{v['reason']}")
            if meta.get("summary"):
                st.markdown("**" + t("Briefing", "สรุปข้อมูล") + "**  \n" + str(meta["summary"]))
            if meta.get("headlines"):
                st.markdown("**" + t("Headlines", "พาดหัวข่าว") + "**\n\n"
                            + "\n".join(f"- {h}" for h in meta["headlines"]))
            st.download_button(t("Download full session (JSON)", "ดาวน์โหลด session เต็ม (JSON)"),
                               r["record_json"], file_name=f"council_{r['ticker']}.json",
                               mime="application/json", key=f"dl_{r['ticker']}", icon=":material/download:")
