"""
Model 2 - charging infrastructure sizing under a capital budget.

Model 1 asks: given the infrastructure we have, how should we run it?
Model 2 asks the prior question: what infrastructure should we have built?

    Decision variables
        n    number of charging ports to install        (integer)
        y    1 if the electrical capacity upgrade is bought (binary)
        z_s  1 if historical session s can be served    (binary)

    Objective
        maximise the share of real observed demand that the built
        infrastructure could have served

    Constraints
        (1) budget        c_port*n + c_upgrade*y <= B
        (2) ports         sum of accepted sessions active at t  <= n     for all t
        (3) power         sum of their minimum power need at t  <= capacity(y)
        (4) site limit    n <= n_max  (physical parking spaces)

Constraint (1) is a capital-budgeting / knapsack row: a fixed budget bought
against indivisible items. Constraint (2) is an interval-packing constraint -
a session occupies one port for its whole stay, so the ports needed at any
instant is the number of accepted sessions overlapping that instant.
Constraint (3) couples the port decision to the electrical one: y is a
classic fixed-charge binary, paying a lump sum to raise a right-hand side.

Constraint (3) uses each session's MINIMUM average power (its energy spread
evenly over its stay). That is a necessary condition, not a sufficient one -
it is a relaxation of the true scheduling problem. Model 1 is then run on
the chosen infrastructure to check whether the schedule really exists. If it
does not, Model 2 was optimistic and we say so rather than hiding it.
"""

import gc

import pandas as pd
import pulp

from .config import PORT_KW, SLOT_HOURS
from .costs import COST_CAPACITY_UPGRADE, COST_PER_PORT, UPGRADE_EXTRA_KW
from .model1 import _pick_solver


def active_sessions_by_slot(sessions: pd.DataFrame, n_slots: int) -> dict:
    """slot -> list of session indices connected during that slot."""
    active = {}
    for i, row in sessions.iterrows():
        for t in range(int(row["slot_start"]), int(row["slot_end"])):
            active.setdefault(t, []).append(i)
    return active


def distinct_active_sets(active: dict) -> dict:
    """
    The active set only changes when a session starts or ends, so long runs
    of consecutive slots share an identical set and would generate identical
    constraints. Keeping one representative per distinct set gives exactly
    the same feasible region with far fewer rows.

    Returns {representative_slot: members}.
    """
    seen, reps = set(), {}
    for t, members in active.items():
        key = frozenset(members)
        if key not in seen:
            seen.add(key)
            reps[t] = members
    return reps


