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


def suggested_multiplier(current: float, ae: float, z: float) -> float:
    """m' = m (Z A/E + (1 - Z)); unchanged when there is no experience yet."""
    return current if math.isnan(ae) else current * (z * ae + (1 - z))
