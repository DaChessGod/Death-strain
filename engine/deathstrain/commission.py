"""commission.py: South African limits on broker commission for individual policies (stage 2C).

Long-term Insurance Act regulations, Part 3A, as consolidated at acts.co.za (read 22 Dec 2026; later
amendments not checked):
- Table 1, individual policy that is not an immediate annuity: primary commission at most 3.25% of all the
  premiums payable over the premium term, and at most 85% of the first year's premium paid up front.
  On level premiums that is min(3.25% x term, 85%) of one year's premium.
- Reg. 3.5(2): if the premiums stop, the broker keeps nothing for up to 6 months of premiums received,
  then months/24 of the commission (7 months 29.17%, 12 months 50%, 24 months 100%). A death is excluded.
Funeral cover is treated as outside both rules.

Not modelled: secondary commission (at most a third of the primary) and replacement policies.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from deathstrain.game_state import PRICE_TERMS
from deathstrain.state import assumption

UNCAPPED_PRODUCTS = ("funeral",)


@dataclass(frozen=True)
class CommissionRules:
    cap_per_term_year: float = assumption(0.0325, "A-COM-CAPYEAR", "Most initial commission per year of policy term (share of one year's premium)")
    cap_first_year: float = assumption(0.85, "A-COM-CAPMAX", "Most initial commission paid up front (share of one year's premium)")
    nil_months: int = assumption(6, "A-COM-NILMONTHS", "A lapse with up to this many months of premiums refunds all the initial commission")
    earned_months: int = assumption(24, "A-COM-EARNMONTHS", "Months of premiums after which the initial commission is fully earned")


RULES = CommissionRules()


def paid_rate(chosen: float, term_years, product: str) -> np.ndarray:
    """The initial commission actually payable on policies of `term_years`: the chosen rate, held to the legal cap."""
    years = np.asarray(term_years, dtype=float)
    if product in UNCAPPED_PRODUCTS:
        return np.full(years.shape, float(chosen))
    cap = np.minimum(RULES.cap_per_term_year * years, RULES.cap_first_year)
    return np.minimum(float(chosen), cap)


def paid_by_term(chosen: float, product: str) -> np.ndarray:
    """paid_rate for each price-list term, in PRICE_TERMS order."""
    return paid_rate(chosen, PRICE_TERMS, product)


def refund_share(months, product: str) -> np.ndarray:
    """Share of the initial commission the broker pays back when a policy lapses after `months` of premiums."""
    m = np.asarray(months, dtype=float)
    if product in UNCAPPED_PRODUCTS:
        return np.zeros(m.shape)
    kept = np.where(m <= RULES.nil_months, 0.0, np.minimum(m / RULES.earned_months, 1.0))
    return 1.0 - kept
