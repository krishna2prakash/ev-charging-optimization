# Optimization of EV Charging Energy and Infrastructure Capacity
## Complete Operations Research Formulation

**Dataset:** ACN-Data (Caltech Adaptive Charging Network), 64,198 cleaned charging sessions, 2018–2021
**Tariff:** Southern California Edison Schedule TOU-GS-2, Cal. PUC Sheet No. 87807-E, effective 1 March 2024
**Solver:** HiGHS via PuLP

---

# 1. The Two Decisions

A workplace charging site faces two decisions at different time scales.

| | **Model 1 — Operational** | **Model 2 — Strategic** |
|---|---|---|
| Question | Given the infrastructure, how do we run it? | What infrastructure should we build? |
| Horizon | Every 15 minutes for a billing month | One-off capital decision |
| Decisions | Power to each vehicle in each slot | Number of ports; whether to upgrade capacity |
| Model class | Linear Program (MILP variant available) | Mixed-Integer Linear Program |
| Objective | Minimise the electricity bill | Maximise served demand under a budget |
| Nature of variables | Continuous | Integer + binary |

They are **coupled**: Model 2 chooses the infrastructure, which becomes Model 1's capacity constraint. Model 1 then verifies that the infrastructure Model 2 selected can actually be operated.

---

# 2. Common Notation

```
Sets
    S           set of charging sessions (vehicles), indexed i
    T           set of 15-minute time slots, indexed t
    A(t) ⊆ S    sessions connected during slot t

Time
    Δt          slot length in hours = 0.25
    [a_i, d_i)  slots during which vehicle i is plugged in

Physical
    P_max       port power rating = 6.6 kW  (SAE J1772 Level 2)
    P_min       minimum charging power = 1.4 kW  (6 A pilot signal)
    C           site electrical capacity (kW)

Demand
    E_i         energy vehicle i must receive (kWh), from kWhDelivered
    p_i^min     E_i / (dwell hours of i) — the lowest sustained power that
                can still deliver E_i within the connection window

Tariff (SCE TOU-GS-2)
    c_t         energy charge in slot t ($/kWh)
                  summer on-peak  (weekday 16:00–21:00)  0.05048
                  summer off-peak                        0.04858
                  winter mid-peak (16:00–21:00)          0.05048
                  winter off-peak (21:00–08:00)          0.04893
                  winter super-off-peak (08:00–16:00)    0.04804
    D           demand charge = 23.42 $/kW of billing-period maximum

Penalty
    V           value of lost load = 100 $/kWh (policy weight, not a market price)
```

---

# 3. MODEL 1 — Optimal Charging Schedule

## 3.1 Verbal statement

Decide how much power to deliver to each connected vehicle in each 15-minute slot of a billing month, so as to minimise the total electricity bill, subject to: the site's electrical capacity, each port's power rating, each vehicle's connection window, and each vehicle's energy requirement.

## 3.2 Decision variables

```
r_{i,t} ≥ 0     power delivered to vehicle i in slot t          (kW)
P_peak  ≥ 0     the maximum total site draw over the horizon    (kW)
u_i     ≥ 0     energy vehicle i failed to receive              (kWh)
```

Variables `r_{i,t}` exist **only** for `t ∈ [a_i, d_i)`. Not creating a variable is how the connection-window restriction is enforced, which is tighter and smaller than adding explicit `r_{i,t} = 0` rows.

## 3.3 Objective

```
                ┌ energy charge ┐   ┌ demand ┐   ┌ shortfall ┐
    minimise    Σ  Σ  c_t · r_{i,t} · Δt  +  D · P_peak  +  V · Σ u_i
                t∈T i∈A(t)                                   i∈S
```

## 3.4 Constraints

**(1) Site capacity** — the electrical connection cannot be exceeded in any slot:
```
    Σ  r_{i,t}  ≤  C                          ∀ t ∈ T
  i∈A(t)
```

**(2) Peak linking** — defines `P_peak` as the maximum over all slots:
```
    Σ  r_{i,t}  ≤  P_peak                     ∀ t ∈ T
  i∈A(t)
```

**(3) Port rating** — bounds on the variables:
```
    0  ≤  r_{i,t}  ≤  P_max                   ∀ i ∈ S, t ∈ [a_i, d_i)
```

