"""
Visual system for the EV charging optimisation dashboard.

The palette is taken from the subject's own world - electrical instrumentation
on a dark panel - and the two signal colours carry meaning rather than
decoration:

    CURRENT (cyan)  = controlled, optimised power
    SURGE   (coral) = uncontrolled peak demand

Those are the same two colours used in every load-curve chart, so the
interface and the data tell the same story.
"""

from contextlib import contextmanager

import matplotlib as mpl
import matplotlib.pyplot as plt
import streamlit as st

# ---- palette ----
VOID = "#070B14"        # instrument-panel ground
DEEP = "#0B1220"
CURRENT = "#35E0D4"     # optimised / controlled
SURGE = "#FF6B4A"       # uncontrolled peak
AMBER = "#FFC46B"       # caution
INK = "#E6EEFB"         # primary text
DIM = "#8497B8"         # secondary text
EDGE = "rgba(120,190,255,0.14)"
GRID = "#1B2740"

CSS = f"""
<style>
:root {{
  --void:{VOID}; --deep:{DEEP};
  --current:{CURRENT}; --surge:{SURGE}; --amber:{AMBER};
  --ink:{INK}; --dim:{DIM}; --grid:{GRID};
  --glass: rgba(20,32,52,0.55);
  --glass-hi: rgba(255,255,255,0.06);
  --edge: {EDGE};
  --mono: ui-monospace,"Cascadia Mono",Consolas,"SF Mono",monospace;
}}

/* ---------- ground: a dark panel with two soft energy sources ---------- */
.stApp {{
  background:
    radial-gradient(1100px 600px at 12% -10%, rgba(53,224,212,0.10), transparent 60%),
    radial-gradient(900px 520px at 88% 0%, rgba(255,107,74,0.07), transparent 62%),
    linear-gradient(180deg, #070B14 0%, #060912 55%, #04070E 100%);
  background-attachment: fixed;
  color: var(--ink);
}}
.main .block-container {{ padding-top: 2.2rem; max-width: 1500px; }}

/* ---------- typography ---------- */
h1,h2,h3 {{ letter-spacing:-0.022em; color:var(--ink); font-weight:650; }}
h1 {{ font-size: 1.9rem !important; }}
h2 {{ font-size: 1.28rem !important; margin-top:.3rem !important; }}
h3 {{ font-size: 1.05rem !important; }}
p, li, label, .stMarkdown {{ color: var(--ink); }}
small, .caption {{ color: var(--dim); }}

/* ---------- masthead ---------- */
.hero {{
  position:relative; padding:26px 30px; margin-bottom:22px;
  border-radius:20px; overflow:hidden;
  background: var(--glass);
  backdrop-filter: blur(22px) saturate(150%);
  -webkit-backdrop-filter: blur(22px) saturate(150%);
  border:1px solid var(--edge);
  box-shadow: 0 18px 50px rgba(0,0,0,.45), inset 0 1px 0 var(--glass-hi);
}}
.hero::after {{           /* current flowing along the top edge */
  content:""; position:absolute; inset:0 0 auto 0; height:1px;
  background: linear-gradient(90deg, transparent, var(--current) 22%, var(--surge) 72%, transparent);
  opacity:.75;
}}
.hero h1 {{ margin:0 0 6px 0; }}
.hero .sub {{ color:var(--dim); font-size:.92rem; max-width:76ch; }}
.eyebrow {{
  font-family:var(--mono); font-size:10.5px; letter-spacing:.22em;
  text-transform:uppercase; color:var(--current); margin-bottom:12px;
}}

/* ---------- instrument readout tiles ---------- */
.tiles {{ display:grid; gap:14px; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); margin:6px 0 18px; }}
.mcard {{
  position:relative; padding:16px 18px 15px; border-radius:16px;
  background: var(--glass);
  backdrop-filter: blur(18px) saturate(140%);
  -webkit-backdrop-filter: blur(18px) saturate(140%);
  border:1px solid var(--edge);
  box-shadow: 0 10px 30px rgba(0,0,0,.35), inset 0 1px 0 var(--glass-hi);
  transition: transform .18s ease, border-color .18s ease;
}}
.mcard:hover {{ transform: translateY(-2px); border-color: rgba(120,190,255,0.26); }}
.mcard::before {{                    /* hairline accent bar */
  content:""; position:absolute; left:18px; top:0; width:34px; height:2px;
  border-radius:0 0 2px 2px; background:var(--current);
}}
.mcard.surge::before {{ background:var(--surge); }}
.mcard.amber::before {{ background:var(--amber); }}
.mcard.neutral::before {{ background:var(--dim); opacity:.5; }}
.mlabel {{
  font-family:var(--mono); font-size:10px; letter-spacing:.16em;
  text-transform:uppercase; color:var(--dim); margin-bottom:9px;
}}
.mvalue {{
  font-family:var(--mono); font-variant-numeric:tabular-nums;
  font-size:1.72rem; font-weight:600; color:var(--ink); line-height:1.05;
}}
.mcard.surge .mvalue {{ color:var(--surge); }}
.mcard.good  .mvalue {{ color:var(--current); }}
.msub {{ font-size:.775rem; color:var(--dim); margin-top:7px; }}

/* ---------- generic glass panel ----------
   Two flavours. `.panel` is for pure markdown blocks. Streamlit widgets
   (charts, tables) cannot live inside a raw div - they render as separate
   DOM nodes - so those use st.container(border=True), styled here through
   its border wrapper. */
.panel {{
  padding:18px 20px; border-radius:16px; margin:6px 0 16px;
  background: var(--glass);
  backdrop-filter: blur(18px) saturate(140%);
  -webkit-backdrop-filter: blur(18px) saturate(140%);
  border:1px solid var(--edge);
  box-shadow: 0 10px 30px rgba(0,0,0,.32), inset 0 1px 0 var(--glass-hi);
}}
.ptitle {{
  font-family:var(--mono); font-size:10px; letter-spacing:.18em;
  text-transform:uppercase; color:var(--current); margin-bottom:2px;
}}
div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > div > div .ptitle),
div[data-testid="stVerticalBlockBorderWrapper"] {{
  background: var(--glass);
  backdrop-filter: blur(18px) saturate(140%);
  -webkit-backdrop-filter: blur(18px) saturate(140%);
  border:1px solid var(--edge) !important;
  border-radius:16px !important;
  box-shadow: 0 10px 30px rgba(0,0,0,.32), inset 0 1px 0 var(--glass-hi);
  padding: 16px 18px !important;
  margin-bottom: 14px;
}}
/* the sidebar is itself a vertical block - do not glass it twice */
section[data-testid="stSidebar"] div[data-testid="stVerticalBlockBorderWrapper"] {{
  background:none; border:none !important; box-shadow:none; padding:0 !important;
}}

/* ---------- sidebar ---------- */
section[data-testid="stSidebar"] {{
  background: rgba(8,13,24,.82);
  backdrop-filter: blur(22px); -webkit-backdrop-filter: blur(22px);
  border-right:1px solid var(--edge);
}}
section[data-testid="stSidebar"] .block-container {{ padding-top:1.6rem; }}

/* ---------- controls ---------- */
.stButton > button {{
  width:100%; border-radius:12px; font-weight:600; letter-spacing:.01em;
  padding:.6rem 1rem; border:1px solid rgba(53,224,212,.45);
  background: linear-gradient(180deg, rgba(53,224,212,.20), rgba(53,224,212,.09));
  color: #DFFFFB; transition: all .18s ease;
}}
.stButton > button:hover {{
  border-color: var(--current);
  box-shadow: 0 0 0 3px rgba(53,224,212,.12), 0 8px 22px rgba(53,224,212,.16);
  transform: translateY(-1px);
}}
.stButton > button:focus-visible {{ outline:2px solid var(--current); outline-offset:2px; }}

div[data-baseweb="select"] > div, .stNumberInput input, .stDateInput input {{
  background: rgba(255,255,255,.045) !important;
  border:1px solid var(--edge) !important; border-radius:10px !important;
  color: var(--ink) !important;
}}
.stSlider [data-baseweb="slider"] div[role="slider"] {{
  background: var(--current) !important; box-shadow:0 0 0 4px rgba(53,224,212,.18);
}}
div[data-testid="stExpander"] {{
  border:1px solid var(--edge) !important; border-radius:14px !important;
  background: rgba(255,255,255,.03) !important; overflow:hidden;
}}
.stRadio [role="radiogroup"] label {{ color: var(--ink); }}

/* ---------- tables ---------- */
div[data-testid="stDataFrame"] {{
  border:1px solid var(--edge); border-radius:14px; overflow:hidden;
  background: rgba(255,255,255,.025);
}}

/* ---------- alerts, restyled to the panel language ---------- */
div[data-testid="stAlert"] {{
  border-radius:13px; border:1px solid var(--edge);
  background: rgba(255,255,255,.035); backdrop-filter: blur(12px);
}}

/* ---------- misc ---------- */
hr, [data-testid="stDivider"] {{ border-color: var(--edge) !important; }}
#MainMenu, footer, header {{ visibility:hidden; }}
@media (prefers-reduced-motion: reduce) {{
  * {{ transition:none !important; animation:none !important; }}
}}
</style>
"""


