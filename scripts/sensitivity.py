"""
Sensitivity analysis for Model 1, formatted to match Excel Solver's
Sensitivity Report - the format taught in this course.

Excel Solver produces two tables:

  Variable Cells : Final Value | Reduced Cost | Objective Coefficient
                   | Allowable Increase | Allowable Decrease
  Constraints    : Final Value | Shadow Price | Constraint R.H. Side
                   | Allowable Increase | Allowable Decrease

PuLP exposes shadow prices and reduced costs, but not the allowable
ranges. We therefore build the model with PuLP, hand it to HiGHS as an
MPS file, and use the HiGHS ranging API to recover the allowable
increase/decrease for both objective coefficients (cost ranging) and
right-hand sides (RHS ranging).

Run:  py scripts/sensitivity.py --site jpl --date 2019-06-27 --cap 78
"""

import argparse
import tempfile
from pathlib import Path

import highspy
import numpy as np
import pandas as pd
import pulp

import evopt as m1
from evopt import tariff

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS = ROOT / "outputs"

INF = highspy.kHighsInf


def build_pulp_model(sessions, times, day_start, cap_max, include_trd=False):
    """Same formulation as Model 1, returned unsolved with handles we need."""
    prob = pulp.LpProblem("EV_Charging_Schedule", pulp.LpMinimize)

    r = {}
    for i, row in sessions.iterrows():
        for t in range(int(row["slot_start"]), int(row["slot_end"])):
            r[(i, t)] = pulp.LpVariable(f"r_{i}_{t}", lowBound=0, upBound=m1.PORT_KW)

    p_peak = pulp.LpVariable("P_peak", lowBound=0)
    u = {i: pulp.LpVariable(f"u_{i}", lowBound=0) for i in sessions.index}

    d_rate = tariff.demand_rate(day_start.date(), include_trd=include_trd)

    prob += (
        pulp.lpSum(tariff.energy_rate(times[t]) * r[(i, t)] * m1.SLOT_HOURS
                   for (i, t) in r)
        + d_rate * p_peak
        + m1.VOLL * pulp.lpSum(u.values())
    ), "Total_Cost"

    row_names = []
    for t in range(len(times)):
        in_slot = [r[(i, tt)] for (i, tt) in r if tt == t]
        if not in_slot:
            continue
        prob += pulp.lpSum(in_slot) <= cap_max, f"capacity_slot_{t}"
        row_names.append(("capacity", t, cap_max))
        prob += pulp.lpSum(in_slot) <= p_peak, f"peak_link_slot_{t}"
        row_names.append(("peak_link", t, 0.0))

    for i, row in sessions.iterrows():
        terms = [r[(i, t)] * m1.SLOT_HOURS
                 for t in range(int(row["slot_start"]), int(row["slot_end"]))]
        prob += (pulp.lpSum(terms) + u[i] == row["energy_capped"],
                 f"energy_session_{i}")
        row_names.append(("energy", i, float(row["energy_capped"])))

    return prob, row_names


def solve_with_ranging(prob):
    """Write the model to MPS, solve in HiGHS, and pull ranging information."""
    with tempfile.TemporaryDirectory() as td:
        mps_path = str(Path(td) / "model.mps")
        prob.writeMPS(mps_path)

        h = highspy.Highs()
        h.setOptionValue("output_flag", False)
        h.readModel(mps_path)
        h.run()

        status = h.getModelStatus()
        if h.modelStatusToString(status) != "Optimal":
            raise RuntimeError(f"HiGHS status: {h.modelStatusToString(status)}")

        sol = h.getSolution()
        lp = h.getLp()
        col_names = [h.getColName(i)[1] for i in range(lp.num_col_)]
        row_names = [h.getRowName(i)[1] for i in range(lp.num_row_)]

        status_rg, ranging = h.getRanging()
        if not ranging.valid:
            raise RuntimeError("HiGHS returned no valid ranging information")

        return {
            "objective": h.getObjectiveValue(),
            "col_names": col_names,
            "row_names": row_names,
            "col_value": np.array(sol.col_value),
            "col_dual": np.array(sol.col_dual),      # reduced costs
            "row_value": np.array(sol.row_value),
            "row_dual": np.array(sol.row_dual),      # shadow prices
            "col_cost": np.array(lp.col_cost_),
            "row_lower": np.array(lp.row_lower_),
            "row_upper": np.array(lp.row_upper_),
            "ranging": ranging,
        }


def _delta_up(range_value: float, current: float) -> float:
    """Allowable Increase = (upper end of the range) - (current value)."""
    if not np.isfinite(range_value):
        return np.inf
    return max(0.0, range_value - current)


def _delta_dn(range_value: float, current: float) -> float:
    """Allowable Decrease = (current value) - (lower end of the range)."""
    if not np.isfinite(range_value):
        return np.inf
    return max(0.0, current - range_value)


