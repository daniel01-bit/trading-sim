"""Visual theme, "trading desk": a hero panel with one big number, above flat hairline "sheets" of rows; figures in
IBM Plex Mono, text in IBM Plex Sans Thai, one amber focus colour. Light and dark palettes."""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass

import streamlit as st


@dataclass(frozen=True)
class Palette:
    name: str
    PAPER: str
    PAPER_ALT: str
    SURFACE: str     # sheets
    INK: str
    INK_MUTED: str
    RULE: str
    NAVY: str        # council + headings
    FOREST: str      # up / combined
    OCHRE: str       # quant / warnings
    OXBLOOD: str     # down
    SLATE: str       # flat
    FOREST_BG: str
    OCHRE_BG: str
    OXBLOOD_BG: str
    SLATE_BG: str
    GRID: str
    HEADER_BG: str
    HERO_BG: str
    HERO_INK: str
    HERO_MUTED: str
    HERO_BAR: str
    HERO_CHIP: str
    ACCENT: str      # the one highlighted bar / tag
    TRACK: str       # empty part of a progress bar

    @property
    def SOURCE_COLORS(self) -> dict[str, str]:
        return {"council": self.NAVY, "quant": self.OCHRE, "combined": self.FOREST, "quant_5d": self.OXBLOOD,
                "combined_v2": self.INK}

    @property
    def DIRECTION_COLORS(self) -> dict[str, str]:
        return {"up": self.FOREST, "down": self.OXBLOOD, "flat": self.SLATE}


# "Trading desk": graphite, hairline rules instead of floating cards, tabular mono numbers, one amber focus colour
# (ACCENT). The action colours do the talking: jade = buy/up, steel blue = hold, amber = wait, coral = sell/down.
LIGHT = Palette(
    name="light", PAPER="#F5F6F7", PAPER_ALT="#EDEFF1", SURFACE="#FFFFFF", INK="#11171C",
    INK_MUTED="#5C6872", RULE="#E1E5E8", NAVY="#2D5B8A", FOREST="#08734F", OCHRE="#8F5D06",
    OXBLOOD="#B3322A", SLATE="#5C6872", FOREST_BG="#E2F2EA", OCHRE_BG="#F6EBD6", OXBLOOD_BG="#F8E3E0",
    SLATE_BG="#EDEFF1", GRID="rgba(17,23,28,0.07)", HEADER_BG="rgba(245,246,247,0.94)",
    HERO_BG="#11161A", HERO_INK="#EEF2F4", HERO_MUTED="#8E9BA4", HERO_BAR="#26313A",
    HERO_CHIP="rgba(255,255,255,0.06)", ACCENT="#E3A63E", TRACK="#E6E9EC",
)
DARK = Palette(
    name="dark", PAPER="#0A0D10", PAPER_ALT="#0E1216", SURFACE="#11161A", INK="#DCE3E7",
    INK_MUTED="#8C99A2", RULE="#1F272D", NAVY="#7FA9D6", FOREST="#34C38F", OCHRE="#E3A63E",
    OXBLOOD="#F16A5E", SLATE="#8C99A2", FOREST_BG="#11281F", OCHRE_BG="#2A2112", OXBLOOD_BG="#2C1614",
    SLATE_BG="#182026", GRID="rgba(220,227,231,0.06)", HEADER_BG="rgba(10,13,16,0.94)",
    HERO_BG="#11161A", HERO_INK="#EEF2F4", HERO_MUTED="#8C99A2", HERO_BAR="#26313A",
    HERO_CHIP="rgba(255,255,255,0.05)", ACCENT="#E3A63E", TRACK="#1F272D",
)

ACTION_KIND = {"BUY": "up", "HOLD": "hold", "WAIT": "warn", "SELL": "down"}


def base_is_dark() -> bool:
    """The viewer's Streamlit theme (system setting or ⋮ → Settings)."""
    try:
        return st.context.theme.type == "dark"
    except Exception:
        return False


def is_dark() -> bool:
    """The dark-mode toggle in the top bar wins; until it is touched, follow the viewer's theme."""
    v = st.session_state.get("dark")  # plain key, not a widget key: widget keys can drop out on a page switch
    return base_is_dark() if v is None else bool(v)


def pal() -> Palette:
    return DARK if is_dark() else LIGHT


FONT = "'IBM Plex Sans Thai', -apple-system, sans-serif"
MONO = "'IBM Plex Mono', ui-monospace, monospace"  # numbers and tickers: columns of figures line up


def _css(p: Palette) -> str:
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans+Thai:wght@400;500;600&display=swap');

html, body, [class*="css"], .stApp, .stMarkdown, button, input, textarea {{ font-family: {FONT}; }}
.stApp {{ background-color: {p.PAPER}; color: {p.INK}; }}
header[data-testid="stHeader"] {{ background-color: {p.HEADER_BG}; }}
.block-container {{ padding-top: 3.6rem; padding-bottom: 3rem; max-width: 1360px; }}
[data-testid="stToolbar"] [data-testid="stAppDeployButton"], [data-testid="stMainMenu"] {{ display: none; }}
:focus-visible {{ outline: 2px solid {p.NAVY} !important; outline-offset: 2px; }}
.stApp {{ font-feature-settings: "tnum" 1; }}
h1, h2, h3, h4 {{ font-family: {FONT} !important; font-weight: 500 !important; color: {p.INK}; letter-spacing: -0.01em; }}
section[data-testid="stSidebar"] {{ background-color: {p.PAPER_ALT}; border-right: none; }}
div[data-testid="stExpander"] details {{ border: none; background: transparent; }}
div[data-testid="stExpander"] summary {{ color: {p.INK_MUTED}; }}

/* hero panel: any container with key starting "hero" */
div[class*="st-key-hero"] {{ background: {p.HERO_BG}; color: {p.HERO_INK}; border-radius: 20px;
    padding: 1.4rem 1.6rem 1.6rem 1.6rem; margin-bottom: 0; }}
div[class*="st-key-hero"] p, div[class*="st-key-hero"] label, div[class*="st-key-hero"] span {{ color: {p.HERO_INK}; }}
div[class*="st-key-hero"] [data-testid="stSelectbox"] [role="group"],
div[class*="st-key-hero"] [data-baseweb="select"] > div {{ background: {p.HERO_CHIP} !important; border: none !important;
    border-radius: 999px !important; min-height: 2.8rem; padding-left: 0.6rem; box-shadow: none !important; }}
div[class*="st-key-hero"] [data-testid="stSelectbox"] input {{ color: {p.HERO_INK} !important;
    -webkit-text-fill-color: {p.HERO_INK}; font-size: 1.05rem; background: transparent !important; }}
div[class*="st-key-hero"] [data-testid="stSelectbox"] button, div[class*="st-key-hero"] [data-testid="stSelectbox"] svg {{
    color: {p.HERO_INK} !important; fill: {p.HERO_INK}; background: transparent !important; }}
div[class*="st-key-hero"] [data-testid="stSelectbox"] {{ max-width: 15rem; }}
.hero-eyebrow, .hero-big, .hero-sub {{ margin: 0; }}
.hero-eyebrow {{ font-size: 0.95rem; color: {p.HERO_MUTED}; margin: 0; }}
.hero-big {{ font-size: 3.1rem !important; font-weight: 400; line-height: 1.05; letter-spacing: -0.02em;
    color: {p.HERO_INK}; text-align: right; font-variant-numeric: tabular-nums; margin: 0; }}
