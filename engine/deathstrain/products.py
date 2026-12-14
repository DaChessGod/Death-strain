"""products.py: a product is data (products.md §2), and `schedules()` turns it into arrays.

Claude-assisted (13 Dec 2026): written in the "Build profit test and experience analysis" thread.
Logged in docs/AUTHORSHIP.md.

Only the small part the profit test needs: the `Product` record and `schedules(product, n)` for the
three demo products (level term, decreasing term, endowment). Price lists, suggestions, validation
and the launch rules come later in this module.

For one policy of term n years and sum insured S, everything downstream reads three arrays:
  b[t-1], t = 1..n   death benefit as a multiple of S, paid at the END of policy year t on death in year t
  s[t-1], t = 1..n   survival benefit as a multiple of S, paid at time t to lives still in force
  pi[t],  t = 0..n-1 1 if a premium is due at the START of policy year t+1 (time t), else 0
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

DEFAULT_LOAN_RATE = 0.1075  # A-PROD-PRIME: game prime rate, growth.md §5 (placeholder)


@dataclass(frozen=True)
class Product:
    code: str
    name: str
    tier: str  # basic / intermediate / advanced
    death_benefit: str  # "level" or "loan_balance"
    survival_benefit: str  # "none" or "maturity"
    surrender: bool  # does a lapse pay max(0, (1 - penalty) V)?
    tax_regime: str = "risk"  # "risk": 27% of profit; "individual": 30% of investment return (growth.md §4.8)

    def __post_init__(self) -> None:
        if self.death_benefit not in ("level", "loan_balance"):
            raise ValueError(f"unknown death benefit rule {self.death_benefit!r}")
        if self.survival_benefit not in ("none", "maturity"):
            raise ValueError(f"unknown survival benefit rule {self.survival_benefit!r}")
        if self.tax_regime not in ("risk", "individual"):
            raise ValueError(f"unknown tax regime {self.tax_regime!r}")


LEVEL_TERM = Product("level_term", "Level term", "basic", "level", "none", False)
DECREASING_TERM = Product("decreasing_term", "Decreasing term", "basic", "loan_balance", "none", False)
ENDOWMENT = Product("endowment", "Endowment assurance", "intermediate", "level", "maturity", True, "individual")
FUNERAL = Product("funeral", "Funeral cover", "basic", "level", "none", False)  # a six-month waiting period applies in the sim (valuation.FUNERAL_WAIT_YEARS)
PRODUCTS = {p.code: p for p in (LEVEL_TERM, DECREASING_TERM, ENDOWMENT, FUNERAL)}


def schedules(product: Product, n: int, loan_rate: float = DEFAULT_LOAN_RATE) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(b, s, pi) for a term of n whole years (see the module docstring for timing).

    Decreasing term: b_t is the balance at the START of year t of a repayment loan of 1 over n years
    at rate j, b_t = (1 - v^(n-t+1)) / (1 - v^n), so b_1 = 1 and b_n is one year's principal.
    """
    if n != int(n) or n < 1:
        raise ValueError(f"term must be a whole number of years >= 1, got {n!r}")
    n = int(n)
    t = np.arange(1, n + 1)
    if product.death_benefit == "level":
        b = np.ones(n)
    else:
        if loan_rate <= -1:
            raise ValueError("loan rate must be above -100%")
        if loan_rate == 0:
            b = (n - t + 1) / n
        else:
            vj = 1.0 / (1.0 + loan_rate)
            b = (1.0 - vj ** (n - t + 1)) / (1.0 - vj ** n)
    s = np.zeros(n)
    if product.survival_benefit == "maturity":
        s[-1] = 1.0
    return b, s, np.ones(n)


