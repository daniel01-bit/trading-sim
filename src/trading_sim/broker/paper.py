"""Local paper broker (SQLite) with a portfolio circuit breaker.

Ported from mini-project-quant's broker_bridge.py, local paper mode only. The Alpaca and
Binance live connectors are intentionally not ported; add them only after the forward
ledger shows an edge.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime

# repo root: src/trading_sim/broker/paper.py -> ../../..; override with TRADING_SIM_DATA_DIR
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DATA_DIR = os.path.join(os.getenv("TRADING_SIM_DATA_DIR", os.path.join(_REPO_ROOT, "data")), "broker")
DB_PATH = os.path.join(DATA_DIR, "paper.db")
LOCAL_INITIAL_CASH = 100000.0


def ensure_broker_tables(db_path: str = DB_PATH):
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS broker_account (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            cash REAL NOT NULL,
            initial_cash REAL NOT NULL,
            updated_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS broker_positions (
            symbol TEXT PRIMARY KEY,
            qty REAL NOT NULL,
            avg_price REAL NOT NULL,
            stop_loss REAL,
            last_price REAL,
            updated_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS broker_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            broker TEXT,
            env_mode TEXT,
            symbol TEXT,
            side TEXT,
            qty REAL,
            price REAL,
            stop_loss REAL,
            notional REAL,
            status TEXT,
            raw_response TEXT,
            created_at TEXT
        )
    """)
    row = conn.execute("SELECT cash FROM broker_account WHERE id = 1").fetchone()
    if not row:
        init_c = LOCAL_INITIAL_CASH
        conn.execute(
            "INSERT INTO broker_account (id, cash, initial_cash, updated_at) VALUES (1, ?, ?, ?)",
            (init_c, init_c, datetime.now().isoformat()),
        )
    # อัปเกรดคอลัมน์ peak_equity อัตโนมัติสำหรับ Portfolio Circuit Breaker (v7.0 Final)
    acc_cols = {r[1] for r in conn.execute("PRAGMA table_info(broker_account)").fetchall()}
    if "peak_equity" not in acc_cols:
        conn.execute("ALTER TABLE broker_account ADD COLUMN peak_equity REAL")
        conn.execute("UPDATE broker_account SET peak_equity = MAX(cash, initial_cash) WHERE id = 1")
    conn.commit()
    conn.close()