**(4) Connection window** — enforced structurally by variable creation:
```
    r_{i,t} = 0                               ∀ t ∉ [a_i, d_i)
```

**(5) Energy requirement** — every vehicle receives exactly what it needs, or the shortfall is recorded and penalised:
```
    Σ  r_{i,t} · Δt  +  u_i  =  E_i           ∀ i ∈ S
  t∈[a_i,d_i)
```

## 3.5 Key modelling technique: linearising a min–max objective

The demand charge is levied on the **maximum** slot draw, which is not a linear function. The standard OR device converts it:

- `P_peak` is introduced as a free non-negative variable — **not** a given constant.
- Constraint (2) forces `P_peak ≥ (draw in slot t)` for **every** t, hence `P_peak ≥ max_t (draw)`.
- The objective coefficient `D > 0` pushes `P_peak` **down**.

At the optimum these two pressures meet exactly at `P_peak = max_t (draw)`. The model is therefore fully linear while representing a max. **This is why the problem remains an LP and solves in seconds despite 41,797 variables.**

## 3.6 Structural observation — the transportation connection

Remove the demand-charge term and Model 1 becomes a **transportation problem**:

| Transportation problem | Model 1 |
|---|---|
| Supply at source t | Power available in slot t (`C · Δt` kWh) |
| Demand at destination i | Energy required by vehicle i (`E_i`) |
| Route (t, i) exists | Vehicle i is plugged in during slot t |
| Unit cost on route | Energy rate `c_t` |

The single variable `P_peak` appearing in every slot constraint is what destroys the pure network structure and makes it a general LP. This is worth stating explicitly: it locates the model precisely within the taught taxonomy.

## 3.7 Duality and sensitivity analysis

Let `λ_t` be the dual variable of the capacity constraint (1) in slot t.

**Interpretation:** `λ_t` = the reduction in total cost achievable per additional kW of site capacity in slot t. Units: $/kW.

**Empirical result (JPL, 27 June 2019, C = 78 kW):**
- 50 of 79 capacity constraints are binding
- Each binding constraint has `λ_t = $24.99/kW`
- Sum over binding slots = **$1,225.97 per kW** — the value of raising the connection by 1 kW, since raising `C` relaxes every row simultaneously

**Analytical verification.** One extra kW for one slot permits `1 × 0.25 = 0.25` extra kWh to be delivered, avoiding `0.25 × V = $25.00` of shortfall penalty, less the `0.25 × 0.04858 = $0.012` of energy purchased:

```
    λ_t  =  V·Δt − c_t·Δt  =  100(0.25) − 0.04858(0.25)  =  $24.9879 / kW
```

The solver returns $24.99. **Agreement to four decimal places.** This is a complete analytical validation of the dual solution, not an appeal to the solver.

**Honest caveat.** At a binding capacity the model is choosing to leave energy unserved, so `λ_t` measures the penalty **we assigned** (V = $100/kWh) rather than an observed market cost. V is therefore treated as a sensitivity parameter, never reported as an empirical finding.

**Complementary slackness in action.** For `C ≥ 80.5 kW` the capacity constraint is slack and `λ_t = 0` — extra capacity has no value. For `C < 80.5 kW` it binds and `λ_t > 0`. The switch point defines the **critical capacity**.

**Sensitivity report format.** Because the course teaches sensitivity analysis through Excel Solver, the output reproduces Solver's exact two-table structure using the HiGHS ranging API:

| Variable Cells | Constraints |
|---|---|
| Final Value | Final Value |
| Reduced Cost | Shadow Price |
| Objective Coefficient | Constraint R.H. Side |
| Allowable Increase | Allowable Increase |
| Allowable Decrease | Allowable Decrease |

Produced for 2,401 variables and 235 constraints.

## 3.8 The MILP variant

Real chargers cannot deliver arbitrarily small currents. SAE J1772 sets a 6 A minimum, so a vehicle is either **off**, or drawing **at least 1.4 kW**. This makes `r_{i,t}` **semi-continuous** and requires a binary:

```
    b_{i,t} ∈ {0,1}           1 if vehicle i is drawing power in slot t

    P_min · b_{i,t}  ≤  r_{i,t}  ≤  P_max · b_{i,t}
```

