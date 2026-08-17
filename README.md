# EV Charging Optimisation — Operations Research Project

Optimisation of electric-vehicle charging energy and infrastructure capacity
at workplace charging sites, built on the Caltech ACN-Data dataset (Caltech
and JPL sites, 2018–2021).

Two coupled decisions are modelled:

- **Model 1 (Operational, LP/MILP)** — given fixed site capacity, schedule
  power to each vehicle in each 15-minute slot to minimise the electricity
  bill under SCE Schedule TOU-GS-2.
- **Model 2 (Strategic, MILP)** — choose how many charging ports to install
  and whether to upgrade site capacity, to maximise served demand under a
  capital budget.

Also included: sensitivity analysis, an interruption-tolerance sweep, a
rolling-horizon re-optimisation model, a robustness/exposure-margin
analysis, and a two-stage stochastic extension of Model 2 under demand
uncertainty.

See [`docs/OR_Models.md`](docs/OR_Models.md) for the full mathematical
formulation.

## Running it

```
pip install streamlit pandas numpy scipy pulp pyarrow matplotlib openpyxl
streamlit run app.py
```

Individual models can also be run from the command line, e.g.:

```
python scripts/run_model1.py --site jpl --year 2019 --month 6 --cap 100
python scripts/verify_model1.py --site jpl --year 2019 --month 6 --cap 100
```

## AI tool disclosure

Portions of this codebase (scripting, debugging, testing, and code review)
were developed with the assistance of Claude (Anthropic). All modelling
decisions, formulations, and results were reviewed and verified by the
project author.
