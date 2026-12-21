"""Shrinks a core backtest run to the small file the dashboard ships (app/static/core_backtest.json).

Usage: python scripts/export_core_summary.py <run folder with summary.json and daily.csv.gz>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "core_backtest.json"


def main(run: str) -> int:
    s = json.loads((Path(run) / "summary.json").read_text(encoding="utf-8"))
    daily = pd.read_csv(Path(run) / "daily.csv.gz", index_col=0, parse_dates=True)
    rules = {}
    for group in ("etf", "stocks"):
        for name, v in s[group].items():
            rules[name] = {"group": group, "better_sharpe": v["better_sharpe"], "more_money": v["more_money"],
                           "proven": v["proven"], "p_holm": round(v["p_holm"], 3),
                           "periods": {p: {k: {m: round(v[p][k][m], 4) for m in ("cagr", "sharpe", "max_drawdown")}
                                           | {"start": v[p][k]["start"]} for k in ("rule", "bench")}
                                       for p in ("full", "2017-on", "2022-on")},
                           "turnover": round(v["full"]["rule"]["turnover"], 2)}
    # month-end growth of 1, with the missing head left out
    eq = (1.0 + daily).cumprod().resample("ME").last()
    curves = {c: {"start": f"{x.index[0]:%Y-%m}", "v": [round(float(y), 4) for y in x]}
              for c, x in ((c, eq[c].dropna()) for c in eq.columns)}
    OUT.write_text(json.dumps({"data_end": s["data_end"], "data_sha256": s["data_sha256"], "run": Path(run).name,
                               "rules": rules, "curves": curves}, separators=(",", ":")) + "\n", encoding="utf-8")
    print(OUT, OUT.stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