def excel_style_reports(res):
    """Produce the two Excel-Solver-shaped tables."""
    rg = res["ranging"]
    cost_dn = np.array(rg.col_cost_dn.value_)
    cost_up = np.array(rg.col_cost_up.value_)
    rhs_dn = np.array(rg.row_bound_dn.value_)
    rhs_up = np.array(rg.row_bound_up.value_)

    # ---------------- Variable Cells ----------------
    # Cost ranging: the range over which an objective coefficient may move
    # with the current optimal basis (hence the solution) unchanged.
    var_rows = []
    for j, name in enumerate(res["col_names"]):
        cost = float(res["col_cost"][j])
        var_rows.append({
            "Cell": name,
            "Final Value": float(res["col_value"][j]),
            "Reduced Cost": float(res["col_dual"][j]),
            "Objective Coefficient": cost,
            "Allowable Increase": _delta_up(cost_up[j], cost),
            "Allowable Decrease": _delta_dn(cost_dn[j], cost),
        })
    var_df = pd.DataFrame(var_rows)

    # ---------------- Constraints ----------------
    # RHS ranging: the range over which a right-hand side may move with the
    # shadow price staying valid.
    con_rows = []
    for i, name in enumerate(res["row_names"]):
        lower = res["row_lower"][i]
        upper = res["row_upper"][i]
        # For <= rows HiGHS stores the bound in row_upper_; for == rows both
        # bounds coincide; for >= rows the binding side is row_lower_.
        rhs = float(upper) if np.isfinite(upper) else float(lower)
        con_rows.append({
            "Cell": name,
            "Final Value": float(res["row_value"][i]),
            "Shadow Price": float(res["row_dual"][i]),
            "Constraint R.H. Side": rhs,
            "Allowable Increase": _delta_up(rhs_up[i], rhs),
            "Allowable Decrease": _delta_dn(rhs_dn[i], rhs),
        })
    con_df = pd.DataFrame(con_rows)

    return var_df, con_df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--date", default="2019-06-27")
    ap.add_argument("--cap", type=float, default=78.0,
                    help="site capacity in kW; pick a binding value so the "
                         "capacity shadow prices are non-zero")
    args = ap.parse_args()

    sessions, day_start, n_slots = m1.load_period(args.site, args.date, 1)
    sessions = m1.to_slots(sessions, day_start, n_slots)
    times = m1.slot_times(day_start, n_slots)

    print(f"{args.site} {args.date}: {len(sessions)} sessions, "
          f"capacity {args.cap:.0f} kW")

    prob, row_meta = build_pulp_model(sessions, times, day_start, args.cap)
    res = solve_with_ranging(prob)
    print(f"Objective (incl. unmet-energy penalty): ${res['objective']:.2f}")

    var_df, con_df = excel_style_reports(res)

    OUTPUTS.mkdir(parents=True, exist_ok=True)
    var_df.to_csv(OUTPUTS / "sensitivity_variable_cells.csv", index=False)
    con_df.to_csv(OUTPUTS / "sensitivity_constraints.csv", index=False)

    # The headline interpretation: the shadow price on the capacity rows is
    # the marginal value of one more kW of site capacity, in $/kW - exactly
    # the number that justifies (or rejects) the investment in Model 2.
    cap_rows = con_df[con_df["Cell"].str.startswith("capacity_slot")]
    binding = cap_rows[cap_rows["Shadow Price"].abs() > 1e-9]

    print(f"\nCapacity constraints: {len(cap_rows)} total, "
          f"{len(binding)} binding (non-zero shadow price)")
    if len(binding):
        total_sp = binding["Shadow Price"].abs().sum()
        per_slot = binding["Shadow Price"].abs().max()
        print(f"  Sum of capacity shadow prices : ${total_sp:.2f} per kW")
        print(f"  Largest single shadow price   : ${per_slot:.2f} per kW")
        print("\n  Interpretation: raising the site's capacity by 1 kW relaxes")
        print("  every binding slot at once, so the marginal value of 1 kW of")
        print(f"  extra capacity on this day is about ${total_sp:.2f}.")

        # Be explicit about where this number comes from: at a binding
        # capacity the model is choosing to leave energy unserved, so the
        # shadow price is the avoided unmet-energy penalty, which is set by
        # our VOLL parameter rather than by any observed market price.
        theo = m1.VOLL * m1.SLOT_HOURS
        print(f"\n  CAVEAT: each binding slot's shadow price (${per_slot:.2f}/kW)")
        print(f"  is almost exactly VOLL x slot length = "
              f"${m1.VOLL:.0f} x {m1.SLOT_HOURS} = ${theo:.2f}, minus the small")
        print("  energy charge avoided. It therefore measures the value we")
        print("  ASSIGNED to unserved demand, not a market-observed cost.")
        print("  VOLL should be treated as a sensitivity parameter in the")
        print("  report, not presented as an empirical result.")
        print("\n  Top binding slots:")
        show = binding.reindex(
            binding["Shadow Price"].abs().sort_values(ascending=False).index
        ).head(8)
        for _, r in show.iterrows():
            slot = int(r["Cell"].split("_")[-1])
            hhmm = times[slot].strftime("%H:%M")
            print(f"    {r['Cell']:<22} {hhmm}  shadow price "
                  f"${abs(r['Shadow Price']):>8.2f}/kW  "
                  f"allow.inc {r['Allowable Increase']:>8.2f}  "
                  f"allow.dec {r['Allowable Decrease']:>8.2f}")
    else:
        print("  Capacity is not binding at this level - its shadow price is")
        print("  zero, meaning extra capacity has no value here. Re-run with")
        print("  a tighter --cap to see a non-zero marginal value.")

    print(f"\nSaved -> {OUTPUTS/'sensitivity_variable_cells.csv'} "
          f"({len(var_df)} rows)")
    print(f"Saved -> {OUTPUTS/'sensitivity_constraints.csv'} ({len(con_df)} rows)")


if __name__ == "__main__":
    main()
