"""
Two-stage stochastic infrastructure sizing.

Model 2 as originally written sizes the site against one month of demand, as
though that demand were known and certain. It is not. Capital is committed
ONCE, years before the demand it will serve, and no two days are alike.

That is precisely the structure of a two-stage stochastic program with
recourse:

    FIRST STAGE   (here-and-now, before uncertainty resolves)
        n   how many ports to build
        y   whether to buy the capacity upgrade
        These are chosen once and cannot be changed per day.

    SECOND STAGE  (wait-and-see, after the day reveals itself)
        z[s,i]  which sessions on scenario-day s actually get served
        These adapt to whichever day occurs.

    OBJECTIVE
        maximise the EXPECTED demand served across all scenario days,
        subject to a single shared capital budget.

Scenarios are real days drawn from the dataset - not synthetic draws from an
assumed distribution. That is the strongest possible defence of the scenario
set: it is the empirical distribution of what actually happened.

Two classical measures follow directly, and both are computed here:

    EVPI  Expected Value of Perfect Information
          = (what you could achieve if you knew the day in advance, on
             average) - (what the stochastic solution achieves)
          The value of a crystal ball. Always >= 0.

    VSS   Value of the Stochastic Solution
          = (stochastic solution) - (what you get by sizing for an "average"
             day and living with that choice)
          What the stochastic model buys you over naive average-case
          planning. Always >= 0.
"""

import gc

import numpy as np
import pandas as pd
import pulp

from .config import PORT_KW, SLOT_HOURS, SLOTS_PER_DAY
from .costs import COST_CAPACITY_UPGRADE, COST_PER_PORT, UPGRADE_EXTRA_KW
from .data import load_period, slot_times, to_slots
from .model1 import _pick_solver
from .model2 import active_sessions_by_slot, distinct_active_sets


# --------------------------------------------------------------------------
# Scenario construction
# --------------------------------------------------------------------------
def build_scenarios(site: str, days, labels: list[str] | None = None
                    ) -> list[dict]:
    """
    One scenario per real calendar day. Each carries its own sessions, its
    own concurrency pattern, and its own minimum-power profile.

    `days` may be a list of date strings, or a list of (label, date) pairs
    as returned by sample_days_across_regimes.
    """
    if days and isinstance(days[0], (tuple, list)):
        labels = [d[0] for d in days]
        days = [d[1] for d in days]
    if labels is None:
        labels = [""] * len(days)

    scenarios = []
    for lab, d in zip(labels, days):
        sessions, start, n_slots = load_period(site, d, 1)
        if sessions.empty:
            continue
        sessions = to_slots(sessions, start, n_slots).reset_index(drop=True)
        if sessions.empty:
            continue
        dwell_h = sessions["n_slots"] * SLOT_HOURS
        scenarios.append({
            "day": d,
            "regime": lab,
            "sessions": sessions,
            "n_slots": n_slots,
            "active": active_sessions_by_slot(sessions, n_slots),
            "p_min": (sessions["energy_capped"] / dwell_h).clip(upper=PORT_KW),
            "weight": sessions["energy_capped"],
            "total_kWh": float(sessions["energy_capped"].sum()),
        })
    return scenarios


def weekdays_in_month(year: int, month: int, limit: int | None = None,
                      seed: int = 0) -> list[str]:
    """Weekday dates in a month - workplace charging is a weekday problem."""
    start = pd.Timestamp(year=year, month=month, day=1)
    end = start + pd.offsets.MonthBegin(1)
    days = pd.date_range(start, end - pd.Timedelta(days=1), freq="B")
    out = [d.strftime("%Y-%m-%d") for d in days]
    if limit is not None and len(out) > limit:
        rng = np.random.default_rng(seed)
        out = sorted(rng.choice(out, size=limit, replace=False).tolist())
    return out


# Demand regimes observed in the ACN data. These are not invented: monthly
# demand at JPL ran ~1,000 kWh per weekday through 2019, collapsed to
# ~150-330 during the 2020 shutdown, and had only partly recovered to
# ~370-640 by 2021. A planner committing capital in 2019 could not have
# forecast that, which is exactly why the sizing decision is a decision
# under uncertainty rather than a prediction problem.
DEMAND_REGIMES = {
    "growth": ["2019-05", "2019-10", "2020-01"],
    "collapse": ["2020-04", "2020-05", "2020-11"],
    "recovery": ["2021-03", "2021-06", "2021-08"],
}


