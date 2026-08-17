"""
Independent verification of the Model 1 solution.

This deliberately does NOT trust the solver. It takes the schedule the
optimiser produced and re-checks every constraint and every headline number
with plain arithmetic, so the result can be defended without appealing to
"the solver said so".

Every check prints PASS or FAIL with the numbers behind it, so each one can
also be reproduced by hand from outputs/model1_profile.csv.

Run:  py scripts/verify_model1.py --site jpl --date 2019-06-27 --cap 150
"""

import argparse

import numpy as np

import evopt as m1
from evopt import tariff

TOL = 1e-6
results = []


def check(name: str, passed: bool, detail: str):
    results.append(passed)
    mark = "PASS" if passed else "FAIL"
    print(f"  [{mark}] {name}")
    print(f"         {detail}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--date", default="2019-06-27",
                    help="single day to verify (ignored if --month is given)")
    ap.add_argument("--year", type=int, default=None)
    ap.add_argument("--month", type=int, default=None,
                    help="verify a whole billing month instead of one day")
    ap.add_argument("--cap", type=float, default=150.0)
    args = ap.parse_args()

    if args.month is not None:
        year = args.year or 2019
        start, n_days = m1.month_bounds(year, args.month)
        sessions, day_start, n_slots = m1.load_period(args.site, start, n_days)
        label = f"{year}-{args.month:02d} (full month, {n_days} days)"
    else:
        sessions, day_start, n_slots = m1.load_period(args.site, args.date, 1)
        label = args.date

    sessions = m1.to_slots(sessions, day_start, n_slots)
    times = m1.slot_times(day_start, n_slots)

    print(f"\nVerifying Model 1 — {args.site} {label}, "
          f"capacity {args.cap:.0f} kW")
    print(f"  {len(sessions)} sessions over {n_slots} slots")
    print("=" * 68)

    opt = m1.solve_schedule(sessions, times, day_start, args.cap)
    power = opt["power_matrix"]           # sessions x slots, in kW
    per_slot = power.sum(axis=0)          # site draw in each slot

    # ---------------------------------------------------------------
    # 1. Energy conservation - did every car actually get what it needed?
    # ---------------------------------------------------------------
    delivered = power.sum(axis=1) * m1.SLOT_HOURS
    target = sessions["energy_capped"].values
    unmet = target - delivered
    worst = float(np.abs(unmet).max())
    check(
        "Every vehicle received its required energy",
        worst < 1e-4,
        f"largest shortfall across {len(sessions)} vehicles = {worst:.2e} kWh "
        f"(total delivered {delivered.sum():.2f} of {target.sum():.2f} kWh)",
    )

    # ---------------------------------------------------------------
    # 2. Site capacity - is the limit respected in every single slot?
    # ---------------------------------------------------------------
    max_draw = float(per_slot.max())
    check(
        "Site capacity never exceeded",
        max_draw <= args.cap + TOL,
        f"highest site draw = {max_draw:.2f} kW vs limit {args.cap:.0f} kW",
    )

    # ---------------------------------------------------------------
    # 3. Port rating - no single vehicle above its charger's rating
    # ---------------------------------------------------------------
    max_car = float(power.max())
    check(
        "No vehicle exceeds the 6.6 kW port rating",
        max_car <= m1.PORT_KW + TOL,
        f"highest single-vehicle draw = {max_car:.3f} kW",
    )

    # ---------------------------------------------------------------
    # 4. Time windows - nobody charges before arriving or after leaving
    # ---------------------------------------------------------------
    violations = 0
    for idx, (i, row) in enumerate(sessions.iterrows()):
        outside = np.concatenate([
            power[idx, :int(row["slot_start"])],
            power[idx, int(row["slot_end"]):],
        ])
        if outside.size and outside.max() > TOL:
            violations += 1
    check(
        "No vehicle charges outside its plugged-in window",
        violations == 0,
        f"{violations} vehicle(s) charging while disconnected",
    )

    # ---------------------------------------------------------------
    # 5. Reported peak matches the schedule
    # ---------------------------------------------------------------
    check(
        "Reported peak matches the computed schedule",
        abs(max_draw - opt["peak_kW"]) < 1e-6,
        f"recomputed {max_draw:.4f} kW vs reported {opt['peak_kW']:.4f} kW",
    )

    # ---------------------------------------------------------------
    # 6. Demand charge arithmetic - peak x tariff rate
    # ---------------------------------------------------------------
    rate = tariff.demand_rate(day_start.date())
    expected = max_draw * rate
    check(
        "Demand charge = peak x tariff rate",
        abs(expected - opt["demand_charge"]) < 1e-6,
        f"{max_draw:.4f} kW x ${rate}/kW = ${expected:.2f} "
        f"(reported ${opt['demand_charge']:.2f})",
    )

    # ---------------------------------------------------------------
    # 7. Energy cost - re-priced slot by slot from the tariff
    # ---------------------------------------------------------------
    recomputed = sum(tariff.energy_rate(times[t]) * per_slot[t] * m1.SLOT_HOURS
                     for t in range(n_slots))
    check(
        "Energy cost re-priced independently from the tariff",
        abs(recomputed - opt["energy_cost"]) < 1e-6,
        f"recomputed ${recomputed:.4f} vs reported ${opt['energy_cost']:.4f}",
    )

    # ---------------------------------------------------------------
    # 8. Baseline delivers the SAME energy - otherwise the saving is fake
    # ---------------------------------------------------------------
    naive_power = m1.naive_baseline(sessions, n_slots)
    naive_energy = naive_power.sum() * m1.SLOT_HOURS
    opt_energy = power.sum() * m1.SLOT_HOURS
    check(
        "Baseline and optimal deliver the same total energy",
        abs(naive_energy - opt_energy) < 1e-3,
        f"baseline {naive_energy:.2f} kWh vs optimal {opt_energy:.2f} kWh "
        f"- the comparison is like-for-like, not cheaper-because-less-service",
    )

    # ---------------------------------------------------------------
    # 9. Optimal must not cost more than the baseline
    # ---------------------------------------------------------------
    naive = m1.price_schedule(naive_power, times, day_start, False)
    naive_total = (naive["energy_cost"]
                   + naive["demand_charge"])
    opt_total = (opt["energy_cost"]
                 + opt["demand_charge"])
    check(
        "Optimised cost is not worse than the uncontrolled baseline",
        opt_total <= naive_total + TOL,
        f"baseline ${naive_total:.2f} vs optimal ${opt_total:.2f} "
        f"(saving ${naive_total - opt_total:.2f})",
    )

    print("=" * 68)
    if all(results):
        print(f"  ALL {len(results)} CHECKS PASSED\n")
    else:
        print(f"  {results.count(False)} of {len(results)} CHECKS FAILED\n")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