.hero-big.left {{ text-align: left; }}
.hero-sub {{ font-size: 0.95rem; color: {p.HERO_MUTED}; text-align: right; margin-top: 0.15rem; }}
.hero-sub.left {{ text-align: left; }}
.hero-meta {{ display: flex; justify-content: space-between; gap: 1rem; flex-wrap: wrap;
    font-size: 0.92rem; color: {p.HERO_MUTED}; margin: 0.9rem 0 0.4rem 0; }}
.hero-meta b {{ color: {p.HERO_INK}; font-weight: 500; }}
.bars {{ position: relative; display: flex; align-items: flex-end; gap: 6px; height: 150px;
    border-top: 1px solid rgba(255,255,255,0.08); padding-top: 26px; }}
.bars .bar {{ flex: 1 1 0; min-width: 3px; background: {p.HERO_BAR}; border-radius: 2px; position: relative; }}
.bars .bar.hl {{ background: {p.ACCENT}; }}
.bars .tag {{ position: absolute; top: -30px; left: 50%; transform: translateX(-50%); white-space: nowrap;
    background: {p.ACCENT}; color: #fff; font-size: 0.85rem; padding: 0.12rem 0.55rem; border-radius: 8px; }}
.bars .tag.right {{ left: auto; right: 0; transform: none; }}
.bars .tag.left {{ left: 0; transform: none; }}
.bars .mid {{ position: absolute; left: 0; right: 0; bottom: calc(50% - 13px); border-top: 1px dashed {p.HERO_MUTED}; opacity: 0.6; }}
.bars .mid span {{ position: absolute; right: 0; top: -1.1rem; font-size: 0.75rem; color: {p.HERO_MUTED}; }}
.bar-axis {{ display: flex; justify-content: space-between; font-size: 0.85rem; color: {p.HERO_MUTED}; margin-top: 0.5rem; }}

/* sheets: containers with key starting "sheet" */
div[class*="st-key-sheet"] {{ background: {p.SURFACE}; border-radius: 16px; padding: 1.25rem 1.5rem 0.8rem 1.5rem;
    margin-top: 0.9rem; border: 1px solid {p.RULE}; }}
.sheet-head {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 0.15rem 1rem;
    margin-bottom: 0.4rem; }}
.sheet-title {{ font-size: 1.2rem; font-weight: 600; color: {p.INK}; letter-spacing: -0.005em; }}
.sheet-aside {{ font-size: 0.88rem; color: {p.INK_MUTED}; }}
.row {{ display: grid; grid-template-columns: minmax(0, 1fr) minmax(110px, 220px) auto; align-items: center;
    gap: 0.25rem 1.4rem; padding: 0.62rem 0; border-bottom: 1px solid {p.RULE}; }}
.row:last-child {{ border-bottom: none; }}
.row > .row-extra {{ grid-column: 1 / -1; }}
.row-main {{ min-width: 0; }}
.row-title {{ font-size: 1.12rem; font-weight: 600; color: {p.INK}; line-height: 1.2; }}
.row-sub {{ font-size: 0.86rem; color: {p.INK_MUTED}; margin-top: 0.1rem; overflow-wrap: anywhere; }}
.row-sub .up {{ color: {p.FOREST}; }} .row-sub .down {{ color: {p.OXBLOOD}; }} .row-sub .flat {{ color: {p.SLATE}; }}
.row-sub .warn {{ color: {p.OCHRE}; }}
.chip {{ display: inline-block; background: {p.SLATE_BG}; color: {p.INK}; border-radius: 8px; font-weight: 500;
    padding: 0.28rem 0.7rem; font-size: 0.92rem; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.chip.up {{ background: {p.FOREST_BG}; color: {p.FOREST}; }}
.chip.down {{ background: {p.OXBLOOD_BG}; color: {p.OXBLOOD}; }}
.chip.warn {{ background: {p.OCHRE_BG}; color: {p.OCHRE}; }}
.row-bar {{ display: flex; align-items: center; gap: 0.7rem; }}
.track {{ flex: 1; height: 5px; background: {p.TRACK}; border-radius: 999px; overflow: hidden; }}
.fill {{ height: 100%; border-radius: 999px; }}
.row-pct {{ width: 2.8rem; text-align: right; font-size: 0.9rem; color: {p.INK_MUTED}; font-variant-numeric: tabular-nums; }}
.checks {{ display: flex; gap: 0.5rem; flex-wrap: wrap; margin-top: 0.6rem; }}
.check {{ font-size: 0.85rem; padding: 0.15rem 0.55rem; border-radius: 999px; background: {p.SLATE_BG}; color: {p.INK_MUTED}; }}
.check.ok {{ background: {p.FOREST_BG}; color: {p.FOREST}; }}
.check.no {{ background: {p.OXBLOOD_BG}; color: {p.OXBLOOD}; }}
.prose {{ font-size: 1.0rem; color: {p.INK}; line-height: 1.6; }}
.muted {{ color: {p.INK_MUTED}; font-size: 0.9rem; }}
.pill {{ display: inline-block; font-size: 0.8rem; padding: 0.12rem 0.55rem; border-radius: 999px; }}
.pill-up {{ background: {p.FOREST_BG}; color: {p.FOREST}; }}
.pill-down {{ background: {p.OXBLOOD_BG}; color: {p.OXBLOOD}; }}
.pill-flat {{ background: {p.SLATE_BG}; color: {p.SLATE}; }}
.pill-warn {{ background: {p.OCHRE_BG}; color: {p.OCHRE}; }}
.pill-navy {{ background: {p.NAVY}; color: {p.PAPER}; }}
.acards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 0.8rem; margin: 0.4rem 0 0.8rem 0; }}
.acard {{ background: {p.SURFACE}; border: 1px solid {p.RULE}; border-radius: 14px; padding: 1rem 1.15rem; }}
.acard .tk {{ font-size: 1.05rem; color: {p.INK_MUTED}; }}
.acard .act {{ font-size: 2.3rem; font-weight: 600; letter-spacing: 0.02em; line-height: 1.1; margin: 0.15rem 0; }}
.acard .act small {{ font-size: 1.0rem; font-weight: 400; color: {p.INK_MUTED}; margin-left: 0.4rem; }}
.acard .why {{ font-size: 0.92rem; color: {p.INK}; }}
.acard .meta {{ font-size: 0.82rem; color: {p.INK_MUTED}; margin-top: 0.35rem; }}
.acard.BUY {{ border-left: 6px solid {p.FOREST}; }} .acard.BUY .act {{ color: {p.FOREST}; }}
.acard.SELL {{ border-left: 6px solid {p.OXBLOOD}; }} .acard.SELL .act {{ color: {p.OXBLOOD}; }}
.acard.HOLD {{ border-left: 6px solid {p.NAVY}; }} .acard.HOLD .act {{ color: {p.NAVY}; }}
.acard.WAIT {{ border-left: 6px solid {p.OCHRE}; }} .acard.WAIT .act {{ color: {p.OCHRE}; }}
.acard.ERR {{ border-left: 6px solid {p.SLATE}; }} .acard.ERR .act {{ color: {p.SLATE}; font-size: 1.4rem; }}
.chip.BUY {{ background: {p.FOREST_BG}; color: {p.FOREST}; }} .chip.SELL {{ background: {p.OXBLOOD_BG}; color: {p.OXBLOOD}; }}
.chip.HOLD, .chip.hold {{ background: {p.SLATE_BG}; color: {p.NAVY}; }} .chip.WAIT {{ background: {p.OCHRE_BG}; color: {p.OCHRE}; }}
.pcards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 0.8rem; margin: 0.4rem 0 0.8rem 0; }}
.pcard {{ border: 1px solid {p.RULE}; border-radius: 14px; padding: 0.95rem 1.1rem; background: {p.SURFACE}; }}
.pcard.BUY {{ border-top: 5px solid {p.FOREST}; }} .pcard.WAIT {{ border-top: 5px solid {p.RULE}; opacity: 0.85; }}
.pcard.HOLD {{ border-top: 5px solid {p.NAVY}; }}
.pcard .ph {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.55rem; }}
.pcard .tk {{ font-size: 1.3rem; font-weight: 600; color: {p.INK}; }}
.pgrid {{ display: grid; grid-template-columns: auto 1fr auto; gap: 0.28rem 0.8rem; align-items: baseline; }}
.pgrid .k {{ font-size: 0.84rem; color: {p.INK_MUTED}; }}
.pgrid .v {{ font-size: 1.0rem; color: {p.INK}; white-space: nowrap; font-variant-numeric: tabular-nums; }}
.pgrid .n {{ font-size: 0.82rem; color: {p.INK_MUTED}; text-align: right; font-variant-numeric: tabular-nums; }}
.ladder {{ position: relative; height: 8px; border-radius: 999px; background: {p.TRACK}; margin: 0.2rem 0 0.75rem 0; }}
.ladder .seg {{ position: absolute; top: 0; bottom: 0; }}
.ladder .seg.loss {{ background: {p.OXBLOOD_BG}; border-radius: 999px 0 0 999px; }}
.ladder .seg.gain {{ background: {p.FOREST_BG}; }}
.ladder .seg.goal {{ background: {p.FOREST}; border-radius: 0 999px 999px 0; }}
.ladder .tick {{ position: absolute; top: -4px; bottom: -4px; width: 2px; background: {p.INK}; }}
.pcard .flags {{ margin-top: 0.55rem; }}
.pcard .pfoot {{ font-size: 0.82rem; color: {p.INK_MUTED}; margin-top: 0.5rem; }}
.stats {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 0.6rem; margin: 0.3rem 0 0.6rem 0; }}
.stat {{ border: 1px solid {p.RULE}; border-radius: 12px; padding: 0.7rem 0.9rem; }}
.stat .k {{ font-size: 0.82rem; color: {p.INK_MUTED}; }}
.stat .v {{ font-size: 1.45rem; color: {p.INK}; font-variant-numeric: tabular-nums; line-height: 1.25; }}
.stat .n {{ font-size: 0.8rem; color: {p.INK_MUTED}; }}
.stat .v.up {{ color: {p.FOREST}; }} .stat .v.down {{ color: {p.OXBLOOD}; }}
.dbars {{ display: flex; align-items: stretch; gap: 6px; height: 170px; position: relative; margin-top: 0.8rem; }}
.dbars .col {{ flex: 1 1 0; min-width: 14px; display: flex; flex-direction: column; position: relative; }}
.dbars .half {{ flex: 1 1 0; display: flex; }}
.dbars .half.top {{ align-items: flex-end; }} .dbars .half.bot {{ align-items: flex-start; }}
.dbars .b {{ width: 100%; border-radius: 3px; }}
.dbars .b.up {{ background: {p.FOREST}; }} .dbars .b.down {{ background: {p.OXBLOOD}; }}
.dbars .val {{ position: absolute; left: 50%; transform: translateX(-50%); font-size: 0.72rem; color: {p.HERO_INK};
    white-space: nowrap; }}