def reset_local_paper_account(initial_cash: float = 100000.0, db_path: str = DB_PATH):
    """รีเซ็ตพอร์ตจำลอง Local Paper กลับเป็นเงินสดเริ่มต้น"""
    ensure_broker_tables(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute(
        "UPDATE broker_account SET cash = ?, initial_cash = ?, peak_equity = ?, updated_at = ? WHERE id = 1",
        (initial_cash, initial_cash, initial_cash, datetime.now().isoformat()),
    )
    conn.execute("DELETE FROM broker_positions")
    conn.commit()
    conn.close()


def evaluate_circuit_breaker(
    current_equity: float,
    peak_equity: float,
    half_size_dd_pct: float = -5.0,
    halt_dd_pct: float = -8.0,
) -> dict:
    """
    ระบบตัดวงจรพอร์ตรวม (Portfolio-Level Circuit Breaker v7.0 Final):
      - Drawdown > -5.0%          -> NORMAL        (size_mult = 1.0, อนุญาตเปิดไม้ปกติ)
      - -8.0% < Drawdown <= -5.0% -> HALF_SIZE     (size_mult = 0.5, ลดขนาดไม้ซื้อลงครึ่งหนึ่งอัตโนมัติ)
      - Drawdown <= -8.0%         -> HALT_NEW_BUYS (size_mult = 0.0, ห้ามเปิดไม้ซื้อใหม่ ยอมให้ขายออกเท่านั้น)
    """
    eff_peak = max(float(peak_equity), float(current_equity), 1.0)
    dd_pct = ((float(current_equity) - eff_peak) / eff_peak) * 100.0
    if dd_pct <= halt_dd_pct:
        return {
            "status": "HALT_NEW_BUYS",
            "size_multiplier": 0.0,
            "drawdown_pct": dd_pct,
            "peak_equity": eff_peak,
            "allow_buy": False,
            "reason": f"Circuit Breaker ทำงาน! พอร์ต Drawdown แตะ {dd_pct:.2f}% (<= {halt_dd_pct:.1f}%) ล็อกการเปิดไม้ซื้อใหม่ทันที",
        }
    elif dd_pct <= half_size_dd_pct:
        return {
            "status": "HALF_SIZE",
            "size_multiplier": 0.5,
            "drawdown_pct": dd_pct,
            "peak_equity": eff_peak,
            "allow_buy": True,
            "reason": f"Circuit Breaker เตือนภัย: พอร์ต Drawdown {dd_pct:.2f}% (<= {half_size_dd_pct:.1f}%) ลดขนาดไม้ซื้อลง 50%",
        }
    return {
        "status": "NORMAL",
        "size_multiplier": 1.0,
        "drawdown_pct": dd_pct,
        "peak_equity": eff_peak,
        "allow_buy": True,
        "reason": f"พอร์ตปกติ (Live Drawdown {dd_pct:.2f}%)",
    }


def get_live_readiness_report(latest_prices: dict[str, float] | None = None, db_path: str = DB_PATH) -> dict:
    """
    ตรวจสอบใบผ่านทางสู่เงินจริง (Live Capital Readiness Gate — Phase 3):
      1) จำนวนคำสั่งขายปิดสถานะ (Paper Closed Trades) >= 30 ไม้
      2) Live Paper Drawdown > -10.0%
      3) Portfolio Circuit Breaker พร้อมทำงาน
    """
    ensure_broker_tables(db_path)
    summary = get_account_summary(latest_prices) if db_path == DB_PATH else {"equity": 100000.0}
    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT initial_cash, peak_equity FROM broker_account WHERE id = 1").fetchone()
    init_c = float(row[0]) if row else 100000.0
    peak_eq = float(row[1]) if (row and row[1]) else init_c
    cur_eq = float(summary.get("equity", init_c))
    if cur_eq > peak_eq:
        peak_eq = cur_eq
        conn.execute("UPDATE broker_account SET peak_equity = ? WHERE id = 1", (peak_eq,))
        conn.commit()

    orders = conn.execute(
        "SELECT side, status FROM broker_orders WHERE status IN ('FILLED', 'filled', 'ACCEPTED', 'accepted', 'NEW', 'SUBMITTED')"
    ).fetchall()
    conn.close()

    total_orders = len(orders)
    closed_sells = sum(1 for side, _ in orders if str(side).upper() == "SELL")
    cb = evaluate_circuit_breaker(cur_eq, peak_eq)
    ret_pct = ((cur_eq / max(init_c, 1.0)) - 1.0) * 100.0

    chk_trades = closed_sells >= 30
    chk_dd = cb["drawdown_pct"] > -10.0
    chk_pnl = ret_pct >= 0.0
    ready = chk_trades and chk_dd and chk_pnl

    return {
        "ready_for_live": ready,
        "status_label": "READY_FOR_LIVE" if ready else "PAPER_VALIDATION_IN_PROGRESS",
        "total_orders": total_orders,
        "closed_sells": closed_sells,
        "target_closed_trades": 30,
        "live_return_pct": ret_pct,
        "live_drawdown_pct": cb["drawdown_pct"],
        "peak_equity": peak_eq,
        "circuit_breaker": cb,
        "checks": {
            "min_30_closed_trades": chk_trades,
            "drawdown_within_10pct": chk_dd,
            "non_negative_paper_return": chk_pnl,
            "circuit_breaker_armed": True,
        },
    }


def log_order_audit(
    broker: str,
    env_mode: str,
    symbol: str,
    side: str,
    qty: float,
    price: float,
    stop_loss: float,
    status: str,
    raw_resp: str = "",
    db_path: str = DB_PATH,
):
    ensure_broker_tables(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        INSERT INTO broker_orders (
            broker, env_mode, symbol, side, qty, price, stop_loss, notional, status, raw_response, created_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            broker,
            env_mode,
            symbol,
            side,
            qty,
            price,
            stop_loss,
            qty * price,
            status,
            raw_resp[:500],
            datetime.now().isoformat(),
        ),
    )
    conn.commit()
    conn.close()


def get_order_history(limit: int = 30, db_path: str = DB_PATH) -> list[dict]:
    ensure_broker_tables(db_path)
    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        """
        SELECT id, broker, env_mode, symbol, side, qty, price, stop_loss, notional, status, created_at
        FROM broker_orders ORDER BY id DESC LIMIT ?
        """,
        (limit,),
    ).fetchall()
    conn.close()
    return [
        {
            "id": r[0],
            "broker": r[1],
            "env_mode": r[2],
            "symbol": r[3],
            "side": r[4],
            "qty": r[5],
            "price": r[6],
            "stop_loss": r[7],
            "notional": r[8],
            "status": r[9],
            "created_at": r[10],
        }
        for r in rows
    ]