def epv_factors(q: np.ndarray, i: float, b: np.ndarray, s: np.ndarray, pi: np.ndarray) -> dict[str, float]:
    """Present values per unit of sum insured / per rand of premium for one policy (products.md §3).

    q is the annual mortality path q_{x+t-1}, t = 1..n (basis table x multiplier), i the rate.
      benefits  sum v^t (t-1)p q_t b_t + sum v^t tp s_t     (death and survival benefits, per S)
      deaths    sum v^t (t-1)p q_t                          (what a claim expense f rides on)
      annuity   sum_{t=0}^{n-1} v^t tp pi_t                 (premium annuity-due, per rand of G)
      renewal   sum_{t=1}^{n-1} v^t tp                      (what renewal expenses ride on)
      renewal_premium  sum_{t=1}^{n-1} v^t tp pi_t          (what renewal commission rides on)
    """
    n = len(q)
    if not (len(b) == len(s) == len(pi) == n):
        raise ValueError("q, b, s and pi must have the same length (the term in years)")
    v = 1.0 / (1.0 + i)
    t = np.arange(1, n + 1)
    p = 1.0 - q
    tp = np.cumprod(p)  # tp[t-1] = {}_t p
    tm1p = np.concat(([1.0], tp[:-1]))  # {}_{t-1} p
    deaths = float((v ** t * tm1p * q).sum())
    benefits = float((v ** t * tm1p * q * b).sum() + (v ** t * tp * s).sum())
    ann_w = v ** (t - 1) * tm1p  # weight of the premium due at time t-1
    annuity = float((ann_w * pi).sum())
    renewal = float((ann_w[1:]).sum())
    renewal_prem = float((ann_w[1:] * pi[1:]).sum())
    return {"benefits": benefits, "deaths": deaths, "annuity": annuity, "renewal": renewal,
            "renewal_premium": renewal_prem}


def equivalence_premium(sum_insured: float, q: np.ndarray, i: float, b: np.ndarray, s: np.ndarray,
                        pi: np.ndarray, *, initial_expense: float = 0.0, renewal_expense: float = 0.0,
                        claim_expense: float = 0.0, commission_initial: float = 0.0,
                        commission_renewal: float = 0.0, margin: float = 0.0) -> float:
    """Annual gross premium G from the equation of value (spec §4.3, generalised to b, s, pi):

        G (annuity (1 - margin) - c0 - cr renewal_premium)
            = S benefits + f deaths + I + e renewal

    Level term gives the spec's G = (S A + I + e (ä - 1) + f A) / (ä (1 - lambda) - c0 - cr (ä - 1)).
    Renewal expense e is paid from policy year 2 on, for every year in force.
    """
    f = epv_factors(q, i, b, s, pi)
    num = sum_insured * f["benefits"] + claim_expense * f["deaths"] + initial_expense + renewal_expense * f["renewal"]
    den = f["annuity"] * (1.0 - margin) - commission_initial * pi[0] - commission_renewal * f["renewal_premium"]
    if den <= 0:
        raise ValueError("the loadings leave nothing of the premium: denominator <= 0")
    return float(num / den)


def loss_moments(sum_insured: float, premium: float, q: np.ndarray, i: float, b: np.ndarray, s: np.ndarray,
                 pi: np.ndarray, *, initial_expense: float = 0.0, renewal_expense: float = 0.0,
                 claim_expense: float = 0.0, commission_initial: float = 0.0,
                 commission_renewal: float = 0.0) -> tuple[float, float]:
    """(E[L0], Var[L0]) of the gross loss at issue, by summing over the n + 1 outcomes (spec §4.3.1).

    Outcome k (k = 1..n): death in policy year k, probability (k-1)p q_k; outcome n+1: survives the term.
    L0 = PV of (benefits + expenses + commission) - PV of premiums paid up to that outcome. Premiums and expenses
    are paid at the start of each year in force, benefits at the end of the year of death or at maturity.
    """
    n = len(q)
    v = 1.0 / (1.0 + i)
    t = np.arange(1, n + 1)
    p = 1.0 - q
    tm1p = np.concat(([1.0], np.cumprod(p)[:-1]))
    cost_start = np.full(n, renewal_expense) + commission_renewal * premium * pi
    cost_start[0] = initial_expense + commission_initial * premium * pi[0]
    out_start = (cost_start - premium * pi) * v ** (t - 1)  # net outgo at the start of year t
    cum_start = np.cumsum(out_start)  # for a life alive at the start of years 1..k
    losses, probs = [], []
    for k in range(1, n + 1):  # dies in year k
        losses.append(cum_start[k - 1] + v ** k * (sum_insured * b[k - 1] + claim_expense))
        probs.append(tm1p[k - 1] * q[k - 1])
    losses_arr = np.array(losses)
    # survival benefits s_t paid at time t to every life alive at t: outcome "dies in year k" gets those with t < k
    surv_pv = np.cumsum(sum_insured * s * v ** t)  # surv_pv[t-1] = PV of s_1..s_t
    losses_arr = losses_arr + np.concat(([0.0], surv_pv[:-1]))  # dies in year k: survival benefits for t <= k-1
    survive_loss = cum_start[-1] + surv_pv[-1]
    all_l = np.append(losses_arr, survive_loss)
    all_p = np.append(probs, tm1p[-1] * p[-1])
    e = float((all_p * all_l).sum())
    return e, float((all_p * (all_l - e) ** 2).sum())