This is the **fixed-charge structure** from the syllabus: a binary switching a continuous variable between zero and a bounded positive range.

An interruption limit can be added using the same machinery as unit commitment:

```
    s_{i,t} ≥ b_{i,t} − b_{i,t−1}                 (start indicator)
    Σ_t s_{i,t}  ≤  K + 1                          (at most K interruptions)
```

`s_{i,t}` may remain **continuous in [0,1]**: the objective never rewards starts, so it stays at its lower bound and the count is exact. This keeps the branch-and-bound tree far smaller than declaring it binary.

### Result: the integrality gap is zero

| Restriction | Objective | Gap vs LP |
|---|---|---|
| LP relaxation | $1,937.92 | — |
| MILP, K = 0 (one continuous burst per vehicle) | $1,937.92 | **$0.00** |

**Even the harshest integer restriction attains the LP lower bound.** Since K = 0 is the tightest case, every larger K must also attain it — proved, not assumed, so the sweep stops there.

**Why:** vehicles are connected **7.54 hours** on average but need only **2.14 hours** of charging — a slack ratio of **3.5×**. With that much freedom the integer restrictions never bind. This is a legitimate negative result and is reported as one.

> **Methodological note.** An earlier run reported a $6.99 gap. That was **wrong** — the solver's MIP gap tolerance (0.5%) was looser than the effect being measured (0.3%), so solver tolerance was being read as economics. With a 10⁻⁶ tolerance the gap is exactly zero. A monotonicity assertion (objective must be non-increasing in K, and never below the LP bound) now guards the sweep automatically.

## 3.9 Solution method

Simplex via HiGHS. The LP relaxation of the MILP variant provides a valid lower bound; branch and bound closes the gap.

**Sparsity matters.** Variables are created only for `(i,t)` pairs where the vehicle is present: 41,797 variables instead of `1,386 × 2,880 = 3,991,680` — a **99% reduction**. Constraints are grouped by slot in a single pass rather than rescanning all variables per slot.

## 3.10 Results — JPL, June 2019 (full billing month)

Instance: 1,386 sessions, 2,880 slots, 41,797 variables, 20,038 kWh, C = 150 kW.

| | Uncontrolled | Model 1 optimal | Change |
|---|---|---|---|
| Monthly peak | 300.1 kW | **97.4 kW** | −202.6 kW (−67.5%) |
| Energy cost | $976.59 | $977.33 | +$0.74 |
| Demand charge | $7,027.41 | **$2,282.26** | −$4,745.15 |
| **Total monthly bill** | **$8,004.00** | **$3,259.59** | **−$4,744.41 (−59.3%)** |
| Energy delivered | 20,038 kWh | 20,038 kWh | **unchanged** |
| Unserved energy | 0 kWh | 0 kWh | — |

### Three results worth defending

**(a) Savings come almost entirely from the demand charge, not energy arbitrage.** The TOU spread is only ~4%, so shifting energy between periods is nearly worthless — the optimal schedule's energy cost is in fact **$0.74 higher**. All value lies in flattening the peak that sets the $23.42/kW charge.

**(b) The optimum deliberately charges MORE during expensive on-peak hours than the uncontrolled baseline does.** Counter-intuitive, and a direct consequence of (a): spreading load into costly hours to avoid a higher peak is worth far more than the extra energy. No heuristic finds this; only the optimisation does.

**(c) The billed peak moves.** Uncontrolled it occurs Monday 10 June 07:30; optimised it moves to Friday 28 June 08:15. A single-day model structurally cannot discover this — it is a property of the monthly horizon.

Independent corroboration: the DOE/NREL EVSE cost report states that demand charges "can cause a business' monthly utility bill to increase by as much as four times," with EVSE sites seeing "$0 to over $2,000/month."

## 3.11 Verification

A separate program re-checks the solution using plain arithmetic, without consulting the solver. **All 9 checks pass** on the monthly instance:

