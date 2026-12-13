"""valuation.py: step-level assurance and annuity values, reserves, and the equivalence price.

Claude-assisted (13 Dec 2026): written in the "Merge batch and build the game loop" thread to
Devon's answer that gross premium reserves and zeroisation are built now. Logged in
docs/AUTHORSHIP.md.

Everything is per step (a quarter when dt = 1/4), so the price, the reserve and the simulated
cash flows use the same timing:
  - the premium and the renewal expense are paid at the START of a step, a death benefit at the
    END of the step in which the policy dies;
  - annual q (from tables.q_path, select then ultimate) becomes a step q = 1 - (1 - q)^dt;
  - commission: c0 of the annual premium at entry, then cr of each instalment from the second
    year (index spy, "steps per year") on.

Per unit of sum insured, for a policy with k steps elapsed:
  A[k]  present value of the death benefit
  D[k]  present value of 1 a year paid in instalments at the start of each step (annuity-due)
  C[k]  the same, but only for steps from the second policy year (what renewal commission rides on)
so, in rand, with sum insured S, annual premium G, claim expense f, renewal expense e, renewal
commission cr, the gross premium reserve for the future is
  V[k] = (S + f) A[k] + e D[k] - G (D[k] - cr C[k]).
The net premium reserve uses P = S A[0] / D[0], f = e = cr = 0. Zeroisation floors each
policy's reserve at 0 (simple, policy by policy: it is not rebuilt from the earlier years).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from deathstrain.game_state import PRICE_AGES, PRICE_TERMS
from deathstrain.tables import Basis, q_path

MAX_TERM = max(PRICE_TERMS)
N_AGES = PRICE_AGES.size


@dataclass(frozen=True)
class BasisTables:
    """Values for one basis (tables, multiplier, interest) at one step length.

    A, D, C have shape (term index, sex, age index, step k), padded with 0 past the term.
    q_step has shape (sex, age index, duration in steps), for durations up to the longest term.
    """

    A: np.ndarray
    D: np.ndarray
    C: np.ndarray
    q_step: np.ndarray
    dt: float
    spy: int
    i: float


def build_basis_tables(bases: tuple[Basis, Basis], multiplier: float, i: float, dt: float) -> BasisTables:
    spy = round(1 / dt)
    kmax = MAX_TERM * spy
    q_year = np.stack([q_path(b, PRICE_AGES, MAX_TERM, multiplier) for b in bases])  # (2, ages, years)
    q_step = 1.0 - (1.0 - np.repeat(q_year, spy, axis=2)) ** dt  # (2, ages, kmax)
    v = (1.0 + i) ** -dt
    shape = (len(PRICE_TERMS), 2, N_AGES, kmax + 1)
    A, D, C = (np.zeros(shape) for _ in range(3))
    for ti, term in enumerate(PRICE_TERMS):
        K = term * spy
        for k in range(K - 1, -1, -1):
            q, p = q_step[:, :, k], 1.0 - q_step[:, :, k]
            A[ti, :, :, k] = v * (q + p * A[ti, :, :, k + 1])
            D[ti, :, :, k] = dt + v * p * D[ti, :, :, k + 1]
            C[ti, :, :, k] = (dt if k >= spy else 0.0) + v * p * C[ti, :, :, k + 1]
    return BasisTables(A, D, C, q_step, dt, spy, i)


def age_index(entry_age: np.ndarray) -> np.ndarray:
    """Row of the price list for an exact entry age (age last birthday, clipped to 18..65)."""
    return np.clip(np.floor(entry_age).astype(int) - PRICE_AGES[0], 0, N_AGES - 1)


def term_index(term_steps: np.ndarray, spy: int) -> np.ndarray:
    years = np.asarray(term_steps) // spy
    out = np.searchsorted(PRICE_TERMS, years)
    if not np.array_equal(np.asarray(PRICE_TERMS)[np.minimum(out, len(PRICE_TERMS) - 1)], years):
        raise ValueError(f"policy terms must be one of {PRICE_TERMS} years")
    return out


def equivalence_price_list(
    tabs: BasisTables, sum_insured: float, initial_expense: float, renewal_expense: float,
    claim_expense: float, commission_initial: float, commission_renewal: float, margin: float,
) -> np.ndarray:
    """Rate per R1,000 of sum insured for every [sex, age 18..65, term]: the equivalence premium
    G = ((1 + margin)(S + f) A0 + I + e D0) / (D0 - c0 - cr C0), computed for sum insured S and
    expressed per R1,000 (so the rand expenses are spread as if every policy were this size)."""
    A0, D0, C0 = (np.moveaxis(x[:, :, :, 0], 0, -1) for x in (tabs.A, tabs.D, tabs.C))  # (sex, age, term)
    G = ((1 + margin) * (sum_insured + claim_expense) * A0 + initial_expense + renewal_expense * D0) / (
        D0 - commission_initial - commission_renewal * C0)
    return G / sum_insured * 1000.0


def reserves(
    tabs: BasisTables, method: str, zeroise: bool, *, sex, entry_age, term_steps, elapsed,
    sum_insured, premium, claim_expense: float, renewal_expense: float, commission_renewal: float,
) -> np.ndarray:
    """Reserve of each policy with `elapsed` steps gone, before the next instalment is paid.

    method "gross" (uses the premium actually charged and the expense assumptions) or "net"
    (net premium, no expenses). elapsed must be below the term (policies that have expired are
    not valued). Returns rand per policy, floored at 0 when zeroise is True.
    """
    ti, ai = term_index(term_steps, tabs.spy), age_index(entry_age)
    sex = np.asarray(sex).astype(int)
    elapsed = np.asarray(elapsed).astype(int)
    S = np.asarray(sum_insured, dtype=float)
    A, D, C = (x[ti, sex, ai, elapsed] for x in (tabs.A, tabs.D, tabs.C))
    if method == "net":
        A0, D0 = tabs.A[ti, sex, ai, 0], tabs.D[ti, sex, ai, 0]
        V = S * (A - A0 / D0 * D)
    elif method == "gross":
        G = np.asarray(premium, dtype=float)
        V = (S + claim_expense) * A + renewal_expense * D - G * (D - commission_renewal * C)
    else:
        raise ValueError("reserve method must be 'gross' or 'net'")
    return np.maximum(V, 0.0) if zeroise else V
