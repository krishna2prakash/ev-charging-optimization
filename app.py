"""
Optimization of EV Charging Energy and Infrastructure Capacity
Interactive dashboard.

Meets the project requirement of a user interface through which the data can
be loaded, statistics generated on demand, and at least two different
optimisations selected and run by the user.

Run:  streamlit run app.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

_HERE = Path(__file__).resolve().parent
for _p in (_HERE, _HERE / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import evopt
import ui_theme as ui

st.set_page_config(page_title="EV Charging Optimisation",
                   page_icon="⚡", layout="wide",
                   initial_sidebar_state="expanded")
ui.inject()


# ==========================================================================
# Cached loading
# ==========================================================================
@st.cache_data(show_spinner=False)
def load_clean_dataset():
    path = evopt.PROCESSED / "sessions_clean.parquet"
    return pd.read_parquet(path) if path.exists() else None


@st.cache_data(show_spinner=False)
def load_horizon(site: str, start: str, n_days: int):
    sessions, period_start, n_slots = evopt.load_period(site, start, n_days)
    sessions = evopt.to_slots(sessions, period_start, n_slots)
    times = evopt.slot_times(period_start, n_slots)
    return sessions, period_start, n_slots, times


def money(x):
    return f"${x:,.0f}"


# ==========================================================================
# Dataset
# ==========================================================================
def page_data(df):
    ui.hero(
        "ACN-Data · California Institute of Technology",
        "The dataset",
        "Every workplace charging session recorded by Caltech's Adaptive "
        "Charging Network at the Caltech campus and NASA's Jet Propulsion "
        "Laboratory, 2018–2021. Real arrivals, real departures, real energy.")

    ui.tiles([
        ("Sessions", f"{len(df):,}", "after cleaning", ""),
        ("Energy delivered", f"{df['kWhDelivered'].sum():,.0f}", "kWh", ""),
        ("Sites", f"{df['site'].nunique()}", "Caltech · JPL", "neutral"),
        ("Period", f"{pd.to_datetime(df['arrival_date']).dt.year.min()}"
                   f"–{pd.to_datetime(df['arrival_date']).dt.year.max()}",
         f"{df['arrival_date'].min()} → {df['arrival_date'].max()}", "neutral"),
    ])

    with ui.panel("Per site"):
        st.dataframe(
            df.groupby("site").agg(
                sessions=("sessionID", "count"),
                total_kWh=("kWhDelivered", "sum"),
                mean_kWh=("kWhDelivered", "mean"),
                mean_dwell_h=("dwell_hours", "mean"),
                peak_concurrency=("peak_concurrency", "max"),
            ).round(2),
            width='stretch')

    with ui.panel("Raw records"):
        st.dataframe(
            df[["site", "sessionID", "connectionTime_local", "disconnectTime_local",
                "kWhDelivered", "dwell_hours", "peak_concurrency"]].head(20),
            width='stretch', height=340)

    with st.expander("How this data was prepared"):
        st.markdown("""
Downloaded from Caltech's ACN-Data API — **65,062 raw sessions**, pulled
month by month because the API fails on deep pagination. Cleaning removed
records with missing connect/disconnect timestamps, non-positive energy, or
physically impossible average power above 20 kW. All timestamps were
converted to local time, and dwell time, average power and per-session peak
concurrency were derived.