def get_account_summary(latest_prices: dict[str, float] | None = None) -> dict:
    """Cash, equity, P&L and open positions of the local paper account."""
    return _fetch_local_paper_account(latest_prices or {})


def _fetch_local_paper_account(latest_prices: dict[str, float]) -> dict:
    ensure_broker_tables()
    conn = sqlite3.connect(DB_PATH)
    acc = conn.execute("SELECT cash, initial_cash FROM broker_account WHERE id = 1").fetchone()
    cash = float(acc[0]) if acc else 100000.0
    init_cash = float(acc[1]) if acc else 100000.0

    pos_rows = conn.execute(
        "SELECT symbol, qty, avg_price, stop_loss, last_price FROM broker_positions WHERE qty > 0"
    ).fetchall()

    positions = []
    market_val = 0.0
    for sym, qty, avg_p, stop_p, last_p in pos_rows:
        cur_p = float(latest_prices.get(sym, last_p if last_p else avg_p))
        if sym in latest_prices:
            conn.execute("UPDATE broker_positions SET last_price = ? WHERE symbol = ?", (cur_p, sym))
        m_val = qty * cur_p
        market_val += m_val
        pnl = (cur_p - avg_p) * qty
        pnl_pct = ((cur_p / avg_p) - 1.0) * 100.0 if avg_p > 0 else 0.0
        positions.append({
            "symbol": sym,
            "qty": float(qty),
            "avg_price": float(avg_p),
            "current_price": cur_p,
            "stop_loss": float(stop_p or 0.0),
            "market_value": m_val,
            "unrealized_pnl": pnl,
            "unrealized_pnl_pct": pnl_pct,
        })
    conn.commit()
    conn.close()

    equity = cash + market_val
    total_pnl = equity - init_cash
    total_pnl_pct = ((equity / init_cash) - 1.0) * 100.0 if init_cash > 0 else 0.0

    return {
        "ok": True,
        "broker": "local_paper",
        "env_mode": "paper",
        "status_text": "เชื่อมต่อ Local Paper Portfolio (SQLite) สำเร็จ",
        "cash": cash,
        "market_value": market_val,
        "equity": equity,
        "total_pnl": total_pnl,
        "total_pnl_pct": total_pnl_pct,
        "positions": positions,
    }


def execute_confirmed_order(
    symbol: str,
    side: str,
    qty: float,
    price: float,
    stop_loss: float = 0.0,
    order_type: str = "limit",
    limit_buffer_pct: float = 0.002,
    enforce_circuit_breaker: bool = True,
) -> dict:
    """Send a limit order to the local paper account.

    Before a BUY the portfolio circuit breaker is checked: at -5% drawdown the size is
    halved, at -8% new buys are blocked.
    """
    side = side.upper().strip()

    if qty <= 0 or price <= 0:
        return {"ok": False, "message": "จำนวน (Qty) และราคาต้องมากกว่า 0"}

    cb_note = ""
    if enforce_circuit_breaker and side == "BUY":
        readiness = get_live_readiness_report({symbol: price})
        cb = readiness["circuit_breaker"]
        if not cb["allow_buy"]:
            return {"ok": False, "message": f"🛑 {cb['reason']}"}
        if cb["size_multiplier"] < 1.0:
            qty = qty * cb["size_multiplier"]
            cb_note = f" [Circuit Breaker {cb['status']}: ลดไม้เหลือ {cb['size_multiplier']*100:.0f}%]"

    res = _execute_local_paper_order(symbol, side, qty, price, stop_loss, order_type=order_type)
    if cb_note and res.get("ok"):
        res["message"] = res["message"] + cb_note
    return res


