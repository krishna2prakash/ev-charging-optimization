"""
Run Model 2 - infrastructure sizing under a capital budget - and then feed
its answer back into Model 1 to check the schedule really exists.

Model 2 uses a relaxed power constraint (each session's minimum sustained
power). That is necessary but not sufficient, so the sizing it returns is an
optimistic bound. Running Model 1 on the chosen infrastructure is what turns
that bound into a verified answer: if Model 1 reports unserved energy, Model
2 was too optimistic and this script says so.

    py run_model2.py --site jpl --year 2019 --month 6 --budget 120000
    py run_model2.py --site jpl --year 2019 --month 6 --sweep
"""

import argparse
import json

import pandas as pd

import evopt


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--year", type=int, default=2019)
    ap.add_argument("--month", type=int, default=6)
    ap.add_argument("--budget", type=float, default=120_000.0,
                    help="capital available, $")
    ap.add_argument("--cap-base", type=float, default=50.0,
                    help="existing site capacity before any upgrade, kW")
    ap.add_argument("--cap-extra", type=float,
                    default=evopt.costs.UPGRADE_EXTRA_KW,
                    help="extra kW unlocked by the upgrade")
    ap.add_argument("--cost-port", type=float, default=evopt.costs.COST_PER_PORT)
    ap.add_argument("--cost-upgrade", type=float,
                    default=evopt.costs.COST_CAPACITY_UPGRADE)
    ap.add_argument("--by-count", action="store_true",
                    help="maximise number of sessions served rather than kWh")
    ap.add_argument("--sweep", action="store_true",
                    help="trace the budget vs served-demand curve")
    return ap.parse_args()


def load(args):
    start, n_days = evopt.month_bounds(args.year, args.month)
    sessions, period_start, n_slots = evopt.load_period(args.site, start, n_days)
    sessions = evopt.to_slots(sessions, period_start, n_slots)
    times = evopt.slot_times(period_start, n_slots)
    return sessions, period_start, n_slots, times, start, n_days


def verify_with_model1(sessions, accepted, times, period_start, capacity):
    """
    Re-solve the accepted sessions as a real scheduling problem. Model 2 only
    checked that average power fits; Model 1 checks that a feasible schedule
    exists slot by slot.
    """
    subset = sessions.loc[accepted].reset_index(drop=True)
    res = evopt.solve_schedule(subset, times, period_start, capacity)
    return subset, res


def main():
    args = parse_args()
    sessions, period_start, n_slots, times, start, n_days = load(args)

    print(f"{args.site} {args.year}-{args.month:02d}: {len(sessions)} sessions, "
          f"{sessions['energy_capped'].sum():,.0f} kWh of real demand")
    print(f"  existing capacity      : {args.cap_base:.0f} kW")
    print(f"  upgrade adds           : {args.cap_extra:.0f} kW "
          f"for ${args.cost_upgrade:,.0f}")
    print(f"  cost per port          : ${args.cost_port:,.0f}")

    common = dict(cap_extra=args.cap_extra, cost_port=args.cost_port,
                  cost_upgrade=args.cost_upgrade,
                  weight_by_energy=not args.by_count)

    if args.sweep:
        budgets = [30_000, 50_000, 75_000, 100_000, 125_000,
                   150_000, 175_000, 200_000]
        print(f"\nBudget sweep ...")
        df = evopt.budget_sweep(sessions, n_slots, args.cap_base, budgets,
                                **common)
        print()
        print(f"{'budget':>10} {'ports':>6} {'upgrade':>8} {'capacity':>9} "
              f"{'spent':>10} {'served':>8} {'gap':>6}")
        for _, r in df.iterrows():
            print(f"${r['budget']:>9,.0f} {r['n_ports']:>6.0f} "
                  f"{'yes' if r['upgrade'] else 'no':>8} "
                  f"{r['capacity_kW']:>7.0f}kW ${r['capital_spent']:>9,.0f} "
                  f"{100*r['served_fraction']:>7.1f}% "
                  f"{100*r['mip_gap_used']:>5.1f}%")
        print("\n  'gap' is the proven optimality tolerance: the true optimum "
              "is\n  within that percentage of the value shown.")
        df.to_csv(evopt.OUTPUTS / f"model2_budget_sweep_{args.site}_"
                                  f"{args.year}{args.month:02d}.csv", index=False)
        print(f"\nSaved -> model2_budget_sweep_"
              f"{args.site}_{args.year}{args.month:02d}.csv")
        return

    print(f"\nModel 2 - sizing under a ${args.budget:,.0f} budget ...")
    r = evopt.solve_sizing(sessions, n_slots, args.budget, args.cap_base,
                           **common)

    print(f"  BUILD                  : {r['n_ports']} ports"
          f"{', + capacity upgrade' if r['upgrade'] else ', no upgrade'}")
    print(f"  resulting capacity     : {r['capacity_kW']:.0f} kW")
    print(f"  capital spent          : ${r['capital_spent']:,.0f} "
          f"of ${r['budget']:,.0f} ({r['budget_used_pct']:.1f}%)")
    print(f"  sessions served        : {r['n_accepted']} of {r['n_sessions']}")
    print(f"  demand served          : {r['served_kWh']:,.0f} of "
          f"{r['total_kWh']:,.0f} kWh ({100*r['served_fraction']:.1f}%)")

    # ---- coupling: does a real schedule exist for what Model 2 accepted? ----
    print(f"\nChecking with Model 1 that a feasible schedule actually exists ...")
    subset, sched = verify_with_model1(sessions, r["accepted"], times,
                                       period_start, r["capacity_kW"])
    print(f"  scheduled peak         : {sched['peak_kW']:.1f} kW "
          f"(capacity {r['capacity_kW']:.0f} kW)")
    print(f"  monthly bill           : ${sched['total_bill']:,.2f}")
    print(f"  unserved energy        : {sched['unmet_kWh']:.3f} kWh")

    if sched["unmet_kWh"] > 1e-3:
        print("  !! Model 2 was OPTIMISTIC: its average-power test passed but")
        print("     no slot-by-slot schedule can deliver all accepted sessions.")
        print("     Treat Model 2's service level as an upper bound.")
    else:
        print("  OK - Model 2's plan is schedulable; its service level is real,")
        print("     not just an average-power approximation.")

    evopt.OUTPUTS.mkdir(parents=True, exist_ok=True)
    tag = f"{args.site}_{args.year}{args.month:02d}"
    out = {k: v for k, v in r.items() if k != "accepted"}
    out["budget_input"] = args.budget
    out["cap_base_kW"] = args.cap_base
    out["schedule_check"] = {
        "peak_kW": sched["peak_kW"],
        "total_bill": sched["total_bill"],
        "unmet_kWh": sched["unmet_kWh"],
        "schedulable": bool(sched["unmet_kWh"] <= 1e-3),
    }
    with open(evopt.OUTPUTS / f"model2_sizing_{tag}.json", "w",
              encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved -> model2_sizing_{tag}.json")


if __name__ == "__main__":
    main()