def inject():
    st.markdown(CSS, unsafe_allow_html=True)
    _style_matplotlib()


def _style_matplotlib():
    mpl.rcParams.update({
        "figure.facecolor": "none",
        "axes.facecolor": "none",
        "savefig.facecolor": "none",
        "text.color": INK,
        "axes.labelcolor": DIM,
        "axes.edgecolor": GRID,
        "xtick.color": DIM,
        "ytick.color": DIM,
        "grid.color": GRID,
        "grid.alpha": 0.55,
        "font.size": 9.5,
        "axes.titlesize": 10.5,
        "axes.titlecolor": INK,
        "legend.frameon": False,
        "legend.labelcolor": INK,
    })


def figure(width=12, height=4.2):
    """A transparent, grid-styled axes that sits correctly on the glass."""
    fig, ax = plt.subplots(figsize=(width, height))
    fig.patch.set_alpha(0)
    ax.set_facecolor("none")
    ax.grid(True, alpha=0.28, linewidth=0.7)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    return fig, ax


def hero(eyebrow: str, title: str, subtitle: str):
    st.markdown(
        f'<div class="hero"><div class="eyebrow">{eyebrow}</div>'
        f'<h1>{title}</h1><div class="sub">{subtitle}</div></div>',
        unsafe_allow_html=True)


def tiles(items):
    """
    items: list of (label, value, sub, tone)
    tone: "" | "good" | "surge" | "amber" | "neutral"
    """
    html = ['<div class="tiles">']
    for label, value, sub, tone in items:
        html.append(
            f'<div class="mcard {tone}"><div class="mlabel">{label}</div>'
            f'<div class="mvalue">{value}</div>'
            f'<div class="msub">{sub}</div></div>')
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


@contextmanager
def panel(title: str = ""):
    """
    A glass panel that Streamlit widgets actually render inside.

    A raw <div> cannot wrap st.dataframe or st.pyplot - Streamlit emits those
    as sibling DOM nodes, so they escape the div and appear underneath it.
    st.container(border=True) creates a real container; the CSS above
    restyles its border wrapper as glass.
    """
    box = st.container(border=True)
    with box:
        if title:
            st.markdown(f'<div class="ptitle">{title}</div>',
                        unsafe_allow_html=True)
        yield box


def note(markdown: str):
    """A standalone glass block for prose - safe to build from a raw div."""
    st.markdown(f'<div class="panel">{markdown}</div>', unsafe_allow_html=True)