.dbars .mid {{ position: absolute; left: 0; right: 0; top: 50%; border-top: 1px dashed {p.HERO_MUTED}; opacity: 0.7; }}
.dlabels {{ display: flex; gap: 6px; margin-top: 0.35rem; }}
.dlabels span {{ flex: 1 1 0; min-width: 14px; text-align: center; font-size: 0.78rem; color: {p.HERO_INK};
    overflow: hidden; text-overflow: clip; white-space: nowrap; }}
.dhint {{ font-size: 0.82rem; color: {p.HERO_MUTED}; margin-top: 0.4rem; }}
/* decision board: the one bold element. Four action columns, a count and the stocks in each */
.board {{ display: grid; grid-template-columns: repeat(var(--cols, 4), minmax(0, 1fr)); gap: 0.7rem; margin: 0.9rem 0 0.3rem 0; }}
.bcol {{ border-top: 3px solid {p.HERO_BAR}; padding: 0.55rem 0.1rem 0.2rem 0; min-width: 0; }}
.bcol .bh {{ display: flex; align-items: baseline; gap: 0.5rem; }}
.bcol .bn {{ font-size: 2.6rem; font-weight: 600; line-height: 1; color: {p.HERO_INK}; letter-spacing: -0.02em; }}
.bcol .bl {{ font-size: 1.05rem; color: {p.HERO_INK}; font-weight: 500; }}
.bcol .bd {{ font-size: 0.8rem; color: {p.HERO_MUTED}; margin-top: 0.2rem; min-height: 1.1rem; }}
.bcol .bt {{ display: flex; flex-wrap: wrap; gap: 0.3rem; margin-top: 0.55rem; }}
.bcol .bt span {{ font-size: 0.82rem; padding: 0.1rem 0.45rem; border-radius: 6px; background: {p.HERO_CHIP};
    color: {p.HERO_INK}; letter-spacing: 0.02em; }}
