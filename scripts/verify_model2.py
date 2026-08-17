"""
Independent verification of the Model 2 sizing solution.

Like verify_model1.py, this deliberately does NOT trust the solver. It takes
the infrastructure plan Model 2 returned and re-checks every constraint with
plain arithmetic, then checks the economic sanity of the answer.

Run:  py verify_model2.py --site jpl --year 2019 --month 6 --budget 120000
"""

import argparse

import evopt
from evopt.model2 import distinct_active_sets

TOL = 1e-6
results = []


def check(name: str, passed: bool, detail: str):
    results.append(passed)
    print(f"  [{'PASS' if passed else 'FAIL'}] {name}")
    print(f"         {detail}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--year", type=int, default=2019)
    ap.add_argument("--month", type=int, default=6)
    ap.add_argument("--budget", type=float, default=120_000.0)
    ap.add_argument("--cap-base", type=float, default=50.0)
    args = ap.parse_args()

    start, n_days = evopt.month_bounds(args.year, args.month)
    sessions, period_start, n_slots = evopt.load_period(args.site, start, n_days)
    sessions = evopt.to_slots(sessions, period_start, n_slots).reset_index(drop=True)
    times = evopt.slot_times(period_start, n_slots)

    print(f"\nVerifying Model 2 — {args.site} {args.year}-{args.month:02d}, "
          f"budget ${args.budget:,.0f}, base capacity {args.cap_base:.0f} kW")
    print(f"  {len(sessions)} sessions over {n_slots} slots")
    print("=" * 70)

    r = evopt.solve_sizing(sessions, n_slots, args.budget, args.cap_base)
    n, y = r["n_ports"], r["upgrade"]
    accepted = set(r["accepted"])
    capacity = r["capacity_kW"]

    cost_port = evopt.costs.COST_PER_PORT
    cost_upg = evopt.costs.COST_CAPACITY_UPGRADE
    cap_extra = evopt.costs.UPGRADE_EXTRA_KW

    # ---------------------------------------------------------------
    # 1. Budget constraint
    # ---------------------------------------------------------------
    spent = cost_port * n + cost_upg * y
    check("Capital spend is within budget",
          spent <= args.budget + TOL,
          f"{n} ports x ${cost_port:,.0f} + upgrade({y}) x ${cost_upg:,.0f} "
          f"= ${spent:,.0f} <= ${args.budget:,.0f}")

    # ---------------------------------------------------------------
    # 2. Reported spend matches recomputed spend
    # ---------------------------------------------------------------
    check("Reported capital spend matches arithmetic",
          abs(spent - r["capital_spent"]) < TOL,
          f"recomputed ${spent:,.2f} vs reported ${r['capital_spent']:,.2f}")

    # ---------------------------------------------------------------
    # 3. Capacity follows from the upgrade decision
    # ---------------------------------------------------------------
    expected_cap = args.cap_base + cap_extra * y
    check("Capacity equals base + upgrade",
          abs(expected_cap - capacity) < TOL,
          f"{args.cap_base:.0f} + {cap_extra:.0f} x {y} = {expected_cap:.0f} kW "
          f"(reported {capacity:.0f} kW)")

    # ---------------------------------------------------------------
    # 4. Port constraint in EVERY slot (not just the sampled ones)
    # ---------------------------------------------------------------
    active = evopt.active_sessions_by_slot(sessions, n_slots)
    worst_slot, worst_count = None, -1
    for t, members in active.items():
        cnt = sum(1 for i in members if i in accepted)
        if cnt > worst_count:
            worst_count, worst_slot = cnt, t
    check("Ports never oversubscribed in any slot",
          worst_count <= n,
          f"busiest slot {worst_slot} ({times[worst_slot]:%a %d %b %H:%M}) has "
          f"{worst_count} accepted sessions vs {n} ports")

    # The objective maximises served demand and puts no cost on capital, so
    # among plans serving the same demand it is indifferent to price. If that
    # degeneracy ever bit, we would see purchased ports idle at every slot.
    check("No purchased port is left permanently idle",
          n - worst_count == 0,
          f"{n} ports bought, {worst_count} in use at the busiest slot "
          f"({n - worst_count} idle)")

    # ---------------------------------------------------------------
    # 5. Power constraint in EVERY slot
    # ---------------------------------------------------------------
    dwell_h = sessions["n_slots"] * evopt.SLOT_HOURS
    p_min = (sessions["energy_capped"] / dwell_h).clip(upper=evopt.PORT_KW)
    worst_p, worst_pt = -1.0, None
    for t, members in active.items():
        load = sum(p_min[i] for i in members if i in accepted)
        if load > worst_p:
            worst_p, worst_pt = load, t
    check("Minimum-power demand fits within capacity in every slot",
          worst_p <= capacity + 1e-6,
          f"heaviest slot needs {worst_p:.2f} kW vs {capacity:.0f} kW capacity")

    # ---------------------------------------------------------------
    # 6. Served energy matches the accepted set
    # ---------------------------------------------------------------
    served = sessions.loc[sorted(accepted), "energy_capped"].sum()
    check("Reported served energy matches the accepted sessions",
          abs(served - r["served_kWh"]) < 1e-3,
          f"recomputed {served:,.2f} kWh vs reported {r['served_kWh']:,.2f} kWh")

    # ---------------------------------------------------------------
    # 7. Ports never exceed the physical site limit
    # ---------------------------------------------------------------
    check("Ports within the physical site limit",
          n <= r["n_max"],
          f"{n} ports <= {r['n_max']} parking spaces "
          f"(= observed maximum concurrency)")

    # ---------------------------------------------------------------
    # 8. THE COUPLING: does a real schedule exist for the accepted set?
    # ---------------------------------------------------------------
    subset = sessions.loc[sorted(accepted)].reset_index(drop=True)
    sched = evopt.solve_schedule(subset, times, period_start, capacity)
    check("Model 1 finds a feasible schedule for the accepted sessions",
          sched["unmet_kWh"] <= 1e-3,
          f"peak {sched['peak_kW']:.1f} kW within {capacity:.0f} kW, "
          f"unserved {sched['unmet_kWh']:.4f} kWh")

    # ---------------------------------------------------------------
    # 9. ECONOMIC SANITY: more budget can never serve less
    # ---------------------------------------------------------------
    print("\n  Monotonicity probe (a larger budget must not serve less) ...")
    lo = evopt.solve_sizing(sessions, n_slots, args.budget * 0.75, args.cap_base)
    hi = evopt.solve_sizing(sessions, n_slots, args.budget * 1.25, args.cap_base)
    mono = (lo["served_fraction"] <= r["served_fraction"] + 0.011
            <= hi["served_fraction"] + 0.022)
    check("Served demand is non-decreasing in budget",
          mono,
          f"${args.budget*0.75:,.0f} -> {100*lo['served_fraction']:.1f}%, "
          f"${args.budget:,.0f} -> {100*r['served_fraction']:.1f}%, "
          f"${args.budget*1.25:,.0f} -> {100*hi['served_fraction']:.1f}%  "
          f"(1% MIP gap tolerance allowed)")

    print("=" * 70)
    if all(results):
        print(f"  ALL {len(results)} CHECKS PASSED\n")
    else:
        print(f"  {results.count(False)} of {len(results)} CHECKS FAILED\n")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
