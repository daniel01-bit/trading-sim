"""Price chart (TradingView Lightweight Charts) with signal markers, plus the
Plotly figures for the scoreboard. Figure builders are pure functions so they can be tested."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from app import theme

from functools import lru_cache
from pathlib import Path

# TradingView Lightweight Charts v4.2.1 (Apache-2.0), vendored so the chart works offline
# and behind proxies that block CDNs. License: app/static/LICENSE-lightweight-charts
LWC_JS = Path(__file__).parent / "static" / "lightweight-charts.standalone.production.js"


@lru_cache(maxsize=1)
def _lwc_source() -> str:
    return LWC_JS.read_text(encoding="utf-8").replace("</script", "<\\/script")


def signal_markers(signals: pd.DataFrame) -> list[dict]:
    """One marker per non-flat signal: council = circle, quant = square, combined = arrow."""
    shapes = {"council": "circle", "quant": "square", "combined": None}
    out = []
    for r in signals.sort_values("as_of").itertuples():
        if r.direction == "flat":
            continue
        up = r.direction == "up"
        shape = shapes.get(r.source) or ("arrowUp" if up else "arrowDown")
        out.append({
            "time": pd.Timestamp(r.as_of).strftime("%Y-%m-%d"),
            "position": "belowBar" if up else "aboveBar",
            "color": theme.SOURCE_COLORS.get(r.source, theme.SLATE),
            "shape": shape,
            "size": 0.8 if r.source != "combined" else 1.2,
        })
    # Lightweight Charts requires markers sorted by time.
    return sorted(out, key=lambda m: m["time"])


def tradingview_html(ticker: str, ohlc: pd.DataFrame, markers: list[dict], height: int = 420) -> str:
    """Self-contained HTML for st.components.v1.html. ohlc: index = dates, columns Open/High/Low/Close[/Volume]."""
    candles = [
        {"time": pd.Timestamp(i).strftime("%Y-%m-%d"), "open": round(float(r.Open), 4),
         "high": round(float(r.High), 4), "low": round(float(r.Low), 4), "close": round(float(r.Close), 4)}
        for i, r in ohlc.iterrows()
    ]
    vols = []
    if "Volume" in ohlc.columns:
        vols = [
            {"time": c["time"], "value": float(v),
             "color": "rgba(20,108,67,0.35)" if c["close"] >= c["open"] else "rgba(155,28,28,0.35)"}
            for c, v in zip(candles, ohlc["Volume"].fillna(0))
        ]
    chart_h = max(260, height - 44)
    legend = (
        f'<span style="color:{theme.NAVY}">● Council</span> '
        f'<span style="color:{theme.OCHRE}">■ Quant</span> '
        f'<span style="color:{theme.FOREST}">▲ Combined</span>'
    )
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"/>
<style>
html,body{{margin:0;padding:0;background:transparent;overflow:hidden;
  font-family:'IBM Plex Mono',ui-monospace,Menlo,monospace;}}
.shell{{background:{theme.SURFACE};border:1px solid {theme.RULE};border-radius:8px;padding:10px 12px 8px;box-sizing:border-box;}}
.legend{{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;font-size:12px;color:{theme.INK};margin-bottom:6px;}}
.title{{font-weight:700;letter-spacing:.03em;}}
#ohlc{{color:{theme.INK_MUTED};font-variant-numeric:tabular-nums;}}
#chart{{width:100%;height:{chart_h}px;}}
</style></head><body>
<div class="shell">
  <div class="legend"><div><span class="title">{json.dumps(ticker.upper())[1:-1]} · 1D</span>&nbsp;&nbsp;{legend}</div><div id="ohlc"></div></div>
  <div id="chart"></div>
</div>
<script>{_lwc_source()}</script>
<script>
(function(){{
  const el = document.getElementById('chart');
  if (!window.LightweightCharts) {{ el.innerHTML = '<p style="color:{theme.INK_MUTED};padding:24px">Chart library could not load.</p>'; return; }}
  const chart = LightweightCharts.createChart(el, {{
    autoSize: true,
    layout: {{ background: {{ type: 'solid', color: '{theme.SURFACE}' }}, textColor: '{theme.INK}',
              fontFamily: "'IBM Plex Mono', monospace" }},
    grid: {{ vertLines: {{ color: 'rgba(213,207,196,0.65)' }}, horzLines: {{ color: 'rgba(213,207,196,0.65)' }} }},
    rightPriceScale: {{ borderColor: '{theme.RULE}' }},
    timeScale: {{ borderColor: '{theme.RULE}' }},
    crosshair: {{ mode: 0 }},
  }});
  const candles = {json.dumps(candles)};
  const series = chart.addCandlestickSeries({{
    upColor: '{theme.FOREST}', downColor: '{theme.OXBLOOD}', borderVisible: false,
    wickUpColor: '{theme.FOREST}', wickDownColor: '{theme.OXBLOOD}' }});
  series.priceScale().applyOptions({{ scaleMargins: {{ top: 0.08, bottom: 0.24 }} }});
  series.setData(candles);
  const vols = {json.dumps(vols)};
  if (vols.length) {{
    const v = chart.addHistogramSeries({{ priceFormat: {{ type: 'volume' }}, priceScaleId: '' }});
    v.priceScale().applyOptions({{ scaleMargins: {{ top: 0.82, bottom: 0 }} }});
    v.setData(vols);
  }}
  series.setMarkers({json.dumps(markers)});
  chart.timeScale().fitContent();
  const ohlc = document.getElementById('ohlc');
  chart.subscribeCrosshairMove(p => {{
    const d = p && p.seriesData ? p.seriesData.get(series) : null;
    ohlc.textContent = d ? `O ${{d.open.toFixed(2)}}  H ${{d.high.toFixed(2)}}  L ${{d.low.toFixed(2)}}  C ${{d.close.toFixed(2)}}` : '';
  }});
}})();
</script></body></html>"""


