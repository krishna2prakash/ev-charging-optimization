"""
Capital cost assumptions for Model 2.

Every figure here comes from the U.S. Department of Energy / NREL report
"Costs Associated With Non-Residential Electric Vehicle Supply Equipment"
(AFDC, 2015), which aggregates cost data from the EV Project (INL) and EPRI
across thousands of real installations:
https://afdc.energy.gov/files/u/publication/evse_cost_report_2015.pdf

These are ASSUMPTIONS, not measurements from our dataset. They are exposed
as parameters everywhere so the sizing decision can be stress-tested against
them rather than silently depending on them.
"""

# ---- Level 2 charging port ----
# The report gives, for Level 2 installation cost per unit (excluding the
# EVSE hardware itself):
#     workplace charging          $2,223 average   (EV Project, 208 installs)
#     non-residential overall     $2,979 average   (EV Project, 2,809 installs)
#     EPRI non-residential        $3,005 per port
#     full observed range         $600 - $12,700
# We model a workplace site, so we take the workplace installation average
# and add an allowance for the EVSE unit itself, giving a round $3,000 all-in
# per port. This sits comfortably inside the observed range and slightly
# above the workplace mean, which is the conservative direction for a
# sizing study.
COST_PER_PORT = 3_000.0

# ---- Electrical service / transformer upgrade ----
# The report cites $10,000-$25,000 for service upgrades such as installing a
# new transformer (Botsford 2014), and $3,500-$9,500 for extending new
# electrical service to a site (INL 2015a). We take the upper end of the
# transformer range as a single lumpy fixed charge - this is deliberately
# pessimistic, so an upgrade has to genuinely earn its place.
COST_CAPACITY_UPGRADE = 25_000.0

# Additional site capacity unlocked by that upgrade, in kW. Not given by the
# report (it is entirely site-specific), so this is our own assumption and
# should be varied in sensitivity analysis.
UPGRADE_EXTRA_KW = 100.0

# ---- Supporting context from the same report ----
# "Demand charges can cause a business' monthly utility bill to increase by
# as much as four times... An EVSE site can experience demand charges from
# $0 to over $2,000/month." This independently corroborates Model 1's
# finding that the demand charge, not energy, dominates the bill.