def solve_sizing(sessions: pd.DataFrame, n_slots: int,
                 budget: float,
                 cap_base: float,
                 cap_extra: float = UPGRADE_EXTRA_KW,
                 cost_port: float = COST_PER_PORT,
                 cost_upgrade: float = COST_CAPACITY_UPGRADE,
                 n_max: int | None = None,
                 weight_by_energy: bool = True,
                 mip_gap: float = 0.01,
                 time_limit: int = 300) -> dict:
    """
    Choose how many ports to build and whether to upgrade the electrical
    connection, so as to serve as much of the real observed demand as the
    budget allows.

    On mip_gap: budgets that make "many ports, small capacity" and "fewer
    ports, upgraded capacity" nearly tie are genuinely hard to prove optimal -
    branch and bound can exhaust memory chasing the last fraction of a
    percent. Testing showed the incumbent solution is found quickly and is
    identical at 1% and 2% gaps; only the optimality proof is expensive. We
    therefore default to 1% and report the gap rather than pretending to an
    exactness we did not pay for.
    """
    sessions = sessions.reset_index(drop=True)
    active = active_sessions_by_slot(sessions, n_slots)

    # Each session's minimum sustained power: its energy spread evenly across
    # the time it is connected. No schedule can serve it with less than this.
    dwell_h = sessions["n_slots"] * SLOT_HOURS
    p_min = (sessions["energy_capped"] / dwell_h).clip(upper=PORT_KW)

    weight = sessions["energy_capped"] if weight_by_energy else pd.Series(
        1.0, index=sessions.index)

    if n_max is None:
        # No point installing more ports than were ever simultaneously needed.
        n_max = max(len(v) for v in active.values()) if active else 0

    prob = pulp.LpProblem("EV_Infrastructure_Sizing", pulp.LpMaximize)

    n = pulp.LpVariable("n_ports", lowBound=0, upBound=n_max, cat="Integer")
    y = pulp.LpVariable("y_upgrade", cat="Binary")
    z = {i: pulp.LpVariable(f"z_{i}", cat="Binary") for i in sessions.index}

    # ---- objective: served demand ----
    prob += pulp.lpSum(weight[i] * z[i] for i in sessions.index), "Served_Demand"

    # ---- (1) capital budget (knapsack / capital budgeting) ----
    prob += cost_port * n + cost_upgrade * y <= budget, "budget"

    # ---- (2) ports, and (3) power, once per distinct active set ----
    reps = distinct_active_sets(active)
    for t, members in reps.items():
        prob += pulp.lpSum(z[i] for i in members) <= n, f"ports_slot_{t}"
        prob += (pulp.lpSum(p_min[i] * z[i] for i in members)
                 <= cap_base + cap_extra * y), f"power_slot_{t}"

    # A too-tight gap can blow the branch-and-bound tree past available
    # memory on the near-tie budgets. Fall back to progressively looser gaps
    # rather than failing outright, and record which one actually produced
    # the answer so the result is never quoted as tighter than it is.
    gap_used = None
    for g in (mip_gap, max(mip_gap, 0.02), max(mip_gap, 0.05)):
        try:
            prob.solve(_pick_solver(g, time_limit))
            gap_used = g
            break
        except MemoryError:
            gc.collect()
            continue
    if gap_used is None:
        raise RuntimeError("Model 2 exhausted memory even at a 5% MIP gap")

    status = pulp.LpStatus[prob.status]
    if status != "Optimal":
        raise RuntimeError(f"Model 2 did not solve to optimality ({status})")

    n_star = int(round(n.value() or 0))
    y_star = int(round(y.value() or 0))
    accepted = [i for i in sessions.index if (z[i].value() or 0) > 0.5]

    total_w = float(weight.sum())
    served_w = float(weight[accepted].sum())

    # Release the underlying solver model. Without this, sweeping many
    # budgets in one process accumulates one full HiGHS model per solve and
    # eventually exhausts memory.
    if hasattr(prob, "solverModel"):
        prob.solverModel = None
    gc.collect()

    return {
        "n_ports": n_star,
        "upgrade": y_star,
        "capacity_kW": float(cap_base + cap_extra * y_star),
        "capital_spent": float(cost_port * n_star + cost_upgrade * y_star),
        "budget": float(budget),
        "budget_used_pct": float(100 * (cost_port * n_star + cost_upgrade * y_star)
                                 / budget) if budget else 0.0,
        "accepted": accepted,
        "n_accepted": len(accepted),
        "n_sessions": int(len(sessions)),
        "served_fraction": served_w / total_w if total_w else 0.0,
        "served_kWh": float(sessions.loc[accepted, "energy_capped"].sum()),
        "total_kWh": float(sessions["energy_capped"].sum()),
        "objective": float(pulp.value(prob.objective)),
        "n_max": int(n_max),
        "mip_gap_used": gap_used,
    }


def budget_sweep(sessions: pd.DataFrame, n_slots: int, cap_base: float,
                 budgets: list[float], **kw) -> pd.DataFrame:
    """
    How does the achievable service level respond to the budget? This traces
    the trade-off curve a decision maker actually wants: what does each extra
    dollar of capital buy in served demand?
    """
    rows = []
    for b in budgets:
        r = solve_sizing(sessions, n_slots, b, cap_base, **kw)
        rows.append({
            "budget": b,
            "n_ports": r["n_ports"],
            "upgrade": r["upgrade"],
            "capacity_kW": r["capacity_kW"],
            "capital_spent": r["capital_spent"],
            "served_fraction": r["served_fraction"],
            "served_kWh": r["served_kWh"],
            "n_accepted": r["n_accepted"],
            "mip_gap_used": r["mip_gap_used"],
        })
    return pd.DataFrame(rows)
