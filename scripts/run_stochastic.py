"""
Two-stage stochastic infrastructure sizing, with EVPI and VSS.

    py run_stochastic.py --site jpl --year 2019 --month 6 --budget 120000
    py run_stochastic.py --site jpl --year 2019 --month 6 --sweep

Deterministic Model 2 sizes the site against one month of demand as though
that demand were certain. This version commits capital ONCE across many real
days, each of which is a scenario, and maximises EXPECTED served demand.
"""

import argparse
import json

import matplotlib.pyplot as plt
import pandas as pd

import evopt
from evopt import stochastic as sto

TEAL = "#2a6f6c"
RUST = "#b0562a"
AMBER = "#8C6314"
GREY = "#8592a0"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--year", type=int, default=2019)
    ap.add_argument("--month", type=int, default=6)
    ap.add_argument("--budget", type=float, default=120_000.0)
    ap.add_argument("--cap-base", type=float, default=50.0)
    ap.add_argument("--scenarios", type=int, default=12,
                    help="number of real weekdays used as scenarios")
    ap.add_argument("--sweep", action="store_true",
                    help="trace EVPI and VSS across budgets")
    args = ap.parse_args()

    per_regime = max(1, args.scenarios // len(sto.DEMAND_REGIMES))
    days = sto.sample_days_across_regimes(args.site, per_regime=per_regime)
    print(f"Building scenarios spanning every observed demand regime ...")
    scenarios = sto.build_scenarios(args.site, days)

    tot = [s["total_kWh"] for s in scenarios]
    print(f"  {len(scenarios)} scenario days loaded")
    for sc in scenarios:
        print(f"    {sc['day']}  [{sc['regime']:<8}] "
              f"{sc['total_kWh']:>7,.0f} kWh")
    print(f"\n  daily demand ranges {min(tot):,.0f} - {max(tot):,.0f} kWh "
          f"({max(tot)/max(min(tot),1):.1f}x)")
    print(f"  This is the uncertainty a capital decision actually faces: not")
    print(f"  which weekday you get, but which REGIME the asset lives through.")
    print(f"  A planner committing capital in 2019 could not have forecast the")
    print(f"  2020 collapse, and the data contains it.\n")

    kw = dict(cap_extra=evopt.costs.UPGRADE_EXTRA_KW)

    # ---------------- sweep ----------------
    if args.sweep:
        rows = []
        for b in [50_000, 75_000, 100_000, 125_000, 150_000]:
            print(f"  analysing budget ${b:,.0f} ...")
            a = sto.analyse(scenarios, b, args.cap_base, **kw)
            sp = a["stochastic"]
            rows.append({
                "budget": b,
                "n_ports": sp["n_ports"],
                "upgrade": sp["upgrade"],
                "expected_served_kWh": sp["expected_served_kWh"],
                "EVPI_kWh": a["EVPI_kWh"],
                "EVPI_pct": a["EVPI_pct"],
                "VSS_kWh": a["VSS_kWh"],
                "VSS_pct": a["VSS_pct"],
            })
        df = pd.DataFrame(rows)
        print(f"\n{'budget':>10}{'ports':>7}{'upg':>5}{'E[served]':>12}"
              f"{'EVPI':>10}{'VSS':>10}")
        for _, r in df.iterrows():
            print(f"${r['budget']:>9,.0f}{r['n_ports']:>7.0f}"
                  f"{'yes' if r['upgrade'] else 'no':>5}"
                  f"{r['expected_served_kWh']:>11,.0f}k"
                  f"{r['EVPI_pct']:>9.2f}%{r['VSS_pct']:>9.2f}%")
        df.to_csv(evopt.OUTPUTS / f"stochastic_sweep_{args.site}_"
                                  f"{args.year}{args.month:02d}.csv", index=False)

        fig, ax = plt.subplots(figsize=(9.5, 4.4))
        ax.plot(df["budget"] / 1000, df["EVPI_pct"], "o-", color=AMBER,
                linewidth=2.1, label="EVPI — value of a crystal ball")
        ax.plot(df["budget"] / 1000, df["VSS_pct"], "s--", color=TEAL,
                linewidth=2.1, label="VSS — value of the stochastic model")
        ax.set_xlabel("Capital budget ($ thousands)")
        ax.set_ylabel("% of expected served demand")
        ax.legend(fontsize=9)
        ax.set_title("Where uncertainty matters most: both gaps peak where "
                     "the sizing decision is genuinely marginal",
                     fontsize=11, loc="left")
        ax.grid(alpha=.3)
        fig.tight_layout()
        fig.savefig(evopt.FIGURES / f"stochastic_gaps_{args.site}_"
                                    f"{args.year}{args.month:02d}.png", dpi=150)
        plt.close(fig)
        print(f"\nSaved -> stochastic_sweep + stochastic_gaps chart")
        return

    # ---------------- single budget ----------------
    print(f"Solving the two-stage stochastic program "
          f"(budget ${args.budget:,.0f}) ...")
    a = sto.analyse(scenarios, args.budget, args.cap_base, **kw)
    sp, ws, eev, mv = (a["stochastic"], a["wait_and_see"], a["eev"],
                       a["mean_value"])

    print(f"\n  STOCHASTIC SOLUTION (build once, face any day)")
    print(f"    build            : {sp['n_ports']} ports"
          f"{', + upgrade' if sp['upgrade'] else ', no upgrade'}")
    print(f"    capacity         : {sp['capacity_kW']:.0f} kW")
    print(f"    capital          : ${sp['capital_spent']:,.0f}")
    print(f"    E[served]        : {sp['expected_served_kWh']:,.1f} kWh/day")
    print(f"    solved to        : {100*sp['mip_gap_used']:.1f}% gap")

    print(f"\n  Per-scenario service under that single plan:")
    for r in sp["per_scenario"]:
        print(f"    {r['day']}  [{r.get('regime',''):<8}] "
              f"{r['served_kWh']:>7,.0f} of {r['total_kWh']:>7,.0f} kWh  "
              f"({100*r['served_frac']:>5.1f}%)")

    print(f"\n  WAIT-AND-SEE (a different, ideal build for each day)")
    print(f"    E[served]        : {ws['ws_value']:,.1f} kWh/day")
    print(f"    ports chosen per day: "
          f"{[r['n_ports'] for r in ws['per_scenario']]}")

    print(f"\n  MEAN-VALUE PLAN (size for one 'average' day, then live with it)")
    print(f"    representative day: {mv['rep_day']}")
    print(f"    build            : {mv['n_ports']} ports"
          f"{', + upgrade' if mv['upgrade'] else ', no upgrade'}")
    print(f"    E[served]        : {eev['expected_served_kWh']:,.1f} kWh/day")

    for w in a.get("warnings", []):
        print(f"\n  !! {w}")

    print(f"\n  EVPI = {a['EVPI_kWh']:,.1f} kWh/day ({a['EVPI_pct']:.2f}%)")
    print(f"    What perfect foresight of the day would be worth. It is the")
    print(f"    ceiling on any forecasting effort - no predictor can beat it.")
    print(f"\n  VSS  = {a['VSS_kWh']:,.1f} kWh/day ({a['VSS_pct']:.2f}%)")
    print(f"    What the stochastic model gains over sizing for an average")
    print(f"    day. This is the payoff for doing stochastic programming at")
    print(f"    all rather than planning on a single representative case.")

    out = {
        "site": args.site, "year": args.year, "month": args.month,
        "budget": args.budget, "cap_base_kW": args.cap_base,
        "n_scenarios": len(scenarios),
        "stochastic": {k: v for k, v in sp.items() if k != "per_scenario"},
        "per_scenario": sp["per_scenario"],
        "ws_value_kWh": ws["ws_value"],
        "mean_value_plan": mv,
        "eev_kWh": eev["expected_served_kWh"],
        "EVPI_kWh": a["EVPI_kWh"], "EVPI_pct": a["EVPI_pct"],
        "VSS_kWh": a["VSS_kWh"], "VSS_pct": a["VSS_pct"],
    }
    path = (evopt.OUTPUTS /
            f"stochastic_{args.site}_{args.year}{args.month:02d}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved -> {path.name}")


if __name__ == "__main__":
    main()