# ---- scoreboard figures ---------------------------------------------------------------

def cumulative_brier(outcomes: pd.DataFrame) -> pd.DataFrame:
    """Per source, the running mean Brier by signal date. Columns: as_of, source, brier, n."""
    rows = []
    for source, g in outcomes.sort_values("as_of").groupby("source"):
        daily = g.groupby("as_of")["brier"].agg(["sum", "count"])
        cum = daily.cumsum()
        rows.append(pd.DataFrame({"as_of": cum.index, "source": source,
                                  "brier": cum["sum"] / cum["count"], "n": cum["count"]}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["as_of", "source", "brier", "n"])


def calibration_bins(outcomes: pd.DataFrame, bins: int = 5) -> pd.DataFrame:
    """Equal-width bins of prob_up. Columns: source, predicted, actual, n."""
    if outcomes.empty:
        return pd.DataFrame(columns=["source", "predicted", "actual", "n"])
    edges = np.linspace(0, 1, bins + 1)
    df = outcomes.assign(bin=pd.cut(outcomes["prob_up"], edges, include_lowest=True))
    out = (df.groupby(["source", "bin"], observed=True)
             .agg(predicted=("prob_up", "mean"), actual=("up", "mean"), n=("up", "size"))
             .reset_index().drop(columns="bin"))
    return out


def cumulative_excess(outcomes: pd.DataFrame) -> pd.DataFrame:
    """Equal-weight daily mean excess return per source, compounded. Columns: as_of, source, equity."""
    rows = []
    active = outcomes[outcomes["direction"] != "flat"]
    for source, g in active.groupby("source"):
        daily = g.groupby("as_of")["excess_return"].mean().sort_index()
        rows.append(pd.DataFrame({"as_of": daily.index, "source": source,
                                  "equity": (1 + daily).cumprod() - 1}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["as_of", "source", "equity"])


def _lines(df: pd.DataFrame, y: str, names: dict[str, str], hover_fmt: str) -> go.Figure:
    fig = go.Figure()
    for source, g in df.groupby("source"):
        fig.add_trace(go.Scatter(
            x=g["as_of"], y=g[y], mode="lines", name=names.get(source, source),
            line=dict(color=theme.SOURCE_COLORS.get(source, theme.SLATE), width=2.2),
            hovertemplate=f"%{{x}}<br>{hover_fmt}<extra>{names.get(source, source)}</extra>",
        ))
    return fig


def fig_cumulative_brier(outcomes: pd.DataFrame, names: dict[str, str], title: str) -> go.Figure:
    fig = _lines(cumulative_brier(outcomes), "brier", names, "%{y:.3f}")
    fig.add_hline(y=0.25, line=dict(color=theme.INK_MUTED, dash="dot"), annotation_text="0.25 coin flip")
    fig.add_hline(y=0.24, line=dict(color=theme.FOREST, dash="dash"), annotation_text="0.24 target",
                  annotation_position="bottom right")
    fig.update_layout(**theme.plotly_layout(title=title))
    return fig


def fig_calibration(outcomes: pd.DataFrame, names: dict[str, str], title: str,
                    x_label: str, y_label: str, perfect: str) -> go.Figure:
    cal = calibration_bins(outcomes)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", name=perfect,
                             line=dict(color=theme.INK_MUTED, dash="dot")))
    for source, g in cal.groupby("source"):
        fig.add_trace(go.Scatter(
            x=g["predicted"], y=g["actual"], mode="markers+lines", name=names.get(source, source),
            marker=dict(size=6 + 2 * np.sqrt(g["n"]), color=theme.SOURCE_COLORS.get(source, theme.SLATE)),
            line=dict(color=theme.SOURCE_COLORS.get(source, theme.SLATE), width=1.4),
            customdata=g["n"], hovertemplate="pred %{x:.2f} · actual %{y:.2f} · n=%{customdata}<extra></extra>",
        ))
    fig.update_layout(**theme.plotly_layout(title=title))
    fig.update_xaxes(title=x_label, range=[0, 1])
    fig.update_yaxes(title=y_label, range=[0, 1])
    return fig


def fig_cumulative_excess(outcomes: pd.DataFrame, names: dict[str, str], title: str) -> go.Figure:
    fig = _lines(cumulative_excess(outcomes), "equity", names, "%{y:+.2%}")
    fig.add_hline(y=0, line=dict(color=theme.INK_MUTED, dash="dot"))
    fig.update_layout(**theme.plotly_layout(title=title))
    fig.update_yaxes(tickformat="+.1%")
    return fig
