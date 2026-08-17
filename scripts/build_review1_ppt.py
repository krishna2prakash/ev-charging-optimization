"""
Builds the Review 1 presentation deck: plan, significance, methodology and
tools only. Deliberately excludes anything that is a RESULT of running
either model - no numbers, no charts, no dashboard screenshots - per the
professor's explicit scoping instruction for this review.

Run:  py scripts/build_review1_ppt.py
"""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt, Emu

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "Review1_Presentation.pptx"

# ---- palette: same instrument-panel language as the dashboard ----
INK = RGBColor(0x0B, 0x12, 0x20)
PANEL = RGBColor(0x11, 0x1B, 0x2E)
WHITE = RGBColor(0xE6, 0xEE, 0xFB)
DIM = RGBColor(0x8B, 0x9B, 0xB8)
CURRENT = RGBColor(0x2A, 0xB8, 0xAE)
SURGE = RGBColor(0xE0, 0x6B, 0x4A)
AMBER = RGBColor(0xC9, 0x8A, 0x3E)
RULE = RGBColor(0x24, 0x32, 0x4A)

SW, SH = Inches(13.333), Inches(7.5)

prs = Presentation()
prs.slide_width = SW
prs.slide_height = SH
BLANK = prs.slide_layouts[6]


def slide():
    s = prs.slides.add_slide(BLANK)
    bg = s.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = INK
    return s