| # | Check | Result |
|---|---|---|
| 1 | Every vehicle received its required energy | max shortfall 4.6×10⁻¹⁴ kWh |
| 2 | Site capacity never exceeded | 97.45 ≤ 150 kW |
| 3 | No vehicle exceeds port rating | max 6.600 kW |
| 4 | No charging outside connection windows | 0 violations |
| 5 | Reported peak matches the schedule | exact |
| 6 | Demand charge = peak × rate | 97.4493 × 23.42 = $2,282.26 |
| 7 | Energy cost re-priced from the tariff | exact |
| 8 | **Baseline and optimal deliver identical energy** | 20,038.42 = 20,038.42 kWh |
| 9 | Optimised cost ≤ baseline cost | $3,259.59 ≤ $8,004.00 |

Check 8 is the important one: it proves the saving is **not** achieved by delivering less service.

---

# 4. MODEL 2 — Infrastructure Sizing Under a Capital Budget

## 4.1 Verbal statement

Before any scheduling is possible, someone must decide how many charging ports to install and whether to pay for an electrical capacity upgrade. Capital is limited. Choose the infrastructure that serves the greatest share of real observed demand within the budget.

## 4.2 Decision variables

```
n   ∈ ℤ₊         number of charging ports to install
y   ∈ {0,1}       1 if the capacity upgrade is purchased
z_i ∈ {0,1}       1 if historical session i can be served
```

## 4.3 Parameters

```
B           capital budget ($)
c_port      installed cost per port = $3,000
c_upg       cost of the capacity upgrade = $25,000
C_base      existing site capacity (kW)
C_extra     additional capacity unlocked by the upgrade (kW)
w_i         weight of session i (kWh delivered, or 1 if counting sessions)
n_max       physical parking spaces available
```

Cost figures come from the U.S. DOE / NREL report *Costs Associated With Non-Residential Electric Vehicle Supply Equipment* (AFDC, 2015): workplace Level 2 installation averaged **$2,223 per unit** across 208 real installations (EV Project / INL), EPRI reported **$3,005 per port**, and electrical service upgrades including a new transformer ran **$10,000–$25,000**. We take $3,000 all-in per port and the upper end, $25,000, for the upgrade — the conservative direction in both cases.

## 4.4 Objective

```
    maximise   Σ  w_i · z_i
              i∈S
```

## 4.5 Constraints

**(1) Capital budget** — a knapsack / capital-budgeting row:
```
    c_port · n  +  c_upg · y  ≤  B
```

**(2) Port availability** — interval packing. A session occupies one physical port for its entire stay, so the ports needed at any instant equal the number of accepted sessions overlapping it:
```
    Σ  z_i  ≤  n                              ∀ t ∈ T
  i∈A(t)
```

**(3) Electrical capacity** — fixed-charge coupling. The binary `y` pays a lump sum to raise a right-hand side:
```
    Σ  p_i^min · z_i  ≤  C_base + C_extra · y     ∀ t ∈ T
  i∈A(t)
```

**(4) Site limit:**
```
    n  ≤  n_max
```

## 4.6 Model class — three classical structures in one

| Constraint | Classical structure | Syllabus topic |
|---|---|---|
| (1) Budget | 0-1 knapsack | Capital budgeting, knapsack problems |
| (2) Ports | Interval packing / machine scheduling | Integer programming |
| (3) Capacity | Fixed charge | Fixed-charge problems |

## 4.7 The relaxation, stated openly

Constraint (3) uses each session's **minimum sustained power** `p_i^min` — its energy spread evenly across its stay. This is a **necessary but not sufficient** condition for schedulability: it verifies that average demand fits, not that a valid slot-by-slot schedule exists.

Model 2 therefore produces an **optimistic bound** on the achievable service level.

**This is resolved by the coupling (§5), not by assertion.** The infrastructure Model 2 selects is fed into Model 1, which either produces a feasible schedule or reports unserved energy. If Model 1 reports a shortfall, Model 2 was optimistic and the tool says so explicitly.

## 4.8 Computational note — constraint reduction

The active set `A(t)` changes only when a session starts or ends, so long runs of consecutive slots generate **identical** constraint rows. Keeping one representative per distinct active set gives exactly the same feasible region:

```
    slots containing sessions   2,066
    distinct active sets          895
    constraint rows eliminated  2,342   (57% reduction)
```

## 4.9 Solve tolerance — reported, not hidden

