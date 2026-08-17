"""
Model 1 - the optimal charging schedule.

    Decision variables
        r[i,t]  power delivered to vehicle i in slot t          (kW, continuous)
        P_peak  the highest total site draw over the horizon    (kW, continuous)
        u[i]    energy vehicle i did not receive                (kWh, continuous)
        b[i,t]  1 if vehicle i is drawing power in slot t       (binary, MILP only)

    Objective
        minimise   energy charges + demand charge + unmet-energy penalty

    Constraints
        (1) site capacity        sum_i r[i,t] <= cap_max        for every t
        (2) peak linking         sum_i r[i,t] <= P_peak         for every t
        (3) port rating          0 <= r[i,t] <= PORT_KW
        (4) connection window    r[i,t] = 0 outside [a_i, d_i)  (enforced by
                                 only creating variables inside the window)
        (5) energy requirement   sum_t r[i,t]*dt + u[i] = E_i   for every i

    Constraint (2) is the standard linear encoding of a min-max objective:
    P_peak is not given, it is pushed up to the largest slot total by (2) and
    pulled down by its cost in the objective.
"""

from datetime import datetime

import numpy as np
import pandas as pd
import pulp

from . import tariff
from .config import PORT_KW, SLOT_HOURS, VOLL
from .pricing import price_schedule


def _pick_solver(mip_gap=None, time_limit=None):
    """First available of HiGHS (python API), HiGHS (CLI), CBC."""
    kwargs = {"msg": False}
    if mip_gap is not None:
        kwargs["gapRel"] = mip_gap
    if time_limit is not None:
        kwargs["timeLimit"] = time_limit

    for factory in (lambda: pulp.HiGHS(**kwargs),
                    lambda: pulp.HiGHS_CMD(**kwargs),
                    lambda: pulp.PULP_CBC_CMD(**kwargs)):
        try:
            s = factory()
            if s.available():
                return s
        except Exception:
            continue
    raise RuntimeError("No solver available")


def _count_switches(sessions: pd.DataFrame, b: dict) -> int:
    """On/off transitions summed over all vehicles - a proxy for chattering."""
    total = 0
    for i, row in sessions.iterrows():
        seq = [int((b[(i, t)].value() or 0) > 0.5)
               for t in range(int(row["slot_start"]), int(row["slot_end"]))]
        total += sum(1 for k in range(1, len(seq)) if seq[k] != seq[k - 1])
    return total


