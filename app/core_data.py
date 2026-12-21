"""Data for the Core portfolio page: the shipped backtest summary and the live record (core.db). Read-only."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
BACKTEST = ROOT / "static" / "core_backtest.json"
DB_ENV = "TRADING_SIM_CORE"
URL_ENV = "TRADING_SIM_CORE_URL"  # set to "" to disable the download
DEFAULT_DB = ROOT.parent / "data" / "core.db"
DEFAULT_URL = "https://raw.githubusercontent.com/daniel01-bit/trading-sim/collected-data/data/core.db"
MAIN = "core_blend"
SPY_HOLD = "spy_hold"

# name -> (label en, label th, what it does en, what it does th)
RULES = {
    SPY_HOLD: ("Buy and hold SPY", "ถือ SPY ยาว",
               "Buy the 500 largest US companies in one fund and leave it alone.",
               "ซื้อกองเดียวที่ถือบริษัทใหญ่สุด 500 แห่งของสหรัฐฯ แล้วปล่อยไว้"),
    "core_blend": ("Main mix", "พอร์ตผสมหลัก",
                   "One third each of calm SPY, strongest sectors and five asset classes.",
                   "แบ่งสามส่วนเท่ากัน: SPY แบบคุมความผันผวน, กลุ่มธุรกิจที่แรงสุด และสินทรัพย์ 5 ประเภท"),
    "core_vol": ("Calm SPY", "SPY คุมความผันผวน",
                 "Hold less SPY when the market swings hard.", "ลดการถือ SPY เมื่อตลาดเหวี่ยงแรง"),
    "core_trend": ("SPY with the trend", "SPY ตามเทรนด์",
                   "Hold more SPY the more of its 3, 6, 9 and 12-month trends are up.",
                   "ยิ่งเทรนด์ 3, 6, 9, 12 เดือนเป็นขาขึ้นมาก ยิ่งถือ SPY มาก"),
    "core_gtaa": ("Five asset classes", "สินทรัพย์ 5 ประเภท",
                  "US stocks, foreign stocks, bonds, commodities and property, each only while above its 10-month average.",
                  "หุ้นสหรัฐฯ หุ้นต่างประเทศ พันธบัตร สินค้าโภคภัณฑ์ อสังหาฯ ถือเฉพาะตัวที่อยู่เหนือค่าเฉลี่ย 10 เดือน"),
    "core_dual": ("US or foreign stocks", "หุ้นสหรัฐฯ หรือต่างประเทศ",
                  "Whichever did better over 12 months, or bonds when stocks lag cash.",
                  "ถือฝั่งที่ดีกว่าใน 12 เดือน หรือพันธบัตรเมื่อหุ้นแพ้เงินสด"),
    "sector_mom": ("Strongest sectors", "กลุ่มธุรกิจที่แรงสุด",
                   "The 3 strongest of 9 US sectors over the past year.", "3 กลุ่มที่แรงที่สุดจาก 9 กลุ่มในรอบปี"),
    "stock_mom": ("Strongest stocks", "หุ้นที่แรงสุด",
                  "The 10 strongest of our 70 stocks over the past year.", "10 ตัวที่แรงที่สุดในรอบปีจากหุ้น 70 ตัว"),
    "stock_multi": ("Four-factor stocks", "หุ้น 4 ปัจจัย",
                    "10 stocks ranked on strength, calmness, nearness to the high and a recent dip.",
                    "10 ตัวที่คะแนนรวมดีสุด: แรง นิ่ง ใกล้จุดสูงสุด และเพิ่งย่อ"),
}

ASSETS = {
    "SPY": ("500 large US companies", "บริษัทใหญ่สหรัฐฯ 500 แห่ง"), "EFA": ("Developed markets outside the US", "ตลาดพัฒนาแล้วนอกสหรัฐฯ"),
    "IEF": ("US government bonds, 7-10 years", "พันธบัตรรัฐบาลสหรัฐฯ 7-10 ปี"), "DBC": ("Commodities", "สินค้าโภคภัณฑ์"),
    "VNQ": ("US property", "อสังหาฯ สหรัฐฯ"), "XLB": ("Materials", "วัสดุ"), "XLE": ("Energy", "พลังงาน"),
    "XLF": ("Financials", "การเงิน"), "XLI": ("Industrials", "อุตสาหกรรม"), "XLK": ("Technology", "เทคโนโลยี"),
    "XLP": ("Everyday goods", "สินค้าจำเป็น"), "XLU": ("Utilities", "สาธารณูปโภค"), "XLV": ("Health care", "สุขภาพ"),
    "XLY": ("Consumer goods and shops", "สินค้าฟุ่มเฟือยและค้าปลีก"),
}


@st.cache_data(show_spinner=False)
def _backtest(mtime: float) -> dict:
    return json.loads(BACKTEST.read_text(encoding="utf-8"))


def backtest() -> dict:
    return _backtest(BACKTEST.stat().st_mtime)


def bench_of(rule: str) -> str:
    """Column of the benchmark curve: the equal-weight 70 stocks for stock rules, else SPY."""
    return "EW70" if backtest()["rules"].get(rule, {}).get("group") == "stocks" else "SPY"


def curve(name: str, start: str | None = None) -> pd.Series:
    """Month-end growth of 1, optionally rebased to 1 at `start` (YYYY-MM)."""
    c = backtest()["curves"][name]
    s = pd.Series(c["v"], index=pd.period_range(c["start"], periods=len(c["v"]), freq="M").to_timestamp("M"))
    if start is not None:
        s = s.loc[start:]
        s = s / s.iloc[0]
    return s


def _db_path() -> Path | None:
    p = os.environ.get(DB_ENV, "").strip()
    local = Path(p) if p else DEFAULT_DB
    if local.is_file():
        return local
    url = os.environ.get(URL_ENV, DEFAULT_URL).strip()
    got = _download(url, int(time.time() // 1800)) if url else None
    return Path(got) if got else None


@st.cache_data(show_spinner=False)
def _download(url: str, slot: int) -> str | None:
    import urllib.request
    target = Path(tempfile.gettempdir()) / "trading-sim-core.db"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = r.read()
    except Exception:
        return None
    if not body.startswith(b"SQLite format 3"):
        return None
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(body)
    os.replace(tmp, target)
    return str(target)


@st.cache_data(show_spinner=False)
def _read(path: str, mtime: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        tg = pd.read_sql_query("SELECT rule, as_of, decided_on, weights FROM targets ORDER BY as_of", con)
        nav = pd.read_sql_query("SELECT rule, date, nav FROM nav", con, parse_dates=["date"])
    finally:
        con.close()
    for c in ("as_of", "decided_on"):
        tg[c] = pd.to_datetime(tg[c]).dt.date
    tg["weights"] = tg["weights"].map(json.loads)
    return tg, nav.pivot(index="date", columns="rule", values="nav") if len(nav) else pd.DataFrame()


def live() -> tuple[pd.DataFrame, pd.DataFrame]:
    """(targets, nav). Both empty until the first daily run with v3."""
    p = _db_path()
    if p is None:
        return pd.DataFrame(columns=["rule", "as_of", "decided_on", "weights"]), pd.DataFrame()
    try:
        return _read(str(p), p.stat().st_mtime)
    except Exception:
        return pd.DataFrame(columns=["rule", "as_of", "decided_on", "weights"]), pd.DataFrame()


def allocation(weights: dict[str, float], amount: float) -> list[tuple[str, float, float]]:
    """(asset, weight, money), biggest first; the rest is CASH."""
    rows = [(k, float(v), float(v) * amount) for k, v in sorted(weights.items(), key=lambda x: -x[1]) if v > 1e-6]
    rest = 1.0 - sum(w for _, w, _ in rows)
    return rows + ([("CASH", rest, rest * amount)] if rest > 0.0005 else [])
