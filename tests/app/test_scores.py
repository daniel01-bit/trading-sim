"""The Scores tab's fast intervals must equal trading_sim.evaluation.scoreboard.scoreboard_ci."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "src"):
    sys.path.insert(0, str(p))
pytest.importorskip("streamlit")

from app import data  # noqa: E402
from app.scores import brier_gap_ci, scoreboard_ci_fast  # noqa: E402
from trading_sim.evaluation.scoreboard import scoreboard_ci  # noqa: E402


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory):
    import os
    os.environ[data.LEDGER_ENV] = str(tmp_path_factory.mktemp("x") / "none.db")
    os.environ[data.URL_ENV] = ""
    return data.load().outcomes


def test_fast_matches_reference(outcomes):
    ref = scoreboard_ci(outcomes, n_boot=120, seed=3)
    fast = scoreboard_ci_fast(outcomes, n_boot=120, seed=3)
    assert list(ref.columns) == list(fast.columns)
    assert ref["source"].tolist() == fast["source"].tolist()
    num = [c for c in ref.columns if c != "source"]
    assert np.allclose(ref[num].astype(float), fast[num].astype(float), equal_nan=True)


def test_fast_handles_old_outcomes_without_spy_columns(outcomes):
    old = outcomes.drop(columns=["brier_vs_spy", "hit_vs_spy"])
    fast = scoreboard_ci_fast(old, n_boot=50)
    ref = scoreboard_ci(old, n_boot=50)
    assert fast["brier_vs_spy"].isna().all()
    assert np.allclose(ref["brier"].astype(float), fast["brier"].astype(float))


def test_brier_gap_interval(outcomes):
    g = brier_gap_ci(outcomes, outcomes, "council", "council", n_boot=50)
    assert g["gap"] == 0 and g["lo"] == 0 and g["hi"] == 0   # a source never beats itself
    assert brier_gap_ci(outcomes, outcomes.iloc[0:0], "council", "random") is None


def test_scores_tab_shows_candidates_apart(monkeypatch):
    """reversal / news_split get their own sheet on the Scores tab and never decide the headline verdict."""
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv(data.URL_ENV, "")
    real = data.load

    def with_candidates():
        f = real()
        extra = f.outcomes[f.outcomes["source"] == "quant"].assign(source="reversal")
        return data.Frames(**{**f.__dict__, "outcomes": data.pd.concat([f.outcomes, extra], ignore_index=True)})

    monkeypatch.setattr(data, "load", with_candidates)
    at = AppTest.from_file(str(ROOT / "app" / "main.py"), default_timeout=90)
    at.session_state["lang"] = "en"
    at.run()
    at.switch_page("views/history.py").run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "Candidate strategies (research)" in html and "Reversal" in html
    assert "vs SPY: Brier" in html and "[" in html


def test_lab_page_follows_my_stocks(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv(data.URL_ENV, "")
    at = AppTest.from_file(str(ROOT / "app" / "main.py"), default_timeout=90)
    at.session_state["lang"] = "en"
    at.query_params["w"] = "NVDA,ZZZZ"
    at.run()
    at.switch_page("views/lab.py").run()
    assert not at.exception, at.exception
    rows = " ".join(str(m.value) for m in at.markdown if "row-title" in str(m.value))
    assert "NVDA" in rows and "ZZZZ" in rows and "AAPL" not in rows
    assert "vs SPY (z" in rows