def solve_schedule(sessions: pd.DataFrame, times: list[datetime],
                   period_start: pd.Timestamp, cap_max: float,
                   include_trd: bool = False,
                   min_power: float = 0.0,
                   max_interruptions: int | None = None,
                   guarantee: tuple[float, float] | None = None,
                   mip_gap: float = 0.005,
                   time_limit: int = 300) -> dict:
    """
    min_power = 0        -> pure LP; power may take any value in [0, PORT_KW].
    min_power > 0        -> MILP; each vehicle is either off in a slot or
                            drawing at least `min_power` (semi-continuous).
    max_interruptions    -> cap on how many times a vehicle's charging may be
                            stopped and restarted. Without it the optimiser
                            may chop charging into dozens of fragments, which
                            is free in the model but wears contactors and
                            alarms drivers in reality.
    guarantee = (H, a)   -> early-delivery service guarantee: every vehicle
                            must receive at least fraction `a` of its energy
                            within the first `H` hours of its stay.

                            Without this the model has perfect foresight and
                            will happily trickle-charge a vehicle across its
                            whole stay, which is optimal for the site peak
                            but leaves a driver called away early with very
                            little charge. The guarantee front-loads delivery
                            and buys robustness against exactly that.
    """
    is_milp = min_power > 0 or max_interruptions is not None
    if max_interruptions is not None and min_power <= 0:
        min_power = 1e-6            # interruption counting needs the binaries

    prob = pulp.LpProblem("EV_Charging_Schedule", pulp.LpMinimize)

    # Sparse: a power variable exists only for slots the vehicle is present,
    # which is also how constraint (4) is enforced.
    r = {(i, t): pulp.LpVariable(f"r_{i}_{t}", lowBound=0, upBound=PORT_KW)
         for i, row in sessions.iterrows()
         for t in range(int(row["slot_start"]), int(row["slot_end"]))}

    b = ({(i, t): pulp.LpVariable(f"b_{i}_{t}", cat="Binary") for (i, t) in r}
         if is_milp else {})

    p_peak = pulp.LpVariable("P_peak", lowBound=0)
    u = {i: pulp.LpVariable(f"u_{i}", lowBound=0) for i in sessions.index}
    d_rate = tariff.demand_rate(period_start.date(), include_trd)

    # ---- objective ----
    prob += (
        pulp.lpSum(tariff.energy_rate(times[t]) * r[(i, t)] * SLOT_HOURS
                   for (i, t) in r)
        + d_rate * p_peak
        + VOLL * pulp.lpSum(u.values())
    ), "Total_Cost"

    # ---- semi-continuous coupling: off, or in [min_power, PORT_KW] ----
    if is_milp:
        for (i, t), var in r.items():
            prob += var >= min_power * b[(i, t)], f"minpow_{i}_{t}"
            prob += var <= PORT_KW * b[(i, t)], f"maxpow_{i}_{t}"

    # ---- interruption counting ----
    # start[i,t] >= b[i,t] - b[i,t-1] registers every off->on transition. The
    # objective never rewards starts, so they stay at their lower bound and
    # the count is exact; start can therefore remain continuous in [0,1],
    # which keeps the branch-and-bound tree far smaller than binaries would.
    if max_interruptions is not None:
        start = {(i, t): pulp.LpVariable(f"start_{i}_{t}", lowBound=0, upBound=1)
                 for (i, t) in r}
        for i, row in sessions.iterrows():
            t0, t1 = int(row["slot_start"]), int(row["slot_end"])
            for t in range(t0, t1):
                prev = b[(i, t - 1)] if t > t0 else 0
                prob += start[(i, t)] >= b[(i, t)] - prev, f"startdef_{i}_{t}"
            # The first burst counts as a start, so K interruptions allows
            # at most K+1 separate bursts.
            prob += (pulp.lpSum(start[(i, t)] for t in range(t0, t1))
                     <= max_interruptions + 1), f"maxint_{i}"

    # ---- (1) site capacity and (2) peak linking ----
    # There is exactly ONE p_peak across the whole horizon, so over a monthly
    # horizon it is the billed monthly maximum demand.
    cap_rows, slots_used = {}, {}
    for (i, t) in r:
        slots_used.setdefault(t, []).append(r[(i, t)])
    for t, terms in slots_used.items():
        c = pulp.lpSum(terms) <= cap_max
        prob += c, f"capacity_slot_{t}"
        cap_rows[t] = c
        prob += pulp.lpSum(terms) <= p_peak, f"peak_link_slot_{t}"

    # ---- (5) energy requirement per vehicle ----
    energy_rows = {}
    for i, row in sessions.iterrows():
        terms = [r[(i, t)] * SLOT_HOURS
                 for t in range(int(row["slot_start"]), int(row["slot_end"]))]
        c = pulp.lpSum(terms) + u[i] == row["energy_capped"]
        prob += c, f"energy_session_{i}"
        energy_rows[i] = c

    # ---- early-delivery guarantee ----
    # Deliver at least fraction `frac` of each vehicle's energy inside the
    # first H hours it is connected, so a driver called away unexpectedly is
    # not stranded by a schedule that banked on their full stay.
    if guarantee is not None:
        H, frac = guarantee
        slots_H = max(1, int(round(H / SLOT_HOURS)))
        for i, row in sessions.iterrows():
            t0, t1 = int(row["slot_start"]), int(row["slot_end"])
            cutoff = min(t0 + slots_H, t1)
            # Never demand more inside the window than a port could physically
            # deliver there, or long-charging vehicles make the whole instance
            # infeasible rather than merely constrained.
            deliverable = PORT_KW * (cutoff - t0) * SLOT_HOURS
            target = min(frac * row["energy_capped"], deliverable)
            if target <= 1e-9:
                continue
            prob += (pulp.lpSum(r[(i, t)] * SLOT_HOURS
                                for t in range(t0, cutoff)) >= target,
                     f"guarantee_{i}")

    prob.solve(_pick_solver(mip_gap if is_milp else None,
                            time_limit if is_milp else None))

    status = pulp.LpStatus[prob.status]
    if status != "Optimal":
        raise RuntimeError(f"Model did not solve to optimality (status: {status})")

    power = np.zeros((len(sessions), len(times)))
    for (i, t), var in r.items():
        power[i, t] = var.value() or 0.0

    result = price_schedule(power, times, period_start, include_trd)
    result.update({
        "unmet_kWh": float(sum(v.value() or 0.0 for v in u.values())),
        "objective": float(pulp.value(prob.objective)),
        "power_matrix": power,
        "is_milp": is_milp,
        "n_binaries": len(b),
    })

    if is_milp:
        # Duals are undefined for a mixed-integer program: the LP duality that
        # gives shadow prices their meaning applies to the relaxation, not to
        # the integer problem. Reporting them here would be wrong, so
        # sensitivity is derived separately from the LP (see sensitivity.py).
        result["capacity_duals"] = {}
        result["energy_duals"] = {}
        result["total_switches"] = _count_switches(sessions, b)
    else:
        result["capacity_duals"] = {t: c.pi for t, c in cap_rows.items()}
        result["energy_duals"] = {i: c.pi for i, c in energy_rows.items()}
    return result
