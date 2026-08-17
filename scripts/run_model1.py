"""
Run Model 1 - the optimal EV charging schedule - and compare it against
uncontrolled "dumb charging" on the same real sessions and the same real
SCE tariff.

The horizon is a parameter. One day shows the shape of a schedule; a full
billing month is what the tariff actually charges for, because the demand
charge is levied once per month on the single highest interval in it.

    py run_model1.py --site jpl --date 2019-06-27
    py run_model1.py --site jpl --year 2019 --month 6
    py run_model1.py --site jpl --month 6 --milp
"""

import argparse
import json

import pandas as pd

import evopt


def report(label: str, res: dict, cap: float | None = None):
    print(f"\n{label}")
    print(f"  peak demand   : {res['peak_kW']:.1f} kW")
    print(f"  energy cost   : ${res['energy_cost']:,.2f}")
    print(f"  demand charge : ${res['demand_charge']:,.2f}")
    print(f"  TOTAL BILL    : ${res['total_bill']:,.2f}")
    if "unmet_kWh" in res:
        print(f"  unmet energy  : {res['unmet_kWh']:.3f} kWh")
    if cap is not None and res["peak_kW"] > cap:
        print(f"  !! exceeds the {cap:.0f} kW site capacity by "
              f"{res['peak_kW'] - cap:.1f} kW - an uncontrolled site would trip "
              f"its protection or need a far larger connection")


def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--date", default="2019-06-27", help="first day of the horizon")
    ap.add_argument("--days", type=int, default=1, help="horizon length in days")
    ap.add_argument("--year", type=int, default=2019,
                    help="use with --month for a whole month")
    ap.add_argument("--month", type=int, help="model a full billing month")
    ap.add_argument("--cap", type=float, default=150.0, help="site capacity, kW")
    ap.add_argument("--include-trd", action="store_true",
                    help="also charge Time-Related Demand on the peak")
    ap.add_argument("--milp", action="store_true",
                    help="enforce the J1772 minimum charging power")
    ap.add_argument("--max-interruptions", type=int,
                    help="cap charging interruptions per vehicle (implies --milp)")
    return ap.parse_args()


def save_outputs(args, start, n_days, sessions, times, n_slots,
                 naive, opt, milp, saving, pct, peak_cut):
    evopt.OUTPUTS.mkdir(parents=True, exist_ok=True)

    def strip(d):
        return {k: v for k, v in d.items()
                if k not in ("power_matrix", "per_slot_kW",
                             "capacity_duals", "energy_duals")}

    summary = {
        "site": args.site, "start": start, "n_days": n_days,
        "capacity_kW": args.cap, "n_sessions": int(len(sessions)),
        "energy_kWh": float(sessions["energy_capped"].sum()),
        "naive": strip(naive), "optimal": strip(opt),
        "saving_usd": float(saving), "saving_pct": float(pct),
        "peak_reduction_kW": float(peak_cut),
    }
    if milp is not None:
        summary["milp"] = strip(milp)
        summary["integrality_gap_usd"] = float(milp["objective"] - opt["objective"])

    tag = f"{args.site}_{start}_{n_days}d"
    with open(evopt.OUTPUTS / f"model1_summary_{tag}.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    pd.DataFrame({
        "slot": range(n_slots),
        "time": [t.strftime("%Y-%m-%d %H:%M") for t in times],
        "tou_period": [evopt.tariff.get_tou_period(t) for t in times],
        "rate_usd_per_kWh": [evopt.tariff.energy_rate(t) for t in times],
        "naive_kW": naive["per_slot_kW"],
        "optimal_kW": opt["per_slot_kW"],
        "capacity_shadow_price": [opt["capacity_duals"].get(t)
                                  for t in range(n_slots)],
    }).to_csv(evopt.OUTPUTS / f"model1_profile_{tag}.csv", index=False)

    print(f"\nSaved -> model1_summary_{tag}.json")
    print(f"Saved -> model1_profile_{tag}.csv")


def main():
    args = parse_args()

    if args.month:
        start, n_days = evopt.month_bounds(args.year, args.month)
        label = f"{args.year}-{args.month:02d} (full month)"
    else:
        start, n_days = args.date, args.days
        label = args.date if n_days == 1 else f"{args.date} +{n_days}d"

    print(f"Loading {args.site} — {label} ...")
    sessions, period_start, n_slots = evopt.load_period(args.site, start, n_days)
    sessions = evopt.to_slots(sessions, period_start, n_slots)
    times = evopt.slot_times(period_start, n_slots)

    print(f"  {len(sessions)} sessions, {n_slots} slots, "
          f"{int(sessions['n_slots'].sum()):,} power variables")
    print(f"  energy to deliver: {sessions['energy_capped'].sum():,.1f} kWh")
    trimmed = sessions["energy_trimmed"].sum()
    if trimmed > 0.05:
        n = int((sessions["energy_trimmed"] > 1e-6).sum())
        print(f"  NOTE: {n} session(s) wanted more than a {evopt.PORT_KW} kW port "
              f"can deliver while connected; targets capped, "
              f"{trimmed:.1f} kWh trimmed")
    print(f"  demand charge rate: "
          f"${evopt.tariff.demand_rate(period_start.date(), args.include_trd):.2f}/kW")

    naive = evopt.price_schedule(evopt.naive_baseline(sessions, n_slots),
                                 times, period_start, args.include_trd)
    report("Uncontrolled baseline ('dumb charging')", naive, args.cap)

    opt = evopt.solve_schedule(sessions, times, period_start, args.cap,
                               args.include_trd)
    report(f"Model 1 optimal (capacity {args.cap:.0f} kW)", opt)

    saving = naive["total_bill"] - opt["total_bill"]
    pct = 100 * saving / naive["total_bill"] if naive["total_bill"] else 0
    peak_cut = naive["peak_kW"] - opt["peak_kW"]
    print(f"\n  Peak reduction : {peak_cut:.1f} kW "
          f"({100 * peak_cut / naive['peak_kW']:.1f}%)")
    print(f"  SAVING         : ${saving:,.2f}  ({pct:.1f}%)")
    if n_days < 28:
        print("  NOTE: horizon is shorter than a billing month, so the demand")
        print("        charge shown is what this period WOULD set if it were the")
        print("        month's worst. Use --month for a true monthly bill.")

    milp = None
    if args.milp or args.max_interruptions is not None:
        milp = evopt.solve_schedule(sessions, times, period_start, args.cap,
                                    args.include_trd,
                                    min_power=evopt.MIN_POWER_KW,
                                    max_interruptions=args.max_interruptions)
        report(f"MILP variant ({milp['n_binaries']} binaries, "
               f"{milp['total_switches']} on/off switches)", milp)
        gap = milp["objective"] - opt["objective"]
        print(f"\n  LP relaxation  : ${opt['objective']:,.2f}  (lower bound)")
        print(f"  MILP           : ${milp['objective']:,.2f}")
        print(f"  INTEGRALITY GAP: ${gap:,.2f} "
              f"({100 * gap / opt['objective']:.2f}%)")

    save_outputs(args, start, n_days, sessions, times, n_slots,
                 naive, opt, milp, saving, pct, peak_cut)


if __name__ == "__main__":
    main()
