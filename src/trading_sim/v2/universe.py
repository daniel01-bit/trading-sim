"""Universes for the v2 sources.

LARGE_30 is the original quant universe, unchanged. MID_40 was picked on 2026-12-13 from
memory of the S&P MidCap 400 and similar $2-20B names, spread over sectors. Picking today's
names for a backtest that starts in 2016 adds survivorship bias (names that failed are not in
the list); the backtest report says so. A liquidity filter (median 20-day dollar volume
>= MIN_DOLLAR_VOLUME) runs at signal time, so a name that is too thin on a date is skipped.
"""

from __future__ import annotations

from trading_sim.quant.universe import LIQUID_UNIVERSE_30

LARGE_30: list[str] = list(LIQUID_UNIVERSE_30)

MID_40: list[str] = [
    # tech / semis
    "CIEN", "LSCC", "ONTO", "MKSI", "FN", "NTNX", "DOCU", "DT", "MANH",
    # consumer
    "CROX", "WING", "TXRH", "ELF", "BJ", "FIVE", "YETI", "BURL",
    # industrials
    "SAIA", "RBC", "ITT", "WCC", "AYI", "TTEK", "GGG", "MTZ",
    # health care
    "EXEL", "HALO", "MEDP", "NBIX", "ENSG",
    # financials
    "EWBC", "WAL", "EVR", "SF", "RGA",
    # energy / materials
    "OVV", "AR", "RRC", "ATI", "CMC",
]

MIN_DOLLAR_VOLUME = 20_000_000.0  # median 20-day close*volume, USD

SECTOR_ETF: dict[str, str] = {
    # large
    "AAPL": "XLK", "MSFT": "XLK", "NVDA": "XLK", "AVGO": "XLK", "AMD": "XLK", "ORCL": "XLK",
    "CRM": "XLK", "ADBE": "XLK", "QCOM": "XLK", "TXN": "XLK",
    "AMZN": "XLY", "TSLA": "XLY", "HD": "XLY",
    "META": "XLC", "GOOGL": "XLC", "NFLX": "XLC",
    "JPM": "XLF", "V": "XLF", "MA": "XLF",
    "UNH": "XLV", "LLY": "XLV", "JNJ": "XLV",
    "XOM": "XLE", "CVX": "XLE",
    "COST": "XLP", "WMT": "XLP", "PG": "XLP",
    "LIN": "XLB", "CAT": "XLI", "GE": "XLI",
    # mid
    "CIEN": "XLK", "LSCC": "XLK", "ONTO": "XLK", "MKSI": "XLK", "FN": "XLK", "NTNX": "XLK",
    "DOCU": "XLK", "DT": "XLK", "MANH": "XLK",
    "CROX": "XLY", "WING": "XLY", "TXRH": "XLY", "ELF": "XLP", "BJ": "XLP", "FIVE": "XLY",
    "YETI": "XLY", "BURL": "XLY",
    "SAIA": "XLI", "RBC": "XLI", "ITT": "XLI", "WCC": "XLI", "AYI": "XLI", "TTEK": "XLI",
    "GGG": "XLI", "MTZ": "XLI",
    "EXEL": "XLV", "HALO": "XLV", "MEDP": "XLV", "NBIX": "XLV", "ENSG": "XLV",
    "EWBC": "XLF", "WAL": "XLF", "EVR": "XLF", "SF": "XLF", "RGA": "XLF",
    "OVV": "XLE", "AR": "XLE", "RRC": "XLE", "ATI": "XLB", "CMC": "XLB",
}

SECTOR_ETFS: list[str] = sorted(set(SECTOR_ETF.values()))
VIX = "^VIX"
BENCHMARK = "SPY"


def all_tickers() -> list[str]:
    return LARGE_30 + [t for t in MID_40 if t not in LARGE_30]


def cap_bucket(ticker: str) -> str:
    return "large" if ticker.upper() in LARGE_30 else "mid"
