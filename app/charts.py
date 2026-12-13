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
    p = theme.pal()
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
            "color": p.SOURCE_COLORS.get(r.source, p.SLATE),
            "shape": shape,
            "size": 0.8 if r.source != "combined" else 1.2,
        })
    # Lightweight Charts requires markers sorted by time.
    return sorted(out, key=lambda m: m["time"])


def _bar_time(ts, intraday: bool):
    ts = pd.Timestamp(ts)
    return int(ts.timestamp()) if intraday else ts.strftime("%Y-%m-%d")


def snap_markers(markers: list[dict], ohlc: pd.DataFrame) -> list[dict]:
    """Intraday bars: move each daily marker to the last bar of its day (markers must sit on a bar)."""
    if ohlc.empty:
        return []
    idx = pd.DatetimeIndex(ohlc.index)
    out = []
    for m in markers:
        day_end = pd.Timestamp(m["time"]) + pd.Timedelta(days=1)
        bars = idx[idx < day_end]
        if len(bars) and bars[-1] >= pd.Timestamp(m["time"]):
            out.append({**m, "time": int(bars[-1].timestamp())})
    return sorted(out, key=lambda m: m["time"])


def tradingview_html(ticker: str, ohlc: pd.DataFrame, markers: list[dict], height: int = 420,
                     interval: str = "1D", price_lines: list[dict] | None = None, legend_html: str | None = None) -> str:
    """Self-contained HTML for st.components.v1.html. ohlc: index = timestamps, columns Open/High/Low/Close[/Volume].
    interval "1D" uses date strings; anything else (15m, 1h) uses unix seconds and snaps markers to bars."""
    p = theme.pal()
    intraday = interval != "1D"
    if intraday:
        markers = snap_markers(markers, ohlc)
    if "Open" not in ohlc.columns:  # close-only cache: draw each bar from the previous close
        ohlc = ohlc.assign(Open=ohlc["Close"].shift(1).fillna(ohlc["Close"]))
        if "High" not in ohlc.columns:
            ohlc = ohlc.assign(High=ohlc[["Open", "Close"]].max(axis=1), Low=ohlc[["Open", "Close"]].min(axis=1))
    lines = [{"price": round(float(x["price"]), 4), "color": x.get("color", p.INK), "title": x.get("title", ""),
              "lineStyle": int(x.get("style", 2)), "lineWidth": int(x.get("width", 1)), "axisLabelVisible": True}
             for x in (price_lines or []) if x.get("price") is not None]
    candles = [
        {"time": _bar_time(i, intraday), "open": round(float(r.Open), 4),
         "high": round(float(r.High), 4), "low": round(float(r.Low), 4), "close": round(float(r.Close), 4)}
        for i, r in ohlc.iterrows()
    ]
    vols = []
    if "Volume" in ohlc.columns:
        vols = [
            {"time": c["time"], "value": float(v),
             "color": "rgba(15,123,95,0.30)" if c["close"] >= c["open"] else "rgba(179,52,43,0.30)"}
            for c, v in zip(candles, ohlc["Volume"].fillna(0))
        ]
    chart_h = max(260, height - 44)
    legend = legend_html if legend_html is not None else (
        f'<span style="color:{p.NAVY}">● Council</span> '
        f'<span style="color:{p.OCHRE}">■ Quant</span> '
        f'<span style="color:{p.FOREST}">▲ Combined</span>'
    )
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"/>
<style>
html,body{{margin:0;padding:0;background:transparent;overflow:hidden;
  font-family:Anuphan,'IBM Plex Sans Thai',sans-serif;}}
.shell{{background:transparent;border:none;padding:0;box-sizing:border-box;}}
.legend{{display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;font-size:12px;color:{p.INK};margin-bottom:6px;}}
.title{{font-weight:700;letter-spacing:.03em;}}
#ohlc{{color:{p.INK_MUTED};font-variant-numeric:tabular-nums;}}
#chart{{width:100%;height:{chart_h}px;}}
</style></head><body>
<div class="shell">
  <div class="legend"><div><span class="title">{json.dumps(ticker.upper())[1:-1]} · {interval}</span>&nbsp;&nbsp;{legend}</div><div id="ohlc"></div></div>
  <div id="chart"></div>
