"""Step 0 collector: run the legacy Quant Workbench daily scan (dry-run, no orders) and save
its rankings as JSON, so price-signal history starts accumulating before the port is done.

Usage: python scripts/legacy/quant_snapshot.py --legacy-dir legacy/quant --out data/quant
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--legacy-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    legacy = args.legacy_dir.resolve()
    sys.path.insert(0, str(legacy))
    import daily_runner  # noqa: E402  (legacy module, resolved from --legacy-dir)

    result = daily_runner.run_daily_cycle(execute=False)
    scan = result["scan"]
    snapshot = {
        "collected_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "spy_regime_label": scan.get("spy_regime_label"),
        "cash_weight_pct": scan.get("cash_weight_pct"),
        "safe_haven_alloc": scan.get("safe_haven_alloc", {}),
        "rankings": scan.get("rankings", []),
        "planned_orders": result.get("orders", []),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = args.out / f"{day}.json"
    path.write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")
    print(f"[quant] saved {len(snapshot['rankings'])} rankings to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
