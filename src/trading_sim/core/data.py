"""Prices for the v3 rules: yfinance for ETFs and stocks, Kenneth French's library for the long check."""

from __future__ import annotations

import io
import logging
import time
import zipfile

import pandas as pd

log = logging.getLogger(__name__)
IRX = "^IRX"
FRENCH = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FRENCH_INDUSTRIES = 12


def fetch_closes(tickers, start: str = "1993-01-01", tries: int = 3, wait: float = 5.0) -> pd.DataFrame:
    """Dividend-adjusted closes, one column per ticker. A ticker that fails every try raises."""
    from trading_sim.v2.collect import fetch_history

    out = {}
    for t in tickers:
        for k in range(tries):
            try:
                out[t] = fetch_history(t, start=start)["close"].dropna()
                break
            except Exception as exc:
                log.warning("%s: %s (try %d)", t, exc, k + 1)
                if k == tries - 1:
                    raise
                time.sleep(wait * (k + 1))
    return pd.DataFrame(out).sort_index()


def parse_french_daily(text: str) -> pd.DataFrame:
    """First table of a daily CSV from the French library, as decimals (-99.99 / -999 = missing)."""
    lines = text.splitlines()
    first = next(i for i, x in enumerate(lines) if x.split(",")[0].strip().isdigit())
    head = [h.strip() for h in lines[first - 1].split(",")]
    rows = []
    for x in lines[first:]:
        parts = [p.strip() for p in x.split(",")]
        if not (parts[0].isdigit() and len(parts[0]) == 8):
            break
        rows.append(parts)
    df = pd.DataFrame(rows, columns=["date", *head[1:]])
    df.index = pd.to_datetime(df.pop("date"), format="%Y%m%d")
    df = df.astype(float)
    return df.where(df > -99.0) / 100.0


def _french(name: str) -> pd.DataFrame:
    import urllib.request

    req = urllib.request.Request(f"{FRENCH}{name}_CSV.zip", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    return parse_french_daily(z.read(z.namelist()[0]).decode("latin-1"))


def fetch_french() -> pd.DataFrame:
    """Daily returns: MKT (market incl. dividends), RF, and the 12 industries (value weighted)."""
    f = _french("F-F_Research_Data_Factors_daily")
    ind = _french(f"{FRENCH_INDUSTRIES}_Industry_Portfolios_daily")
    out = pd.DataFrame({"MKT": f["Mkt-RF"] + f["RF"], "RF": f["RF"]})
    return out.join(ind, how="inner")