</div>
<script>{_lwc_source()}</script>
<script>
(function(){{
  const el = document.getElementById('chart');
  if (!window.LightweightCharts) {{ el.innerHTML = '<p style="color:{p.INK_MUTED};padding:24px">Chart library could not load.</p>'; return; }}
  const chart = LightweightCharts.createChart(el, {{
    autoSize: true,
    layout: {{ background: {{ type: 'solid', color: '{p.SURFACE}' }}, textColor: '{p.INK}',
              fontFamily: "Anuphan, sans-serif" }},
    grid: {{ vertLines: {{ color: '{p.GRID}' }}, horzLines: {{ color: '{p.GRID}' }} }},
    rightPriceScale: {{ borderColor: '{p.RULE}' }},
    timeScale: {{ borderColor: '{p.RULE}', timeVisible: {str(intraday).lower()}, secondsVisible: false }},
    crosshair: {{ mode: 0 }},
  }});
  const candles = {json.dumps(candles)};
  const series = chart.addCandlestickSeries({{
    upColor: '{p.FOREST}', downColor: '{p.OXBLOOD}', borderVisible: false,
    wickUpColor: '{p.FOREST}', wickDownColor: '{p.OXBLOOD}' }});
  series.priceScale().applyOptions({{ scaleMargins: {{ top: 0.08, bottom: 0.24 }} }});
  series.setData(candles);
  const vols = {json.dumps(vols)};
  if (vols.length) {{
    const v = chart.addHistogramSeries({{ priceFormat: {{ type: 'volume' }}, priceScaleId: '' }});
    v.priceScale().applyOptions({{ scaleMargins: {{ top: 0.82, bottom: 0 }} }});
    v.setData(vols);
  }}
  series.setMarkers({json.dumps(markers)});
  {json.dumps(lines)}.forEach(l => series.createPriceLine(l));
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
    p = theme.pal()
    fig = go.Figure()
    for source, g in df.groupby("source"):
        fig.add_trace(go.Scatter(
            x=g["as_of"], y=g[y], mode="lines", name=names.get(source, source),
            line=dict(color=p.SOURCE_COLORS.get(source, p.SLATE), width=2.2),
            hovertemplate=f"%{{x}}<br>{hover_fmt}<extra>{names.get(source, source)}</extra>",
        ))
    return fig


def fig_cumulative_brier(outcomes: pd.DataFrame, names: dict[str, str], title: str,
                         baselines: pd.DataFrame | None = None) -> go.Figure:
    p = theme.pal()
    fig = _lines(cumulative_brier(outcomes), "brier", names, "%{y:.3f}")
    if baselines is not None and not baselines.empty:
        for source, g in cumulative_brier(baselines).groupby("source"):
            fig.add_trace(go.Scatter(x=g["as_of"], y=g["brier"], mode="lines", name=names.get(source, source),
                                     line=dict(color=p.SLATE, width=1.4, dash="dash" if source == "random" else "dot"),
                                     hovertemplate=f"%{{x}}<br>%{{y:.3f}}<extra>{names.get(source, source)}</extra>"))
    fig.add_hline(y=0.25, line=dict(color=p.INK_MUTED, dash="dot"), annotation_text="0.25 coin flip")
    fig.add_hline(y=0.24, line=dict(color=p.FOREST, dash="dash"), annotation_text="0.24 target",
                  annotation_position="bottom right")
    fig.update_layout(**theme.plotly_layout(title=title))
    return fig


def fig_calibration(outcomes: pd.DataFrame, names: dict[str, str], title: str,
                    x_label: str, y_label: str, perfect: str) -> go.Figure:
    p = theme.pal()
    cal = calibration_bins(outcomes)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", name=perfect,
                             line=dict(color=p.INK_MUTED, dash="dot")))
    for source, g in cal.groupby("source"):
        fig.add_trace(go.Scatter(
            x=g["predicted"], y=g["actual"], mode="markers+lines", name=names.get(source, source),
            marker=dict(size=6 + 2 * np.sqrt(g["n"]), color=p.SOURCE_COLORS.get(source, p.SLATE)),
            line=dict(color=p.SOURCE_COLORS.get(source, p.SLATE), width=1.4),
            customdata=g["n"], hovertemplate="pred %{x:.2f} · actual %{y:.2f} · n=%{customdata}<extra></extra>",
        ))
    fig.update_layout(**theme.plotly_layout(title=title))
    fig.update_xaxes(title=x_label, range=[0, 1])
    fig.update_yaxes(title=y_label, range=[0, 1])
    return fig


def fig_cumulative_excess(outcomes: pd.DataFrame, names: dict[str, str], title: str) -> go.Figure:
    p = theme.pal()
    fig = _lines(cumulative_excess(outcomes), "equity", names, "%{y:+.2%}")
    fig.add_hline(y=0, line=dict(color=p.INK_MUTED, dash="dot"))
    fig.update_layout(**theme.plotly_layout(title=title))
    fig.update_yaxes(tickformat="+.1%")
    return fig


def fig_equity(curve: pd.DataFrame, name: str, spy_name: str, eq_title: str, dd_title: str) -> go.Figure:
    """Top: the rule's paper equity vs SPY (both start at 1). Bottom: drawdown from the running peak."""
    from plotly.subplots import make_subplots
    p = theme.pal()
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32], vertical_spacing=0.06,
                        subplot_titles=(eq_title, dd_title))
    x = pd.to_datetime(curve["as_of"])
    fig.add_trace(go.Scatter(x=x, y=curve["equity"] - 1, name=name, mode="lines",
                             line=dict(color=p.ACCENT, width=2.2), hovertemplate="%{y:+.2%}<extra></extra>"), 1, 1)
    fig.add_trace(go.Scatter(x=x, y=curve["spy_equity"] - 1, name=spy_name, mode="lines",
                             line=dict(color=p.SLATE, width=1.6, dash="dot"), hovertemplate="%{y:+.2%}<extra></extra>"),
                  1, 1)
    fig.add_trace(go.Scatter(x=x, y=curve["drawdown"], name=name, mode="lines", showlegend=False, fill="tozeroy",
                             line=dict(color=p.OXBLOOD, width=1.4), hovertemplate="%{y:.2%}<extra></extra>"), 2, 1)
    fig.add_trace(go.Scatter(x=x, y=curve["spy_drawdown"], name=spy_name, mode="lines", showlegend=False,
                             line=dict(color=p.SLATE, width=1.2, dash="dot"), hovertemplate="%{y:.2%}<extra></extra>"),
                  2, 1)
    fig.update_layout(**theme.plotly_layout(height=480, margin=dict(l=56, r=16, t=80, b=36),
                                            legend=dict(orientation="h", y=1.16, x=1, xanchor="right",
                                                        bgcolor="rgba(0,0,0,0)")))
    fig.update_yaxes(tickformat="+.1%", gridcolor=p.RULE, zeroline=False, row=1, col=1)
    fig.update_yaxes(tickformat=".1%", gridcolor=p.RULE, zeroline=False, row=2, col=1)
    span = max(1, (x.max() - x.min()).days) if len(x) else 1
    fig.update_xaxes(gridcolor=p.RULE, tickformat="%-d %b", hoverformat="%-d %b %Y", dtick=86400000 * max(1, span // 8))
    for a in fig.layout.annotations:
        a.update(font=dict(size=13, color=p.INK_MUTED), x=0, xanchor="left")
    return fig


def fig_calibration_one(table: pd.DataFrame, name: str, color: str, title: str, x_label: str, y_label: str,
                        perfect: str) -> go.Figure:
    """One source: dots at (mean predicted, share that went up) per bin, dot size = count, bars = count."""
    p = theme.pal()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", name=perfect, line=dict(color=p.INK_MUTED, dash="dot")))
    if not table.empty:
        fig.add_trace(go.Scatter(
            x=table["predicted"], y=table["actual"], mode="markers+lines+text", name=name,
            text=[f"n={n}" for n in table["n"]], textposition="top center", textfont=dict(size=11, color=p.INK_MUTED),
            marker=dict(size=8 + 3 * np.sqrt(table["n"]), color=color, line=dict(color=p.SURFACE, width=1)),
            line=dict(color=color, width=1.4),
            hovertemplate="pred %{x:.2f} · actual %{y:.2f}<extra></extra>"))
    fig.update_layout(**theme.plotly_layout(title=title, height=380))
    fig.update_xaxes(title=x_label, range=[0, 1])
    fig.update_yaxes(title=y_label, range=[-0.02, 1.08])
    return fig


def fig_r_multiples(trades: pd.DataFrame, title: str) -> go.Figure:
    """Histogram of closed trades' R, coloured by exit reason."""
    p = theme.pal()
    colors = {"target": p.FOREST, "trail": p.NAVY, "trailing_stop": p.NAVY, "time": p.SLATE, "flip": p.OCHRE,
              "stop": p.OXBLOOD}
    fig = go.Figure()
    for reason, g in trades.groupby("exit_reason"):
        fig.add_trace(go.Histogram(x=g["r_multiple"], name=str(reason), marker_color=colors.get(reason, p.SLATE),
                                   xbins=dict(size=0.25), hovertemplate="R %{x}<br>n=%{y}<extra></extra>"))
    fig.add_vline(x=0, line=dict(color=p.INK_MUTED, dash="dot"))
    fig.update_layout(**theme.plotly_layout(title=title, barmode="stack", height=300))
    fig.update_xaxes(title="R")
    return fig


def hit_over_time(outcomes: pd.DataFrame, source: str) -> pd.DataFrame:
    """Cumulative hit rate by date for one source, with a 95% Wilson band. The band treats signals as independent,
    so it is narrower than the block-bootstrap range the verdict uses: a guide to the trend, not the verdict."""
    o = outcomes[(outcomes["source"] == source) & outcomes["hit"].notna()]
    if o.empty:
        return pd.DataFrame(columns=["as_of", "n", "hit", "lo", "hi"])
    g = o.groupby("as_of")["hit"].agg(["sum", "count"]).sort_index().cumsum()
    n, k = g["count"].astype(float), g["sum"].astype(float)
    z = 1.96
    ph = k / n
    centre = (ph + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return pd.DataFrame({"as_of": pd.to_datetime(g.index), "n": n.values, "hit": ph.values,
                         "lo": (centre - half).values, "hi": (centre + half).values})


def fig_hit_over_time(table: pd.DataFrame, name: str, color: str, bar: float, bar_label: str,
                      coin_label: str) -> go.Figure:
    p = theme.pal()
    fig = go.Figure()
    if not table.empty:
        fig.add_trace(go.Scatter(x=table["as_of"], y=table["hi"], mode="lines", line=dict(width=0),
                                 hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=table["as_of"], y=table["lo"], mode="lines", line=dict(width=0), fill="tonexty",
                                 fillcolor=_alpha(color, 0.18), hoverinfo="skip", name="95%"))
        fig.add_trace(go.Scatter(x=table["as_of"], y=table["hit"], mode="lines+markers", name=name,
                                 line=dict(color=color, width=2.2), marker=dict(size=5), customdata=table["n"],
                                 hovertemplate="%{x|%-d %b}<br>%{y:.0%} · n=%{customdata:.0f}<extra></extra>"))
    fig.add_hline(y=0.5, line=dict(color=p.INK_MUTED, dash="dot"), annotation_text=coin_label,
                  annotation_position="bottom right")
    fig.add_hline(y=bar, line=dict(color=p.FOREST, dash="dash"), annotation_text=bar_label,
                  annotation_position="top right")
    fig.update_layout(**theme.plotly_layout(title=""))
    fig.update_yaxes(tickformat=".0%", range=[0, 1])
    fig.update_xaxes(tickformat="%-d %b")
    if not table.empty and (table["as_of"].max() - table["as_of"].min()).days <= 20:
        fig.update_xaxes(dtick=86400000.0)  # short history: one tick per day, not repeated hourly labels
    fig.update_layout(showlegend=False, height=320, margin=dict(l=8, r=8, t=16, b=8))
    return fig


def _alpha(hex_color: str, a: float) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return hex_color
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"
