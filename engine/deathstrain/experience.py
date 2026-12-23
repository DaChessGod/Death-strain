"""experience.py: A/E intervals, credibility and the suggested multiplier.

Claude-assisted (13 Dec 2026): written in the "Merge batch and build the game loop" thread.
Logged in docs/AUTHORSHIP.md.

95% interval for A/E uses the Wilson-Hilferty approximation to the Poisson limits of the actual
deaths (game-loop.md §4 step 24). Credibility is limited fluctuation: Z = min(1, sqrt(n / N_FULL))
with N_FULL = 1,082 expected deaths (full credibility, 90% probability within 5%; A-EXP-FULL).
The suggested multiplier moves the current one by the credibility-weighted A/E.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np

N_FULL = 1082  # A-EXP-FULL: expected deaths for full credibility
Z95 = 1.959964


def wilson_hilferty_interval(actual: float, expected: float) -> tuple[float, float]:
    """95% interval for actual / expected, treating actual as a Poisson count."""
    if expected <= 0:
        return (math.nan, math.nan)
    a = max(actual, 0.0)
    lo = 0.0 if a == 0 else a * (1 - 1 / (9 * a) - Z95 / (3 * math.sqrt(a))) ** 3
    b = a + 1.0
    hi = b * (1 - 1 / (9 * b) + Z95 / (3 * math.sqrt(b))) ** 3
    return (max(lo, 0.0) / expected, hi / expected)


def credibility(expected_deaths: float) -> float:
    return min(1.0, math.sqrt(max(expected_deaths, 0.0) / N_FULL))


def suggested_multiplier(opening: float, deaths: float, unit_expected: float, z: float) -> float:
    """m' = Z x (all actual deaths / all expected deaths at multiplier 1) + (1 - Z) x the opening multiplier. Following
    the advice does not move it: it never multiplies the current multiplier. The opening one until there is experience."""
    return z * deaths / unit_expected + (1.0 - z) * opening if unit_expected > 0 else opening


# ---------------------------------------------------------------------------
# Added 13 Dec 2026 (Claude-assisted, "Build profit test and experience analysis" thread)
# ---------------------------------------------------------------------------


def exact_poisson_interval(actual: int, expected: float) -> tuple[float, float]:
    """The exact (Garwood) 95% interval for actual / expected, by bisection on the Poisson cdf.

    Used to check the Wilson-Hilferty approximation, which is what the game shows."""
    if expected <= 0:
        return (math.nan, math.nan)

    def cdf(k: int, lam: float) -> float:  # P(N <= k)
        term = total = math.exp(-lam)
        for j in range(1, k + 1):
            term *= lam / j
            total += term
        return total

    def solve(f: Callable[[float], float], lo: float, hi: float) -> float:
        for _ in range(200):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
        return (lo + hi) / 2

    k = int(actual)
    # upper limit: P(N <= k) = 2.5%, falls as lam grows; lower limit: P(N >= k) = 2.5%, rises with lam
    hi_lam = solve(lambda lam: cdf(k, lam) - 0.025, 0.0, k + 20 + 10 * math.sqrt(k + 1))
    lo_lam = 0.0 if k == 0 else solve(lambda lam: 0.025 - (1 - cdf(k - 1, lam)), 0.0, hi_lam)
    return (lo_lam / expected, hi_lam / expected)


def ae_table(exp) -> dict:
    """A/E by count and by amount for each channel and in total, with the 95% interval on the count.

    `exp` is a game_state.Experience (annual: ins.exp_last, cumulative: ins.exp_cum). A = 0 gives A/E = 0 with
    an upper limit; E = 0 gives nan (no experience yet)."""
    from deathstrain.policies import CHANNELS  # local import: policies imports state, which imports this module's users

    def one(a_n, e_n, a_amt, e_amt) -> dict:
        return {"actual": float(a_n), "expected": float(e_n), "ae_count": a_n / e_n if e_n > 0 else math.nan,
                "interval": wilson_hilferty_interval(a_n, e_n),
                "ae_amount": a_amt / e_amt if e_amt > 0 else math.nan}

    out = {ch: one(exp.actual_n[i], exp.expected_n[i], exp.actual_amt[i], exp.expected_amt[i])
           for i, ch in enumerate(CHANNELS)}
    out["total"] = one(exp.actual_n.sum(), exp.expected_n.sum(), exp.actual_amt.sum(), exp.expected_amt.sum())
    return out


def premium_sensitivity(price: Callable[[float], float], m: float, ae: float, interval: tuple[float, float],
                        z: float) -> dict:
    """Spec §4.3.1: the premium at four multipliers, all from the same pricing function.

    The A/E is measured against the CURRENT basis (which already includes m), so the multiplier that
    would have fitted is m x A/E; the same scaling gives the interval ends and the credibility-weighted
    suggestion m (1 - Z + Z A/E). `price(m)` returns the premium for multiplier m (G is non-decreasing in m).
    No experience yet (ae nan) gives four equal values.
    """
    if math.isnan(ae):
        m_low = m_point = m_high = m_cred = m
    else:
        m_low, m_point, m_high = m * interval[0], m * ae, m * interval[1]
        m_cred = m * (z * ae + 1.0 - z)  # one period, against the basis it was measured on
    return {"m_low": m_low, "m_point": m_point, "m_high": m_high, "m_credibility": m_cred,
            "g_low": price(m_low), "g_point": price(m_point), "g_high": price(m_high), "g_credibility": price(m_cred)}


def parameter_risk_width(price: Callable[[float], float], m: float, deaths: float) -> float:
    """Width of [G(m lo), G(m hi)] when `deaths` are observed and A/E = 1 (expected = deaths).

    Falls roughly like 1 / sqrt(deaths): only more data (or credibility) shrinks parameter risk."""
    if deaths <= 0:
        return math.nan
    lo, hi = wilson_hilferty_interval(deaths, deaths)
    return price(m * hi) - price(m * lo)


def process_risk_per_policy(var_loss: float, n_policies: np.ndarray | int) -> np.ndarray:
    """Standard deviation of the average loss per policy for a book of N independent policies: sqrt(Var(L0) / N)."""
    return np.sqrt(var_loss / np.asarray(n_policies, dtype=float))
