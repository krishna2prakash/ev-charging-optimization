"""
Charts for Model 1: uncontrolled vs optimised load profile, the TOU tariff
backdrop, and the capacity-vs-cost trade-off curve.

Run:  py scripts/plot_model1.py --site jpl --date 2019-06-27 --cap 150
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import evopt as m1
from evopt import tariff

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "outputs" / "figures"

TEAL = "#2a6f6c"
RUST = "#b0562a"
GREY = "#8592a0"


def plot_profiles(profile: pd.DataFrame, cap: float, day, outpath: Path):
    fig, (ax_rate, ax) = plt.subplots(
        2, 1, figsize=(11, 6.5), sharex=True,
        gridspec_kw={"height_ratios": [1, 3.2], "hspace": 0.08},
    )

    x = profile["slot"].values
    hours = x * m1.SLOT_MINUTES / 60.0

    # --- tariff strip ---
    rates = profile["rate_usd_per_kWh"].values
    ax_rate.step(hours, rates, where="post", color=GREY, linewidth=1.4)
    ax_rate.fill_between(hours, rates, step="post", color=GREY, alpha=0.18)
    # The TOU spread on this tariff is only ~4%, so an axis anchored at zero
    # would render the rate as a flat line and hide the structure entirely.
    lo, hi = rates.min(), rates.max()
    pad = max((hi - lo) * 0.6, 0.0004)
    ax_rate.set_ylim(lo - pad, hi + pad)
    ax_rate.set_ylabel("$/kWh", fontsize=9)

    season = "summer" if 6 <= day.month <= 9 else "winter"
    daytype = "weekend/holiday" if day.weekday() >= 5 else "weekday"
    ax_rate.set_title(
        f"SCE TOU-GS-2 energy rate and site load — {day.date()} "
        f"({season} {daytype}); on-peak {hi:.5f} vs off-peak {lo:.5f} $/kWh",
        fontsize=11, loc="left",
    )
    ax_rate.tick_params(labelsize=8)
    ax_rate.margins(x=0)

    # --- load profiles ---
    for a in (ax_rate, ax):
        a.axvspan(16, 21, color=RUST, alpha=0.07, zorder=0)

    ax.step(hours, profile["naive_kW"], where="post", color=RUST,
            linewidth=1.8, label="Uncontrolled ('dumb charging')")
    ax.fill_between(hours, profile["naive_kW"], step="post",
                    color=RUST, alpha=0.13)
    ax.step(hours, profile["optimal_kW"], where="post", color=TEAL,
            linewidth=2.0, label="Model 1 optimal schedule")
    ax.fill_between(hours, profile["optimal_kW"], step="post",
                    color=TEAL, alpha=0.18)

    ax.axhline(cap, color="black", linestyle="--", linewidth=1.2,
               label=f"Site capacity ({cap:.0f} kW)")

    naive_peak = profile["naive_kW"].max()
    opt_peak = profile["optimal_kW"].max()
    ax.annotate(f"peak {naive_peak:.0f} kW", xy=(hours[profile['naive_kW'].idxmax()], naive_peak),
                xytext=(6, 6), textcoords="offset points", color=RUST,
                fontsize=9, fontweight="bold")
    ax.annotate(f"peak {opt_peak:.0f} kW", xy=(hours[profile['optimal_kW'].idxmax()], opt_peak),
                xytext=(6, -14), textcoords="offset points", color=TEAL,
                fontsize=9, fontweight="bold")

    ax.set_xlabel("Hour of day (local)", fontsize=10)
    ax.set_ylabel("Site power draw (kW)", fontsize=10)
    ax.set_xticks(range(0, 25, 2))
    ax.set_xlim(0, 24)
    ax.margins(x=0)
    ax.legend(loc="upper right", fontsize=9, framealpha=0.95)
    ax.tick_params(labelsize=9)

    fig.text(0.905, 0.02, "shaded 16:00–21:00 = on-peak window",
             ha="right", fontsize=8, color=GREY)
    fig.tight_layout()
    fig.savefig(outpath, dpi=150)
    plt.close(fig)
    print(f"  saved {outpath.name}")


def plot_capacity_curve(sessions, times, day_start, outpath: Path,
                        caps=None):
    """Sweep site capacity: how do peak, cost and unserved energy respond?"""
    if caps is None:
        caps = [70, 74, 78, 80, 82, 85, 90, 100, 120, 150, 200]

    rows = []
    for cap in caps:
        r = m1.solve_schedule(sessions, times, day_start, cap)
        rows.append({
            "cap": cap,
            "peak": r["peak_kW"],
            "energy_cost": r["energy_cost"],
            "demand_charge": r["demand_charge"],
            "unmet": r["unmet_kWh"],
        })
    sweep = pd.DataFrame(rows)

    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.plot(sweep["cap"], sweep["demand_charge"], "o-", color=TEAL,
            linewidth=2, label="Monthly demand charge ($)")
    ax.set_xlabel("Site electrical capacity (kW)", fontsize=10)
    ax.set_ylabel("Monthly demand charge ($)", fontsize=10, color=TEAL)
    ax.tick_params(axis="y", labelcolor=TEAL)

    ax2 = ax.twinx()
    ax2.plot(sweep["cap"], sweep["unmet"], "s--", color=RUST,
             linewidth=1.8, label="Unserved energy (kWh)")
    ax2.set_ylabel("Unserved energy (kWh)", fontsize=10, color=RUST)
    ax2.tick_params(axis="y", labelcolor=RUST)

    # The exact critical capacity is the peak the model settles on when
    # capacity is abundant: the demand charge already pushes the peak as low
    # as the session windows physically allow, so that peak IS the smallest
    # capacity that still serves every kWh. Reading it off the sweep grid
    # would only ever give the nearest grid point above it.
    critical = float(sweep.loc[sweep["unmet"] < 1e-6, "peak"].min())
    ax.axvline(critical, color="black", linestyle=":", linewidth=1.3)
    ymid = ax.get_ylim()[0] + 0.45 * (ax.get_ylim()[1] - ax.get_ylim()[0])
    ax.annotate(f"critical capacity ≈ {critical:.1f} kW\n"
                f"(below this, demand is unserved)",
                xy=(critical, ymid), xytext=(14, 0),
                textcoords="offset points", fontsize=9, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.35", facecolor="white",
                          edgecolor=GREY, alpha=0.9))

    ax.set_title("Capacity trade-off: below the critical level, demand goes unserved",
                 fontsize=11, loc="left")
    lines = ax.get_lines()[:1] + ax2.get_lines()[:1]
    ax.legend(lines, [l.get_label() for l in lines], loc="center right", fontsize=9)
    fig.tight_layout()
    fig.savefig(outpath, dpi=150)
    plt.close(fig)
    print(f"  saved {outpath.name}")
    return sweep


def plot_month(site: str, year: int, month: int, cap: float, outpath: Path):
    """
    The whole billing month on one axis. This is the chart that makes the
    demand charge intuitive: dozens of uncontrolled spikes, but only the
    single tallest one is ever billed.
    """
    start, n_days = m1.month_bounds(year, month)
    sessions, period_start, n_slots = m1.load_period(site, start, n_days)
    sessions = m1.to_slots(sessions, period_start, n_slots)
    times = m1.slot_times(period_start, n_slots)

    naive = m1.price_schedule(m1.naive_baseline(sessions, n_slots), times,
                              period_start)
    opt = m1.solve_schedule(sessions, times, period_start, cap)
    saving = naive["total_bill"] - opt["total_bill"]
    pct = 100 * saving / naive["total_bill"]
    d_rate = tariff.demand_rate(period_start.date())

    days = np.arange(n_slots) / m1.SLOTS_PER_DAY
    fig, ax = plt.subplots(figsize=(13, 4.8))
    ax.plot(days, naive["per_slot_kW"], color=RUST, linewidth=0.8,
            label=f"Uncontrolled (peak {naive['peak_kW']:.0f} kW)")
    ax.plot(days, opt["per_slot_kW"], color=TEAL, linewidth=0.9,
            label=f"Model 1 optimal (peak {opt['peak_kW']:.0f} kW)")
    ax.axhline(naive["peak_kW"], color=RUST, linestyle=":", linewidth=1.1)
    ax.axhline(opt["peak_kW"], color=TEAL, linestyle=":", linewidth=1.1)
    ax.axhline(cap, color="black", linestyle="--", linewidth=1.1,
               label=f"Site capacity ({cap:.0f} kW)")

    ax.set_xlabel(f"Day of month ({year}-{month:02d})", fontsize=10)
    ax.set_ylabel("Site power draw (kW)", fontsize=10)
    ax.set_xlim(0, n_days)
    ax.set_xticks(range(0, n_days + 1, 2))
    ax.legend(loc="upper right", fontsize=9)
    # Escape the dollar signs - matplotlib reads a $...$ pair as LaTeX math
    # mode and would silently swallow the text between them.
    ax.set_title(
        f"Full billing month — only the single highest interval is charged at "
        f"\\${d_rate}/kW.  Monthly saving \\${saving:,.0f} ({pct:.0f}%)",
        fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(outpath, dpi=150)
    plt.close(fig)
    print(f"  saved {outpath.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--date", default="2019-06-27")
    ap.add_argument("--cap", type=float, default=150.0)
    ap.add_argument("--month", type=int,
                    help="also draw the full-billing-month chart")
    ap.add_argument("--year", type=int, default=2019)
    args = ap.parse_args()

    FIG.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")

    if args.month:
        print(f"Building month chart for {args.site} "
              f"{args.year}-{args.month:02d} ...")
        plot_month(args.site, args.year, args.month, args.cap,
                   FIG / f"model1_month_{args.site}_{args.year}{args.month:02d}.png")

    sessions, day_start, n_slots = m1.load_period(args.site, args.date, 1)
    sessions = m1.to_slots(sessions, day_start, n_slots)
    times = m1.slot_times(day_start, n_slots)

    print(f"Building charts for {args.site} {args.date} ...")

    naive_power = m1.naive_baseline(sessions, n_slots)
    naive = m1.price_schedule(naive_power, times, day_start, False)
    opt = m1.solve_schedule(sessions, times, day_start, args.cap)

    profile = pd.DataFrame({
        "slot": range(n_slots),
        "tou_period": [tariff.get_tou_period(t) for t in times],
        "rate_usd_per_kWh": [tariff.energy_rate(t) for t in times],
        "naive_kW": naive["per_slot_kW"],
        "optimal_kW": opt["per_slot_kW"],
    })

    plot_profiles(profile, args.cap, day_start,
                  FIG / f"model1_profile_{args.site}_{args.date}.png")
    sweep = plot_capacity_curve(sessions, times, day_start,
                                FIG / f"model1_capacity_curve_{args.site}_{args.date}.png")
    sweep.to_csv(ROOT / "outputs" / "model1_capacity_sweep.csv", index=False)
    print(f"  saved model1_capacity_sweep.csv")


if __name__ == "__main__":
    main()