def _execute_local_paper_order(
    symbol: str,
    side: str,
    qty: float,
    price: float,
    stop_loss: float,
    order_type: str = "limit",
    db_path: str = DB_PATH,
) -> dict:
    ensure_broker_tables(db_path)
    conn = sqlite3.connect(db_path)
    acc_row = conn.execute("SELECT cash, peak_equity FROM broker_account WHERE id = 1").fetchone()
    cash = float(acc_row[0])
    peak_eq = float(acc_row[1]) if acc_row[1] else cash
    pos = conn.execute("SELECT qty, avg_price FROM broker_positions WHERE symbol = ?", (symbol,)).fetchone()
    cur_qty = float(pos[0]) if pos else 0.0
    cur_avg = float(pos[1]) if pos else 0.0

    # จำลอง Slippage จริง 0.05% สำหรับ Limit Order (5 bps) + Commission 0.1%
    slip = 0.0005 if order_type.lower() == "limit" else 0.0012
    exec_price = price * (1.0 + slip) if side == "BUY" else price * (1.0 - slip)
    notional = qty * exec_price
    fee = notional * 0.001  # ค่าธรรมเนียมจำลอง 0.1%

    if side == "BUY":
        if cash < notional + fee:
            conn.close()
            return {"ok": False, "message": f"เงินสดในพอร์ตไม่พอ (ต้องการ {notional+fee:,.2f} แต่มี {cash:,.2f})"}
        new_cash = cash - notional - fee
        new_qty = cur_qty + qty
        new_avg = ((cur_qty * cur_avg) + notional) / new_qty if new_qty > 0 else exec_price
        conn.execute("UPDATE broker_account SET cash = ?, updated_at = ? WHERE id = 1", (new_cash, datetime.now().isoformat()))
        conn.execute(
            """
            INSERT INTO broker_positions (symbol, qty, avg_price, stop_loss, last_price, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol) DO UPDATE SET
                qty = excluded.qty,
                avg_price = excluded.avg_price,
                stop_loss = excluded.stop_loss,
                last_price = excluded.last_price,
                updated_at = excluded.updated_at
            """,
            (symbol, new_qty, new_avg, stop_loss, price, datetime.now().isoformat()),
        )
        msg = f"✅ [Local Paper {order_type.upper()}] ซื้อ (BUY) {symbol} จำนวน {qty:,.4f} หน่วย @ {exec_price:,.2f} (รวม {notional:,.2f}, Stop-Loss {stop_loss:,.2f})"
    else:
        if cur_qty <= 0:
            conn.close()
            return {"ok": False, "message": f"ไม่มีสถานะถือครองของ {symbol} ให้ขาย"}
        sell_qty = min(qty, cur_qty)
        sell_notional = sell_qty * exec_price
        sell_fee = sell_notional * 0.001
        new_cash = cash + sell_notional - sell_fee
        rem_qty = cur_qty - sell_qty
        conn.execute("UPDATE broker_account SET cash = ?, updated_at = ? WHERE id = 1", (new_cash, datetime.now().isoformat()))
        if rem_qty <= 1e-6:
            conn.execute("DELETE FROM broker_positions WHERE symbol = ?", (symbol,))
        else:
            if stop_loss > 0:
                conn.execute(
                    "UPDATE broker_positions SET qty = ?, stop_loss = ?, last_price = ? WHERE symbol = ?",
                    (rem_qty, stop_loss, price, symbol),
                )
            else:
                conn.execute("UPDATE broker_positions SET qty = ?, last_price = ? WHERE symbol = ?", (rem_qty, price, symbol))
        msg = f"✅ [Local Paper {order_type.upper()}] ขาย (SELL) {symbol} จำนวน {sell_qty:,.4f} หน่วย @ {exec_price:,.2f} (รับเงินสุทธิ {sell_notional-sell_fee:,.2f})"

    # อัปเดต Peak Equity เพื่อใช้คำนวณ Portfolio Drawdown Circuit Breaker
    pos_val = conn.execute("SELECT COALESCE(SUM(qty * last_price), 0) FROM broker_positions").fetchone()[0]
    new_eq = new_cash + float(pos_val or 0.0)
    if new_eq > peak_eq:
        conn.execute("UPDATE broker_account SET peak_equity = ? WHERE id = 1", (new_eq,))

    conn.commit()
    conn.close()
    log_order_audit("local_paper", "paper", symbol, side, qty, exec_price, stop_loss, "FILLED", msg, db_path=db_path)
    return {"ok": True, "message": msg}
