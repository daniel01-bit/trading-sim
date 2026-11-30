"""Visual theme carried over from AI Stock Council Sim: paper background, navy ink,
IBM Plex Sans/Mono + Newsreader. Also the Plotly layout that matches it."""

from __future__ import annotations

import html
from dataclasses import dataclass

import streamlit as st

@dataclass(frozen=True)
class Palette:
    name: str
    PAPER: str
    PAPER_ALT: str
    SURFACE: str
    INK: str
    INK_MUTED: str
    RULE: str
    NAVY: str      # council + headings
    FOREST: str    # up / combined
    OCHRE: str     # quant / warnings
    OXBLOOD: str   # down
    SLATE: str     # flat
    FOREST_BG: str
    OCHRE_BG: str
    OXBLOOD_BG: str
    SLATE_BG: str
    GRID: str
    HEADER_BG: str

    @property
    def SOURCE_COLORS(self) -> dict[str, str]:
        return {"council": self.NAVY, "quant": self.OCHRE, "combined": self.FOREST}

    @property
    def DIRECTION_COLORS(self) -> dict[str, str]:
        return {"up": self.FOREST, "down": self.OXBLOOD, "flat": self.SLATE}


LIGHT = Palette(
    name="light", PAPER="#ECE9E2", PAPER_ALT="#E4E0D7", SURFACE="#F5F3EE", INK="#1C222D",
    INK_MUTED="#5C6370", RULE="#D5CFC4", NAVY="#1E3252", FOREST="#146C43", OCHRE="#A86416",
    OXBLOOD="#9B1C1C", SLATE="#475569", FOREST_BG="#E2F0E8", OCHRE_BG="#F6EBDC", OXBLOOD_BG="#F6E4E4",
    SLATE_BG="#E5E8EC", GRID="rgba(213,207,196,0.65)", HEADER_BG="rgba(236,233,226,0.94)",
)
DARK = Palette(
    name="dark", PAPER="#14161B", PAPER_ALT="#1B1E24", SURFACE="#1E2128", INK="#E7E4DC",
    INK_MUTED="#9A9FA8", RULE="#2C303A", NAVY="#8FB0E0", FOREST="#4CC38A", OCHRE="#D4A055",
    OXBLOOD="#EF6B6B", SLATE="#94A3B8", FOREST_BG="#173326", OCHRE_BG="#3A2D18", OXBLOOD_BG="#3B1C1C",
    SLATE_BG="#262B35", GRID="rgba(44,48,58,0.72)", HEADER_BG="rgba(20,22,27,0.94)",
)


def is_dark() -> bool:
    """True when the viewer's active Streamlit theme is dark (⋮ → Settings, or their system setting)."""
    try:
        return st.context.theme.type == "dark"
    except Exception:
        return False


def pal() -> Palette:
    return DARK if is_dark() else LIGHT


def _css(p: Palette) -> str:
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600;700&family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Sans+Thai:wght@400;500;600;700&family=Newsreader:opsz,wght@6..72,500;6..72,600;6..72,700&family=Noto+Serif+Thai:wght@500;600;700&display=swap');

html, body, [class*="css"] {{
    font-family: 'IBM Plex Sans', 'IBM Plex Sans Thai', -apple-system, sans-serif;
    color: {p.INK};
}}
.stApp {{ background-color: {p.PAPER}; }}
header[data-testid="stHeader"] {{
    background-color: {p.HEADER_BG};
    border-bottom: 1px solid {p.RULE};
}}
.block-container {{ padding-top: 3.1rem; padding-bottom: 3rem; max-width: 1280px; }}
section[data-testid="stSidebar"] {{ background-color: {p.PAPER_ALT}; border-right: 1px solid {p.RULE}; }}
div[data-testid="stExpander"] {{ background-color: {p.SURFACE}; border-color: {p.RULE}; }}
h1, h2, h3 {{ font-family: 'Newsreader', 'Noto Serif Thai', Georgia, serif !important; color: {p.NAVY}; letter-spacing: -0.015em; }}