def sample_days_across_regimes(site: str, per_regime: int = 2,
                               seed: int = 0) -> list[tuple[str, str]]:
    """
    Draw scenario days spanning every observed demand regime.

    Day-to-day variation inside a single month is NOT the uncertainty that
    matters here - measured peak concurrency at JPL was 51-53 on essentially
    every weekday of June 2019, so every day wants the same infrastructure
    and knowing the day in advance is worth almost nothing. The uncertainty
    a capital decision actually faces is which REGIME the asset will live
    through.

    Returns [(regime, date), ...].
    """
    rng = np.random.default_rng(seed)
    picked = []
    for regime, months in DEMAND_REGIMES.items():
        cands = []
        for ym in months:
            y, m = int(ym[:4]), int(ym[5:])
            cands.extend(weekdays_in_month(y, m))
        if not cands:
            continue
        take = min(per_regime, len(cands))
        for d in rng.choice(cands, size=take, replace=False):
            picked.append((regime, str(d)))
    return sorted(picked, key=lambda x: x[1])


# --------------------------------------------------------------------------
# The two-stage stochastic program
# --------------------------------------------------------------------------
def solve_stochastic(scenarios: list[dict], budget: float, cap_base: float,
                     cap_extra: float = UPGRADE_EXTRA_KW,
                     cost_port: float = COST_PER_PORT,
                     cost_upgrade: float = COST_CAPACITY_UPGRADE,
                     n_max: int | None = None,
                     probs: list[float] | None = None,
                     fix_n: int | None = None,
                     fix_y: int | None = None,
                     mip_gap: float = 0.01,
                     time_limit: int = 600) -> dict:
    """
    Solve the two-stage program. If `fix_n`/`fix_y` are given, the first-stage
    decision is forced - which is how the EEV term of the VSS is evaluated.
    """
    S = len(scenarios)
    if probs is None:
        probs = [1.0 / S] * S          # each observed day equally likely

    if n_max is None:
        n_max = max(max(len(v) for v in sc["active"].values())
                    for sc in scenarios)

    prob = pulp.LpProblem("stochastic_sizing", pulp.LpMaximize)

    # ---- first stage: one decision for all scenarios ----
    n = pulp.LpVariable("n_ports", lowBound=0, upBound=n_max, cat="Integer")
    y = pulp.LpVariable("y_upgrade", cat="Binary")
    if fix_n is not None:
        prob += n == fix_n, "fix_n"
    if fix_y is not None:
        prob += y == fix_y, "fix_y"

    prob += cost_port * n + cost_upgrade * y <= budget, "budget"

    # ---- second stage: recourse, one set of decisions per scenario ----
    z = {}
    obj_terms = []
    for s, sc in enumerate(scenarios):
        idx = sc["sessions"].index
        z[s] = {i: pulp.LpVariable(f"z_{s}_{i}", cat="Binary") for i in idx}
        w = sc["weight"]
        obj_terms.append(probs[s] * pulp.lpSum(w[i] * z[s][i] for i in idx))

        for t, members in distinct_active_sets(sc["active"]).items():
            prob += pulp.lpSum(z[s][i] for i in members) <= n, f"ports_{s}_{t}"
            prob += (pulp.lpSum(sc["p_min"][i] * z[s][i] for i in members)
                     <= cap_base + cap_extra * y), f"power_{s}_{t}"

    prob += pulp.lpSum(obj_terms), "expected_served_kWh"

    gap_used = None
    for g in (mip_gap, max(mip_gap, 0.02), max(mip_gap, 0.05)):
        try:
            prob.solve(_pick_solver(g, time_limit))
            gap_used = g
            break
        except MemoryError:
            gc.collect()
    if gap_used is None:
        raise RuntimeError("stochastic program exhausted memory even at 5% gap")

    if pulp.LpStatus[prob.status] != "Optimal":
        raise RuntimeError(f"stochastic program status: "
                           f"{pulp.LpStatus[prob.status]}")

    n_star = int(round(n.value() or 0))
    y_star = int(round(y.value() or 0))

    per_scen = []
    for s, sc in enumerate(scenarios):
        served = sum(sc["weight"][i] for i in sc["sessions"].index
                     if (z[s][i].value() or 0) > 0.5)
        per_scen.append({
            "day": sc["day"],
            "regime": sc.get("regime", ""),
            "total_kWh": sc["total_kWh"],
            "served_kWh": float(served),
            "served_frac": float(served / sc["total_kWh"]) if sc["total_kWh"] else 0.0,
        })

    if hasattr(prob, "solverModel"):
        prob.solverModel = None
    gc.collect()

    return {
        "n_ports": n_star,
        "upgrade": y_star,
        "capacity_kW": float(cap_base + cap_extra * y_star),
        "capital_spent": float(cost_port * n_star + cost_upgrade * y_star),
        "expected_served_kWh": float(pulp.value(prob.objective)),
        "per_scenario": per_scen,
        "mip_gap_used": gap_used,
        "n_scenarios": S,
    }