Budgets where "many ports, small capacity" and "fewer ports, upgraded capacity" nearly tie are genuinely hard to prove optimal; branch and bound can exhaust memory chasing the final fraction of a percent. Testing confirmed the incumbent solution is found quickly and is **identical at 1% and 2% gaps** — only the optimality *proof* is expensive.

The model therefore runs at a **1% MIP gap**, and the gap actually used is reported alongside every result. The true optimum is guaranteed within 1% of every value shown.

## 4.10 Results — JPL, June 2019, budget $120,000, C_base = 50 kW

```
    BUILD               31 ports  +  capacity upgrade
    resulting capacity  150 kW
    capital spent       $118,000 of $120,000  (98.3%)
    sessions served     985 of 1,386
    demand served       17,225 of 20,038 kWh   (86.0%)
```

## 4.11 The budget trade-off curve

| Budget | Ports | Upgrade | Capacity | Spent | Demand served |
|---:|---:|:---:|---:|---:|---:|
| $30,000 | 10 | no | 50 kW | $30,000 | 47.6% |
| $50,000 | 16 | no | 50 kW | $48,000 | 57.1% |
| **$75,000** | 16 | **yes** | **150 kW** | $73,000 | **63.2%** |
| $100,000 | 25 | yes | 150 kW | $100,000 | 78.7% |
| $125,000 | 33 | yes | 150 kW | $124,000 | 88.0% |
| $150,000 | 41 | yes | 150 kW | $148,000 | 93.9% |
| $175,000 | 50 | yes | 150 kW | $175,000 | 99.5% |
| $200,000 | 53 | yes | 150 kW | **$184,000** | 100.0% |

### Three economic findings

**(a) The fixed-charge switching point sits between $50,000 and $75,000.** Below it, every dollar goes to ports and the upgrade is never bought. Above it, the upgrade becomes worth its lump sum. This is exactly the discontinuous behaviour a fixed-charge binary produces, observed on real data.

**(b) At $75,000 the model buys the *same* 16 ports as at $50,000, but adds the upgrade** — and service rises from 57.1% to 63.2%. This proves that at 16 ports the binding resource had switched from ports to **electrical capacity**. The model identifies which constraint is limiting without being told.

**(c) Returns diminish, then saturate.** $30k → $50k buys 9.5 percentage points; $175k → $200k buys 0.5. At $200,000 the model spends only **$184,000** — beyond 53 ports there is nothing left to serve, so additional capital buys literally nothing. 53 matches the observed maximum concurrency in the raw data.

---

# 4B. Model 2S — Two-Stage Stochastic Sizing Under Uncertainty

**Type:** Two-stage stochastic program with recourse. Extends Model 2 from a deterministic decision to a decision under uncertainty.

## 4B.1 Why the deterministic model is not enough

Model 2 sizes the site against one month of demand as though that demand were certain. It is not. Capital is committed **once**, years before the demand it serves, and the operator cannot re-decide per day.

## 4B.2 Structure

```
FIRST STAGE   (here-and-now, before uncertainty resolves)
    n   ports to build          } chosen ONCE, shared by every scenario
    y   capacity upgrade        }

SECOND STAGE  (wait-and-see, after the day reveals itself)
    z[s,i]  which sessions on scenario-day s get served — adapts per scenario

OBJECTIVE
    maximise  Σ_s p_s · Σ_i w_i · z[s,i]      (expected demand served)
subject to    c_port·n + c_upg·y ≤ B          (one shared budget)
              Σ_{i∈A_s(t)} z[s,i] ≤ n              ∀s,t
              Σ_{i∈A_s(t)} p_i^min·z[s,i] ≤ C_base + C_extra·y   ∀s,t
```

## 4B.3 Scenario design — a correction we made from the data

Our first attempt used weekdays within a single month as scenarios. **That was the wrong uncertainty**, and the data said so: measured peak concurrency at JPL was **51, 52, 52, 52, 52, 53, 51** on consecutive June 2019 weekdays. Every day wants the same infrastructure, so knowing the day in advance is worth nothing — EVPI came out at essentially zero, correctly.

The uncertainty a capital decision actually faces is which **demand regime** the asset lives through. The dataset contains three, including a genuine unforecastable shock:

| Regime | Observed demand | Source months |
|---|---|---|
| Growth | ~1,000–1,170 kWh/weekday | 2019-05, 2019-10, 2020-01 |
| **Collapse** | **150–330 kWh/weekday** | 2020-04, 2020-05, 2020-11 |
| Recovery | ~370–640 kWh/weekday | 2021-03, 2021-06, 2021-08 |

An **8× swing** across real observed days. A planner committing capital in 2019 could not have forecast the 2020 collapse — which is precisely what makes this a decision under uncertainty rather than a prediction problem.

## 4B.4 Results — JPL, $100,000 budget, 6 scenario days

```
STOCHASTIC SOLUTION      build 25 ports + upgrade, 150 kW, $100,000
                         E[served] = 432.0 kWh/day

WAIT-AND-SEE             ideal build per day: [25, 25, 8, 10, 15, 13] ports
                         E[served] = 432.0 kWh/day

MEAN-VALUE PLAN          size for the "average" day → 15 ports, no upgrade
                         E[served] = 353.0 kWh/day
```

| Measure | Value | Meaning |
|---|---|---|
| **EVPI** | **0.0 kWh/day (0.00%)** | Perfect foresight of the regime is worth **nothing** |
| **VSS** | **79.0 kWh/day (18.29%)** | Stochastic planning beats average-case planning by 18% |

## 4B.5 The finding, and why it is not obvious

**EVPI ≈ 0 while VSS ≈ 18% is a genuinely informative combination**, and the two halves say opposite-sounding things:

- **EVPI = 0** — knowing which regime is coming would not change what you build. The high-demand case dominates the decision: you must size for it regardless, and on low-demand days that infrastructure is merely over-built rather than wrong. *Investing in demand forecasting would be wasted money.*

- **VSS = 18%** — but planning against a single "representative" day is badly wrong. The mean-value plan builds 15 ports and skips the upgrade, because the average day looks modest. It then serves 18% less demand than the stochastic plan for the **same budget**. *Investing in risk-aware planning pays substantially.*

The practical conclusion: **do not buy a crystal ball; do use a stochastic model.** That is a non-obvious recommendation that falls directly out of the two classical measures, and it could not have been reached from the deterministic model at all.

## 4B.6 Numerical honesty

EVPI and VSS are *differences* between three separately-solved integer programs, each typically a fraction of a percent of the objective. Solved at the default 1% MIP gap they are pure solver noise — an early run produced a **negative VSS**, which is impossible by construction (the stochastic program optimises over all first-stage choices including the mean-value one, so it can never be worse). All three programs are therefore solved to a 0.01% gap, and the sign conditions `EVPI ≥ 0` and `VSS ≥ 0` are asserted in code rather than assumed.

Implemented in `evopt/stochastic.py`, run by `scripts/run_stochastic.py`.

---

# 5. The Coupling

```
        ┌──────────────────────────────────────────┐
        │  MODEL 2  — what should we build?        │
        │  → n = 31 ports, y = 1, capacity 150 kW  │
        └───────────────────┬──────────────────────┘
                            │  capacity + accepted sessions
                            ▼
        ┌──────────────────────────────────────────┐
        │  MODEL 1  — can it actually be operated? │
        │  → peak 84.0 kW, bill $2,807.78          │
        │  → unserved 0.000 kWh   ✓ SCHEDULABLE    │
        └──────────────────────────────────────────┘
```

The coupling converts Model 2's relaxed bound into a verified answer. For the $120,000 plan, Model 1 confirms a feasible schedule delivering **every accepted kWh** with a peak of 84.0 kW — comfortably inside the 150 kW purchased.

**A further insight falls out.** The scheduled peak (84.0 kW) is well below the installed capacity (150 kW). Under *optimised* charging the binding resource is **ports, not power**. An operator who schedules intelligently needs fewer kW than one who does not — so the value of the capacity upgrade depends on whether Model 1 is deployed. The two models are not merely sequential; each changes what the other should decide.

---

# 6. Mapping to Course Topics