.sidebar-brand {{ border-top: 3px solid {p.NAVY}; border-bottom: 1px solid {p.RULE};
    padding: 0.75rem 0 0.7rem 0; margin-bottom: 0.95rem; }}
.sidebar-brand-title {{ font-family: 'Newsreader', 'Noto Serif Thai', Georgia, serif; font-size: 1.9rem;
    font-weight: 700; color: {p.NAVY}; letter-spacing: -0.025em; line-height: 1.15; }}
.sidebar-brand-sub {{ font-size: 0.78rem; color: {p.INK_MUTED}; margin-top: 0.2rem; }}

.kpi-row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 0.75rem; margin: 0.4rem 0 1.1rem 0; }}
.kpi-card {{ background: {p.SURFACE}; border: 1px solid {p.RULE}; border-top: 3px solid {p.NAVY};
    border-radius: 6px; padding: 0.7rem 0.9rem; }}
.kpi-label {{ font-family: 'IBM Plex Mono', 'IBM Plex Sans Thai', monospace; font-size: 0.68rem; font-weight: 600;
    letter-spacing: 0.08em; text-transform: uppercase; color: {p.INK_MUTED}; }}
.kpi-value {{ font-family: 'IBM Plex Mono', monospace; font-size: 1.6rem; font-weight: 600; color: {p.INK};
    font-variant-numeric: tabular-nums; margin-top: 0.15rem; }}
.kpi-sub {{ font-size: 0.78rem; color: {p.INK_MUTED}; }}

.pill {{ display: inline-block; font-family: 'IBM Plex Mono', 'IBM Plex Sans Thai', monospace; font-size: 0.72rem;
    font-weight: 600; letter-spacing: 0.04em; padding: 0.12rem 0.5rem; border-radius: 999px; }}
.pill-up {{ background: {p.FOREST_BG}; color: {p.FOREST}; }}
.pill-down {{ background: {p.OXBLOOD_BG}; color: {p.OXBLOOD}; }}
.pill-flat {{ background: {p.SLATE_BG}; color: {p.SLATE}; }}
.pill-warn {{ background: {p.OCHRE_BG}; color: {p.OCHRE}; }}
.pill-navy {{ background: {p.NAVY}; color: {p.PAPER}; }}

.vote-card {{ background: {p.SURFACE}; border: 1px solid {p.RULE}; border-radius: 6px; padding: 0.75rem 0.9rem;
    margin-bottom: 0.6rem; overflow-wrap: break-word; line-height: 1.48; }}
.vote-head {{ display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; margin-bottom: 0.3rem; }}
.vote-name {{ font-family: 'Newsreader', 'Noto Serif Thai', Georgia, serif; font-weight: 600; font-size: 1.05rem; color: {p.NAVY}; }}
.vote-reason {{ font-size: 0.88rem; color: {p.INK}; }}
.note {{ font-size: 0.82rem; color: {p.INK_MUTED}; }}
</style>
"""


def inject() -> None:
    st.markdown(_css(pal()), unsafe_allow_html=True)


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
    p = pal()
    layout = dict(
        paper_bgcolor=p.SURFACE,
        plot_bgcolor=p.SURFACE,
        font=dict(family="IBM Plex Sans, IBM Plex Sans Thai, sans-serif", color=p.INK, size=12),
        margin=dict(l=48, r=16, t=36, b=40),
        xaxis=dict(gridcolor=p.RULE, linecolor=p.RULE, zeroline=False),
        yaxis=dict(gridcolor=p.RULE, linecolor=p.RULE, zeroline=False),
        legend=dict(orientation="h", y=1.08, x=0, bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(font_family="IBM Plex Mono, monospace"),
        height=340,
    )
    layout.update(overrides)
    return layout
