"""
evopt - EV charging optimisation for the ACN-Data dataset.

Layout:
    config.py    constants and paths
    tariff.py    SCE Schedule TOU-GS-2 rates and time-of-use periods
    data.py      loading sessions and mapping them onto time slots
    pricing.py   costing a schedule, and the uncontrolled baseline
    model1.py    the charging-schedule LP/MILP

Everything below is re-exported so callers can just do:

    import evopt
    sessions, start, n_slots = evopt.load_period("jpl", "2019-06-27")
"""

from . import costs, tariff
from .config import (
    FIGURES,
    MIN_POWER_KW,
    OUTPUTS,
    PORT_KW,
    PROCESSED,
    ROOT,
    SLOT_HOURS,
    SLOT_MINUTES,
    SLOTS_PER_DAY,
    TZ,
    VOLL,
)
from .data import load_period, month_bounds, slot_times, to_slots
from .model1 import solve_schedule
from .model2 import active_sessions_by_slot, budget_sweep, solve_sizing
from .pricing import naive_baseline, price_schedule
from .rolling import simulate as simulate_rolling

__all__ = [
    "tariff", "costs",
    # config
    "ROOT", "PROCESSED", "OUTPUTS", "FIGURES",
    "SLOT_MINUTES", "SLOTS_PER_DAY", "SLOT_HOURS",
    "PORT_KW", "MIN_POWER_KW", "VOLL", "TZ",
    # data
    "load_period", "month_bounds", "to_slots", "slot_times",
    # pricing
    "naive_baseline", "price_schedule",
    # models
    "solve_schedule",
    "solve_sizing", "budget_sweep", "active_sessions_by_slot",
    "simulate_rolling",
]