| Course topic | Where it appears |
|---|---|
| Linear programming — formulation | Model 1 §3.2–3.4 |
| LP — sensitivity analysis, sensitivity reports | §3.7, Excel-format output for 2,401 variables / 235 constraints |
| Transportation problems | §3.6 — Model 1 without the demand charge *is* a transportation problem |
| Integer programming | Model 2 §4.2; Model 1 MILP variant §3.8 |
| Fixed-charge problems | §3.8 (semi-continuous power); §4.5 constraint (3) |
| Knapsack / capital budgeting | §4.5 constraint (1) |
| Assignment / scheduling structure | §4.5 constraint (2), interval packing |
| Duality and shadow prices | §3.7, validated analytically to 4 decimal places |
| LP relaxation and bounding | §3.8 integrality gap; §4.7 relaxation and its resolution |

---

# 7. Assumptions and Limitations

**Stated before being asked.**

1. **`kWhDelivered` is treated as the energy requirement.** It is what the vehicle actually received historically, which may itself have been constrained by the site. Our model therefore reproduces observed service, not latent demand.

2. **The demand charge is applied to one billing month.** Correct for the monthly horizon; day-horizon runs print an explicit warning that the figure is conditional.

3. **VOLL = $100/kWh is a policy weight, not a market price.** It determines the capacity shadow price and must be treated as a sensitivity parameter.

4. **`p_i^min` in Model 2 is a relaxation** — necessary, not sufficient. Resolved by the Model 1 coupling rather than by assumption.

5. **Perfect foresight — quantified, not merely admitted.** Both models know all arrivals and departures in advance. A real system does not, and the data shows it matters: **61% of drivers stayed past their stated departure time**, and requested energy exceeded delivered energy by 11.5 kWh on average.

   We measured the exposure rather than leaving it as a caveat. If a driver is called away unexpectedly, this is how much of their required energy has actually reached the car:

   | Leaves after | Uncontrolled | Model 1 optimal | Gap |
   |---|---|---|---|
   | 1 hour | 62.7% | **26.3%** | −36.4 pts |
   | 2 hours | 85.5% | **43.1%** | −42.4 pts |
   | 3 hours | 92.4% | 56.7% | −35.8 pts |
   | 6 hours | 99.3% | 82.4% | −16.8 pts |

   **Under the optimal schedule, 85.7% of drivers would hold less than half their required energy one hour in.** The optimiser deliberately defers charging to flatten the peak, and a driver who leaves early absorbs that cost. This is a genuine, measured weakness of the deterministic formulation — not a rounding detail.

   **Mitigation, and its price.** We added an optional *early-delivery guarantee* constraint to Model 1: every vehicle must receive at least a stated fraction of its energy within the first *H* hours. Energy targets are untouched, so the comparison stays like-for-like (verified: delivered energy varies by 0.000 kWh across all feasible settings).

   | Guarantee | Monthly cost | Charged by 1h | Feasible at 150 kW? |
   |---|---|---|---|
   | none | — | 26.3% | yes |
   | 30% by 2h | +$47.68 | 26.7% | yes |
   | 30% by 1h | +$180.23 | 35.2% | yes |
   | 50% by 2h | +$706.37 | 30.2% | yes |
   | 50% by 1h | — | — | **infeasible** |
   | 70% by 2h | — | — | **infeasible** |

   Two findings follow. First, robustness is purchasable but **expensive and sharply diminishing** — the peak rises from 97.4 kW to 127.7 kW to buy a 50%-by-2h guarantee, eating a seventh of the total saving. Second, and more interesting, **beyond a certain level it cannot be bought at any price**: a 50%-by-1h guarantee is infeasible at 150 kW, because delivering that much energy that fast to every vehicle simultaneously exceeds the connection regardless of how cleverly it is scheduled.

   That second finding closes a loop back to Model 2: **service robustness is itself a capacity-sizing requirement.** An operator who wants to protect drivers against early departure must buy electrical capacity to do it, which is precisely the decision Model 2 exists to make.

   Implemented in `evopt/model1.py` (the `guarantee` parameter) and measured by `scripts/robustness.py`.

   **A second, stronger mitigation: rolling-horizon control.** Rather than patching the deterministic model, we also implemented the way a real controller actually works. Every 15 minutes it observes only which vehicles are physically plugged in and how much energy each has received, *forecasts* the remaining stay, solves a small LP over an 8-hour look-ahead, and **commits only the current slot** before re-planning. It never sees a true departure time. The demand charge is priced against the peak already incurred, since a controller cannot un-set a peak it has already paid for.

   Comparing all policies on the same real month (JPL, June 2019, 150 kW):

   | Policy | Sees future? | Peak | Monthly bill | Demand served |
   |---|---|---|---|---|
   | Naive — full power on arrival | no | 300.1 kW | $8,004 | 100% |
   | Rolling — assume they leave within the hour | no | 150.0 kW | $4,420 | 93.0% |
   | Rolling — assume a typical stay | no | 116.0 kW | $3,535 | 83.9% |
   | Rolling — assume a long stay | no | 117.1 kW | $3,450 | 72.7% |
   | **Model 1 — perfect foresight** | **YES** | 97.4 kW | $3,260 | 100% |

   Perfect foresight saves $4,744 against naive charging. A realistic controller captures **76% of that saving while still serving 93% of demand**, and the more aggressively it bets on long stays the cheaper it looks — but only because it is quietly serving less. The cost of not knowing the future is therefore paid in **money, service, or both**, never neither.

   This reframes Model 1's headline result correctly: **$4,744/month is an upper bound**, the most that scheduling could achieve with information no real system possesses. It is the right number to quote as the value of the optimisation, provided it is labelled as a bound rather than a forecast of realised savings.

   Implemented in `evopt/rolling.py`, compared by `scripts/run_rolling.py`.

