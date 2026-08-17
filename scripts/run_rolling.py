"""
How much is knowing the future actually worth?

Compares four ways of running the same site on the same real sessions:

    naive              charge everyone at full power on arrival
    rolling (forecast) re-decide every 15 min using only what is known now
    perfect foresight  Model 1, told every departure time in advance

The gap between the last two is the VALUE OF INFORMATION - the part of
Model 1's saving that exists only because it was allowed to see the future,
and which no real controller can capture.

Run:  py run_rolling.py --site jpl --year 2019 --month 6 --cap 150
      py run_rolling.py --site jpl --date 2019-06-27 --days 1
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import evopt

OUT = evopt.OUTPUTS
FIG = evopt.FIGURES

TEAL = "#2a6f6c"
RUST = "#b0562a"
AMBER = "#8C6314"
GREY = "#8592a0"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--date", default="2019-06-27")
    ap.add_argument("--days", type=int, default=1)
    ap.add_argument("--year", type=int, default=2019)
    ap.add_argument("--month", type=int)
    ap.add_argument("--cap", type=float, default=150.0)
    ap.add_argument("--lookahead", type=float, default=8.0,
                    help="planning window in hours")
    args = ap.parse_args()

    if args.month:
        start, n_days = evopt.month_bounds(args.year, args.month)
        label = f"{args.year}-{args.month:02d}"
    else:
        start, n_days = args.date, args.days
        label = f"{args.date} (+{n_days}d)"

    sessions, period_start, n_slots = evopt.load_period(args.site, start, n_days)
    sessions = evopt.to_slots(sessions, period_start, n_slots)
    times = evopt.slot_times(period_start, n_slots)
    required = sessions["energy_capped"].sum()

    print(f"{args.site} {label}: {len(sessions)} sessions, {n_slots} slots, "
          f"{required:,.0f} kWh required, capacity {args.cap:.0f} kW\n")

    rows = []

    # ---- 1. naive ----
    naive_power = evopt.naive_baseline(sessions, n_slots)
    naive = evopt.price_schedule(naive_power, times, period_start)
    rows.append({
        "policy": "naive (full power on arrival)",
        "knows_future": "no",
        "peak_kW": naive["peak_kW"],
        "total_bill": naive["total_bill"],
        "delivered_kWh": naive["energy_delivered_kWh"],
        "unmet_kWh": max(required - naive["energy_delivered_kWh"], 0.0),
    })

    # ---- 2. rolling horizon, several forecasts ----
    for pred, desc in [
        ("conservative", "rolling — assume they leave within the hour"),
        ("typical", "rolling — assume a typical stay"),
        ("optimistic", "rolling — assume a long stay"),
    ]:
        print(f"  simulating {pred} ...")
        r = evopt.simulate_rolling(sessions, times, period_start, args.cap,
                                   predictor=pred, lookahead_h=args.lookahead)
        priced = evopt.price_schedule(r["power_matrix"], times, period_start)
        rows.append({
            "policy": desc,
            "knows_future": "no",
            "peak_kW": priced["peak_kW"],
            "total_bill": priced["total_bill"],
            "delivered_kWh": r["delivered_kWh"],
            "unmet_kWh": r["unmet_kWh"],
        })

    # ---- 3. perfect foresight ----
    print("  solving perfect foresight ...")
    opt = evopt.solve_schedule(sessions, times, period_start, args.cap)
    rows.append({
        "policy": "perfect foresight (Model 1)",
        "knows_future": "YES",
        "peak_kW": opt["peak_kW"],
        "total_bill": opt["total_bill"],
        "delivered_kWh": opt["energy_delivered_kWh"],
        "unmet_kWh": opt["unmet_kWh"],
    })

    df = pd.DataFrame(rows)
    df["service_pct"] = 100 * df["delivered_kWh"] / required

    print(f"\n{'policy':<44}{'future?':>8}{'peak':>9}{'bill':>12}"
          f"{'served':>9}{'unmet kWh':>11}")
    print("-" * 93)
    for _, r in df.iterrows():
        print(f"{r['policy']:<44}{r['knows_future']:>8}"
              f"{r['peak_kW']:>8.1f}kW${r['total_bill']:>11,.0f}"
              f"{r['service_pct']:>8.1f}%{r['unmet_kWh']:>11,.1f}")

    # ---- the headline: how much of the saving survives reality? ----
    # Every policy is measured against the same naive baseline, because that
    # is what a site does today. Perfect foresight sets the ceiling; the
    # rolling policies show how much of that ceiling a controller that cannot
    # see the future actually reaches, and what service it gives up doing so.
    naive_bill = df[df.policy.str.startswith("naive")].iloc[0]["total_bill"]
    fore = df[df.policy.str.startswith("perfect")].iloc[0]
    max_saving = naive_bill - fore["total_bill"]

    print(f"\n  Perfect foresight saves ${max_saving:,.0f} against naive "
          f"charging — the theoretical ceiling.")
    print(f"  How much of that does each realistic controller capture?\n")
    print(f"  {'controller':<40}{'saving':>11}{'captured':>11}{'service':>10}")
    print("  " + "-" * 70)
    for _, r in df[df.policy.str.startswith("rolling")].iterrows():
        sv = naive_bill - r["total_bill"]
        print(f"  {r['policy'].replace('rolling — ',''):<40}"
              f"${sv:>10,.0f}{100*sv/max_saving:>10.0f}%"
              f"{r['service_pct']:>9.1f}%")

    print("\n  Read this as a trade-off, not a ranking: the cheapest rolling")
    print("  policies are cheap partly because they serve less demand. The")
    print("  gap to perfect foresight is the price of not knowing the future.")

    OUT.mkdir(parents=True, exist_ok=True)
    tag = f"{args.site}_{start}_{n_days}d"
    df.to_csv(OUT / f"rolling_comparison_{tag}.csv", index=False)

    # ---- chart: cost vs service ----
    FIG.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for _, r in df.iterrows():
        color = TEAL if r["knows_future"] == "YES" else (
            RUST if r["policy"].startswith("naive") else AMBER)
        ax.scatter(r["service_pct"], r["total_bill"], s=140, color=color,
                   zorder=3, edgecolor="white", linewidth=1.4)
        ax.annotate(r["policy"].replace("rolling — ", ""),
                    xy=(r["service_pct"], r["total_bill"]),
                    xytext=(0, 13), textcoords="offset points",
                    ha="center", fontsize=8.5, color=GREY)
    ax.set_xlabel("Demand actually served (%)")
    ax.set_ylabel("Monthly bill ($)")
    ax.set_title("Not knowing the future costs money, service, or both",
                 fontsize=11, loc="left")
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(FIG / f"rolling_tradeoff_{tag}.png", dpi=150)
    plt.close(fig)

    print(f"\nSaved -> rolling_comparison_{tag}.csv")
    print(f"Saved -> rolling_tradeoff_{tag}.png")


if __name__ == "__main__":
    main()
