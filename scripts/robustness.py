"""
What happens when a driver leaves unexpectedly early?

Model 1 assumes perfect foresight: it knows every departure time in advance
and is free to spread a vehicle's charging across its entire stay. That is
the assumption most likely to fail in reality - a driver called away by an
emergency leaves with whatever has been delivered so far, and a schedule
that deliberately trickle-charged them to flatten the site peak will have
served them badly.

This script does two things.

1. MEASURES the exposure. For the optimal schedule and the uncontrolled
   baseline, it computes how much of each vehicle's energy has actually
   been delivered after 1, 2, 3 ... hours. If the optimal schedule is
   systematically behind, that is a real cost of optimisation and we should
   report it rather than hide it.

2. FIXES it, at a price. A "safety margin" tightens every vehicle's
   deadline to a fraction of its true stay, forcing charging to finish
   early. Sweeping that margin traces the trade-off between robustness and
   the electricity bill - the decision a real operator actually faces.

Run:  py scripts/robustness.py --site jpl --year 2019 --month 6 --cap 150
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import evopt

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
FIG = OUT / "figures"

TEAL = "#2a6f6c"
RUST = "#b0562a"
AMBER = "#8C6314"
GREY = "#8592a0"


# --------------------------------------------------------------------------
# 1. Exposure: how much has each vehicle received after H hours?
# --------------------------------------------------------------------------
def delivery_progress(power: np.ndarray, sessions: pd.DataFrame,
                      hours: list[float]) -> pd.DataFrame:
    """
    For each vehicle, the fraction of its required energy delivered within
    the first H hours of its stay, for each H in `hours`.

    This is the quantity a driver actually cares about when they are called
    away: not the site peak, but how full their battery is right now.
    """
    slots_per_hour = int(round(1.0 / evopt.SLOT_HOURS))
    rows = []
    for pos, (_, row) in enumerate(sessions.iterrows()):
        t0, t1 = int(row["slot_start"]), int(row["slot_end"])
        need = row["energy_capped"]
        if need <= 1e-9:
            continue
        for h in hours:
            cutoff = min(t0 + int(round(h * slots_per_hour)), t1)
            got = power[pos, t0:cutoff].sum() * evopt.SLOT_HOURS
            rows.append({
                "session": pos,
                "hours": h,
                "fraction": min(got / need, 1.0),
                "shortfall_kWh": max(need - got, 0.0),
                "stay_hours": (t1 - t0) * evopt.SLOT_HOURS,
            })
    return pd.DataFrame(rows)


def summarise_exposure(prog: pd.DataFrame, label: str) -> pd.DataFrame:
    g = prog.groupby("hours").agg(
        mean_fraction=("fraction", "mean"),
        median_fraction=("fraction", "median"),
        pct_under_half=("fraction", lambda s: 100 * (s < 0.5).mean()),
        total_shortfall_kWh=("shortfall_kWh", "sum"),
    ).reset_index()
    g["schedule"] = label
    return g


# --------------------------------------------------------------------------
# 2. The fix: an explicit early-delivery guarantee
# --------------------------------------------------------------------------
# An earlier version of this analysis shortened each vehicle's deadline by a
# "safety margin" instead. That was wrong: shrinking the window below what a
# port can physically deliver forced the energy target to be trimmed, so the
# robustness metric improved partly because the target had been lowered - a
# comparison that is not like-for-like.
#
# The guarantee constraint (implemented in evopt/model1.py) is the honest
# version: the energy requirement is untouched, and the model is simply
# required to deliver a stated fraction of it within the first H hours.


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--year", type=int, default=2019)
    ap.add_argument("--month", type=int, default=6)
    ap.add_argument("--cap", type=float, default=150.0)
    args = ap.parse_args()

    start, n_days = evopt.month_bounds(args.year, args.month)
    sessions, period_start, n_slots = evopt.load_period(args.site, start, n_days)
    sessions = evopt.to_slots(sessions, period_start, n_slots)
    times = evopt.slot_times(period_start, n_slots)

    print(f"{args.site} {args.year}-{args.month:02d}: {len(sessions)} sessions, "
          f"{sessions['energy_capped'].sum():,.0f} kWh, capacity {args.cap:.0f} kW\n")

    # ---------------- part 1: exposure ----------------
    print("PART 1 - Exposure to an unexpected early departure")
    print("  If a driver is called away after H hours, how much of the energy")
    print("  they needed has actually reached the car?\n")

    naive_power = evopt.naive_baseline(sessions, n_slots)
    opt = evopt.solve_schedule(sessions, times, period_start, args.cap)

    hours = [1, 2, 3, 4, 6]
    prog_naive = delivery_progress(naive_power, sessions, hours)
    prog_opt = delivery_progress(opt["power_matrix"], sessions, hours)

    exposure = pd.concat([
        summarise_exposure(prog_naive, "uncontrolled"),
        summarise_exposure(prog_opt, "optimised"),
    ], ignore_index=True)

    print(f"  {'after':>7} {'uncontrolled':>14} {'optimised':>12} "
          f"{'gap':>8} {'left <50% (opt)':>17}")
    for h in hours:
        a = exposure[(exposure.hours == h) &
                     (exposure.schedule == "uncontrolled")].iloc[0]
        b = exposure[(exposure.hours == h) &
                     (exposure.schedule == "optimised")].iloc[0]
        print(f"  {h:>5}h {100*a.mean_fraction:>13.1f}% "
              f"{100*b.mean_fraction:>11.1f}% "
              f"{100*(b.mean_fraction-a.mean_fraction):>+7.1f}% "
              f"{b.pct_under_half:>16.1f}%")

    exposure.to_csv(OUT / f"robustness_exposure_{args.site}_"
                          f"{args.year}{args.month:02d}.csv", index=False)

    # ---------------- part 2: the guarantee trade-off ----------------
    print("\nPART 2 - Buying robustness with an early-delivery guarantee")
    print("  Require every vehicle to receive at least X% of its energy")
    print("  within the first 2 hours. Energy targets are unchanged.\n")

    base_bill = opt["total_bill"]
    rows = []
    for horizon in (1.0, 2.0):
        for frac in [0.0, 0.3, 0.5, 0.7, 0.9]:
            if frac == 0 and horizon != 1.0:
                continue                      # the no-guarantee case is shared
            g = None if frac == 0 else (horizon, frac)
            try:
                r = evopt.solve_schedule(sessions, times, period_start,
                                         args.cap, guarantee=g)
            except RuntimeError as e:
                # Infeasibility here is informative, not a failure: it means
                # this level of protection cannot be delivered at all within
                # the site's capacity, however you schedule.
                if "Infeasible" in str(e):
                    print(f"  guarantee {frac:>4.0%} by {horizon:.0f}h  "
                          f"INFEASIBLE at {args.cap:.0f} kW - this much "
                          f"protection cannot be bought at any price here")
                    rows.append({
                        "horizon_h": horizon, "guarantee_frac": frac,
                        "feasible": False, "peak_kW": np.nan,
                        "total_bill": np.nan, "extra_cost": np.nan,
                        "mean_frac_1h": np.nan, "mean_frac_2h": np.nan,
                        "pct_under_half_at_1h": np.nan, "unmet_kWh": np.nan,
                        "energy_delivered_kWh": np.nan,
                    })
                    continue
                raise

            pm = delivery_progress(r["power_matrix"], sessions, [1, 2])
            f1 = pm[pm.hours == 1]["fraction"].mean()
            f2 = pm[pm.hours == 2]["fraction"].mean()
            exposed = 100 * (pm[pm.hours == 1]["fraction"] < 0.5).mean()
            rows.append({
                "horizon_h": horizon,
                "guarantee_frac": frac,
                "feasible": True,
                "peak_kW": r["peak_kW"],
                "total_bill": r["total_bill"],
                "extra_cost": r["total_bill"] - base_bill,
                "mean_frac_1h": f1,
                "mean_frac_2h": f2,
                "pct_under_half_at_1h": exposed,
                "unmet_kWh": r["unmet_kWh"],
                "energy_delivered_kWh": r["energy_delivered_kWh"],
            })
            tag = "none" if frac == 0 else f"{frac:.0%} by {horizon:.0f}h"
            print(f"  guarantee {tag:>10}  peak {r['peak_kW']:>6.1f} kW  "
                  f"bill ${r['total_bill']:>9,.2f} "
                  f"(+${r['total_bill']-base_bill:>7,.2f})  "
                  f"by-1h {100*f1:>5.1f}%  by-2h {100*f2:>5.1f}%  "
                  f"stranded {exposed:>5.1f}%  "
                  f"delivered {r['energy_delivered_kWh']:,.0f} kWh")

    sweep = pd.DataFrame(rows)
    sweep.to_csv(OUT / f"robustness_guarantee_{args.site}_"
                       f"{args.year}{args.month:02d}.csv", index=False)

    # Every row must deliver the same total energy - otherwise the robustness
    # gain would just be service being quietly cut, which is the exact error
    # the earlier safety-margin version made.
    ok = sweep[sweep["feasible"]]
    spread = (ok["energy_delivered_kWh"].max()
              - ok["energy_delivered_kWh"].min())
    print(f"\n  Energy delivered varies by {spread:.3f} kWh across all feasible "
          f"rows - {'like-for-like' if spread < 1 else 'NOT like-for-like'}")

    # ---------------- charts ----------------
    FIG.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    for label, color in [("uncontrolled", RUST), ("optimised", TEAL)]:
        d = exposure[exposure.schedule == label]
        ax.plot(d["hours"], 100 * d["mean_fraction"], "o-", color=color,
                linewidth=2.1, markersize=6, label=label)
    ax.set_xlabel("Hours after plugging in")
    ax.set_ylabel("Mean % of needed energy delivered")
    ax.set_ylim(0, 105)
    ax.legend(fontsize=9)
    ax.set_title("Exposure to early departure: the optimised schedule "
                 "deliberately charges later", fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(FIG / f"robustness_exposure_{args.site}_"
                      f"{args.year}{args.month:02d}.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    for horizon, color in ((1.0, TEAL), (2.0, AMBER)):
        d = sweep[(sweep["feasible"]) &
                  ((sweep["horizon_h"] == horizon) |
                   (sweep["guarantee_frac"] == 0))].sort_values("guarantee_frac")
        if d.empty:
            continue
        ax.plot(100 * d["mean_frac_1h"], d["extra_cost"], "o-", color=color,
                linewidth=2.2, markersize=7,
                label=f"guarantee measured at {horizon:.0f}h")
        for _, r in d.iterrows():
            lbl = "none" if r["guarantee_frac"] == 0 else \
                  f"{r['guarantee_frac']:.0%}"
            ax.annotate(lbl, xy=(100 * r["mean_frac_1h"], r["extra_cost"]),
                        xytext=(0, 10), textcoords="offset points",
                        ha="center", fontsize=8.5, color=GREY)
    ax.legend(fontsize=9)
    ax.set_xlabel("Robustness — mean % of needed energy delivered within 1 hour")
    ax.set_ylabel("Extra cost vs the unconstrained optimum ($/month)")
    ax.set_title("The price of robustness: protecting drivers who leave early "
                 "costs money, and this is how much",
                 fontsize=11, loc="left")
    fig.tight_layout()
    fig.savefig(FIG / f"robustness_tradeoff_{args.site}_"
                      f"{args.year}{args.month:02d}.png", dpi=150)
    plt.close(fig)

    print(f"\nSaved -> robustness_exposure_*.csv / .png")
    print(f"Saved -> robustness_guarantee_*.csv, robustness_tradeoff_*.png")


if __name__ == "__main__":
    main()
