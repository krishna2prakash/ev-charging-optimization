"""Shared constants and paths for the EV charging optimisation models."""

from pathlib import Path

# scripts/evopt/config.py -> scripts/evopt -> scripts -> project root
ROOT = Path(__file__).resolve().parent.parent.parent
PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"
FIGURES = OUTPUTS / "figures"

# --- time discretisation ---
SLOT_MINUTES = 15
SLOTS_PER_DAY = 24 * 60 // SLOT_MINUTES           # 96
SLOT_HOURS = SLOT_MINUTES / 60.0                  # 0.25 h

# --- charging hardware ---
PORT_KW = 6.6                                     # Level 2 rating

# SAE J1772 sets the minimum continuous pilot signal at 6 A. At the 208 V
# supply used by the ACN hardware that is ~1.25 kW; we round to 1.4 kW as a
# conservative floor. Below this a vehicle either refuses to draw current or
# charges so inefficiently that delivered energy is unreliable. Enforcing
# "off, or at least MIN_POWER_KW" makes each power variable semi-continuous,
# which turns the LP into a MILP with fixed-charge structure.
MIN_POWER_KW = 1.4

# --- modelling parameters ---
VOLL = 100.0            # $/kWh penalty on unmet energy. Not a market price:
                        # a policy weight expressing how badly we want every
                        # vehicle served. Treat it as a sensitivity parameter.

TZ = "America/Los_Angeles"    # both ACN sites sit in SCE territory
