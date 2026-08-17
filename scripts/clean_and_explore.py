"""
Week 1 — Data pipeline for the ACN-Data EV charging dataset.

Loads the raw Caltech + JPL session JSON, cleans it into a single tidy
DataFrame, engineers the columns both optimisation models will need, and
produces the first batch of real descriptive statistics + charts.

Run:  py scripts/clean_and_explore.py
"""

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
FIG_DIR = ROOT / "outputs" / "figures"

# ACN charging hardware: nearly all Caltech/JPL stations are Level 2 (~6.6 kW).
# Used to sanity-check average power and as the default port rating for Model 2.
RATED_PORT_KW = 6.6


def load_site(site: str) -> pd.DataFrame:
    with open(RAW_DIR / f"{site}_sessions.json", encoding="utf-8") as f:
        records = json.load(f)
    df = pd.DataFrame(records)
    df["site"] = site
    return df


def extract_user_inputs(df: pd.DataFrame) -> pd.DataFrame:
    """
    userInputs is an optional list (drivers could skip entering it at
    plug-in). Where present, it holds the driver's STATED intent - kWh
    requested and requested departure time - known in advance, unlike
    kWhDelivered/disconnectTime which are only known after the fact.
    This is what a real scheduler would actually have to work with.
    """
    def first_input(x):
        if isinstance(x, list) and len(x) > 0 and isinstance(x[0], dict):
            return x[0]
        return {}

    parsed = df["userInputs"].apply(first_input)
    df["has_user_input"] = parsed.apply(lambda d: len(d) > 0)
    df["kWhRequested"] = parsed.apply(lambda d: d.get("kWhRequested"))
    df["minutesAvailable"] = parsed.apply(lambda d: d.get("minutesAvailable"))
    df["requestedDeparture_raw"] = parsed.apply(lambda d: d.get("requestedDeparture"))
    df["milesRequested"] = parsed.apply(lambda d: d.get("milesRequested"))
    df["paymentRequired"] = parsed.apply(lambda d: d.get("paymentRequired"))
    return df


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = extract_user_inputs(df)

    # Parse the RFC-1123 timestamp strings (e.g. "Wed, 25 Apr 2018 11:08:04 GMT")
    for col in ["connectionTime", "disconnectTime", "doneChargingTime"]:
        df[col] = pd.to_datetime(df[col], format="%a, %d %b %Y %H:%M:%S GMT",
                                  utc=True, errors="coerce")
    df["requestedDeparture"] = pd.to_datetime(
        df["requestedDeparture_raw"], format="%a, %d %b %Y %H:%M:%S GMT",
        utc=True, errors="coerce"
    )

    before = len(df)

    # Drop rows with no connection/disconnect time or non-positive energy —
    # these are unusable for both scheduling and demand statistics.
    df = df.dropna(subset=["connectionTime", "disconnectTime"])
    df = df[df["kWhDelivered"].notna() & (df["kWhDelivered"] > 0)]

    # Disconnect must be after connection; drop the handful of bad records
    # where clock skew or a logging error makes dwell time negative or zero.
    df = df[df["disconnectTime"] > df["connectionTime"]]

    # Convert to local time (all Caltech/JPL stations are Pacific) for
    # human-meaningful hour-of-day / day-of-week statistics.
    df["connectionTime_local"] = df["connectionTime"].dt.tz_convert("America/Los_Angeles")
    df["disconnectTime_local"] = df["disconnectTime"].dt.tz_convert("America/Los_Angeles")
    df["requestedDeparture_local"] = df["requestedDeparture"].dt.tz_convert("America/Los_Angeles")

    # Engineered columns both models need.
    df["dwell_hours"] = (df["disconnectTime"] - df["connectionTime"]).dt.total_seconds() / 3600
    df["avg_power_kW"] = df["kWhDelivered"] / df["dwell_hours"]
    df["arrival_hour"] = df["connectionTime_local"].dt.hour
    df["arrival_dow"] = df["connectionTime_local"].dt.day_name()
    df["arrival_date"] = df["connectionTime_local"].dt.date
    df["is_weekend"] = df["connectionTime_local"].dt.dayofweek >= 5

    # A session claiming an implausible average draw (data glitch, e.g. a
    # dwell time of a few seconds with several kWh delivered) is dropped —
    # nothing in ACN's hardware exceeds ~20 kW (a handful of DC fast spots).
    df = df[df["avg_power_kW"] <= 20]

    # Where a driver logged their intent, compare it to what actually
    # happened - useful both as a statistic and as ground truth for a
    # "realistic" version of Model 1 that only knows requested info.
    df["requested_vs_delivered_kWh"] = df["kWhRequested"] - df["kWhDelivered"]
    df["stayed_past_request"] = (
        df["disconnectTime"] > df["requestedDeparture"]
    )

    after = len(df)
    print(f"  cleaned: {before} -> {after} rows ({before - after} dropped)")
    return df.reset_index(drop=True)


