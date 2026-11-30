"""Visual theme carried over from AI Stock Council Sim: paper background, navy ink,
IBM Plex Sans/Mono + Newsreader. Also the Plotly layout that matches it."""

from __future__ import annotations

import html

import streamlit as st

PAPER = "#ECE9E2"
PAPER_ALT = "#E4E0D7"
SURFACE = "#F5F3EE"
INK = "#1C222D"
INK_MUTED = "#5C6370"
RULE = "#D5CFC4"
NAVY = "#1E3252"
FOREST = "#146C43"
OCHRE = "#A86416"
OXBLOOD = "#9B1C1C"
SLATE = "#475569"

SOURCE_COLORS = {"council": NAVY, "quant": OCHRE, "combined": FOREST}
DIRECTION_COLORS = {"up": FOREST, "down": OXBLOOD, "flat": SLATE}

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600;700&family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Sans+Thai:wght@400;500;600;700&family=Newsreader:opsz,wght@6..72,500;6..72,600;6..72,700&family=Noto+Serif+Thai:wght@500;600;700&display=swap');

html, body, [class*="css"] {{
    font-family: 'IBM Plex Sans', 'IBM Plex Sans Thai', -apple-system, sans-serif;
    color: {INK};
}}
.stApp {{ background-color: {PAPER}; }}
header[data-testid="stHeader"] {{
    background-color: rgba(236, 233, 226, 0.94);
    border-bottom: 1px solid {RULE};
}}
.block-container {{ padding-top: 3.1rem; padding-bottom: 3rem; max-width: 1280px; }}
section[data-testid="stSidebar"] {{ background-color: {PAPER_ALT}; border-right: 1px solid {RULE}; }}
div[data-testid="stExpander"] {{ background-color: {SURFACE}; border-color: {RULE}; }}
h1, h2, h3 {{ font-family: 'Newsreader', 'Noto Serif Thai', Georgia, serif !important; color: {NAVY}; letter-spacing: -0.015em; }}

.sidebar-brand {{ border-top: 3px solid {NAVY}; border-bottom: 1px solid {RULE};
    padding: 0.75rem 0 0.7rem 0; margin-bottom: 0.95rem; }}
.sidebar-brand-title {{ font-family: 'Newsreader', 'Noto Serif Thai', Georgia, serif; font-size: 1.9rem;
    font-weight: 700; color: {NAVY}; letter-spacing: -0.025em; line-height: 1.15; }}
.sidebar-brand-sub {{ font-size: 0.78rem; color: {INK_MUTED}; margin-top: 0.2rem; }}

.kpi-row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 0.75rem; margin: 0.4rem 0 1.1rem 0; }}
.kpi-card {{ background: {SURFACE}; border: 1px solid {RULE}; border-top: 3px solid {NAVY};
    border-radius: 6px; padding: 0.7rem 0.9rem; }}
.kpi-label {{ font-family: 'IBM Plex Mono', 'IBM Plex Sans Thai', monospace; font-size: 0.68rem; font-weight: 600;
    letter-spacing: 0.08em; text-transform: uppercase; color: {INK_MUTED}; }}
.kpi-value {{ font-family: 'IBM Plex Mono', monospace; font-size: 1.6rem; font-weight: 600; color: {INK};
    font-variant-numeric: tabular-nums; margin-top: 0.15rem; }}
.kpi-sub {{ font-size: 0.78rem; color: {INK_MUTED}; }}

.pill {{ display: inline-block; font-family: 'IBM Plex Mono', 'IBM Plex Sans Thai', monospace; font-size: 0.72rem;
    font-weight: 600; letter-spacing: 0.04em; padding: 0.12rem 0.5rem; border-radius: 999px; }}
.pill-up {{ background: #E2F0E8; color: {FOREST}; }}
.pill-down {{ background: #F6E4E4; color: {OXBLOOD}; }}
.pill-flat {{ background: #E5E8EC; color: {SLATE}; }}
.pill-warn {{ background: #F6EBDC; color: {OCHRE}; }}
.pill-navy {{ background: {NAVY}; color: #FFFFFF; }}

.vote-card {{ background: {SURFACE}; border: 1px solid {RULE}; border-radius: 6px; padding: 0.75rem 0.9rem;
    margin-bottom: 0.6rem; overflow-wrap: break-word; line-height: 1.48; }}
.vote-head {{ display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; margin-bottom: 0.3rem; }}
.vote-name {{ font-family: 'Newsreader', 'Noto Serif Thai', Georgia, serif; font-weight: 600; font-size: 1.05rem; color: {NAVY}; }}
.vote-reason {{ font-size: 0.88rem; color: {INK}; }}
.note {{ font-size: 0.82rem; color: {INK_MUTED}; }}
</style>
"""


def inject() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def brand(title: str, sub: str) -> None:
    st.markdown(
        f'<div class="sidebar-brand"><div class="sidebar-brand-title">{html.escape(title)}</div>'
        f'<div class="sidebar-brand-sub">{html.escape(sub)}</div></div>',
        unsafe_allow_html=True,
    )


def pill(text: str, kind: str) -> str:
    return f'<span class="pill pill-{kind}">{html.escape(text)}</span>'


def kpi_row(items: list[tuple[str, str, str]]) -> None:
    """items: (label, value, sub)."""
    cards = "".join(
        f'<div class="kpi-card"><div class="kpi-label">{html.escape(label)}</div>'
        f'<div class="kpi-value">{html.escape(value)}</div><div class="kpi-sub">{html.escape(sub)}</div></div>'
        for label, value, sub in items
    )
    st.markdown(f'<div class="kpi-row">{cards}</div>', unsafe_allow_html=True)


def plotly_layout(**overrides) -> dict:
    layout = dict(
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font=dict(family="IBM Plex Sans, IBM Plex Sans Thai, sans-serif", color=INK, size=12),
        margin=dict(l=48, r=16, t=36, b=40),
        xaxis=dict(gridcolor=RULE, linecolor=RULE, zeroline=False),
        yaxis=dict(gridcolor=RULE, linecolor=RULE, zeroline=False),
        legend=dict(orientation="h", y=1.08, x=0, bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(font_family="IBM Plex Mono, monospace"),
        height=340,
    )
    layout.update(overrides)
    return layout
