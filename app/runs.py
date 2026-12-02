"""Council runs started from the dashboard: a background job per run, and a history on disk.

A job runs in its own thread, so it keeps going when the viewer switches pages; the page only
polls its progress. Every finished ticker is saved as one JSON file in the history folder
(TRADING_SIM_RUNS_DIR, default data/dashboard_runs). These runs are previews and never go into
the ledger. On Streamlit Community Cloud the folder lives until the app restarts.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from app import council_run as cr

RUNS_ENV = "TRADING_SIM_RUNS_DIR"
ROOT = Path(__file__).resolve().parent.parent


def runs_dir() -> Path:
    d = Path(os.environ.get(RUNS_ENV, "").strip() or ROOT / "data" / "dashboard_runs")
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---- history --------------------------------------------------------------------------------

def save(result: cr.RunResult, provider: str, model: str) -> str:
    rid = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}_{result.ticker}_{uuid.uuid4().hex[:6]}"
    sig = result.signal or {}
    meta = sig.get("meta") or {}
    action, why = cr.recommend(sig.get("prob_up", 0.5), sig.get("confidence", 0.0), meta.get("votes"))
    doc = {"id": rid, "ticker": result.ticker, "ok": result.ok, "provider": provider, "model": model,
           "finished_utc": result.finished_utc or datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
           "signal": sig, "usage": result.usage, "error": result.error,
           "action": action if result.ok else "", "action_reason": why if result.ok else ""}
    out_dir = runs_dir()
    tmp = out_dir / f"{rid}.json.tmp"
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, out_dir / f"{rid}.json")
    if result.record_json:
        stmp = out_dir / f"{rid}.session.json.tmp"
        stmp.write_text(result.record_json, encoding="utf-8")
        os.replace(stmp, out_dir / f"{rid}.session.json")
    return rid


def list_runs() -> list[dict]:
    out = []
    for f in runs_dir().glob("*.json"):
        if f.name.endswith(".session.json"):
            continue
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("id"), str) and doc["id"] and isinstance(doc.get("ticker"), str):
            out.append(doc)
    return sorted(out, key=lambda d: d["id"], reverse=True)


def session_json(rid: str) -> str:
    f = runs_dir() / f"{rid}.session.json"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def delete(ids: list[str]) -> int:
    n = 0
    for rid in ids:
        if not rid or "/" in rid or ".." in rid:
            continue
        for f in (runs_dir() / f"{rid}.json", runs_dir() / f"{rid}.session.json"):
            if f.exists():
                f.unlink()
                n += f.suffix == ".json" and not f.name.endswith(".session.json")
    return n


# ---- background jobs ------------------------------------------------------------------------

@dataclass
class Job:
    id: str
    tickers: list[str]
    provider: str
    model: str
    started_utc: str
    state: str = "running"            # running | done | error
    current: str = ""                 # ticker being analysed
    lines: list[str] = field(default_factory=list)
    run_ids: list[str] = field(default_factory=list)
    done: int = 0
    error: str = ""

    def view(self) -> dict:
        return asdict(self)


_JOBS: dict[str, Job] = {}
_LOCK = threading.Lock()


def get(job_id: str | None) -> Job | None:
    with _LOCK:
        return _JOBS.get(job_id or "")


def start(provider: str, model: str, key: str, tickers: list[str], rounds: int = 1,
          base_url: str | None = None, runner=None) -> str:
    """Start a run in a background thread and return its job id. `runner` is for tests."""
    runner = runner or cr.run
    job = Job(uuid.uuid4().hex[:10], list(tickers), provider, model, datetime.now(UTC).strftime("%H:%M UTC"))
    with _LOCK:
        _JOBS[job.id] = job

    def work() -> None:
        try:
            for t in tickers:
                job.current = t

                def progress(stage: str, detail: str, _t=t) -> None:
                    job.lines.append(f"{_t} · {stage} · {detail}"[:200])
                    del job.lines[:-40]

                res = runner(provider, model, key, [t], rounds, on_progress=progress, base_url=base_url)
                for r in res:
                    job.run_ids.append(save(r, provider, model))
                job.done += 1
            job.state = "done"
        except Exception as exc:  # client could not start, network down
            msg = str(exc).replace(key, "•••") if key else str(exc)
            job.error, job.state = f"{type(exc).__name__}: {msg[:300]}", "error"
        finally:
            job.current = ""

    threading.Thread(target=work, name=f"council-{job.id}", daemon=True).start()
    return job.id