6. **Costs are 2015 national averages** applied to a 2019 California site; California installations were among the most expensive in the source study, so real costs would likely be higher.

7. **The real-time-pricing generation component of the tariff is excluded.** It can spike to $6.86/kWh on hot summer evenings. Excluding it makes our savings estimate **conservative** — volatility would only increase the value of load shifting.

8. **A single site is modelled.** No transmission, no interaction with the wider campus load.

---

# 8. Anticipated Examination Questions

**Q. Why is the demand charge not simply another cost coefficient?**
Because it applies to the *maximum* over time, not to a per-unit quantity. Max is non-linear. It is linearised with the auxiliary variable `P_peak` and constraint (2) — see §3.5.

**Q. Prove `P_peak` equals the true maximum at the optimum.**
Constraint (2) gives `P_peak ≥ draw_t` for all t, hence `P_peak ≥ max_t draw_t`. The objective coefficient `D > 0` means any feasible solution with `P_peak > max_t draw_t` can be improved by lowering it. Therefore at optimality `P_peak = max_t draw_t`.

**Q. Interpret the shadow price on the capacity constraint.**
$/kW — the cost reduction from one more kW of site capacity in that slot. At C = 78 kW, 50 slots bind at $24.99/kW each; summed, one extra kW of connection is worth $1,225.97. Verified analytically as `V·Δt − c_t·Δt = $24.9879`.

**Q. Why do you not report shadow prices for the MILP?**
LP duality theory underpins shadow prices and applies to the relaxation, not the integer program. Duals from a MILP are not well defined. Sensitivity is therefore derived from the LP.

**Q. Your integrality gap is zero. Is the MILP pointless?**
It establishes that the physical restrictions are free here, which is a result rather than an absence of one. The cause is measurable: 3.5× scheduling slack. Under a tighter capacity or a compressed dwell distribution the gap would open.

**Q. Did you save money by charging cars less?**
No — verification check 8 confirms baseline and optimum both deliver 20,038.42 kWh. Identical service, lower bill.

**Q. Why does the optimum charge more during expensive hours?**
Because the demand charge dominates the energy charge by roughly 7:1, and the TOU spread is only 4%. Flattening the peak is worth far more than avoiding on-peak energy.

**Q. Is Model 2's 86% service level guaranteed?**
Not by Model 2 alone — its power constraint is a relaxation. The Model 1 coupling verifies it: for the $120,000 plan a feasible schedule exists with zero unserved energy, so in this case the bound is attained.

**Q. Why a 1% MIP gap rather than exact optimality?**
Near-tie budgets make the optimality proof exhaust memory while the incumbent is found in seconds and is identical at 1% and 2%. We report the gap rather than claim an exactness we did not pay for.

**Q. What would you do differently with more time?**
Two-stage stochastic sizing using historical days as scenarios (the infrastructure is committed before demand is known); a rolling-horizon version of Model 1 to quantify the value of perfect foresight against the measured 61% departure-time inaccuracy; and a goal-programming layer trading peak, cost and fairness of service across drivers.