def box(s, l, t, w, h):
    tb = s.shapes.add_textbox(l, t, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    return tb, tf


def para(tf, text, size, color, bold=False, first=False, align=PP_ALIGN.LEFT,
        space_after=6, font="Georgia", italic=False):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = align
    p.space_after = Pt(space_after)
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    r.font.name = font
    return p


def eyebrow(s, text, top=Inches(0.55)):
    _, tf = box(s, Inches(0.7), top, Inches(10), Inches(0.4))
    para(tf, text.upper(), 12, CURRENT, bold=True, first=True,
        font="Consolas")
    tf.paragraphs[0].runs[0].font._rPr.get_or_add_latin().typeface = "Consolas"


def title(s, text, top=Inches(0.95), size=30):
    _, tf = box(s, Inches(0.7), top, Inches(11.9), Inches(0.9))
    para(tf, text, size, WHITE, bold=True, first=True, font="Georgia")


def rule(s, top):
    ln = s.shapes.add_shape(1, Inches(0.7), top, Inches(11.93), Pt(1.2))
    ln.fill.solid(); ln.fill.fore_color.rgb = RULE
    ln.line.fill.background()
    ln.shadow.inherit = False
    return ln


def panel(s, l, t, w, h, accent=CURRENT):
    shp = s.shapes.add_shape(1, l, t, w, h)
    shp.fill.solid(); shp.fill.fore_color.rgb = PANEL
    shp.line.color.rgb = RULE
    shp.line.width = Pt(0.75)
    shp.shadow.inherit = False
    bar = s.shapes.add_shape(1, l + Inches(0.18), t, Inches(0.34), Pt(2.4))
    bar.fill.solid(); bar.fill.fore_color.rgb = accent
    bar.line.fill.background()
    bar.shadow.inherit = False
    return shp


def bullets(tf, items, size=15, color=WHITE, first=True, space_after=10,
           bold_lead=None):
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if (first and i == 0) else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.level = 0
        r = p.add_run()
        r.text = f"—  {item}"
        r.font.size = Pt(size)
        r.font.color.rgb = color
        r.font.name = "Calibri"


def footer(s, n):
    _, tf = box(s, Inches(0.7), Inches(7.08), Inches(6), Inches(0.35))
    para(tf, "Optimization of EV Charging Energy and Infrastructure Capacity",
        10, DIM, first=True, font="Consolas")
    _, tf2 = box(s, Inches(11.9), Inches(7.08), Inches(0.7), Inches(0.35))
    para(tf2, f"{n:02d}", 10, DIM, first=True, align=PP_ALIGN.RIGHT,
        font="Consolas")


# ==========================================================================
# 1. Title
# ==========================================================================
s = slide()
bar = s.shapes.add_shape(1, Inches(0.7), Inches(2.55), Inches(2.0), Pt(3))
bar.fill.solid(); bar.fill.fore_color.rgb = CURRENT
bar.line.fill.background(); bar.shadow.inherit = False

_, tf = box(s, Inches(0.7), Inches(2.75), Inches(11.9), Inches(0.5))
para(tf, "OPERATIONS RESEARCH  ·  PROJECT REVIEW 1", 14, CURRENT, bold=True,
    first=True, font="Consolas")

_, tf = box(s, Inches(0.65), Inches(3.15), Inches(11.9), Inches(2.0))
para(tf, "Optimization of EV Charging Energy", 40, WHITE, bold=True,
    first=True, font="Georgia")
para(tf, "and Infrastructure Capacity", 40, WHITE, bold=True, font="Georgia")

_, tf = box(s, Inches(0.7), Inches(4.85), Inches(10.5), Inches(0.8))
para(tf, "A proposal for two coupled optimisation models — an operational "
    "charging schedule and a strategic infrastructure-sizing decision — "
    "built on real workplace EV charging data.",
    15, DIM, first=True, font="Calibri")

_, tf = box(s, Inches(0.7), Inches(6.3), Inches(8), Inches(0.9))
para(tf, "Group [_]  ·  [Member 1] · [Member 2] · [Member 3] · [Member 4]",
    12.5, DIM, first=True, font="Calibri")
para(tf, "Dataset: ACN-Data, California Institute of Technology", 12.5, DIM,
    font="Calibri")


# ==========================================================================
# 2. The problem
# ==========================================================================
s = slide()
eyebrow(s, "The problem")
title(s, "A shared resource, two decisions, one bill")
rule(s, Inches(1.75))

col_w = Inches(5.75)
p1 = panel(s, Inches(0.7), Inches(2.1), col_w, Inches(4.3), accent=CURRENT)
_, tf = box(s, Inches(1.05), Inches(2.35), col_w - Inches(0.6), Inches(3.9))
para(tf, "Operational question", 17, CURRENT, bold=True, first=True,
    font="Georgia")
para(tf, "Given the charging ports and electrical capacity that already "
    "exist, how should power be shared among every connected vehicle, "
    "minute by minute, to keep the electricity bill as low as possible?",
    14.5, WHITE, space_after=14, font="Calibri")
bullets(tf, [
    "A fixed number of vehicles arrive and leave through the day",
    "The site's electrical connection has a hard capacity limit",
    "Commercial tariffs bill on the single worst 15-minute peak of "
    "the month, not on total energy used",
], size=13.5, color=DIM)

p2 = panel(s, Inches(6.75), Inches(2.1), col_w, Inches(4.3), accent=AMBER)
_, tf = box(s, Inches(7.1), Inches(2.35), col_w - Inches(0.6), Inches(3.9))
para(tf, "Strategic question", 17, AMBER, bold=True, first=True,
    font="Georgia")
para(tf, "Before any of that scheduling is possible, someone must decide "
    "how many charging ports to build and whether to invest in more "
    "electrical capacity — under a fixed capital budget.",
    14.5, WHITE, space_after=14, font="Calibri")
bullets(tf, [
    "Capital is limited and every port and every kW costs money",
    "Under-building leaves real demand unserved",
    "Over-building wastes capital that could serve more vehicles",
], size=13.5, color=DIM)
footer(s, 2)


# ==========================================================================
# 3. Significance
# ==========================================================================
s = slide()
eyebrow(s, "Significance")
title(s, "Why this is worth optimising")
rule(s, Inches(1.75))

_, tf = box(s, Inches(0.7), Inches(2.05), Inches(11.9), Inches(0.9))
para(tf, "Uncoordinated (“dumb”) charging — every vehicle drawing "
    "maximum power the moment it plugs in — is the default behaviour of "
    "almost every commercial charging deployment today, and it is the "
    "worst case on both fronts at once.",
    15.5, WHITE, first=True, font="Calibri")

items = [
    ("Demand charges dominate the bill", CURRENT,
     "Published DOE/NREL cost data shows demand charges can raise a "
     "site's monthly electricity bill by as much as four times, ranging "
     "from $0 to over $2,000 a month, driven entirely by an uncoordinated "
     "peak."),
    ("Capacity decisions are made blind", AMBER,
     "Charging infrastructure is typically sized by rule of thumb, not by "
     "a formal trade-off between capital cost and the demand it can "
     "actually serve."),
    ("Real infrastructure is already capacity-constrained", SURGE,
     "Workplace charging is growing quickly, and once a site's physical "
     "port count is reached, further demand is simply not served — a "
     "real and quantifiable planning question, not a hypothetical one."),
]
x = Inches(0.7)
for label, color, body in items:
    panel(s, x, Inches(3.15), Inches(3.85), Inches(3.15), accent=color)
    _, tf = box(s, x + Inches(0.35), Inches(3.42), Inches(3.3), Inches(2.75))
    para(tf, label, 15.5, color, bold=True, first=True, font="Georgia")
    para(tf, body, 12.5, DIM, font="Calibri", space_after=0)
    x += Inches(4.1)
footer(s, 3)


# ==========================================================================
# 4. Literature & positioning
# ==========================================================================
s = slide()
eyebrow(s, "Literature review")
title(s, "Where this project sits")
rule(s, Inches(1.75))

rows = [
    ("Dataset origin", "Lee, Low et al. (Caltech) — published the ACN-Data "
     "dataset and a real-time control algorithm for the physical hardware "
     "it comes from."),
    ("Charging scheduling", "Prior LP/MILP formulations minimise cost with "
     "infrastructure held fixed — the operational question alone."),
    ("Capacity planning", "Prior siting and sizing studies optimise "
     "infrastructure with operations approximated or simulated — the "
     "strategic question alone."),
    ("Departure-time uncertainty", "Established literature finds driver-"
     "stated departure times are largely unreliable, a factor this "
     "project's data exploration will quantify on real sessions."),
]
top = Inches(2.05)
for label, body in rows:
    _, tf = box(s, Inches(0.7), top, Inches(2.7), Inches(0.9))
    para(tf, label, 14, CURRENT, bold=True, first=True, font="Georgia")
    _, tf2 = box(s, Inches(3.55), top, Inches(9.0), Inches(0.9))
    para(tf2, body, 13, WHITE, first=True, font="Calibri")
    top += Inches(1.02)

p = panel(s, Inches(0.7), Inches(6.15), Inches(11.93), Inches(0.85),
         accent=AMBER)
_, tf = box(s, Inches(1.05), Inches(6.28), Inches(11.3), Inches(0.65))
para(tf, "The gap this project targets: coupling a retrospective capacity-"
    "sizing decision to an operational schedule, evaluated in real "
    "currency against a real, currently-filed commercial tariff.",
    13.5, WHITE, italic=True, first=True, font="Calibri")
footer(s, 4)


# ==========================================================================
# 5. Dataset
# ==========================================================================
s = slide()
eyebrow(s, "Data source")
title(s, "ACN-Data — Adaptive Charging Network")
rule(s, Inches(1.75))

panel(s, Inches(0.7), Inches(2.1), Inches(7.1), Inches(4.3), accent=CURRENT)
_, tf = box(s, Inches(1.05), Inches(2.4), Inches(6.4), Inches(3.8))
para(tf, "Published by the California Institute of Technology", 15, WHITE,
    bold=True, first=True, font="Georgia")
bullets(tf, [
    "Real workplace EV charging sessions from two live sites: the "
    "Caltech campus and NASA's Jet Propulsion Laboratory",
    "Each record: connection time, disconnection time, energy "
    "delivered, and — for many sessions — the driver's own stated "
    "estimate of what they would need",
    "Multi-year span, publicly accessible via a registered API",
    "Chosen because it carries genuine arrival, departure and energy "
    "behaviour — the exact inputs both optimisation models require",
], size=13.5, space_after=13)

panel(s, Inches(8.1), Inches(2.1), Inches(4.55), Inches(4.3), accent=AMBER)
_, tf = box(s, Inches(8.45), Inches(2.4), Inches(3.9), Inches(3.8))
para(tf, "Supporting cost data", 15, AMBER, bold=True, first=True,
    font="Georgia")
para(tf, "U.S. DOE / NREL published report on non-residential EV charging "
    "installation costs, used to ground the infrastructure-sizing model "
    "in real capital figures rather than assumed ones.",
    13, DIM, font="Calibri", space_after=12)
para(tf, "Tariff", 15, AMBER, bold=True, font="Georgia")
para(tf, "A currently-filed Southern California Edison commercial "
    "electricity tariff — the real rate schedule that would apply to "
    "these sites.", 13, DIM, font="Calibri")
footer(s, 5)


# ==========================================================================
# 6. Model 1 methodology
# ==========================================================================
s = slide()
eyebrow(s, "Methodology  ·  Model 1")
title(s, "Optimal charging schedule — Linear Program")
rule(s, Inches(1.75))

panel(s, Inches(0.7), Inches(2.05), Inches(5.9), Inches(4.35), accent=CURRENT)
_, tf = box(s, Inches(1.02), Inches(2.3), Inches(5.3), Inches(4.0))
para(tf, "Decides how much power to deliver to every connected vehicle in "
    "every 15-minute interval, so as to minimise the electricity bill.",
    13.5, WHITE, first=True, font="Calibri", space_after=14)
para(tf, "Decision variables", 13, CURRENT, bold=True, font="Georgia",
    space_after=6)
bullets(tf, [
    "Power delivered to each vehicle in each time slot",
    "The peak site draw across the billing period",
    "Unmet energy for each vehicle, if capacity is insufficient",
], size=12.5, space_after=8)
para(tf, "Objective", 13, CURRENT, bold=True, font="Georgia",
    space_after=6)
bullets(tf, ["Minimise time-of-use energy cost + peak demand charge"],
    size=12.5, space_after=0)

panel(s, Inches(6.85), Inches(2.05), Inches(5.78), Inches(4.35),
     accent=CURRENT)
_, tf = box(s, Inches(7.17), Inches(2.3), Inches(5.2), Inches(4.0))
para(tf, "Constraints", 13, CURRENT, bold=True, first=True, font="Georgia",
    space_after=6)
bullets(tf, [
    "Site electrical capacity in every interval",
    "Each port's rated power limit",
    "Each vehicle only draws power while connected",
    "Every vehicle's energy requirement is met",
], size=12.5, space_after=9)
para(tf, "Key techniques", 13, CURRENT, bold=True, font="Georgia",
    space_after=6)
bullets(tf, [
    "Linearising a min-max objective (the peak-demand term)",
    "LP sensitivity analysis and shadow prices",
    "Extension to a MILP with a fixed-charge structure to reflect "
    "minimum charging current",
], size=12.5, space_after=0)
footer(s, 6)


# ==========================================================================
# 7. Model 2 methodology
# ==========================================================================
s = slide()
eyebrow(s, "Methodology  ·  Model 2")
title(s, "Infrastructure sizing — Mixed-Integer Program")
rule(s, Inches(1.75))

panel(s, Inches(0.7), Inches(2.05), Inches(5.9), Inches(4.35), accent=AMBER)
_, tf = box(s, Inches(1.02), Inches(2.3), Inches(5.3), Inches(4.0))
para(tf, "Chooses how many charging ports to build and whether to buy an "
    "electrical capacity upgrade, within a fixed capital budget.",
    13.5, WHITE, first=True, font="Calibri", space_after=14)
para(tf, "Decision variables", 13, AMBER, bold=True, font="Georgia",
    space_after=6)
bullets(tf, [
    "Number of charging ports to install (integer)",
    "Whether to purchase a capacity upgrade (binary)",
    "Which historical sessions the built infrastructure can serve",
], size=12.5, space_after=8)
para(tf, "Objective", 13, AMBER, bold=True, font="Georgia", space_after=6)
bullets(tf, ["Maximise the share of real demand served, within budget"],
    size=12.5, space_after=0)

panel(s, Inches(6.85), Inches(2.05), Inches(5.78), Inches(4.35), accent=AMBER)
_, tf = box(s, Inches(7.17), Inches(2.3), Inches(5.2), Inches(4.0))
para(tf, "Classical structures used", 13, AMBER, bold=True, first=True,
    font="Georgia", space_after=6)
bullets(tf, [
    "Capital budgeting / knapsack constraint on total spend",
    "Fixed-charge binary coupling the upgrade decision to capacity",
    "Interval-packing constraint on simultaneous port use",
], size=12.5, space_after=9)
para(tf, "Coupling to Model 1", 13, AMBER, bold=True, font="Georgia",
    space_after=6)
bullets(tf, [
    "The infrastructure Model 2 selects becomes Model 1's capacity "
    "input, so the schedule can be checked against the investment "
    "decision it depends on",
], size=12.5, space_after=0)
footer(s, 7)


# ==========================================================================
# 8. Course mapping
# ==========================================================================
s = slide()
eyebrow(s, "Course alignment")
title(s, "Mapping to the syllabus")
rule(s, Inches(1.75))

pairs = [
    ("Linear programming & sensitivity analysis", "Model 1 formulation and its shadow-price interpretation"),
    ("Transportation problems", "Model 1 reduces to this structure once the demand charge is removed"),
    ("Integer programming", "Both the MILP variant of Model 1 and all of Model 2"),
    ("Fixed-charge problems", "The capacity-upgrade binary and the minimum-current restriction"),
    ("Capital budgeting / knapsack problems", "Model 2's budget constraint"),
]
top = Inches(2.15)
for a, b in pairs:
    panel(s, Inches(0.7), top, Inches(11.93), Inches(0.82), accent=CURRENT)
    _, tf = box(s, Inches(1.0), top + Inches(0.12), Inches(4.6), Inches(0.6))
    para(tf, a, 13.5, WHITE, bold=True, first=True, font="Georgia")
    _, tf2 = box(s, Inches(5.85), top + Inches(0.12), Inches(6.6), Inches(0.6))
    para(tf2, b, 12.5, DIM, first=True, font="Calibri")
    top += Inches(0.95)
footer(s, 8)


# ==========================================================================
# 9. Tools
# ==========================================================================
s = slide()
eyebrow(s, "Tools & technology")
title(s, "What we are building it with")
rule(s, Inches(1.75))

cols = [
    ("Data processing", CURRENT, ["Python", "pandas / NumPy", "Parquet for the cleaned dataset"]),
    ("Optimisation", AMBER, ["PuLP modelling layer", "HiGHS solver (LP & MILP)", "Open source, no license cost"]),
    ("Interface", SURGE, ["Streamlit", "Interactive parameter controls", "matplotlib for charts"]),
]
x = Inches(0.7)
for label, color, items in cols:
    panel(s, x, Inches(2.15), Inches(3.85), Inches(3.9), accent=color)
    _, tf = box(s, x + Inches(0.32), Inches(2.42), Inches(3.25), Inches(3.4))
    para(tf, label, 16, color, bold=True, first=True, font="Georgia")
    bullets(tf, items, size=13, space_after=10)
    x += Inches(4.1)

_, tf = box(s, Inches(0.7), Inches(6.3), Inches(11.9), Inches(0.7))
para(tf, "All tools are open source and capable of handling the full "
    "multi-year, multi-thousand-session real dataset without sampling.",
    12.5, DIM, italic=True, first=True, font="Calibri")
footer(s, 9)


# ==========================================================================
# 10. Planned UI
# ==========================================================================
s = slide()
eyebrow(s, "Planned interface")
title(s, "Dashboard structure")
rule(s, Inches(1.75))

pages = [
    ("Dataset", "Load the cleaned session data and inspect it directly."),
    ("Statistics", "Generate descriptive statistics and charts on demand."),
    ("Model 1", "Select parameters — site, capacity, time horizon — and "
     "run the scheduling optimisation."),
    ("Model 2", "Select a capital budget and cost assumptions, and run "
     "the infrastructure-sizing optimisation."),
]
x = Inches(0.7)
for label, body in pages:
    panel(s, x, Inches(2.2), Inches(2.83), Inches(3.6), accent=CURRENT)
    _, tf = box(s, x + Inches(0.25), Inches(2.45), Inches(2.35), Inches(3.2))
    para(tf, label, 15, CURRENT, bold=True, first=True, font="Georgia",
        space_after=10)
    para(tf, body, 12, DIM, font="Calibri", space_after=0)
    x += Inches(3.06)

_, tf = box(s, Inches(0.7), Inches(6.1), Inches(11.9), Inches(0.8))
para(tf, "The interface satisfies the project requirement directly: data "
    "can be loaded, statistics generated on demand, and at least two "
    "different optimisations selected and run by the user.",
    12.5, DIM, italic=True, first=True, font="Calibri")
footer(s, 10)


# ==========================================================================
# 11. Roadmap
# ==========================================================================
s = slide()
eyebrow(s, "Project plan")
title(s, "Roadmap to the final review")
rule(s, Inches(1.75))

phases = [
    ("1", "Data pipeline", "Acquire, clean and validate the dataset; establish descriptive statistics."),
    ("2", "Model 1", "Formulate and implement the scheduling LP; extend to a MILP variant; sensitivity analysis."),
    ("3", "Model 2", "Formulate and implement the sizing MILP; couple its output to Model 1."),
    ("4", "Interface", "Build the interactive dashboard across all required pages."),
    ("5", "Validation", "Independent verification of every result; prepare the final report and presentation."),
]
top = Inches(2.15)
for n, label, body in phases:
    circ = s.shapes.add_shape(9, Inches(0.7), top + Inches(0.05), Inches(0.5),
                              Inches(0.5))
    circ.fill.solid(); circ.fill.fore_color.rgb = CURRENT
    circ.line.fill.background(); circ.shadow.inherit = False
    tf = circ.text_frame
    tf.word_wrap = False
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = n
    r.font.size = Pt(16); r.font.bold = True; r.font.color.rgb = INK
    r.font.name = "Georgia"
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE

    _, tf2 = box(s, Inches(1.5), top, Inches(2.6), Inches(0.75))
    para(tf2, label, 15, WHITE, bold=True, first=True, font="Georgia")
    _, tf3 = box(s, Inches(4.25), top, Inches(8.3), Inches(0.75))
    para(tf3, body, 13, DIM, first=True, font="Calibri")
    top += Inches(0.92)
footer(s, 11)


# ==========================================================================
# 12. What the final review will show
# ==========================================================================
s = slide()
eyebrow(s, "Looking ahead")
title(s, "What the final review will present")
rule(s, Inches(1.75))

_, tf = box(s, Inches(0.7), Inches(2.05), Inches(11.9), Inches(0.8))
para(tf, "This review has covered the plan, its significance, the "
    "methodology and the tools. The final review will present:",
    15, WHITE, first=True, font="Calibri")

items = [
    "Quantified results from both optimisation models on real data",
    "Interpretation of the sensitivity analysis and shadow prices",
    "The infrastructure budget-vs-service trade-off",
    "A live, working interactive dashboard",
    "Independent verification of every reported result",
]
top = Inches(3.05)
for it in items:
    panel(s, Inches(0.7), top, Inches(11.93), Inches(0.68), accent=AMBER)
    _, tf = box(s, Inches(1.05), top + Inches(0.1), Inches(11.2), Inches(0.5))
    para(tf, it, 14, WHITE, first=True, font="Calibri")
    top += Inches(0.8)
footer(s, 12)


# ==========================================================================
# 13. Closing
# ==========================================================================
s = slide()
bar = s.shapes.add_shape(1, Inches(0.7), Inches(3.1), Inches(2.0), Pt(3))
bar.fill.solid(); bar.fill.fore_color.rgb = CURRENT
bar.line.fill.background(); bar.shadow.inherit = False

_, tf = box(s, Inches(0.7), Inches(3.3), Inches(11.9), Inches(1.0))
para(tf, "Thank you", 34, WHITE, bold=True, first=True, font="Georgia")
_, tf = box(s, Inches(0.7), Inches(4.15), Inches(11.9), Inches(0.6))
para(tf, "Questions and feedback welcome.", 15, DIM, first=True,
    font="Calibri")


prs.save(OUT)
print(f"Saved -> {OUT}")
print(f"{len(prs.slides.__iter__.__self__._sldIdLst)} slides")
