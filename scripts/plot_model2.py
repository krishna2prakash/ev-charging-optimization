"""
Charts for Model 2: what each extra dollar of capital buys, and where the
fixed-charge capacity upgrade becomes worth its lump sum.

Run:  py plot_model2.py --site jpl --year 2019 --month 6
"""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

import evopt

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "outputs" / "figures"

TEAL = "#2a6f6c"
RUST = "#b0562a"
GREY = "#8592a0"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="jpl")
    ap.add_argument("--year", type=int, default=2019)
    ap.add_argument("--month", type=int, default=6)
    ap.add_argument("--cap-base", type=float, default=50.0)
    args = ap.parse_args()

    csv = (evopt.OUTPUTS /
           f"model2_budget_sweep_{args.site}_{args.year}{args.month:02d}.csv")
    if csv.exists():
        df = pd.read_csv(csv)
        print(f"Using existing sweep: {csv.name}")
    else:
        print("No sweep found; solving ...")
        start, n_days = evopt.month_bounds(args.year, args.month)
        s, p, n_slots = evopt.load_period(args.site, start, n_days)
        s = evopt.to_slots(s, p, n_slots)
        df = evopt.budget_sweep(
            s, n_slots, args.cap_base,
            [30_000, 50_000, 75_000, 100_000, 125_000,
             150_000, 175_000, 200_000])
        df.to_csv(csv, index=False)

    FIG.mkdir(parents=True, exist_ok=True)
    plt.style.use("seaborn-v0_8-whitegrid")

    fig, ax = plt.subplots(figsize=(10, 5))
    budgets_k = df["budget"] / 1000
    served_pct = df["served_fraction"] * 100

    ax.plot(budgets_k, served_pct, "o-", color=TEAL, linewidth=2.2,
            markersize=7, label="Share of real demand served")
    ax.set_xlabel("Capital budget ($ thousands)", fontsize=10)
    ax.set_ylabel("Demand served (%)", fontsize=10, color=TEAL)
    ax.tick_params(axis="y", labelcolor=TEAL)
    ax.set_ylim(0, 105)

    # Mark where the lumpy capacity upgrade first becomes worth buying - the
    # switching point of the fixed-charge binary.
    upg = df["upgrade"].astype(int).values
    switch = None
    for i in range(1, len(upg)):
        if upg[i] == 1 and upg[i - 1] == 0:
            switch = (budgets_k.iloc[i - 1] + budgets_k.iloc[i]) / 2
            break
    if switch is not None:
        ax.axvline(switch, color=RUST, linestyle="--", linewidth=1.4)
        ax.annotate("capacity upgrade\nbecomes worth buying",
                    xy=(switch, 25), xytext=(10, 0),
                    textcoords="offset points", fontsize=9,
                    color=RUST, fontweight="bold")

    ax2 = ax.twinx()
    ax2.step(budgets_k, df["n_ports"], where="mid", color=GREY,
             linewidth=1.6, linestyle=":", label="Ports installed")
    ax2.set_ylabel("Ports installed", fontsize=10, color=GREY)
    ax2.tick_params(axis="y", labelcolor=GREY)
    ax2.set_ylim(0, df["n_ports"].max() * 1.25)

    for _, r in df.iterrows():
        ax.annotate(f"{int(r['n_ports'])}p" + ("+U" if r["upgrade"] else ""),
                    xy=(r["budget"] / 1000, r["served_fraction"] * 100),
                    xytext=(0, 9), textcoords="offset points",
                    ha="center", fontsize=8, color=TEAL)

    ax.set_title(
        f"Model 2 — what each dollar of capital buys "
        f"({args.site.upper()}, {args.year}-{args.month:02d}); "
        f"labels show ports (+U = with upgrade)",
        fontsize=11, loc="left")
    lines = ax.get_lines()[:1] + ax2.get_lines()[:1]
    ax.legend(lines, [l.get_label() for l in lines],
              loc="lower right", fontsize=9)
    fig.tight_layout()
    out = FIG / f"model2_budget_curve_{args.site}_{args.year}{args.month:02d}.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"  saved {out.name}")

    # ---- marginal value of capital ----
    d = df.sort_values("budget").reset_index(drop=True)
    d["marginal_kWh_per_1k"] = (d["served_kWh"].diff()
                                / (d["budget"].diff() / 1000))
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.bar(d["budget"][1:] / 1000, d["marginal_kWh_per_1k"][1:],
           width=18, color=TEAL, alpha=0.85)
    ax.set_xlabel("Capital budget ($ thousands)", fontsize=10)
    ax.set_ylabel("Extra kWh served\nper $1,000 spent", fontsize=10)
    ax.set_title("Diminishing returns: each additional $1,000 buys less "
                 "served demand than the last", fontsize=11, loc="left")
    fig.tight_layout()
    out2 = FIG / f"model2_marginal_value_{args.site}_{args.year}{args.month:02d}.png"
    fig.savefig(out2, dpi=150)
    plt.close(fig)
    print(f"  saved {out2.name}")


if __name__ == "__main__":
    main()
