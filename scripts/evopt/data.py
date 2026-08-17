"""
Turning the cleaned session records into model-ready inputs.

Everything here is pure data preparation: selecting a time window, clipping
sessions to it, and mapping wall-clock times onto integer slot indices the
optimiser can use.
"""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from .config import PORT_KW, PROCESSED, SLOT_HOURS, SLOT_MINUTES, SLOTS_PER_DAY, TZ


def load_period(site: str, start: str, n_days: int = 1
                ) -> tuple[pd.DataFrame, pd.Timestamp, int]:
    """
    Every session overlapping a window of `n_days` from local midnight on
    `start`, clipped to that window.

    Sessions straddling the window edge have their energy pro-rated by the
    share of dwell time that falls inside, so we never ask the model to
    deliver energy belonging to a neighbouring period.

    Returns (sessions, period_start, n_slots).
    """
    df = pd.read_parquet(PROCESSED / "sessions_clean.parquet")
    df = df[df["site"] == site].copy()

    period_start = pd.Timestamp(start, tz=TZ)
    period_end = period_start + pd.Timedelta(days=n_days)

    s = df[(df["connectionTime_local"] < period_end)
           & (df["disconnectTime_local"] > period_start)].copy()

    full_dwell_h = (s["disconnectTime_local"]
                    - s["connectionTime_local"]).dt.total_seconds() / 3600.0

    s["start_clip"] = s["connectionTime_local"].clip(lower=period_start)
    s["end_clip"] = s["disconnectTime_local"].clip(upper=period_end)
    clipped_dwell_h = (s["end_clip"]
                       - s["start_clip"]).dt.total_seconds() / 3600.0

    s["energy_target"] = s["kWhDelivered"] * (clipped_dwell_h / full_dwell_h).clip(0, 1)
    s = s[clipped_dwell_h > 0].reset_index(drop=True)

    return s, period_start, n_days * SLOTS_PER_DAY


def month_bounds(year: int, month: int) -> tuple[str, int]:
    """(first-day-string, number-of-days) for a calendar month."""
    start = pd.Timestamp(year=year, month=month, day=1)
    return start.strftime("%Y-%m-%d"), (start + pd.offsets.MonthBegin(1) - start).days


def to_slots(sessions: pd.DataFrame, period_start: pd.Timestamp,
             n_slots: int) -> pd.DataFrame:
    """Map each session's clipped window onto integer slot indices [a_i, d_i)."""
    offset_start = (sessions["start_clip"] - period_start).dt.total_seconds() / 60.0
    offset_end = (sessions["end_clip"] - period_start).dt.total_seconds() / 60.0

    s = sessions.copy()
    s["slot_start"] = np.floor(offset_start / SLOT_MINUTES).astype(int).clip(0, n_slots)
    s["slot_end"] = np.ceil(offset_end / SLOT_MINUTES).astype(int).clip(0, n_slots)
    s["n_slots"] = s["slot_end"] - s["slot_start"]
    s = s[s["n_slots"] > 0].reset_index(drop=True)

    # A port cannot exceed PORT_KW, so the most a session can physically
    # receive is PORT_KW x (hours available). Cap the target there and record
    # the trim, rather than handing the solver a target it can never meet.
    ceiling = PORT_KW * s["n_slots"] * SLOT_HOURS
    s["energy_capped"] = np.minimum(s["energy_target"], ceiling)
    s["energy_trimmed"] = s["energy_target"] - s["energy_capped"]
    return s


def slot_times(period_start: pd.Timestamp, n_slots: int) -> list[datetime]:
    """Wall-clock local time at the start of each slot."""
    return [(period_start + timedelta(minutes=SLOT_MINUTES * t)).to_pydatetime()
            for t in range(n_slots)]
