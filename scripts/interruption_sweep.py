"""
How much does smooth charging cost?

The LP is free to chop a vehicle's charging into as many fragments as it
likes. Real hardware and real drivers dislike that. This sweeps the cap on
interruptions per vehicle and measures what smoothness costs, producing the
integrality-gap curve for the report.

Run:  py scripts/interruption_sweep.py --site jpl --date 2019-06-27 --cap 150
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

import evopt as m1

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
FIG = OUT / "figures"

TEAL = "#2a6f6c"
RUST = "#b0562a"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--date", default="2019-06-27")
    ap.add_argument("--cap", type=float, default=150.0)
    args = ap.parse_args()

    sessions, day_start, n_slots = m1.load_period(args.site, args.date, 1)
    sessions = m1.to_slots(sessions, day_start, n_slots)
    times = m1.slot_times(day_start, n_slots)

    print(f"{args.site} {args.date}: {len(sessions)} sessions, "
          f"capacity {args.cap:.0f} kW\n")

    # The effects here are fractions of a percent, so the solver's own MIP gap
    # tolerance must be far tighter than the effect being measured - otherwise
    # we report solver slop as economics. 1e-9 makes branch-and-bound explode
    # on this model; 1e-6 is still three orders of magnitude below the ~0.1%
    # effects we are looking for.
    TIGHT_GAP = 1e-6

    lp = m1.solve_schedule(sessions, times, day_start, args.cap)
    lp_obj = lp["objective"]
    print(f"LP relaxation (no integer structure): ${lp_obj:.2f}")
    print(f"  peak {lp['peak_kW']:.1f} kW\n")

    rows = [{
        "limit": "LP (no limit)",
        "k": None,
        "objective": lp_obj,
        "gap_usd": 0.0,
        "gap_pct": 0.0,
        "peak_kW": lp["peak_kW"],
        "switches": None,
        "unmet_kWh": lp["unmet_kWh"],
    }]

    for k in [0, 1, 2, 3, 5, 10]:
        # k=0 is the tightest possible restriction (one continuous burst per
        # vehicle). If even that attains the LP lower bound, every larger k
        # must attain it too - a less constrained problem cannot be worse -
        # so there is nothing left to discover and we stop rather than burn
        # branch-and-bound effort proving a foregone conclusion.
        if rows[-1]["k"] == 0 and abs(rows[-1]["gap_usd"]) < 1e-6:
            print(f"  k=0 already attains the LP bound, so every k>0 must too "
                  f"- skipping k={k} onwards (proved, not assumed)")
            break

        res = m1.solve_schedule(sessions, times, day_start, args.cap,
                                min_power=m1.MIN_POWER_KW,
                                max_interruptions=k,
                                mip_gap=TIGHT_GAP, time_limit=600)
        gap = res["objective"] - lp_obj
        rows.append({
            "limit": f"max {k} interruption(s)",
            "k": k,
            "objective": res["objective"],
            "gap_usd": gap,
            "gap_pct": 100 * gap / lp_obj if lp_obj else 0,
            "peak_kW": res["peak_kW"],
            "switches": res["total_switches"],
            "unmet_kWh": res["unmet_kWh"],
        })
        print(f"  k={k:<3} objective ${res['objective']:>9.2f}  "
              f"gap ${gap:>7.2f} ({100*gap/lp_obj:>5.2f}%)  "
              f"peak {res['peak_kW']:>6.1f} kW  "
              f"switches {res['total_switches']:>4}  "
              f"unmet {res['unmet_kWh']:.3f} kWh")

    df = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "interruption_sweep.csv", index=False)

    # Sanity check. Allowing MORE interruptions can only ever help, so the
    # objective must be non-increasing in k, and every point must sit at or
    # above the LP relaxation. A violation means the solver stopped early
    # rather than that we found something interesting.
    d = df[df["k"].notna()].sort_values("k")
    objs = d["objective"].tolist()
    violations = [(d["k"].iloc[j], objs[j], objs[j + 1])
                  for j in range(len(objs) - 1) if objs[j + 1] > objs[j] + 1e-6]
    if violations:
        print("\n  !! MONOTONICITY VIOLATED - results are not trustworthy:")
        for k, a, b_ in violations:
            print(f"     k={k:.0f} gives ${a:.2f} but k={k+1:.0f} gives ${b_:.2f}")
        print("     Tighten the solver MIP gap further before reporting these.")
    elif (d["objective"] < lp_obj - 1e-6).any():
        print("\n  !! A MILP objective fell below the LP relaxation - impossible;"
              " check the formulation.")
    else:
        print("\n  monotonicity check passed (objective non-increasing in k,"
              " all >= LP bound)")

    # ---- chart ----
    FIG.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")

    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.plot(d["k"], d["gap_usd"], "o-", color=TEAL, linewidth=2,
            label="Extra cost vs LP relaxation ($)")
    ax.set_xlabel("Interruptions allowed per vehicle", fontsize=10)
    ax.set_ylabel("Integrality gap ($)", fontsize=10, color=TEAL)
    ax.tick_params(axis="y", labelcolor=TEAL)
    ax.axhline(0, color="grey", linewidth=0.8, linestyle=":")

    ax2 = ax.twinx()
    ax2.plot(d["k"], d["switches"], "s--", color=RUST, linewidth=1.8,
             label="Total on/off switches")
    ax2.set_ylabel("Total on/off switches across all vehicles",
                   fontsize=10, color=RUST)
    ax2.tick_params(axis="y", labelcolor=RUST)

    ax.set_title("The price of smooth charging: allowing fewer interruptions "
                 "costs more", fontsize=11, loc="left")
    lines = ax.get_lines()[:1] + ax2.get_lines()[:1]
    ax.legend(lines, [l.get_label() for l in lines], loc="upper right",
              fontsize=9)
    fig.tight_layout()
    fig.savefig(FIG / f"interruption_tradeoff_{args.site}_{args.date}.png",
                dpi=150)
    plt.close(fig)

    print(f"\nSaved -> {OUT/'interruption_sweep.csv'}")
    print(f"Saved -> interruption_tradeoff_{args.site}_{args.date}.png")


if __name__ == "__main__":
    main()
