# Optimization of EV Charging Energy and Infrastructure Capacity

**Operations Research Project — Review 1 Submission**

**Group members:** [Name 1], [Name 2], [Name 3], [Name 4]
**Dataset:** ACN-Data — Adaptive Charging Network Dataset
**Dataset source:** California Institute of Technology, https://ev.caltech.edu/dataset

---

## 1. Problem Statement

Workplace electric-vehicle charging is a shared-infrastructure problem with two coupled decisions. **Operationally**, a site operator with a fixed number of charging ports and a fixed electrical connection must decide, at fine time resolution, how much power to deliver to each connected vehicle so that every driver's energy need is met without exceeding the site's electrical capacity, while minimizing the cost of energy purchased under a time-varying commercial tariff. **Strategically**, before any of that scheduling can happen, the operator must decide how much infrastructure to build in the first place — how many charging ports, and whether to invest in additional electrical capacity — under a fixed capital budget, so that as much real driver demand as possible can be served.

This project uses three years of real charging-session records from a live deployment (Caltech and NASA JPL campuses, operated by Caltech's Adaptive Charging Network) to answer both questions with two structurally different optimization models drawn from this course: a **linear program** for the operational scheduling decision, and an **integer program** for the strategic capacity-sizing decision. The two are coupled — the capacity chosen by the strategic model becomes the operating constraint fed into the operational model — so the tool shows not just an abstract optimum, but the real operational consequence of a real investment decision.

### 1.1 Why this matters

Uncoordinated ("dumb") charging — where every vehicle draws maximum power immediately on arrival — is the default behavior of nearly all commercial charging deployments today. It is also the worst case for two reasons that this project quantifies directly on real data:

1. **Commercial electricity tariffs bill a demand charge** on the single highest 15-minute power peak in a month, independent of total energy consumed. A single uncoordinated morning rush can set a site's electricity bill for 30 days.
2. **Shared electrical infrastructure has a hard capacity limit.** Our own analysis of the dataset (Section 4) shows that one of the two real sites in this data ran at its physical capacity ceiling for approximately a third of its three-year operating life — meaning the capacity-sizing question is not hypothetical, it already happened.

---

## 2. Literature Review

### 2.1 The dataset and its origin

The Adaptive Charging Network (ACN) was deployed at Caltech in 2016 and later extended to NASA JPL. Caltech published the underlying dataset and, separately, the real-time control algorithm that runs the physical hardware:

- Lee, Z., Li, T., Low, S. — *ACN-Data: Analysis and Applications of an Open EV Charging Dataset* — Caltech (source of our dataset). [PDF](https://ev.caltech.edu/assets/pub/ACN_Data_Analysis_and_Applications.pdf)
- Lee, Z., Low, S. et al. — *Adaptive Charging Networks: A Framework for Smart Electric Vehicle Charging* — describes the deployed control system. [arXiv:2012.02636](https://arxiv.org/abs/2012.02636)
- *ACN-Sim: An Open-Source Simulator for Data-Driven Electric Vehicle Charging Research* — the accompanying simulation framework. [arXiv:2012.02809](https://arxiv.org/pdf/2012.02809)

### 2.2 Charging scheduling under grid constraints (motivates Model 1)

- Hu et al. (2014) formulate an LP that determines an optimal EV charging schedule minimizing aggregator cost while preventing distribution-system congestion — the closest prior LP formulation to our Model 1.
- *A Two-Stage Stochastic Optimization Model for Scheduling Electric Vehicle Charging* — [OSTI](https://www.osti.gov/servlets/purl/1362132)
- *On–Off Scheduling for Electric Vehicle Charging Using Binary Optimization Approaches* — an integer formulation of the scheduling problem. [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8588457/)

### 2.3 Infrastructure sizing and capacity planning (motivates Model 2)

- *A two-stage optimization framework for EV charging station planning considering investment cost and service satisfaction* — siting and capacity co-optimization. [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0306261925016411)
- *Research on optimization algorithms for localization and capacity determination of chargers* — compares genetic algorithms, surrogate optimization, and MILP for capacity sizing. [Nature Scientific Reports](https://www.nature.com/articles/s41598-024-66231-6)

### 2.4 Departure-time and demand uncertainty (motivates our data-quality analysis)

- *A Two-Layers Predictive Algorithm for Workplace EV Charging* — establishes that driver-stated departure times are frequently inaccurate. [arXiv:2307.08311](https://arxiv.org/pdf/2307.08311)
- *Scheduling EV charging with uncertain departure times* — [ResearchGate](https://www.researchgate.net/publication/359491901_Scheduling_EV_charging_with_uncertain_departure_times)

### 2.5 The gap this project addresses

Section 2.2 optimizes operations with infrastructure held fixed. Section 2.3 optimizes infrastructure with operations approximated or simulated. Section 2.1's own Caltech-authored work solves a *third*, different problem: real-time control of live hardware via convex optimization and model predictive control, re-solving continuously as unpredictable arrivals occur.

**No prior work we found couples a retrospective capacity-sizing decision to an operational scheduling decision on this dataset, evaluated in real currency against a real published tariff.** That coupling — and the empirical capacity-saturation finding that motivates it — is the contribution of this project.

---

## 3. Novelty and Positioning

This project does not claim a new algorithm. EV charging optimization is an active, well-published research area, including by the team that built and published this exact dataset. Positioning:

> *Prior work on this dataset, including from the team that published it, addresses real-time control of live charging hardware using convex optimization and model predictive control. We address a different question: using the completed historical record, was this deployment's infrastructure correctly sized, and what would optimal scheduling have cost in hindsight? We answer this using the linear programming, sensitivity analysis, integer programming, and Analytic Hierarchy Process techniques taught in this course, and we quantify the answer in real currency against the site's actual historical operation and a real, currently-filed commercial electricity tariff.*

Three concrete, verifiable differentiators:

1. **A retrospective capacity right-sizing finding, derived by us from raw session data.** JPL's site reached its observed peak concurrency of 52 simultaneous sessions in roughly 31% of all sessions across 3.5 years of operation — meaning it operated at its physical ceiling for a large share of its life. This number appears nowhere in the cited literature; it is computed directly from the raw timestamps in Section 4.
2. **A real-dollar counterfactual.** Using Southern California Edison's currently-filed commercial tariff (Schedule TOU-GS-2, Cal. PUC Sheet No. 87807-E, effective March 1, 2024 — a real, citable, CPUC-approved rate), we compute what the site's actual historical sessions would have cost under our optimized schedule versus an uncoordinated baseline.
3. **A Multicriteria Decision-Making layer (AHP) for the capital investment choice** between competing infrastructure options (add ports only / upgrade the electrical connection / do nothing), with a formal consistency check — a course technique with no counterpart in the cited systems-engineering literature.

---

## 4. Dataset

**Source:** ACN-Data, Caltech, https://ev.caltech.edu/dataset (registered API access, official Caltech-published data, CC-licensed for research use).

**Scale:** 65,062 raw charging sessions across two sites (Caltech: 31,424; JPL: 33,638), spanning April 2018 to September 2021. After cleaning (dropping records with missing timestamps, non-positive energy, or physically implausible average power), **64,198 usable sessions** remain — a 1.3% drop rate.

**Per-session fields used:** `connectionTime`, `disconnectTime`, `kWhDelivered`, `stationID`, `spaceID`, `siteID`, and — for roughly 73% of sessions — a driver-entered `userInputs` block containing `kWhRequested` and `requestedDeparture`, i.e. the driver's *stated intent at plug-in time*, distinct from what actually happened.

### 4.1 Descriptive statistics (full results and charts in `outputs/figures/`)

| Statistic | Value |
|---|---|
| Total sessions (cleaned) | 64,198 |
| Date range | 2018-04-25 to 2021-09-13 |
| Total energy delivered | 741,515 kWh |
| Mean energy per session | 11.55 kWh (median 8.97) |
| Mean dwell time | 6.35 hours |
| Mean delivered power | 2.40 kW |
| Weekend share of sessions | 8.5% |
| **Peak concurrent sessions, JPL** | **52** |
| Sessions with driver-stated intent | 46,987 (73.2%) |
| Mean (requested − delivered) energy | +11.48 kWh |
| Share of sessions overstaying requested departure | 61.3% |

### 4.2 Key findings

**Finding 1 — capacity saturation at JPL.** JPL's peak-concurrency distribution shows a sharp spike at exactly 52 simultaneous sessions, touching over 10,000 of JPL's 33,638 sessions. Caltech's distribution, by contrast, is smooth with no such spike. This asymmetry is direct evidence that JPL operated at its physical port-count ceiling for a substantial share of its life — the empirical justification for Model 2.

**Finding 2 — driver-stated intent is systematically unreliable.** Among sessions with logged driver input, requested energy exceeds delivered energy by 11.5 kWh on average, and 61% of drivers stay connected past their own stated departure time. This is consistent with, and quantitatively confirms, prior literature's finding that stated departure times are largely inaccurate (Section 2.4) — and justifies why Model 1 treats requested inputs as unreliable signals rather than hard constraints.

**Finding 3 — sharp commuter arrival peak.** Arrivals concentrate heavily between 6 AM and 9 AM, consistent with workplace commuter charging. This is the operational justification for a demand-charge-aware objective in Model 1: an uncoordinated system lets this narrow arrival window set the month's peak demand charge.

---

## 5. Model 1 — Optimal Charging Schedule (Linear Program)

**Type:** Linear Programming, with sensitivity analysis (course topics: LP formulation, LP sensitivity analysis and interpretation of sensitivity reports).

### 5.1 Decision variables

```
r[i,t]  ≥ 0     power delivered to session i in time slot t          (kW)
P_peak  ≥ 0     the billing-period peak power draw across all slots  (kW)
u[i]    ≥ 0     unmet energy for session i (slack, penalized)        (kWh)
```

### 5.2 Parameters

```
Δt              slot duration (15 minutes = 0.25 h)
rate(t)         SCE Schedule TOU-GS-2 energy rate in slot t          ($/kWh)
                  = 0.05048  if t falls in 4pm-9pm (On-Peak)
                  = 0.04858  otherwise (Off-Peak)
demand_rate     Facilities-Related Demand charge = 23.42             ($/kW)
Cap_max         maximum simultaneous site power draw (transformer)   (kW)
p_max_i         maximum charge rate of session i's port (6.6 kW, Level 2)
E_i             energy target for session i (kWhDelivered, from data)
[a_i, d_i]      session i's connection/disconnection window (slots)
VOLL            penalty cost per kWh of unmet demand ($100/kWh — large
                enough that the optimizer only leaves demand unmet
                when physically infeasible to serve it)
```

### 5.3 Objective

```
minimize   Σ_t  rate(t) · ( Σ_i r[i,t] ) · Δt      ← energy cost
         + demand_rate · P_peak                     ← demand charge
         + VOLL · Σ_i u[i]                          ← unserved-energy penalty
```

### 5.4 Constraints

```
(1) Capacity limit:        Σ_i r[i,t]  ≤  Cap_max                    ∀t

(2) Peak-linking (min-max): Σ_i r[i,t]  ≤  P_peak                    ∀t
    — the standard LP encoding of a min-max objective: P_peak is not
      given, it is driven up to the largest slot total by constraint
      (2), and driven down by its cost in the objective.

(3) Session window:         r[i,t] = 0     for t ∉ [a_i, d_i)

(4) Port rating:             0 ≤ r[i,t] ≤ p_max_i                    ∀i,t

(5) Energy requirement:      Σ_t r[i,t]·Δt + u[i]  =  E_i             ∀i
```

### 5.5 Sensitivity analysis plan

Because the professor's course teaches sensitivity analysis through Excel Solver's standard report format, Model 1's output includes a sensitivity report using the same structure and vocabulary: a Variable Cells table (Reduced Cost, Objective Coefficient, Allowable Increase/Decrease) and a Constraints table (Shadow Price, Constraint R.H. Side, Allowable Increase/Decrease) for the capacity constraint (1) in particular — its shadow price is the marginal value, in $/kW, of one additional kW of site capacity, which directly informs the investment decision in Model 2.

### 5.6 Baseline for comparison

An uncoordinated ("naive") baseline schedules every session at full port power (6.6 kW) immediately upon arrival until either its energy target is met or it departs. Comparing the naive schedule's cost to the LP-optimal schedule's cost, on the same real sessions and the same real tariff, produces the counterfactual dollar-savings result described in Section 3.

### 5.7 Results — JPL, 27 June 2019 (implemented and solved)

Test day: a summer weekday at JPL with 77 overlapping sessions and 1,090 kWh to deliver — a maximum-concurrency day, so the peak it sets is the month's billing peak.

| | Uncontrolled | Model 1 optimal | Change |
|---|---|---|---|
| Peak site demand | 269.5 kW | **80.5 kW** | −189.0 kW (−70.1%) |
| Energy cost (this day) | $53.16 | $53.45 | +$0.29 |
| Monthly demand charge set by this peak | $6,310.66 | **$1,884.47** | **−$4,426.19** |
| Energy left unserved | 0 kWh | 0 kWh | — |

**Combined saving: $4,425.90 — a 69.5% reduction** — with every kWh of real demand still delivered.

Three findings worth defending in the review:

1. **Essentially all of the saving comes from the demand charge, not from energy arbitrage.** The TOU spread on this tariff is only about 4% (on-peak $0.05048 vs off-peak $0.04858/kWh), so shifting energy between periods is nearly worthless — the optimal schedule's energy cost is fractionally *higher* than the baseline's. The value lies entirely in flattening the peak that sets the $23.42/kW monthly charge.

2. **The optimal schedule deliberately charges more during the expensive on-peak window than the uncontrolled one does.** Counter-intuitive, and a direct consequence of finding 1: spreading load into expensive hours to avoid a higher peak is worth far more than the extra energy cost. This is the kind of non-obvious result that falls out of an optimisation and never out of a heuristic.

3. **The uncontrolled profile peaks at 269.5 kW — 80% above the 150 kW capacity assumed here.** An uncontrolled site would trip its protection or require a far larger and more expensive grid connection. This is the empirical bridge into Model 2.

### 5.8 Critical capacity and shadow prices

Sweeping the capacity constraint (`outputs/model1_capacity_sweep.csv`) identifies a **critical capacity of 80.5 kW** — the smallest site capacity that still serves 100% of this day's real demand. Above it the capacity constraint is slack and its shadow price is zero, so extra capacity has no value. Below it the constraint binds and demand goes unserved.

At a binding capacity (e.g. 78 kW), 50 of the 79 capacity constraints are active with a shadow price of **$24.99/kW** each. This is verifiable analytically: relaxing one slot by 1 kW allows an extra 1 kW × 0.25 h = 0.25 kWh to be delivered, avoiding 0.25 × VOLL = $25.00 of penalty, less the $0.012 of energy actually purchased — giving $24.988, matching the solver to four decimal places.

**Caveat stated before being asked:** the binding case is one where the model chooses to leave energy unserved, so this shadow price measures the penalty *we assigned* to unserved demand (VOLL = $100/kWh), not a market-observed cost. VOLL is therefore treated as a sensitivity parameter, not reported as an empirical finding.

Full Excel-Solver-format reports: `outputs/sensitivity_variable_cells.csv` (2,401 variables) and `outputs/sensitivity_constraints.csv` (235 constraints), each carrying Final Value, Reduced Cost / Shadow Price, Objective Coefficient / R.H. Side, and Allowable Increase / Decrease, produced via the HiGHS ranging API.

---

## 6. Model 2 — Charger and Capacity Sizing Under a Budget

**Type:** Integer Programming — a capital-budgeting / fixed-charge / knapsack-family model (course topics: integer programming, fixed-charge problems, capital budgeting problems).

### 6.1 Decision variables

```
n  ∈ ℤ⁺        number of charging ports to install
y  ∈ {0,1}      1 if the electrical capacity upgrade is purchased
z_s ∈ {0,1}     1 if historical session s is fully servable under (n, y)
```

### 6.2 Parameters

```
c_port          cost per installed port
c_upgrade       fixed cost of the capacity upgrade
Cap_base        existing electrical capacity (kW)
Cap_extra       additional capacity unlocked by the upgrade (kW)
p_max           rated power per port (kW)
B               total investment budget
overlap_s       real, data-derived peak concurrency during session s's
                own connection window (Section 4, Finding 1)
```

### 6.3 Objective

```
maximize   Σ_s  z_s        (optionally kWh-weighted)
```

### 6.4 Constraints

```
(1) Budget:              c_port·n + c_upgrade·y  ≤  B

(2) Capacity linking:    n · p_max  ≤  Cap_base + Cap_extra · y
    — couples the two decisions: ports cannot be installed beyond what
      the (possibly upgraded) connection can simultaneously supply.

(3) Servability:         z_s ≤ 1  if n ≥ overlap_s, else z_s = 0
    — a session is only fully servable if enough ports were installed
      to cover its real observed concurrent demand.
```

### 6.5 Coupling to Model 1

Once Model 2 selects `n*` and `y*`, these become Model 1's `Cap_max = min(n*·p_max, Cap_base + Cap_extra·y*)` for a re-run of the operational schedule — showing the actual operating cost and peak demand that follow from a given capital decision.

### 6.6 Multicriteria layer (AHP)

Where multiple candidate investment packages (e.g., ports-only / upgrade-only / combined) are compared, criterion weights (cost, service-level improvement, implementation risk) are elicited via pairwise comparison and combined into a single score, with the consistency ratio checked against the standard CR < 0.10 threshold before the weights are accepted.

---

## 7. Planned User Interface

| Page | Function |
|---|---|
| Data | Load the cleaned dataset; view row counts, date range, schema |
| Statistics | On-demand descriptive statistics and charts (Section 4) |
| Model selection | Choose Model 1, Model 2, or both coupled |
| Parameters | Set transformer capacity, budget, tariff period, date/session filter |
| Results | Schedule chart, cost breakdown, sensitivity report (Excel-style), capacity decision, coverage results |

## 8. Technology

Python (pandas, NumPy) for data processing; **PuLP** with the **HiGHS** solver for both LP and MILP models; a dashboard layer (to be finalized) for the interactive UI.

## 9. References

All sources cited inline in Sections 2 and 3 with direct links; full tariff citation: Southern California Edison, Schedule TOU-GS-2-RTP, Cal. PUC Sheet No. 87807-E, effective March 1, 2024, https://www.sce.com/sites/default/files/custom-files/PDF_Files/ELECTRIC_SCHEDULES_TOU-GS-2-RTP.pdf
