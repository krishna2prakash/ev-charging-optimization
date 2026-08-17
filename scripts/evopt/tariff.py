"""
Southern California Edison — Schedule TOU-GS-2 (General Service, Medium).

Source: SCE Schedule TOU-GS-2-RTP, Cal. PUC Sheet No. 87807-E,
effective 1 March 2024. Delivery-service "Total" energy rates and
Facilities-Related Demand charge, as filed with the CPUC.
https://www.sce.com/sites/default/files/custom-files/PDF_Files/ELECTRIC_SCHEDULES_TOU-GS-2-RTP.pdf

We use the filed delivery TOU energy rates plus the Facilities-Related
Demand (FRD) charge. The same schedule also carries a Real-Time Pricing
generation component that varies hourly with forecast temperature and can
spike far above these values on hot summer evenings; we deliberately
exclude it so the cost model stays a clean two-rate-plus-demand-charge
structure. Excluding it makes our savings estimate CONSERVATIVE - a
volatile RTP layer would only increase the value of shifting load.

Caltech and JPL are both inside SCE's service territory, so this is the
tariff a real operator at these sites would actually face.
"""

from datetime import date, datetime

# --- Energy charges, $/kWh (delivery "Total" column, Sheet 2) ---
ENERGY_RATES = {
    ("summer", "on_peak"): 0.05048,
    ("summer", "mid_peak"): 0.04893,
    ("summer", "off_peak"): 0.04858,
    ("winter", "mid_peak"): 0.05048,
    ("winter", "off_peak"): 0.04893,
    ("winter", "super_off_peak"): 0.04804,
}

# --- Demand charges, $/kW of monthly maximum demand (Sheet 2) ---
FRD_PER_KW = 23.42          # Facilities-Related Demand, applies year round
TRD_SUMMER_ON_PEAK_KW = 16.23   # Time-Related Demand, summer on-peak
TRD_WINTER_MID_PEAK_KW = 2.63   # Time-Related Demand, winter weekday 4-9pm

CUSTOMER_CHARGE_PER_MONTH = 226.01  # fixed, does not affect optimisation

# SCE holidays named in Special Condition 1 (weekend pricing applies).
_HOLIDAYS_MMDD = {(1, 1), (7, 4), (11, 11), (12, 25)}


def get_season(d: date) -> str:
    """Summer runs 1 June - 30 September inclusive; winter is the rest."""
    return "summer" if 6 <= d.month <= 9 else "winter"


def is_weekend_or_holiday(d: date) -> bool:
    if d.weekday() >= 5:
        return True
    # Fixed-date holidays only. The floating holidays (Presidents' Day,
    # Memorial Day, Labor Day, Thanksgiving) are not enumerated here; on
    # those days this function under-reports and the model prices the day
    # as a weekday. Documented rather than silently ignored.
    return (d.month, d.day) in _HOLIDAYS_MMDD


def get_tou_period(ts: datetime) -> str:
    """
    TOU period for a local-time timestamp, per Special Condition 1:

        Summer weekday  : On-Peak 4-9pm,  Off-Peak all other hours
        Summer weekend  : Mid-Peak 4-9pm, Off-Peak all other hours
        Winter (all days): Mid-Peak 4-9pm, Super-Off-Peak 8am-4pm,
                           Off-Peak 9pm-8am
    """
    season = get_season(ts.date())
    hour = ts.hour
    in_evening_block = 16 <= hour < 21

    if season == "summer":
        if in_evening_block:
            return "mid_peak" if is_weekend_or_holiday(ts.date()) else "on_peak"
        return "off_peak"

    # winter
    if in_evening_block:
        return "mid_peak"
    if 8 <= hour < 16:
        return "super_off_peak"
    return "off_peak"


def energy_rate(ts: datetime) -> float:
    """Energy charge in $/kWh for the slot beginning at local time `ts`."""
    return ENERGY_RATES[(get_season(ts.date()), get_tou_period(ts))]


def demand_rate(d: date, include_trd: bool = False) -> float:
    """
    $/kW applied to the billing-period peak.

    FRD always applies. TRD is period-specific (summer on-peak / winter
    weekday mid-peak) and is off by default: charging it against a single
    all-day peak would overstate the bill, since TRD is assessed on the
    peak *within* its own TOU window, not the daily peak.
    """
    rate = FRD_PER_KW
    if include_trd:
        rate += (TRD_SUMMER_ON_PEAK_KW if get_season(d) == "summer"
                 else TRD_WINTER_MID_PEAK_KW)
    return rate