**65,062 → 64,198 usable sessions**, a 1.3% drop rate.
        """)


# ==========================================================================
# Statistics
# ==========================================================================
def page_statistics(df):
    ui.hero("Exploratory analysis", "Statistics",
            "Generated on demand from the cleaned dataset. The three findings "
            "that shape both optimisation models are called out below their "
            "charts.")

    sites = st.multiselect("Sites", sorted(df["site"].unique()),
                           default=sorted(df["site"].unique()))
    d = df[df["site"].isin(sites)] if sites else df
    if d.empty:
        st.warning("Select at least one site to see statistics.")
        return

    need = (d["kWhDelivered"] / evopt.PORT_KW).replace(0, np.nan)
    slack = (d["dwell_hours"] / need).median()

    ui.tiles([
        ("Sessions", f"{len(d):,}", "in selection", ""),
        ("Mean energy", f"{d['kWhDelivered'].mean():.1f}", "kWh per session", ""),
        ("Mean dwell", f"{d['dwell_hours'].mean():.1f}", "hours connected", ""),
        ("Slack ratio", f"{slack:.1f}×", "time available ÷ time needed", "good"),
    ])

    chart = st.selectbox("Chart", [
        "Arrivals by hour of day",
        "Slack — time available vs time needed",
        "Concurrency distribution",
        "Driver-stated intent vs reality",
        "Dwell time distribution",
        "Energy per session",
        "Sessions by day of week",
    ])

    with ui.panel(chart):
        fig, ax = ui.figure(11, 4)
        note = None

        if chart == "Arrivals by hour of day":
            v = d["arrival_hour"].value_counts().sort_index()
            ax.bar(v.index, v.values, color=ui.CURRENT, alpha=.85, width=.72)
            ax.set_xlabel("Hour of day"); ax.set_ylabel("Sessions")
            ax.set_xticks(range(0, 24, 2))
            note = ("Everyone plugs in within the same three-hour commuter "
                    "window. That simultaneity, not total consumption, is what "
                    "stresses the electrical connection.")

        elif chart == "Slack — time available vs time needed":
            ax.hist([d["dwell_hours"].clip(upper=24), need.clip(upper=24)],
                    bins=40, color=[ui.CURRENT, ui.SURGE], alpha=.85,
                    label=["Time connected", "Charging time needed"])
            ax.set_xlabel("Hours"); ax.set_ylabel("Sessions"); ax.legend()
            note = (f"Vehicles stay about **{slack:.1f}× longer than they need**. "
                    "This spare time is the entire reason scheduling can flatten "
                    "the peak without anyone receiving less charge.")

        elif chart == "Concurrency distribution":
            for site, g in d.groupby("site"):
                v = g["peak_concurrency"].value_counts().sort_index()
                ax.plot(v.index, v.values, linewidth=1.9,
                        color=ui.SURGE if site == "jpl" else ui.CURRENT, label=site)
            ax.set_xlabel("Concurrent sessions"); ax.set_ylabel("Sessions")
            ax.legend()
            note = ("JPL's spike at 52 is the site sitting at its physical port "
                    "ceiling for roughly a third of its life. That is the "
                    "evidence Model 2 exists to act on.")

        elif chart == "Driver-stated intent vs reality":
            hi = d[d["has_user_input"]]
            if hi.empty:
                st.info("No driver-entered estimates in this selection.")
            else:
                ax.hist(hi["requested_vs_delivered_kWh"].clip(-20, 20), bins=60,
                        color=ui.AMBER, alpha=.85)
                ax.axvline(0, color=ui.INK, linewidth=1)
                ax.set_xlabel("kWh requested − kWh delivered")
                ax.set_ylabel("Sessions")
                note = (f"{100*d['has_user_input'].mean():.0f}% of sessions logged "
                        f"a driver estimate. Of those, "
                        f"{100*hi['stayed_past_request'].mean():.0f}% stayed past "
                        "their own stated departure, and requests exceeded actual "
                        f"use by {hi['requested_vs_delivered_kWh'].mean():.1f} kWh "
                        "on average. Driver promises are not a reliable input.")

        elif chart == "Dwell time distribution":
            ax.hist(d["dwell_hours"].clip(upper=24), bins=60, color=ui.CURRENT,
                    alpha=.85)
            ax.set_xlabel("Hours connected"); ax.set_ylabel("Sessions")

        elif chart == "Energy per session":
            ax.hist(d["kWhDelivered"].clip(upper=40), bins=60, color=ui.CURRENT,
                    alpha=.85)
            ax.set_xlabel("kWh delivered"); ax.set_ylabel("Sessions")

        else:
            order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                     "Saturday", "Sunday"]
            v = d["arrival_dow"].value_counts().reindex(order)
            ax.bar(range(7), v.values, color=ui.CURRENT, alpha=.85, width=.68)
            ax.set_xticks(range(7))
            ax.set_xticklabels([o[:3] for o in order])
            ax.set_ylabel("Sessions")

        fig.tight_layout()
        st.pyplot(fig, width='stretch')
    if note:
        ui.note(note)


# ==========================================================================
# Model 1
# ==========================================================================
def page_model1(df):
    ui.hero(
        "Model 1 · Linear program",
        "Optimal charging schedule",
        "Decides the power delivered to every vehicle in every 15-minute slot "
        "so the electricity bill is as small as possible, while every vehicle "
        "still receives exactly the energy it received in reality.")

    sites = sorted(df["site"].unique())
    c1, c2, c3 = st.columns([1, 1.2, 1.4])
    site = c1.selectbox("Site", sites,
                        index=sites.index("jpl") if "jpl" in sites else 0)
    horizon = c2.radio("Horizon", ["Single day", "Full billing month"],
                       index=1, horizontal=True)
    cap = c3.slider("Site electrical capacity (kW)", 40, 320, 150, step=5)

    if horizon == "Single day":
        day = st.date_input("Date", value=pd.Timestamp("2019-06-27").date())
        start, n_days = str(day), 1
    else:
        c4, c5 = st.columns(2)
        year = c4.selectbox("Year", [2018, 2019, 2020, 2021], index=1)
        month = c5.selectbox("Month", list(range(1, 13)), index=5)
        start, n_days = evopt.month_bounds(year, month)

    with st.expander("Advanced — integer restrictions"):
        use_milp = st.checkbox(
            "Enforce the J1772 minimum charging power (turns the LP into a MILP)")
        max_int = None
        if use_milp:
            max_int = st.number_input(
                "Maximum charging interruptions per vehicle", 0, 20, 2)
        st.caption("A charger cannot deliver an arbitrarily small current. "
                   "Enforcing a 1.4 kW floor makes each power variable "
                   "semi-continuous and introduces one binary per vehicle "
                   "per slot.")

    if not st.button("Run Model 1", type="primary"):
        ui.note("Set the capacity and horizon above, then run the "
                "optimisation. A full month builds roughly 42,000 variables "
                "and solves in a few seconds.")
        return

    with st.spinner("Loading sessions…"):
        sessions, period_start, n_slots, times = load_horizon(site, start, n_days)
    if sessions.empty:
        st.error("No sessions in that period. Choose another date.")
        return

    with st.spinner("Solving…"):
        naive = evopt.price_schedule(
            evopt.naive_baseline(sessions, n_slots), times, period_start)
        opt = evopt.solve_schedule(
            sessions, times, period_start, cap,
            min_power=evopt.MIN_POWER_KW if use_milp else 0.0,
            max_interruptions=max_int)

    saving = naive["total_bill"] - opt["total_bill"]
    pct = 100 * saving / naive["total_bill"] if naive["total_bill"] else 0
    cut = naive["peak_kW"] - opt["peak_kW"]

    ui.tiles([
        ("Uncontrolled peak", f"{naive['peak_kW']:.0f} kW",
         money(naive["total_bill"]) + " total bill", "surge"),
        ("Optimised peak", f"{opt['peak_kW']:.0f} kW",
         money(opt["total_bill"]) + " total bill", "good"),
        ("Peak reduction", f"{cut:.0f} kW",
         f"{100*cut/naive['peak_kW']:.0f}% lower", "good"),
        ("Bill saving", money(saving), f"{pct:.1f}% of the bill", "good"),
    ])

    if opt["unmet_kWh"] > 1e-3:
        st.error(f"{opt['unmet_kWh']:.2f} kWh could not be delivered within "
                 f"{cap} kW — this comparison is no longer like-for-like.")
    else:
        st.success(f"All {opt['energy_delivered_kWh']:,.0f} kWh delivered. "
                   "Identical service, lower bill.")

    if n_days < 28:
        st.warning("This horizon is shorter than a billing month, so the "
                   "demand charge shown is what the period *would* set if it "
                   "were the month's worst. Choose a full month for a true "
                   "bill.")

    with ui.panel("Site load profile"):
        fig, ax = ui.figure(12, 4.3)
        x = np.arange(n_slots) / evopt.SLOTS_PER_DAY
        lw = 1.7 if n_days == 1 else 0.85
        ax.plot(x, naive["per_slot_kW"], color=ui.SURGE, linewidth=lw,
                label=f"Uncontrolled — peak {naive['peak_kW']:.0f} kW")
        ax.fill_between(x, naive["per_slot_kW"], color=ui.SURGE, alpha=.10)
        ax.plot(x, opt["per_slot_kW"], color=ui.CURRENT, linewidth=lw + .25,
                label=f"Optimised — peak {opt['peak_kW']:.0f} kW")
        ax.fill_between(x, opt["per_slot_kW"], color=ui.CURRENT, alpha=.14)
        ax.axhline(cap, color=ui.INK, linestyle="--", linewidth=1,
                   alpha=.55, label=f"Capacity {cap} kW")
        if n_days == 1:
            ax.set_xticks(np.arange(0, 1.001, 1 / 8))
            ax.set_xticklabels([f"{h:02d}:00" for h in range(0, 25, 3)])
            ax.set_xlabel("Hour of day")
        else:
            ax.set_xlabel("Day of month")
        ax.set_ylabel("Site power draw (kW)")
        ax.set_xlim(0, x[-1])
        ax.legend(fontsize=8.5, loc="upper right")
        fig.tight_layout()
        st.pyplot(fig, width='stretch')

    with ui.panel("Where the saving comes from"):
        breakdown = pd.DataFrame({
            "Uncontrolled": [naive["peak_kW"], naive["energy_cost"],
                             naive["demand_charge"], naive["total_bill"]],
            "Optimised": [opt["peak_kW"], opt["energy_cost"],
                          opt["demand_charge"], opt["total_bill"]],
        }, index=["Peak (kW)", "Energy cost ($)", "Demand charge ($)",
                  "Total bill ($)"])
        breakdown["Change"] = breakdown["Optimised"] - breakdown["Uncontrolled"]
        st.dataframe(breakdown.round(2), width='stretch')
        st.caption("The energy cost barely moves — it can even rise. Nearly the "
                   "whole saving comes from flattening the peak, because the "
                   "time-of-use spread on this tariff is only about 4% while the "
                   "demand charge is $23.42 per kW.")

    if opt.get("is_milp"):
        st.info(f"MILP variant · {opt['n_binaries']:,} binary variables · "
                f"{opt.get('total_switches', 0)} on/off switches across all "
                f"vehicles.")


# ==========================================================================
# Model 2
# ==========================================================================
def page_model2(df):
    ui.hero(
        "Model 2 · Mixed-integer program",
        "Infrastructure sizing under a budget",
        "Chooses how many charging ports to build and whether to buy an "
        "electrical capacity upgrade, then hands the plan to Model 1 to check "
        "that it can actually be operated.")

    sites = sorted(df["site"].unique())
    c1, c2, c3 = st.columns([1, 1, 1.6])
    site = c1.selectbox("Site", sites,
                        index=sites.index("jpl") if "jpl" in sites else 0,
                        key="m2site")
    year = c2.selectbox("Year", [2018, 2019, 2020, 2021], index=1, key="m2y")
    month = c3.selectbox("Month", list(range(1, 13)), index=5, key="m2m")
    budget = st.slider("Capital budget ($)", 20_000, 250_000, 120_000,
                       step=5_000, format="$%d")

    with st.expander("Cost and capacity assumptions"):
        a1, a2, a3 = st.columns(3)
        cost_port = a1.number_input("Cost per port ($)", 500, 12_000,
                                    int(evopt.costs.COST_PER_PORT), step=250)
        cost_upg = a2.number_input("Capacity upgrade ($)", 5_000, 60_000,
                                   int(evopt.costs.COST_CAPACITY_UPGRADE),
                                   step=1_000)
        cap_extra = a3.number_input("Upgrade adds (kW)", 20, 300,
                                    int(evopt.costs.UPGRADE_EXTRA_KW), step=10)
        cap_base = st.slider("Existing capacity before upgrade (kW)",
                             10, 200, 50, step=5)
        st.caption(
            "Defaults from the U.S. DOE/NREL report *Costs Associated With "
            "Non-Residential EVSE* (2015): workplace Level 2 installation "
            "averaged $2,223 per unit across 208 real installations, and "
            "service upgrades including a new transformer ran $10,000–$25,000.")

    mode = st.radio("Run", ["Single budget", "Budget sweep"], horizontal=True)

    if not st.button("Run Model 2", type="primary"):
        ui.note("Choose a budget, then run. A sweep solves eight sizing "
                "problems and traces what each additional dollar of capital "
                "buys.")
        return

    start, n_days = evopt.month_bounds(year, month)
    with st.spinner("Loading sessions…"):
        sessions, period_start, n_slots, times = load_horizon(site, start, n_days)
    if sessions.empty:
        st.error("No sessions in that month.")
        return

    kw = dict(cap_extra=cap_extra, cost_port=cost_port, cost_upgrade=cost_upg)

    # ---------------- sweep ----------------
    if mode == "Budget sweep":
        budgets = [30_000, 50_000, 75_000, 100_000, 125_000,
                   150_000, 175_000, 200_000]
        with st.spinner("Solving eight sizing problems…"):
            sweep = evopt.budget_sweep(sessions, n_slots, cap_base, budgets, **kw)

        switch = None
        u = sweep["upgrade"].astype(int).values
        for i in range(1, len(u)):
            if u[i] == 1 and u[i - 1] == 0:
                switch = (sweep["budget"].iloc[i - 1] + sweep["budget"].iloc[i]) / 2
                break

        ui.tiles([
            ("Cheapest plan", f"{int(sweep['n_ports'].iloc[0])} ports",
             f"{100*sweep['served_fraction'].iloc[0]:.0f}% served for "
             f"{money(sweep['budget'].iloc[0])}", "neutral"),
            ("Upgrade pays off at", money(switch) if switch else "—",
             "the fixed-charge switching point", "amber"),
            ("Full service at",
             money(sweep.loc[sweep["served_fraction"] > .999, "budget"].min())
             if (sweep["served_fraction"] > .999).any() else "—",
             "100% of demand served", "good"),
        ])

        with ui.panel("What each dollar of capital buys"):
            fig, ax = ui.figure(11, 4.2)
            ax.plot(sweep["budget"] / 1000, 100 * sweep["served_fraction"],
                    "o-", color=ui.CURRENT, linewidth=2.3, markersize=6.5)
            ax.fill_between(sweep["budget"] / 1000,
                            100 * sweep["served_fraction"],
                            color=ui.CURRENT, alpha=.10)
            for _, r in sweep.iterrows():
                ax.annotate(f"{int(r['n_ports'])}p" + ("+U" if r["upgrade"] else ""),
                            xy=(r["budget"] / 1000, 100 * r["served_fraction"]),
                            xytext=(0, 9), textcoords="offset points",
                            ha="center", fontsize=8, color=ui.DIM)
            if switch:
                ax.axvline(switch / 1000, color=ui.AMBER, linestyle="--",
                           linewidth=1.3)
                ax.annotate("upgrade becomes\nworth buying",
                            xy=(switch / 1000, 22), xytext=(9, 0),
                            textcoords="offset points", fontsize=8.5,
                            color=ui.AMBER, fontweight="bold")
            ax.set_xlabel("Capital budget ($ thousands)")
            ax.set_ylabel("Demand served (%)")
            ax.set_ylim(0, 108)
            fig.tight_layout()
            st.pyplot(fig, width='stretch')

        show = sweep.copy()
        show["served %"] = (100 * show["served_fraction"]).round(1)
        show["upgrade"] = show["upgrade"].map({0: "no", 1: "yes"})
        with ui.panel("Plans"):
            st.dataframe(show[["budget", "n_ports", "upgrade", "capacity_kW",
                               "capital_spent", "served %"]],
                         width='stretch')
            st.caption("**p** = ports, **+U** = capacity upgrade purchased. "
                       "Below the switching point every dollar goes to ports; "
                       "above it the lump-sum upgrade earns its place.")
        return

    # ---------------- single budget ----------------
    with st.spinner("Solving the sizing problem…"):
        r = evopt.solve_sizing(sessions, n_slots, budget, cap_base, **kw)

    ui.tiles([
        ("Ports to build", f"{r['n_ports']}", "Level 2, 6.6 kW each", "good"),
        ("Capacity upgrade", "Yes" if r["upgrade"] else "No",
         f"resulting capacity {r['capacity_kW']:.0f} kW",
         "good" if r["upgrade"] else "neutral"),
        ("Capital spent", money(r["capital_spent"]),
         f"{r['budget_used_pct']:.0f}% of {money(budget)}", ""),
        ("Demand served", f"{100*r['served_fraction']:.1f}%",
         f"{r['n_accepted']:,} of {r['n_sessions']:,} sessions", "good"),
    ])
    st.caption(f"Solved to within {100*r['mip_gap_used']:.1f}% of proven "
               "optimality.")

    with ui.panel("Does a schedule actually exist for this plan?"):
        st.markdown(
            "Model 2 checks only that each vehicle's *average* power fits — "
            "necessary, but not sufficient. Model 1 now checks whether a valid "
            "slot-by-slot schedule exists for the sessions Model 2 accepted.")
        with st.spinner("Verifying with Model 1…"):
            subset = sessions.loc[r["accepted"]].reset_index(drop=True)
            sched = evopt.solve_schedule(subset, times, period_start,
                                         r["capacity_kW"])

    ui.tiles([
        ("Scheduled peak", f"{sched['peak_kW']:.0f} kW",
         f"within {r['capacity_kW']:.0f} kW installed", "good"),
        ("Monthly bill", money(sched["total_bill"]),
         "under optimised charging", ""),
        ("Unserved energy", f"{sched['unmet_kWh']:.3f}", "kWh",
         "good" if sched["unmet_kWh"] <= 1e-3 else "surge"),
    ])

    if sched["unmet_kWh"] > 1e-3:
        st.error("Model 2 was optimistic. Its average-power test passed, but "
                 "no slot-by-slot schedule can deliver every accepted "
                 "session — treat its service level as an upper bound.")
    else:
        st.success("The plan is schedulable. Model 2's service level is real, "
                   "not an average-power approximation.")
        if sched["peak_kW"] < r["capacity_kW"] * 0.75:
            st.info(
                f"The scheduled peak ({sched['peak_kW']:.0f} kW) sits well "
                f"below the installed capacity ({r['capacity_kW']:.0f} kW), so "
                "**ports, not power, are the binding resource** here. An "
                "operator who schedules intelligently needs fewer kW than one "
                "who does not — which is why the two models have to be solved "
                "together.")


# ==========================================================================
def main():
    df = load_clean_dataset()
    if df is None:
        st.error("Cleaned dataset not found. Build it first:\n\n"
                 "```\ncd scripts\npy download_acndata.py\n"
                 "py clean_and_explore.py\n```")
        st.stop()

    with st.sidebar:
        st.markdown(
            "<div class='eyebrow'>Operations Research</div>"
            "<div style='font-weight:650;font-size:1.02rem;line-height:1.3;"
            "margin-bottom:4px'>EV Charging Energy &amp; Infrastructure "
            "Capacity</div>"
            "<div style='color:#8497B8;font-size:.78rem'>Two coupled "
            "optimisation models on real charging data</div>",
            unsafe_allow_html=True)
        st.divider()
        page = st.radio("Page", ["Dataset", "Statistics",
                                 "Model 1 — Scheduling",
                                 "Model 2 — Sizing"],
                        label_visibility="collapsed")
        st.divider()
        st.markdown(
            f"<div style='font-family:ui-monospace,monospace;font-size:.72rem;"
            f"color:#8497B8;line-height:1.9'>"
            f"SESSIONS &nbsp;<span style='color:#E6EEFB'>{len(df):,}</span><br>"
            f"ENERGY &nbsp;&nbsp;&nbsp;<span style='color:#E6EEFB'>"
            f"{df['kWhDelivered'].sum():,.0f} kWh</span><br>"
            f"TARIFF &nbsp;&nbsp;&nbsp;<span style='color:#E6EEFB'>"
            f"SCE TOU-GS-2</span><br>"
            f"DEMAND &nbsp;&nbsp;&nbsp;<span style='color:#35E0D4'>"
            f"${evopt.tariff.FRD_PER_KW}/kW</span><br>"
            f"SOLVER &nbsp;&nbsp;&nbsp;<span style='color:#E6EEFB'>HiGHS</span>"
            f"</div>", unsafe_allow_html=True)

    if page == "Dataset":
        page_data(df)
    elif page == "Statistics":
        page_statistics(df)
    elif page.startswith("Model 1"):
        page_model1(df)
    else:
        page_model2(df)


if __name__ == "__main__":
    main()
