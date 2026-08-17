"""
Pricing a charging schedule, and the uncontrolled baseline it is judged
against.

Both functions take or return a "power matrix": a (sessions x slots) array
of kW, which is the common currency between the baseline, the optimiser and
the verifier.
"""

from datetime import datetime

import numpy as np
import pandas as pd

from . import tariff
from .config import PORT_KW, SLOT_HOURS


def naive_baseline(sessions: pd.DataFrame, n_slots: int) -> np.ndarray:
    """
    "Dumb charging": every vehicle draws full port power the moment it plugs
    in, until its energy target is met or it leaves.

    Deliberately ignores site capacity - that is the point. It shows the peak
    an uncontrolled site would actually pull, which is what makes the case
    for scheduling in the first place.
    """
    power = np.zeros((len(sessions), n_slots))
    for i, row in sessions.iterrows():
        remaining = row["energy_capped"]
        for t in range(int(row["slot_start"]), int(row["slot_end"])):
            if remaining <= 1e-9:
                break
            delivered = min(PORT_KW * SLOT_HOURS, remaining)
            power[i, t] = delivered / SLOT_HOURS
            remaining -= delivered
    return power


def price_schedule(power: np.ndarray, times: list[datetime],
                   period_start: pd.Timestamp,
                   include_trd: bool = False) -> dict:
    """
    Price a power matrix under the SCE tariff.

    `demand_charge` is levied on the single highest interval in the horizon.
    Over a monthly horizon that is exactly the billed monthly maximum demand;
    over a single day it is only the charge that day WOULD set if it happened
    to be the month's worst - so read day-horizon results accordingly.
    """
    per_slot_kw = power.sum(axis=0)
    energy_cost = float(sum(
        tariff.energy_rate(times[t]) * per_slot_kw[t] * SLOT_HOURS
        for t in range(len(times))
    ))
    peak_kw = float(per_slot_kw.max())
    demand_charge = peak_kw * tariff.demand_rate(period_start.date(), include_trd)

    return {
        "energy_cost": energy_cost,
        "peak_kW": peak_kw,
        "demand_charge": float(demand_charge),
        "total_bill": float(energy_cost + demand_charge),
        "energy_delivered_kWh": float(per_slot_kw.sum() * SLOT_HOURS),
        "per_slot_kW": per_slot_kw.tolist(),
    }