def compute_overlap(df: pd.DataFrame) -> pd.DataFrame:
    """
    For each session, count how many other sessions (same site) were
    connected at the same time. This is the real, data-derived quantity
    Model 2's servability constraint depends on: a session can only be
    "servable" by n ports if concurrent demand at its peak never exceeds n.
    """
    results = []
    for site, g in df.groupby("site"):
        g = g.sort_values("connectionTime").reset_index()
        starts = g["connectionTime"].values.astype("datetime64[s]").astype(np.int64)
        ends = g["disconnectTime"].values.astype("datetime64[s]").astype(np.int64)

        events = np.concatenate([starts, ends])
        deltas = np.concatenate([np.ones(len(starts), dtype=int),
                                  -np.ones(len(ends), dtype=int)])
        order = np.argsort(events, kind="mergesort")
        running = np.cumsum(deltas[order])
        concurrency_at_event = pd.Series(running, index=events[order])

        # peak concurrency observed during each session's own window
        peak = np.empty(len(g), dtype=int)
        conc_sorted = concurrency_at_event.sort_index()
        idx_arr = conc_sorted.index.values
        val_arr = conc_sorted.values
        for i in range(len(g)):
            lo = np.searchsorted(idx_arr, starts[i], side="left")
            hi = np.searchsorted(idx_arr, ends[i], side="right")
            peak[i] = val_arr[lo:hi].max() if hi > lo else 1

        g["peak_concurrency"] = peak
        results.append(g.set_index("index"))

    out = pd.concat(results).sort_index()
    return out


