"""
Rolling-horizon (online) charging control.

Model 1 as formulated has perfect foresight: it is told every departure time
before the day starts. That is what lets it trickle-charge a vehicle across
its whole stay, and it is why a driver called away early is left badly
served (see scripts/robustness.py).

A real controller never knows the future. It knows only:

    * which vehicles are plugged in right now
    * how much energy each has received so far
    * a FORECAST of how much longer each will stay

and it re-decides every few minutes as reality corrects the forecast.

That is what this module simulates:

    for each decision point t:
        observe which vehicles are actually present
        forecast each one's remaining stay
        solve a small LP over the next `lookahead` hours
        APPLY ONLY THE FIRST SLOT of that plan
        advance to t+1 and observe what really happened

Two details make the simulation honest rather than a disguised oracle:

1.  The forecast never sees the true departure time (except in the
    deliberately-labelled "oracle" mode, which exists only to reproduce the
    perfect-foresight bound for comparison).

2.  The demand charge is priced against the peak ALREADY INCURRED this
    month. Staying under the running peak is free; exceeding it costs money.
    A controller cannot un-set a peak it already paid for, and pretending
    otherwise would flatter the result.
"""

from datetime import datetime

import numpy as np
import pandas as pd
import pulp

from . import tariff
from .config import PORT_KW, SLOT_HOURS, SLOTS_PER_DAY, VOLL
from .model1 import _pick_solver


# --------------------------------------------------------------------------
# Departure forecasting
# --------------------------------------------------------------------------
def forecast_departure(mode: str, t: int, slot_start: int, slot_end: int,
                       typical_slots: int) -> int:
    """
    Predict the slot at which a vehicle present at time `t` will leave.

    mode = "oracle"        the true departure (perfect foresight - baseline only)
         = "typical"       assume it stays a typical total duration
         = "conservative"  assume it could leave very soon
         = "optimistic"    assume it stays a long time

    Never returns a value <= t: a vehicle observed as present now has at
    least the current slot remaining.
    """
    if mode == "oracle":
        return slot_end
    if mode == "conservative":
        est = t + 4                      # assume ~1 hour left
    elif mode == "optimistic":
        est = slot_start + 2 * typical_slots
    else:                                # "typical"
        est = slot_start + typical_slots
    return max(int(est), t + 1)


# --------------------------------------------------------------------------
# The simulation
# --------------------------------------------------------------------------
def simulate(sessions: pd.DataFrame, times: list[datetime],
             period_start: pd.Timestamp, cap_max: float,
             predictor: str = "typical",
             lookahead_h: float = 8.0,
             resolve_every: int = 1,
             include_trd: bool = False,
             verbose: bool = False) -> dict:
    """
    Run the online controller across the whole horizon and return the power
    schedule it actually produced, priced the same way as Model 1's.
    """
    n_slots = len(times)
    n = len(sessions)
    s_start = sessions["slot_start"].to_numpy(int)
    s_end = sessions["slot_end"].to_numpy(int)
    need = sessions["energy_capped"].to_numpy(float)

    # A "typical" stay, learned from the same data the controller would have
    # seen historically. Deliberately a single global number: a controller
    # cannot look up an individual driver's future.
    typical_slots = int(np.median(s_end - s_start))

    delivered = np.zeros(n)
    power = np.zeros((n, n_slots))
    peak_so_far = 0.0
    look = max(1, int(round(lookahead_h / SLOT_HOURS)))
    d_rate = tariff.demand_rate(period_start.date(), include_trd)
    solver = _pick_solver()

    t = 0
    while t < n_slots:
        present = np.where((s_start <= t) & (s_end > t))[0]
        # Only vehicles that still want energy are worth planning for.
        present = [i for i in present if need[i] - delivered[i] > 1e-9]

        if not present:
            t += resolve_every
            continue

        est_end = {i: min(forecast_departure(predictor, t, s_start[i],
                                             s_end[i], typical_slots),
                          n_slots)
                   for i in present}
        horizon_end = min(t + look, max(est_end.values()))
        window = range(t, horizon_end)
        if horizon_end <= t:
            t += resolve_every
            continue

        prob = pulp.LpProblem("rolling_step", pulp.LpMinimize)
        r = {(i, k): pulp.LpVariable(f"r_{i}_{k}", lowBound=0, upBound=PORT_KW)
             for i in present for k in window if k < est_end[i]}
        if not r:
            t += resolve_every
            continue

        # Only the amount by which we EXCEED the running peak is billable.
        p_excess = pulp.LpVariable("p_excess", lowBound=0)
        shortfall = {i: pulp.LpVariable(f"s_{i}", lowBound=0) for i in present}

        prob += (
            pulp.lpSum(tariff.energy_rate(times[k]) * r[(i, k)] * SLOT_HOURS
                       for (i, k) in r)
            + d_rate * p_excess
            + VOLL * pulp.lpSum(shortfall.values())
        )

        for k in window:
            terms = [r[(i, k)] for i in present if (i, k) in r]
            if not terms:
                continue
            prob += pulp.lpSum(terms) <= cap_max
            prob += pulp.lpSum(terms) <= peak_so_far + p_excess

        for i in present:
            terms = [r[(i, k)] * SLOT_HOURS for k in window if (i, k) in r]
            if terms:
                prob += (pulp.lpSum(terms) + shortfall[i]
                         >= need[i] - delivered[i])

        prob.solve(solver)
        if pulp.LpStatus[prob.status] != "Optimal":
            # Degrade gracefully rather than abort: give everyone present an
            # equal share of whatever capacity remains.
            share = min(PORT_KW, cap_max / max(len(present), 1))
            for i in present:
                for k in range(t, min(t + resolve_every, n_slots)):
                    if s_start[i] <= k < s_end[i]:
                        power[i, k] = share
        else:
            # Commit ONLY the slots up to the next decision point. Everything
            # beyond that is provisional and will be re-planned.
            for k in range(t, min(t + resolve_every, horizon_end)):
                for i in present:
                    if (i, k) in r:
                        power[i, k] = r[(i, k)].value() or 0.0

        for k in range(t, min(t + resolve_every, n_slots)):
            drawn = power[:, k].sum()
            peak_so_far = max(peak_so_far, drawn)
        delivered = power.sum(axis=1) * SLOT_HOURS

        if verbose and t % (SLOTS_PER_DAY // 2) == 0:
            print(f"    t={t:>5} ({times[t]:%d %b %H:%M})  "
                  f"present={len(present):>3}  peak so far={peak_so_far:6.1f} kW")

        t += resolve_every

    # Vehicles cannot receive energy after they physically leave, so any
    # remaining need at their true departure is genuinely unserved.
    delivered = power.sum(axis=1) * SLOT_HOURS
    unmet = np.maximum(need - delivered, 0.0)

    return {
        "power_matrix": power,
        "delivered_kWh": float(delivered.sum()),
        "required_kWh": float(need.sum()),
        "unmet_kWh": float(unmet.sum()),
        "n_short": int((unmet > 1e-6).sum()),
        "predictor": predictor,
    }
