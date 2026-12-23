"""capital.py: SCR proxy, tax, status.

Claude-assisted (13 Dec 2026): written in the "Merge batch and build the game loop" thread
(game-loop.md §4 steps 22 to 23, growth.md §4.8). Logged in docs/AUTHORSHIP.md.
"""

from __future__ import annotations

import math

import numpy as np

SCR_Z = 2.576  # one-sided 99.5% normal quantile
TAX_RATE = 0.27
TRUSTEE_TAX_RATE = 0.30  # growth.md §4.8: individual policyholder fund (endowments), on investment return


def scr_proxy(q_step: np.ndarray, dsar: np.ndarray, weight: np.ndarray | None = None) -> float:
    """2.576 sqrt(sum q (1 - q) DSAR^2) over the policies in force at the start of the step.
    `weight` is how many policies each row stands for (the forecast's expected survivors); None means one."""
    each = q_step * (1.0 - q_step) * np.square(dsar)
    return float(SCR_Z * np.sqrt((each if weight is None else each * weight).sum()))


SETOFF_FLOOR = 1_000_000.0  # A-TAX-CAP: assessed loss set-off is capped at max(R1m, 80% of taxable income)
SETOFF_SHARE = 0.80


def scr_total(life: float, parts: dict) -> float:
    """The SCR from a life amount (net of reinsurance) and the other pieces in Insurer.scr_parts: life, interest and
    expense risk in quadrature, plus operational risk, and never below the minimum."""
    basic = math.sqrt(life ** 2 + parts.get("interest", 0.0) ** 2 + parts.get("expense", 0.0) ** 2)
    return max(basic + parts.get("operational", 0.0), parts.get("minimum", 0.0))


def tax_due(taxable_profit: float, assessed_loss: float, floor: float = SETOFF_FLOOR) -> tuple[float, float]:
    """(tax, new assessed loss). A loss is carried forward; set-off in a profitable year is capped at the
    greater of `floor` (R1m) and 80% of that year's taxable profit (growth.md §4.8, the rule for companies since 2023)."""
    if taxable_profit <= 0:
        return 0.0, assessed_loss - taxable_profit
    used = min(assessed_loss, taxable_profit, max(floor, SETOFF_SHARE * taxable_profit))
    return TAX_RATE * (taxable_profit - used), assessed_loss - used


def status_for(assets: float, reserves: float, free_assets: float, previous: str) -> str:
    """Free assets below 0 -> supervision; assets below reserves -> ruined (and ruin is final). A company that has closed
    to new business stays in run_off unless it is ruined."""
    if previous == "ruined" or assets < reserves:
        return "ruined"
    if previous == "run_off":
        return "run_off"
    return "supervision" if free_assets < 0 else "active"


def scr_per_policy(q: np.ndarray, dsar: np.ndarray, n_policies: int) -> np.ndarray:
    """SCR proxy per policy for a book of n identical policies: scr_proxy(q, dsar) / n.

    With n copies of one policy, z sqrt(n q (1 - q) dsar^2) / n = z sqrt(q (1 - q)) |dsar| / sqrt(n): the
    risk per policy falls like 1 / sqrt(n) (diversification). Used by the profit test's capital view
    (Claude-assisted, 13 Dec 2026, "Build profit test and experience analysis" thread).
    """
    if n_policies < 1:
        raise ValueError("n_policies must be at least 1")
    q, dsar = np.asarray(q, dtype=float), np.asarray(dsar, dtype=float)
    return SCR_Z * np.sqrt(q * (1.0 - q)) * np.abs(dsar) / np.sqrt(n_policies)
