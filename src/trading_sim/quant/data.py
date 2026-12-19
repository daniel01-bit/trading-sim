"""Daily OHLCV download with a SQLite cache (yfinance)."""

from __future__ import annotations

import logging
import os
import pandas as pd
import sqlite3
import yfinance as yf
from datetime import datetime

logger = logging.getLogger(__name__)



def extract_series(df: pd.DataFrame, field: str, ticker: str) -> pd.Series:
    """ดึงคอลัมน์ราคา/วอลุ่มจาก DataFrame ของ yfinance (รองรับทั้ง MultiIndex และปกติ)"""
    if isinstance(df.columns, pd.MultiIndex):
        if (field, ticker) in df.columns:
            return df[(field, ticker)].astype(float)
        return df[field].iloc[:, 0].astype(float)
    return df[field].astype(float)


def fetch_ohlcv(ticker: str, period: str, force_refresh: bool = False) -> dict[str, pd.Series]:
    """ดาวน์โหลดข้อมูล High, Low, Close, Volume (ผ่าน Local SQLite Cache ใน quant_v4_modules เพื่อความเร็วสูง)"""
    try:

        ohlcv, _ = fetch_ohlcv_cached(ticker, period, force_refresh=force_refresh)
        return ohlcv
    except Exception as cache_exc:
        logger.warning("price cache failed for %s (%s): %s; downloading directly", ticker, period, cache_exc)
        df = yf.download(ticker, period=period, progress=False, auto_adjust=False)
        df = df.dropna(how="all")
        if df.empty:
            raise ValueError(f"ไม่พบข้อมูลสำหรับ {ticker} (period={period})") from cache_exc
        close = extract_series(df, "Close", ticker).dropna()
        high = extract_series(df, "High", ticker).reindex(close.index).fillna(close)
        low = extract_series(df, "Low", ticker).reindex(close.index).fillna(close)
        volume = extract_series(df, "Volume", ticker).reindex(close.index).fillna(0.0)
        return {"high": high, "low": low, "close": close, "volume": volume}


# repo root: src/trading_sim/quant/data.py -> ../../..; override with TRADING_SIM_DATA_DIR
WORK_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


DATA_DIR = os.path.join(os.getenv("TRADING_SIM_DATA_DIR", os.path.join(WORK_DIR, "data")), "quant")
DB_PATH = os.path.join(DATA_DIR, "price_cache.db")


def ensure_cache_table(db_path: str = DB_PATH):
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS price_cache (
            ticker TEXT,
            period TEXT,
            dt TEXT,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            cached_date TEXT,
            PRIMARY KEY (ticker, period, dt)
        )
    """)
    conn.commit()
    conn.close()


def fetch_ohlcv_cached(
    ticker: str,
    period: str,
    force_refresh: bool = False,
    db_path: str = DB_PATH,
) -> tuple[dict[str, pd.Series], bool]:
    """
    ดึงข้อมูล OHLCV โดยเช็กจาก SQLite Cache ก่อน:
      - หากมีข้อมูลของวันนี้ใน Cache แล้ว จะโหลดจาก SQLite ทันที (< 30 ms)
      - หากยังไม่มีหรือสั่ง force_refresh จะดึงจาก yfinance แล้วบันทึกลง Cache
    คืนค่า: (ohlcv_dict, from_cache_bool)
    """
    ensure_cache_table(db_path)
    today_str = datetime.now().strftime("%Y-%m-%d")

    if not force_refresh:
        conn = sqlite3.connect(db_path)
        rows = conn.execute(
            """
            SELECT dt, high, low, close, volume, cached_date
            FROM price_cache
            WHERE ticker = ? AND period = ?
            ORDER BY dt ASC
            """,
            (ticker, period),
        ).fetchall()
        conn.close()

        if len(rows) >= 30 and rows[-1][5] == today_str:
            idx = pd.to_datetime([r[0] for r in rows])
            high = pd.Series([float(r[1]) for r in rows], index=idx, dtype=float)
            low = pd.Series([float(r[2]) for r in rows], index=idx, dtype=float)
            close = pd.Series([float(r[3]) for r in rows], index=idx, dtype=float)
            vol = pd.Series([float(r[4]) for r in rows], index=idx, dtype=float)
            return {"high": high, "low": low, "close": close, "volume": vol}, True

    # ดึงสดจาก yfinance
    df = yf.download(ticker, period=period, progress=False, auto_adjust=False)
    df = df.dropna(how="all")
    if df.empty:
        raise ValueError(f"ไม่พบข้อมูลสำหรับ {ticker} (period={period})")

    def _ext(field: str) -> pd.Series:
        if isinstance(df.columns, pd.MultiIndex):
            if (field, ticker) in df.columns:
                return df[(field, ticker)].astype(float)
            return df[field].iloc[:, 0].astype(float)
        return df[field].astype(float)

    close = _ext("Close").dropna()
    high = _ext("High").reindex(close.index).fillna(close)
    low = _ext("Low").reindex(close.index).fillna(close)
    vol = _ext("Volume").reindex(close.index).fillna(0.0)

    # บันทึกลง SQLite Cache
    conn = sqlite3.connect(db_path)
    conn.execute("DELETE FROM price_cache WHERE ticker = ? AND period = ?", (ticker, period))
    records = [
        (
            ticker,
            period,
            dt.strftime("%Y-%m-%d"),
            float(h),
            float(l),
            float(c),
            float(v),
            today_str,
        )
        for dt, h, l, c, v in zip(close.index, high.values, low.values, close.values, vol.values)
    ]
    conn.executemany(
        "INSERT OR REPLACE INTO price_cache (ticker, period, dt, high, low, close, volume, cached_date) VALUES (?,?,?,?,?,?,?,?)",
        records,
    )
    conn.commit()
    conn.close()

    return {"high": high, "low": low, "close": close, "volume": vol}, False