# --------------------------------------------------------------------------
# EVPI and VSS
# --------------------------------------------------------------------------
def wait_and_see(scenarios: list[dict], budget: float, cap_base: float,
                 probs: list[float] | None = None, **kw) -> dict:
    """
    Solve every scenario as if it were known in advance, each free to pick
    its own ideal infrastructure. The probability-weighted average of those
    optima is the WS value - achievable only with a crystal ball.
    """
    S = len(scenarios)
    if probs is None:
        probs = [1.0 / S] * S

    total, rows = 0.0, []
    for s, sc in enumerate(scenarios):
        r = solve_stochastic([sc], budget, cap_base, **kw)
        total += probs[s] * r["expected_served_kWh"]
        rows.append({"day": sc["day"], "n_ports": r["n_ports"],
                     "upgrade": r["upgrade"],
                     "served_kWh": r["expected_served_kWh"]})
    return {"ws_value": total, "per_scenario": rows}


def mean_value_solution(scenarios: list[dict], budget: float, cap_base: float,
                        **kw) -> dict:
    """
    The naive alternative a planner would reach for without stochastic
    programming: size the site for a single 'average' day, then live with
    that choice whatever actually happens.

    We use the scenario whose total demand is closest to the mean - a real
    day rather than a synthetic average, so the instance stays physically
    meaningful (an averaged day has no coherent concurrency pattern).
    """
    totals = np.array([sc["total_kWh"] for sc in scenarios])
    rep = int(np.argmin(np.abs(totals - totals.mean())))
    r = solve_stochastic([scenarios[rep]], budget, cap_base, **kw)
    return {"rep_day": scenarios[rep]["day"], "n_ports": r["n_ports"],
            "upgrade": r["upgrade"]}


def analyse(scenarios: list[dict], budget: float, cap_base: float,
            tight_gap: float = 1e-4, **kw) -> dict:
    """
    Full stochastic analysis: SP, WS, EEV, and the two classical gaps.

    EVPI and VSS are DIFFERENCES between three separately-solved programs,
    and both are typically a fraction of a percent of the objective. A 1%
    MIP gap therefore swamps them entirely - it would report solver noise as
    economics, and can even produce a negative VSS, which is impossible by
    construction (the stochastic solution optimises over all first-stage
    choices, including the mean-value one, so it can never be worse).

    All three programs are therefore solved to a far tighter tolerance than
    the effect being measured, and the theoretical sign conditions are
    asserted afterwards rather than assumed.
    """
    kw = {**kw, "mip_gap": tight_gap}

    sp = solve_stochastic(scenarios, budget, cap_base, **kw)
    ws = wait_and_see(scenarios, budget, cap_base, **kw)

    mv = mean_value_solution(scenarios, budget, cap_base, **kw)
    eev = solve_stochastic(scenarios, budget, cap_base,
                           fix_n=mv["n_ports"], fix_y=mv["upgrade"], **kw)

    evpi = ws["ws_value"] - sp["expected_served_kWh"]
    vss = sp["expected_served_kWh"] - eev["expected_served_kWh"]

    # Sign conditions that must hold if the solves are tight enough.
    tol = 1e-6 * max(sp["expected_served_kWh"], 1.0)
    warnings = []
    if evpi < -tol:
        warnings.append(
            f"EVPI is negative ({evpi:.3f} kWh) - impossible. The wait-and-see "
            f"bound cannot be below the stochastic optimum; the solves are not "
            f"tight enough to measure a gap this small.")
    if vss < -tol:
        warnings.append(
            f"VSS is negative ({vss:.3f} kWh) - impossible. The stochastic "
            f"solution optimises over all first-stage choices including the "
            f"mean-value one, so it cannot be worse; tighten the MIP gap.")

    return {
        "warnings": warnings,
        "stochastic": sp,
        "wait_and_see": ws,
        "mean_value": mv,
        "eev": eev,
        "EVPI_kWh": float(evpi),
        "VSS_kWh": float(vss),
        "EVPI_pct": float(100 * evpi / sp["expected_served_kWh"])
        if sp["expected_served_kWh"] else 0.0,
        "VSS_pct": float(100 * vss / sp["expected_served_kWh"])
        if sp["expected_served_kWh"] else 0.0,
    }