def make_stats_and_charts(df: pd.DataFrame):
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    stats = {}
    stats["total_sessions"] = int(len(df))
    stats["sessions_by_site"] = df["site"].value_counts().to_dict()
    stats["date_range"] = [str(df["arrival_date"].min()), str(df["arrival_date"].max())]
    stats["total_kWh_delivered"] = float(df["kWhDelivered"].sum())
    stats["avg_kWh_per_session"] = float(df["kWhDelivered"].mean())
    stats["median_kWh_per_session"] = float(df["kWhDelivered"].median())
    stats["avg_dwell_hours"] = float(df["dwell_hours"].mean())
    stats["median_dwell_hours"] = float(df["dwell_hours"].median())
    stats["avg_power_kW"] = float(df["avg_power_kW"].mean())
    stats["weekend_share"] = float(df["is_weekend"].mean())
    stats["peak_concurrency_overall"] = int(df["peak_concurrency"].max())
    stats["p95_concurrency"] = float(df["peak_concurrency"].quantile(0.95))
    stats["p99_concurrency"] = float(df["peak_concurrency"].quantile(0.99))

    has_input = df[df["has_user_input"]]
    stats["sessions_with_user_input"] = int(len(has_input))
    stats["share_with_user_input"] = float(df["has_user_input"].mean())
    if len(has_input) > 0:
        stats["avg_kWh_requested"] = float(has_input["kWhRequested"].mean())
        stats["avg_requested_vs_delivered_kWh"] = float(
            has_input["requested_vs_delivered_kWh"].mean()
        )
        stats["share_stayed_past_requested_departure"] = float(
            has_input["stayed_past_request"].mean()
        )

    with open(PROCESSED_DIR / "summary_stats.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, default=str)

    print("\n=== SUMMARY STATISTICS ===")
    for k, v in stats.items():
        print(f"  {k}: {v}")

    # --- charts ---
    plt.style.use("seaborn-v0_8-whitegrid")

    fig, ax = plt.subplots(figsize=(8, 4))
    df["arrival_hour"].value_counts().sort_index().plot(kind="bar", ax=ax, color="#2a6f6c")
    ax.set_title("Arrivals by hour of day")
    ax.set_xlabel("Hour"); ax.set_ylabel("Sessions")
    fig.tight_layout(); fig.savefig(FIG_DIR / "arrivals_by_hour.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4))
    df["dwell_hours"].clip(upper=24).plot(kind="hist", bins=60, ax=ax, color="#2a6f6c")
    ax.set_title("Dwell time distribution (clipped at 24h)")
    ax.set_xlabel("Hours connected"); ax.set_ylabel("Sessions")
    fig.tight_layout(); fig.savefig(FIG_DIR / "dwell_time_hist.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4))
    df["kWhDelivered"].clip(upper=40).plot(kind="hist", bins=60, ax=ax, color="#2a6f6c")
    ax.set_title("Energy delivered per session (kWh, clipped at 40)")
    ax.set_xlabel("kWh"); ax.set_ylabel("Sessions")
    fig.tight_layout(); fig.savefig(FIG_DIR / "energy_hist.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4))
    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    df["arrival_dow"].value_counts().reindex(order).plot(kind="bar", ax=ax, color="#2a6f6c")
    ax.set_title("Sessions by day of week")
    ax.set_xlabel(""); ax.set_ylabel("Sessions")
    fig.tight_layout(); fig.savefig(FIG_DIR / "sessions_by_dow.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4))
    for site, g in df.groupby("site"):
        g["peak_concurrency"].value_counts().sort_index().plot(ax=ax, label=site)
    ax.set_title("Distribution of peak concurrent sessions (per-session basis)")
    ax.set_xlabel("Concurrent sessions during this session's window")
    ax.set_ylabel("Count of sessions"); ax.legend()
    fig.tight_layout(); fig.savefig(FIG_DIR / "concurrency_dist.png", dpi=150); plt.close(fig)

    has_input = df[df["has_user_input"]]
    if len(has_input) > 20:
        fig, ax = plt.subplots(figsize=(8, 4))
        has_input["requested_vs_delivered_kWh"].clip(-20, 20).plot(
            kind="hist", bins=60, ax=ax, color="#b0562a"
        )
        ax.axvline(0, color="black", linewidth=1)
        ax.set_title("Requested minus delivered kWh (sessions with stated intent)")
        ax.set_xlabel("kWhRequested - kWhDelivered"); ax.set_ylabel("Sessions")
        fig.tight_layout()
        fig.savefig(FIG_DIR / "requested_vs_delivered.png", dpi=150)
        plt.close(fig)

    print(f"\nCharts saved to {FIG_DIR}")


def main():
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    print("Loading raw data...")
    caltech = load_site("caltech")
    jpl = load_site("jpl")
    df = pd.concat([caltech, jpl], ignore_index=True)
    print(f"  loaded {len(df)} raw sessions ({len(caltech)} caltech + {len(jpl)} jpl)")

    print("\nCleaning...")
    df = clean(df)

    print("\nComputing per-session concurrency (this drives Model 2)...")
    df = compute_overlap(df)

    keep_cols = [
        "site", "sessionID", "stationID", "spaceID",
        "connectionTime", "disconnectTime", "doneChargingTime",
        "connectionTime_local", "disconnectTime_local",
        "kWhDelivered", "dwell_hours", "avg_power_kW",
        "arrival_hour", "arrival_dow", "arrival_date", "is_weekend",
        "peak_concurrency",
        "has_user_input", "kWhRequested", "minutesAvailable",
        "requestedDeparture", "requestedDeparture_local",
        "milesRequested", "paymentRequired",
        "requested_vs_delivered_kWh", "stayed_past_request",
    ]
    df_out = df[keep_cols]
    out_path = PROCESSED_DIR / "sessions_clean.parquet"
    df_out.to_parquet(out_path, index=False)
    print(f"\nSaved cleaned dataset -> {out_path} ({len(df_out)} rows)")

    make_stats_and_charts(df_out)


if __name__ == "__main__":
    main()