.bcol.k-up {{ border-top-color: #2FB386; }} .bcol.k-hold {{ border-top-color: #7FA6D3; }}
.bcol.k-warn {{ border-top-color: #C9A34A; }} .bcol.k-down {{ border-top-color: #E0675C; }}
.bcol.k-flat {{ border-top-color: {p.HERO_BAR}; }}
.bcol.k-up .bn {{ color: #4FD3A6; }} .bcol.k-down .bn {{ color: #FF8A7E; }}
.bcol .bl .ar {{ font-weight: 600; margin-right: 0.2rem; }}
.bcol.zero .bn {{ color: {p.HERO_MUTED}; }}
.hero-top {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 0.3rem 1rem; }}
.hero-title {{ font-size: 1.35rem; font-weight: 600; color: {p.HERO_INK}; }}
.hero-note {{ font-size: 0.86rem; color: {p.HERO_MUTED}; line-height: 1.55; padding-bottom: 0.25rem; }}
.prog {{ display: grid; grid-template-columns: minmax(6rem, 10rem) 1fr 3.6rem; gap: 0.35rem 0.9rem; align-items: center;
    margin: 0.9rem 0 0.4rem 0; }}
.prog .pn {{ font-size: 0.92rem; color: {p.HERO_INK}; }}
.prog .pt {{ height: 6px; border-radius: 999px; background: {p.HERO_CHIP}; overflow: hidden; }}
.prog .pf {{ height: 100%; background: {p.HERO_MUTED}; border-radius: 999px; }}
.prog .pf.done {{ background: {"#4FD3A6" if p.name == "light" else p.FOREST}; }}
.prog .pv {{ font-size: 0.88rem; color: {p.HERO_MUTED}; text-align: right; }}
.group-head {{ display: flex; align-items: baseline; gap: 0.6rem; margin: 0.9rem 0 0.1rem 0; padding-bottom: 0.3rem;
    border-bottom: 2px solid {p.RULE}; }}
.group-head .gl {{ font-size: 1.0rem; font-weight: 600; }}
.group-head .gn {{ font-size: 0.88rem; color: {p.INK_MUTED}; }}
.group-head .gd {{ font-size: 0.84rem; color: {p.INK_MUTED}; margin-left: auto; }}
.group-head.k-up .gl {{ color: {p.FOREST}; }} .group-head.k-hold .gl {{ color: {p.NAVY}; }}
.group-head.k-warn .gl {{ color: {p.OCHRE}; }} .group-head.k-down .gl {{ color: {p.OXBLOOD}; }}
.group-head.k-up {{ border-color: {p.FOREST}; }} .group-head.k-hold {{ border-color: {p.NAVY}; }}
.group-head.k-warn {{ border-color: {p.OCHRE}; }} .group-head.k-down {{ border-color: {p.OXBLOOD}; }}
.chip.flat {{ background: {p.SLATE_BG}; color: {p.INK_MUTED}; }}
/* inside the dark hero: readable segmented control and trust pills */
div[class*="st-key-hero"] [data-testid="stButtonGroup"] button {{ background: transparent !important;
    border-color: {p.HERO_BAR} !important; }}
div[class*="st-key-hero"] [data-testid="stButtonGroup"] button p {{ color: {p.HERO_MUTED} !important; }}
div[class*="st-key-hero"] [data-testid="stButtonGroup"] button[aria-checked="true"] {{ background: {p.HERO_INK} !important; }}
div[class*="st-key-hero"] [data-testid="stButtonGroup"] button[aria-checked="true"] p {{ color: {p.HERO_BG} !important; }}
div[class*="st-key-hero"] .pill {{ background: transparent; border: 1px solid currentColor; }}
div[class*="st-key-hero"] .pill-up {{ color: #6FD3AE !important; }}
div[class*="st-key-hero"] .pill-down {{ color: #F0958C !important; }}
div[class*="st-key-hero"] .pill-warn {{ color: #E6C35C !important; }}
.srcviews {{ display: flex; flex-direction: column; gap: 0.5rem; }}
.srcview {{ display: flex; align-items: center; gap: 0.5rem; padding: 0.5rem 0; border-bottom: 1px solid {p.RULE}; }}
.srcview .sn {{ font-weight: 600; white-space: nowrap; }}
.srcview .sp {{ flex: 1; }}
.srcline {{ display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; margin: 0 0 0.2rem 0; }}
.srcline .sn {{ font-size: 1.05rem; font-weight: 600; color: {p.HERO_INK}; }}
.srcline .sx {{ font-size: 0.86rem; color: {p.HERO_MUTED}; }}
.fresh {{ display: inline-flex; align-items: center; gap: 0.35rem; font-size: 0.86rem; color: {p.INK_MUTED}; }}
.fresh .dot {{ width: 8px; height: 8px; border-radius: 50%; display: inline-block; }}
.fresh .dot.ok {{ background: {p.FOREST}; }} .fresh .dot.late {{ background: {p.OCHRE}; }}
.fresh .dot.old {{ background: {p.OXBLOOD}; }}
.lede {{ font-size: 1.02rem; color: {p.INK}; margin: 0.1rem 0 0.3rem 0; }}
.lede b {{ font-weight: 600; }}
details.stats {{ margin-top: 0.25rem; }}
details.stats summary {{ cursor: pointer; font-size: 0.86rem; color: {p.NAVY}; list-style: none; }}
details.stats summary::before {{ content: "▸ "; }}
details.stats[open] summary::before {{ content: "▾ "; }}
details.stats .row-sub {{ margin: 0.3rem 0; }}
.welcome {{ border: 1px solid {p.RULE}; border-left: 4px solid {p.NAVY}; border-radius: 12px; padding: 0.8rem 1rem;
    background: {p.SURFACE}; margin: 0.4rem 0 0.8rem 0; }}
.welcome p {{ margin: 0.2rem 0; font-size: 0.95rem; }}
details.welcome {{ padding: 0.5rem 1rem; }}
details.welcome summary {{ cursor: pointer; font-size: 0.92rem; color: {p.INK_MUTED}; min-height: 2rem;
    display: flex; align-items: center; list-style: none; }}
details.welcome summary::before {{ content: "ⓘ"; margin-right: 0.5rem; color: {p.NAVY}; }}
details.welcome[open] summary {{ color: {p.INK}; margin-bottom: 0.3rem; }}
.empty {{ border: 1px dashed {p.SLATE}; background: {p.SURFACE}; border-radius: 16px; padding: 1.5rem; text-align: left; color: {p.INK_MUTED}; }}
.empty b {{ display: block; color: {p.INK}; font-weight: 600; margin-bottom: 0.25rem; }}
.bcol.k-flat .bn {{ color: {p.HERO_MUTED}; }}
.hero-big.long {{ font-size: 2.1rem !important; line-height: 1.2; }}
.alert {{ border-radius: 12px; padding: 0.6rem 0.9rem; margin: 0.4rem 0; font-size: 0.95rem; border: 1px solid {p.RULE}; }}
.alert.up {{ background: {p.FOREST_BG}; color: {p.FOREST}; }} .alert.down {{ background: {p.OXBLOOD_BG}; color: {p.OXBLOOD}; }}
abbr.term {{ text-decoration: underline dotted {p.INK_MUTED}; text-underline-offset: 3px; cursor: help; }}
.tblwrap {{ overflow: auto; border: 1px solid {p.RULE}; border-radius: 12px; background: {p.SURFACE}; }}
.tbl {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; font-variant-numeric: tabular-nums; }}
.tbl th {{ position: sticky; top: 0; background: {p.PAPER_ALT}; color: {p.INK_MUTED}; font-weight: 500;
    text-align: left; padding: 0.55rem 0.75rem; white-space: nowrap; border-bottom: 1px solid {p.RULE}; }}
.tbl td {{ padding: 0.55rem 0.75rem; border-bottom: 1px solid {p.RULE}; color: {p.INK}; white-space: nowrap; }}
.tbl tr:last-child td {{ border-bottom: none; }}
.tbl tbody tr:hover td {{ background: {p.PAPER_ALT}; }}
.tbl .n {{ text-align: right; }}
.tbl td.up {{ color: {p.FOREST}; }} .tbl td.down {{ color: {p.OXBLOOD}; }}
.tbl td:first-child {{ font-weight: 600; }}
.tbl a {{ color: {p.NAVY}; }}
/* screener rows: our own HTML rows (themed in light and dark), each covered by an invisible full-row button */
.srow {{ display: grid; grid-template-columns: minmax(0,1.1fr) minmax(0,1.35fr) minmax(0,1fr) minmax(0,0.95fr) 88px; align-items: center; gap: 0.75rem; box-sizing: border-box;
    padding: 0.45rem 0.75rem; border-radius: 10px; min-height: 52px; font-variant-numeric: tabular-nums; }}
.srow.plan {{ grid-template-columns: minmax(0,0.85fr) minmax(0,1.6fr) 3em minmax(0,1.15fr) minmax(0,0.85fr) 64px; }}
.srow.plan .bar {{ display: none; }}
.srow.plan .spark {{ width: 64px; }}
.srow.head {{ min-height: 0; padding-top: 0; padding-bottom: 0.35rem; font-size: 0.82rem; color: {p.INK_MUTED};
    border-bottom: 1px solid {p.RULE}; border-radius: 0; }}
.srow .nm b {{ display: block; font-weight: 600; letter-spacing: 0.01em; }}
.srow small {{ display: block; font-size: 0.78rem; color: {p.INK_MUTED}; line-height: 1.5; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.srow .num {{ text-align: right; }}
.srow .num b {{ display: block; font-weight: 500; }}
.srow .chg {{ font-size: 0.8rem; color: {p.INK_MUTED}; }}
.srow .chg.up {{ color: {p.FOREST}; }} .srow .chg.down {{ color: {p.OXBLOOD}; }}
.srow .pb {{ display: flex; align-items: center; gap: 0.45rem; }}
.srow .bar {{ flex: 1; height: 6px; border-radius: 3px; background: {p.TRACK}; overflow: hidden; max-width: 70px; }}
.srow .bar i {{ display: block; height: 100%; background: {p.NAVY}; border-radius: 3px; }}
.srow .pv {{ font-size: 0.88rem; min-width: 2.4em; text-align: right; }}
.srow .tgt {{ font-size: 0.88rem; white-space: nowrap; }}
.srow .head span, .srow.head span {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.srow .chip {{ white-space: nowrap; max-width: 100%; overflow: hidden; text-overflow: ellipsis; vertical-align: middle; }}
.spark polyline {{ stroke: {p.SLATE}; }} .spark.up polyline {{ stroke: {p.FOREST}; }}
.spark.down polyline {{ stroke: {p.OXBLOOD}; }}
div[class*="st-key-srow_"] {{ position: relative; gap: 0 !important; border-bottom: 1px solid {p.RULE}; }}
div[class*="st-key-scr_rows"], div[class*="st-key-scr_rows"] > div {{ gap: 0 !important; }}
div[class*="st-key-srow_"]:hover .srow {{ background: {p.PAPER_ALT}; }}
div[class*="st-key-srow_"] .srow.sel {{ background: {p.SLATE_BG}; box-shadow: inset 3px 0 0 {p.NAVY}; }}
div[class*="st-key-srow_"] [data-testid="stElementContainer"]:has([data-testid="stButton"]) {{
    position: absolute !important; inset: 0; width: 100% !important; height: 100% !important; z-index: 2; margin: 0; }}
div[class*="st-key-srow_"] [data-testid="stButton"], div[class*="st-key-srow_"] [data-testid="stButton"] > div {{
    width: 100% !important; height: 100% !important; }}
div[class*="st-key-srow_"] [data-testid="stButton"] button {{ width: 100%; height: 100%; opacity: 0; cursor: pointer;
    border: none; }}
div[class*="st-key-srow_"] [data-testid="stMarkdown"], div[class*="st-key-srow_"] [data-testid="stMarkdownContainer"] {{
    margin: 0 !important; }}
div[class*="st-key-srow_"]:has(button:focus-visible) .srow {{ outline: 2px solid {p.NAVY}; outline-offset: -2px; }}
div[class*="st-key-scr_rows"] {{ padding-right: 0.25rem; }}
@media (max-width: 640px) {{
  .srow, .srow.plan {{ grid-template-columns: minmax(0,1fr) minmax(0,1.45fr) 3em minmax(0,0.95fr); gap: 0.5rem; padding: 0.5rem 0.4rem; }}
  .srow .hide-s {{ display: none; }} .srow .bar {{ display: none; }}
  .hero-big {{ font-size: 2.3rem !important; }} .row-title {{ font-size: 1.1rem; }}
  .row {{ grid-template-columns: minmax(0, 1fr) auto; }}
  .row > .row-bar {{ grid-column: 1 / -1; order: 3; }}
  div[class*="st-key-hero"], div[class*="st-key-sheet"] {{ padding: 1.0rem 1.0rem 0.7rem 1.0rem; border-radius: 14px; }}
  .board {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .block-container {{ padding-top: 3rem; padding-left: 0.8rem; padding-right: 0.8rem; }}
}}
</style>
"""


def _base_override(p: Palette) -> str:
    """Repaint Streamlit's own widgets when the toggle differs from the viewer's base theme."""
    return f"""
<style>
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stBottom"] > div {{
    background-color: {p.PAPER} !important; color: {p.INK}; }}
section[data-testid="stSidebar"], section[data-testid="stSidebar"] > div {{ background-color: {p.PAPER_ALT} !important; }}
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label, section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] span, [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li,
[data-testid="stMarkdownContainer"] strong, [data-testid="stHeading"] *, [data-testid="stExpander"] summary *,
[data-baseweb="tab"] p, [data-testid="stCheckbox"] p, [data-testid="stRadio"] p,
[data-testid="stSidebarNavLink"] span {{ color: {p.INK}; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color: {p.INK_MUTED} !important; }}
[data-testid="stAlertContainer"] {{ background-color: {p.SURFACE} !important; border: 1px solid {p.INK_MUTED}33; }}
[data-testid="stAlertContainer"] p, [data-testid="stAlertContainer"] div {{ color: {p.INK} !important; }}
[data-baseweb="input"], [data-baseweb="input"] > div, [data-baseweb="base-input"], [data-testid="stTextInputRootElement"],
[data-baseweb="select"] > div, [data-baseweb="textarea"],
[data-testid="stNumberInputContainer"], [data-testid="stSelectbox"] [role="group"],
[data-testid="stMultiSelect"] [role="group"], [data-testid="stDateInputField"], [data-testid="stTimeInput"] [role="group"] {{
    background-color: {p.PAPER_ALT} !important; border-color: {p.RULE} !important; }}
input, textarea, [data-baseweb="select"] span, [data-testid="stDateInputField"] span,
[data-testid="stDateInputField"] svg {{ color: {p.INK} !important; -webkit-text-fill-color: {p.INK}; }}
[data-testid^="stBaseButton-secondary"], [data-testid="stButtonGroup"] button, [data-testid="stNumberInput"] button {{
    background-color: {p.SURFACE} !important; color: {p.INK} !important; border-color: {p.RULE} !important; }}
[data-testid^="stBaseButton-secondary"] p, [data-testid="stButtonGroup"] button p {{ color: {p.INK} !important; }}
[data-testid="stButtonGroup"] button[kind$="Active"] {{ background-color: {p.SLATE_BG} !important; }}
[data-testid^="stBaseButton"]:disabled {{ background-color: {p.SLATE_BG} !important; color: {p.INK_MUTED} !important;
    border: 1px solid {p.RULE} !important; }}
[data-testid^="stBaseButton"]:disabled p {{ color: {p.INK_MUTED} !important; }}
[data-testid="stExpander"] details, [data-testid="stExpander"] summary {{ background-color: transparent !important; }}
[data-testid="stExpander"] summary:hover {{ background-color: {p.SLATE_BG} !important; }}
[data-testid="stCode"] pre, [data-testid="stCode"] code {{ background-color: {p.PAPER_ALT} !important; color: {p.INK}; }}
[data-baseweb="popover"] ul, [data-baseweb="popover"] li, [data-baseweb="menu"] {{
    background-color: {p.SURFACE} !important; color: {p.INK} !important; }}
/* floating layers live outside the page (popover body, select menus, calendar, tooltips): repaint them too */
[data-testid="stPopoverBody"], [data-testid$="VirtualDropdown"], [data-baseweb="calendar"],
[data-baseweb="calendar"] > div, [data-baseweb="datepicker"], [data-testid="stTooltipContent"],
[data-baseweb="tooltip"] > div {{ background-color: {p.SURFACE} !important; color: {p.INK} !important;
    border-color: {p.RULE} !important; }}
[data-testid="stPopoverBody"] {{ border: 1px solid {p.RULE} !important; }}
[role="option"], [role="option"] *, [data-baseweb="calendar"] *, [data-testid="stTooltipContent"] * {{ color: {p.INK} !important; }}
[role="option"]:hover, [role="option"][aria-selected="true"] {{ background-color: {p.SLATE_BG} !important; }}
[data-baseweb="calendar"] [aria-selected="true"] div, [data-baseweb="calendar"] [aria-selected="true"] {{
    background-color: {p.NAVY} !important; color: {p.PAPER} !important; }}
[data-testid="stPopoverButton"] {{ background-color: {p.SURFACE} !important; color: {p.INK} !important;
    border-color: {p.RULE} !important; }}
[data-testid="stPopoverButton"] * {{ color: {p.INK} !important; }}
[data-testid="stTable"] table, [data-testid="stTable"] th, [data-testid="stTable"] td {{
    background-color: {p.SURFACE} !important; color: {p.INK} !important; border-color: {p.RULE} !important; }}
[data-testid="stSidebarNavLink"]:hover, [data-testid="stSidebarNavLink"][aria-current="page"] {{
    background-color: {p.SLATE_BG} !important; }}
/* switches and radio dots keep the other theme's colours otherwise (light knob on a light page) */
[data-testid="stCheckbox"] label > span + div {{ background-color: {p.RULE} !important; }}
[data-testid="stCheckbox"] label:has(input:checked) > span + div {{ background-color: {p.NAVY} !important; }}
[data-testid="stCheckbox"] label > span + div > div {{ background-color: {p.SURFACE} !important;
    box-shadow: 0 0 0 1px {p.INK_MUTED}55 !important; }}
[data-testid="stRadioOption"] > span + div > div:not([data-testid]) {{ background-color: {p.SURFACE} !important;
    border: 1px solid {p.INK_MUTED} !important; }}
[data-testid="stRadioOption"][data-selected="true"] > span + div > div:not([data-testid]) {{ background-color: {p.NAVY} !important;
    border-color: {p.NAVY} !important; }}
[data-testid="stRadioOption"] > span + div > div:not([data-testid]) > div {{ background-color: {p.SURFACE} !important; }}
</style>
"""


TOPBAR_CSS = """
<style>
.st-key-theme_sync { display: none !important; }
.st-key-topbar { position: fixed; top: 0.5rem; right: 1.2rem; z-index: 999991;
    width: auto !important; gap: 0.9rem; align-items: center; padding: 0.15rem 0.9rem; border-radius: 999px; }
.st-key-topbar [data-testid="stWidgetLabel"] p, .st-key-topbar label p { font-size: 0.92rem; }
.st-key-topbar [data-testid="stMarkdownContainer"] p { margin: 0; }
.st-key-topbar .fresh { white-space: nowrap; }
.st-key-topbar [data-testid="stMarkdown"], .st-key-topbar [data-testid="stMarkdownContainer"] { margin: 0 !important; display: flex; align-items: center; }
/* bigger hit areas: the whole label is clickable, so give it a 44px box */
.st-key-topbar [role="radiogroup"] label, .st-key-topbar [data-testid="stCheckbox"] label {
    min-height: 44px; align-items: center; padding: 0 0.35rem; cursor: pointer; }
.st-key-topbar [role="radiogroup"] { gap: 0.2rem; }
.st-key-topbar [data-testid="stRadio"] [data-testid="stWidgetLabel"] { display: none; }
.st-key-topbar [data-testid="stElementContainer"] { display: flex; align-items: center; min-height: 44px; }
.st-key-topbar [role="radiogroup"] label, .st-key-topbar [data-testid="stCheckbox"] label { display: flex; margin: 0; }
.st-key-topbar [data-testid="stCheckbox"], .st-key-topbar [data-testid="stRadio"] { display: flex; align-items: center; }
@media (max-width: 640px) {
  .st-key-topbar { right: 0.8rem; top: 3.4rem; gap: 0.5rem; }
  .st-key-topbar .fresh .ft { display: none; }
}
</style>
"""


NUM = (".hero-big, .bcol .bn, .stat .v, .pgrid .v, .tbl td.n, .row-pct, "
       ".chip, .sheet-aside, .fresh, .prog .pv")


def _desk_css(p: Palette) -> str:
    """The "trading desk" layer: flat hairline panels, mono figures, amber focus rule on the hero."""
    return f"""
<style>
section[data-testid="stSidebar"] {{ background: {p.PAPER_ALT} !important; border-right: 1px solid {p.RULE} !important; }}
[data-testid="stSidebarNavLink"][aria-current="page"] {{ background: transparent !important; box-shadow: inset 2px 0 0 {p.ACCENT}; }}
{NUM} {{ font-family: {MONO} !important; font-variant-numeric: tabular-nums; letter-spacing: -0.01em; }}
.hero-big {{ font-weight: 500 !important; font-size: 3.4rem !important; }}
.bcol .bn {{ font-weight: 500; font-family: {MONO}; }}
/* panels: flat, hairline, square-ish; the hero is the same surface with an amber rule on top */
div[class*="st-key-hero"] {{ border-radius: 4px; border: 1px solid {p.RULE if p.name == "dark" else p.HERO_BAR};
    box-shadow: inset 0 2px 0 {p.ACCENT}; }}
div[class*="st-key-sheet"] {{ border-radius: 4px; border: 1px solid {p.RULE}; padding: 1rem 1.2rem 0.6rem 1.2rem; margin-top: 0.7rem; }}
.sheet-head {{ border-bottom: 1px solid {p.RULE}; padding-bottom: 0.5rem; margin-bottom: 0.6rem; }}
.sheet-title {{ font-size: 1.0rem; font-weight: 600; }}
.pcards {{ grid-template-columns: repeat(auto-fill, minmax(min(100%, 380px), 1fr)); gap: 0; border-top: 1px solid {p.RULE};
    border-left: 1px solid {p.RULE}; }}
.pcard {{ border-radius: 0; border: none; border-right: 1px solid {p.RULE}; border-bottom: 1px solid {p.RULE};
    background: transparent; }}
.pcard.BUY {{ border-top: none; box-shadow: inset 2px 0 0 {p.FOREST}; }}
.pcard.HOLD {{ border-top: none; box-shadow: inset 2px 0 0 {p.NAVY}; }}
.pcard.WAIT {{ border-top: none; }}
.pcard .tk {{ font-family: {MONO}; font-size: 1.1rem; }}
.pgrid .n {{ white-space: nowrap; }}
.chip {{ border-radius: 3px; }}
.bcol {{ border-top-width: 2px; }}
.bcol .bt span {{ border-radius: 2px; font-family: {MONO}; font-size: 0.78rem; }}
.stat {{ border-radius: 3px; }}
.srow {{ min-height: 52px !important; }}
.srow .nm b, .srow .nm strong {{ font-family: {MONO}; }}
.row-pct {{ width: auto; min-width: 3.4rem; white-space: nowrap; }}
.welcome {{ border-radius: 3px; border-left: 2px solid {p.ACCENT}; }}
details.pfoot {{ font-size: 0.82rem; color: {p.INK_MUTED}; margin-top: 0.5rem; }}
details.pfoot summary {{ cursor: pointer; list-style: none; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
details.pfoot summary::-webkit-details-marker {{ display: none; }}
details.pfoot summary::before {{ content: "▸ "; color: {p.ACCENT}; }}
details.pfoot[open] summary {{ white-space: normal; }}
details.pfoot[open] summary::before {{ content: "▾ "; }}
.todo {{ display: flex; gap: 0.7rem; align-items: baseline; margin: 0.7rem 0 0.1rem 0; padding: 0.55rem 0.8rem;
    border-left: 2px solid {p.ACCENT}; background: {p.HERO_CHIP}; color: {p.HERO_INK}; font-size: 0.98rem; line-height: 1.5; }}
.todo .tl {{ font-family: {MONO}; font-size: 0.78rem; color: {p.ACCENT}; white-space: nowrap; }}
.decide {{ border: 1px solid {p.RULE}; border-radius: 3px; padding: 0.7rem 0.9rem 0.4rem 0.9rem; margin: 0.7rem 0 0.6rem 0; }}
.decide .dh {{ display: flex; justify-content: space-between; font-weight: 600; margin-bottom: 0.35rem; }}
.decide .dn {{ font-family: {MONO}; color: {p.ACCENT}; }}
.checklist {{ list-style: none; padding: 0 !important; margin: 0 !important; }}
.checklist li {{ margin: 0 !important; }}
.checklist li {{ display: flex; gap: 0.55rem; padding: 0.28rem 0; font-size: 0.92rem; border-top: 1px solid {p.RULE}; }}
.checklist .ck {{ width: 1.1rem; font-weight: 600; text-align: center; }}
.checklist li.ok .ck {{ color: {p.FOREST}; }} .checklist li.no .ck {{ color: {p.OXBLOOD}; }}
.checklist li.na {{ color: {p.INK_MUTED}; }}

.stats.money {{ grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.4rem; }}
.stats.money .stat {{ padding: 0.5rem 0.6rem; }}
.stats.money .v {{ font-size: 1.15rem; }}
.pgrid .k {{ white-space: nowrap; }}
dl.gloss {{ margin: 0; font-size: 0.86rem; }}
dl.gloss dt {{ font-weight: 600; margin-top: 0.55rem; }}
dl.gloss dd {{ margin: 0.1rem 0 0 0; color: {p.INK_MUTED}; line-height: 1.45; }}
</style>
"""


def inject() -> None:
    p = pal()
    css = _css(p) + _desk_css(p) + TOPBAR_CSS
    if is_dark() != base_is_dark():
        css += _base_override(p)
    st.markdown(css, unsafe_allow_html=True)
    # Streamlit drops the page's elements (and this <style>) while it switches pages, e.g. when a council run
    # starts, so a dark choice flashed back to light. Keep a copy at the end of <body>, outside the app's tree, which page switches leave alone.
    with st.container(key="theme_sync"):
        st.html(_head_style_js(css), unsafe_allow_javascript=True)


def _head_style_js(css: str) -> str:
    body = re.sub(r"</?style>", "", css)
    payload = json.dumps(body).replace("</", "<\\/")
    return ("<script>(function(){var d=window.document,s=d.getElementById('ts-theme');"
            "if(!s){s=d.createElement('style');s.id='ts-theme';d.body.appendChild(s);}"
            f"s.textContent={payload};}})();</script>")


def esc(x) -> str:
    return html.escape(str(x))


def pill(text: str, kind: str) -> str:
    return f'<span class="pill pill-{kind}">{esc(text)}</span>'


# ---- hero pieces ---------------------------------------------------------------------------

def hero_number(eyebrow: str, value: str, sub: str = "", align: str = "right") -> None:
    cls = "" if align == "right" else " left"
    st.markdown(
        (f'<div class="hero-eyebrow" style="text-align:{align}">{esc(eyebrow)}</div>' if eyebrow else "")
        + f'<div class="hero-big{cls}">{esc(value)}</div>'
        + (f'<div class="hero-sub{cls}">{esc(sub)}</div>' if sub else ""),
        unsafe_allow_html=True,
    )


def hero_meta(left: str, right: str) -> None:
    """Both sides may contain <b>…</b>; everything else must be escaped by the caller."""
    st.markdown(f'<div class="hero-meta"><span>{left}</span><span>{right}</span></div>', unsafe_allow_html=True)


def hero_bars(values: list[float], axis: list[str], highlight: int | None = None, tag: str = "",
              scale: float | None = None, title: str = "", midline: str = "") -> None:
    """A slim bar strip like a spending chart. `axis` labels are spread evenly under it."""
    if not values:
        return
    top = scale or max(max(values), 1e-9)
    parts = []
    n = len(values)
    for i, v in enumerate(values):
        h = max(3.0, 100.0 * max(v, 0) / top)
        hl = " hl" if i == highlight else ""
        label = ""
        if i == highlight and tag:
            side = " right" if i > n * 0.8 else (" left" if i < n * 0.2 else "")
            label = f'<span class="tag{side}">{esc(tag)}</span>'
        parts.append(f'<div class="bar{hl}" style="height:{h:.1f}%">{label}</div>')
    ax = "".join(f"<span>{esc(a)}</span>" for a in axis)
    mid = f'<div class="mid"><span>{esc(midline)}</span></div>' if midline else ""
    head = f'<div class="hero-eyebrow" style="margin:0.9rem 0 0.2rem 0">{esc(title)}</div>' if title else ""
    st.markdown(f'{head}<div class="bars">{mid}{"".join(parts)}</div><div class="bar-axis">{ax}</div>',
                unsafe_allow_html=True)


def hero_diverging(probs: list[float], labels: list[str], title: str = "", hint: str = "",
                   texts: list[str] | None = None) -> None:
    """One bar per stock around a 50/50 line: up bars rise (green), down bars drop (red). `texts` replaces the
    printed value (default: the probability)."""
    if not probs:
        return
    top = max(max(abs(p - 0.5) for p in probs), 0.05)
    cols = []
    for i, p in enumerate(probs):
        h = 100.0 * abs(p - 0.5) / top
        txt = esc(texts[i]) if texts else f"{p:.2f}"
        d = "up" if p >= 0.5 else "down"
        bar = f'<div class="b {d}" style="height:{max(h, 2):.1f}%"></div>'
        val = f'<span class="val" style="{"bottom:calc(50% + " + f"{h / 2:.1f}% + 2px)" if d == "up" else "bottom:calc(50% + 2px)"}">{txt}</span>'
        top_half = f'<div class="half top">{bar if d == "up" else ""}</div>'
        bot_half = f'<div class="half bot">{bar if d == "down" else ""}</div>'
        cols.append(f'<div class="col">{top_half}{bot_half}{val}</div>')
    head = f'<div class="hero-eyebrow" style="margin:0.9rem 0 0 0">{esc(title)}</div>' if title else ""
    lab = "".join(f"<span>{esc(x)}</span>" for x in labels)
    st.markdown(f'{head}<div class="dbars"><div class="mid"></div>{"".join(cols)}</div><div class="dlabels">{lab}</div>'
                + (f'<div class="dhint">{esc(hint)}</div>' if hint else ""), unsafe_allow_html=True)


# ---- sheet pieces --------------------------------------------------------------------------

def sheet_head(title: str, aside: str = "") -> None:
    st.markdown(f'<div class="sheet-head"><span class="sheet-title">{esc(title)}</span>'
                f'<span class="sheet-aside">{esc(aside)}</span></div>', unsafe_allow_html=True)


def row_html(title: str, sub_html: str, chip: str, chip_kind: str, frac: float | None,
             bar_color: str, right: str, extra_html: str = "") -> str:
    """One compact row: title + small subline (caller-escaped HTML) on the left, a thin bar in the middle, the chip on
    the right. On a phone the bar drops below. `extra_html` spans the whole width under the row."""
    bar = '<div class="row-bar"></div>'
    if frac is not None:
        w = max(0.0, min(1.0, frac)) * 100
        bar = (f'<div class="row-bar"><div class="track"><div class="fill" style="width:{w:.1f}%;'
               f'background:{bar_color}"></div></div><span class="row-pct">{esc(right)}</span></div>')
    chip_html = f'<span class="chip {chip_kind}">{esc(chip)}</span>' if chip else "<span></span>"
    extra = f'<div class="row-extra">{extra_html}</div>' if extra_html else ""
    return (f'<div class="row"><div class="row-main"><div class="row-title">{esc(title)}</div>'
            f'<div class="row-sub">{sub_html}</div></div>{bar}{chip_html}{extra}</div>')


def action_card(ticker: str, action: str, local: str, why: str, meta: str = "") -> str:
    """Big Buy / Hold / Wait / Sell card. `action` is the code (colour), `local` the word shown."""
    kind = action if action in ("BUY", "HOLD", "SELL", "WAIT") else "ERR"
    return (f'<div class="acard {kind}"><div class="tk">{esc(ticker)}</div><div class="act">{esc(local or action)}</div>'
            f'<div class="why">{esc(why)}</div>' + (f'<div class="meta">{esc(meta)}</div>' if meta else "") + "</div>")


def action_cards(cards: list[str]) -> None:
    st.markdown(f'<div class="acards">{"".join(cards)}</div>', unsafe_allow_html=True)


def board(columns: list[tuple[str, str, str, list[str]]], max_tickers: int = 14, arrows: list[str] | None = None) -> str:
    """Decision board: (colour kind, label, one-line meaning, tickers) per column; `arrows` one per column."""
    cols = []
    for i, (code, label, desc, tickers) in enumerate(columns):
        shown = tickers[:max_tickers]
        more = len(tickers) - len(shown)
        chips = "".join(f"<span>{esc(x)}</span>" for x in shown) + (f"<span>+{more}</span>" if more > 0 else "")
        zero = " zero" if not tickers else ""
        ar = f'<span class="ar">{esc(arrows[i])}</span>' if arrows and arrows[i] and arrows[i] != "·" else ""
        cols.append(f'<div class="bcol k-{code}{zero}"><div class="bh"><span class="bn">{len(tickers)}</span>'
                    f'<span class="bl">{ar}{esc(label)}</span></div><div class="bd">{esc(desc)}</div>'
                    f'<div class="bt">{chips}</div></div>')
    return f'<div class="board" style="--cols:{len(cols)}">{"".join(cols)}</div>'


def hero_top(title: str, note_html: str = "") -> None:
    """Title on the left of a dark panel, a small note (caller-escaped HTML) on the right."""
    st.markdown(f'<div class="hero-top"><span class="hero-title">{esc(title)}</span>'
                f'<span class="hero-note">{note_html}</span></div>', unsafe_allow_html=True)


def progress_rows(items: list[tuple[str, int, int]]) -> str:
    """(name, n, target) per row: a slim bar toward the target."""
    out = []
    for name, n, target in items:
        frac = min(1.0, n / target) if target else 0.0
        done = " done" if frac >= 1 else ""
        out.append(f'<span class="pn">{esc(name)}</span><div class="pt"><div class="pf{done}" '
                   f'style="width:{frac * 100:.0f}%"></div></div><span class="pv">{n}/{target}</span>')
    return f'<div class="prog">{"".join(out)}</div>'


def group_head(code: str, label: str, n: int, desc: str = "") -> str:
    return (f'<div class="group-head k-{code}"><span class="gl">{esc(label)}</span><span class="gn">{n}</span>'
            + (f'<span class="gd">{esc(desc)}</span>' if desc else "") + "</div>")


def term(word: str, explain: str) -> str:
    """A word with a hover explanation."""
    return f'<abbr class="term" title="{esc(explain)}">{esc(word)}</abbr>'


def stat(label: str, value: str, note: str = "", kind: str = "") -> str:
    return (f'<div class="stat"><div class="k">{esc(label)}</div><div class="v {kind}">{esc(value)}</div>'
            + (f'<div class="n">{esc(note)}</div>' if note else "") + "</div>")


def stats(items: list[str]) -> None:
    st.markdown(f'<div class="stats">{"".join(items)}</div>', unsafe_allow_html=True)


def rows(items: list[str]) -> None:
    st.markdown("".join(items), unsafe_allow_html=True)


def plotly_layout(**overrides) -> dict:
    p = pal()
    layout = dict(
        paper_bgcolor=p.SURFACE,
        plot_bgcolor=p.SURFACE,
        font=dict(family="IBM Plex Sans Thai, sans-serif", color=p.INK, size=13),
        margin=dict(l=48, r=16, t=40, b=40),
        xaxis=dict(gridcolor=p.RULE, linecolor=p.RULE, zeroline=False, automargin=True),
        yaxis=dict(gridcolor=p.RULE, linecolor=p.RULE, zeroline=False, automargin=True),
        legend=dict(orientation="h", y=1.1, x=0, bgcolor="rgba(0,0,0,0)"),
        height=320,
    )
    layout.update(overrides)
    return layout


def html_table(rows: list[dict], cols: list[tuple[str, str, str]], max_height: int = 520) -> None:
    """A table in the app's own colours (st.dataframe draws on a canvas that ignores the dark toggle).
    cols: (key, label, kind), kind one of text | num | int | pct (value already in %) | signed (in %, arrow and
    colour) | r (R multiple, arrow and colour) | link."""
    def cell(v, kind: str) -> str:
        if v is None or (isinstance(v, float) and v != v):
            return '<td class="n">–</td>' if kind != "text" else "<td>–</td>"
        if kind == "num":
            return f'<td class="n">{float(v):,.2f}</td>'
        if kind == "int":
            return f'<td class="n">{int(v)}</td>'
        if kind == "pct":
            return f'<td class="n">{float(v):+.2f}%</td>'
        if kind in ("signed", "r"):
            x = round(float(v), 2) + 0.0
            cls = "up" if x > 0 else ("down" if x < 0 else "")
            arrow = "↑ " if x > 0 else ("↓ " if x < 0 else "")
            txt = f"{x:+.2f}%" if kind == "signed" else f"{x:+.2f} R"
            return f'<td class="n {cls}">{arrow}{txt}</td>'
        if kind == "link":
            u = esc(str(v))
            label = esc(str(v).split("//", 1)[-1].split("/", 1)[0].removeprefix("www."))
            return f'<td><a href="{u}" target="_blank" rel="noopener">{label} ↗</a></td>'
        return f"<td>{esc(str(v))}</td>"

    head = "".join(f'<th class="{"n" if k not in ("text", "link") else ""}">{esc(lbl)}</th>' for _, lbl, k in cols)
    body = "".join("<tr>" + "".join(cell(r.get(key), k) for key, _, k in cols) + "</tr>" for r in rows)
    st.markdown(f'<div class="tblwrap" style="max-height:{max_height}px"><table class="tbl"><thead><tr>{head}'
                f"</tr></thead><tbody>{body}</tbody></table></div>", unsafe_allow_html=True)
