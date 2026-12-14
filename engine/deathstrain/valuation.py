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
(renewal expense e and renewal commission cr are paid from the second policy year on, as in spec §4.3; aligned
13 Dec 2026), so, in rand, with sum insured S, annual premium G, claim expense f, renewal expense e, renewal
commission cr, the gross premium reserve for the future is
  V[k] = (S + f) A[k] + e C[k] - G (D[k] - cr C[k]).
The net premium reserve uses P = S A[0] / D[0], f = e = cr = 0. Zeroisation floors each
policy's reserve at 0 (simple, policy by policy: it is not rebuilt from the earlier years).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from deathstrain.game_state import PRICE_AGES, PRICE_TERMS
from deathstrain.products import DEFAULT_LOAN_RATE, DECREASING_TERM, schedules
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
    E: np.ndarray | None = None  # pure endowment: PV of 1 paid at the end of the term to a survivor (endowment assurance)
    A_fun: np.ndarray | None = None  # as A, with no death benefit in the waiting period (funeral cover)
    A_dec: np.ndarray | None = None  # as A, for a benefit that falls with a loan balance (decreasing term), per unit of the starting sum insured


FUNERAL_WAIT_YEARS = 0.5  # A-FUN-WAIT: no death benefit in the first six months (the premiums paid are refunded)


def waiting_steps(spy: int) -> int:
    return int(round(FUNERAL_WAIT_YEARS * spy))


@lru_cache(maxsize=8)
def _balance_cached(spy: int, loan_rate: float) -> tuple:
    return tuple(np.repeat(schedules(DECREASING_TERM, term, loan_rate)[0], spy) for term in PRICE_TERMS)


def balance_steps(spy: int, loan_rate: float = DEFAULT_LOAN_RATE) -> list[np.ndarray]:
    """For each price term: the share of the starting sum insured a decreasing term pays on a death in each step (the loan balance at the
    start of that policy year; a repayment loan at the game prime rate, products.schedules)."""
    return list(_balance_cached(spy, loan_rate))


def benefit_share(term_steps: np.ndarray, elapsed: np.ndarray, spy: int, loan_rate: float = DEFAULT_LOAN_RATE) -> np.ndarray:
    """Share of the starting sum insured payable on a death in step `elapsed` of a decreasing term policy (1 for a level one: use only on dec policies)."""
    tab = balance_steps(spy, loan_rate)
    ti = term_index(term_steps, spy)
    el = np.clip(np.asarray(elapsed).astype(int), 0, None)
    out = np.zeros(len(ti))
    for j in range(len(PRICE_TERMS)):
        m = ti == j
        out[m] = tab[j][np.minimum(el[m], len(tab[j]) - 1)]
    return out


def build_basis_tables(bases: tuple[Basis, Basis], multiplier: float, i: float, dt: float) -> BasisTables:
    spy = round(1 / dt)
    kmax = MAX_TERM * spy
    q_year = np.stack([q_path(b, PRICE_AGES, MAX_TERM, multiplier) for b in bases])  # (2, ages, years)
    q_step = 1.0 - (1.0 - np.repeat(q_year, spy, axis=2)) ** dt  # (2, ages, kmax)
    v = (1.0 + i) ** -dt
    shape = (len(PRICE_TERMS), 2, N_AGES, kmax + 1)
    A, D, C, A_dec, E, A_fun = (np.zeros(shape) for _ in range(6))
    wait = waiting_steps(spy)
    bal = balance_steps(spy)
    for ti, term in enumerate(PRICE_TERMS):
        K = term * spy
        E[ti, :, :, K] = 1.0
        for k in range(K - 1, -1, -1):
            E[ti, :, :, k] = v * (1.0 - q_step[:, :, k]) * E[ti, :, :, k + 1]
            q, p = q_step[:, :, k], 1.0 - q_step[:, :, k]
            A[ti, :, :, k] = v * (q + p * A[ti, :, :, k + 1])
            A_fun[ti, :, :, k] = v * (q * (1.0 if k >= wait else 0.0) + p * A_fun[ti, :, :, k + 1])
            A_dec[ti, :, :, k] = v * (q * bal[ti][k] + p * A_dec[ti, :, :, k + 1])
            D[ti, :, :, k] = dt + v * p * D[ti, :, :, k + 1]
            C[ti, :, :, k] = (dt if k >= spy else 0.0) + v * p * C[ti, :, :, k + 1]
    return BasisTables(A, D, C, q_step, dt, spy, i, E, A_fun, A_dec)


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
    decreasing: bool = False, endowment: bool = False, funeral: bool = False,
) -> np.ndarray:
    """Rate per R1,000 of sum insured for every [sex, age 18..65, term]: the equivalence premium
    G = ((S + f) A0 + I + e C0) / (D0 (1 - margin) - c0 - cr C0), computed for sum insured S and
    expressed per R1,000 (so the rand expenses are spread as if every policy were this size)."""
    A0, D0, C0 = (np.moveaxis(x[:, :, :, 0], 0, -1) for x in ((tabs.A_dec if decreasing else tabs.A_fun if funeral else tabs.A), tabs.D, tabs.C))  # (sex, age, term)
    # spec §4.3 (aligned 13 Dec 2026): G (D0 (1 - lambda) - c0 - cr C0) = (S + f) A0 + I + e C0, with the
    # renewal expense and renewal commission from policy year 2 on (C0 is the annuity from year 2)
    E0 = np.moveaxis(tabs.E[:, :, :, 0], 0, -1) if endowment else 0.0  # the maturity benefit
    G = ((sum_insured + claim_expense) * A0 + sum_insured * E0 + initial_expense + renewal_expense * C0) / (
        D0 * (1 - margin) - commission_initial - commission_renewal * C0)
    return G / sum_insured * 1000.0


def reserves(
    tabs: BasisTables, method: str, zeroise: bool, *, sex, entry_age, term_steps, elapsed,
    sum_insured, premium, claim_expense: float, renewal_expense: float, commission_renewal: float,
    decreasing=None, endowment=None, funeral=None,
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
    if decreasing is not None and np.any(decreasing):  # these policies' benefit falls with the loan balance
        dec = np.asarray(decreasing, dtype=bool)
        A = np.where(dec, tabs.A_dec[ti, sex, ai, elapsed], A)
    if funeral is not None and np.any(funeral):
        A = np.where(np.asarray(funeral, dtype=bool), tabs.A_fun[ti, sex, ai, elapsed], A)
    Ek = Ek0 = 0.0
    if endowment is not None and np.any(endowment):  # an endowment also pays S to the survivors at the end of the term
        en = np.asarray(endowment, dtype=bool)
        Ek, Ek0 = np.where(en, tabs.E[ti, sex, ai, elapsed], 0.0), np.where(en, tabs.E[ti, sex, ai, 0], 0.0)
    if method == "net":
        A0 = tabs.A[ti, sex, ai, 0] if decreasing is None else np.where(np.asarray(decreasing, bool), tabs.A_dec[ti, sex, ai, 0], tabs.A[ti, sex, ai, 0])
        D0 = tabs.D[ti, sex, ai, 0]
        V = S * ((A + Ek) - (A0 + Ek0) / D0 * D)
    elif method == "gross":
        G = np.asarray(premium, dtype=float)
        V = (S + claim_expense) * A + S * Ek + renewal_expense * C - G * (D - commission_renewal * C)
    else:
        raise ValueError("reserve method must be 'gross' or 'net'")
    return np.maximum(V, 0.0) if zeroise else V


def explain_policy(
    tabs: BasisTables, method: str, zeroise: bool, *, sex: int, entry_age: float, term_steps: int, elapsed: int,
    sum_insured: float, premium: float, claim_expense: float = 0.0, renewal_expense: float = 0.0,
    commission_renewal: float = 0.0,
) -> dict:
    """Every intermediate value behind one policy's reserve in one step, for the calculation sheet.

    (Claude-assisted, 13 Dec 2026, "Build profit test and experience analysis" thread.) `elapsed` = k, the steps
    gone; the instalment due at the start of step k is paid, the step's death benefit is paid at its end.
    Returns the inputs, q (annual and for the step), v, the factors A, D, C at k and k + 1, the reserve before and
    after the step (before = value at the start of step k, before the instalment), the DSAR S + f - V(k+1), and the
    one-step recursion check: (V_k + net instalment) = v (q (S + f) + p V_{k+1}); its residual is 0 unless the
    reserve is floored at 0 (zeroisation) or a net reserve is used with f = e = cr = 0.
    """
    ti, ai = int(term_index(np.array([term_steps]), tabs.spy)[0]), int(age_index(np.array([entry_age]))[0])
    sx, k = int(sex), int(elapsed)
    K = int(term_steps)
    if not 0 <= k < K:
        raise ValueError("elapsed must be at least 0 and below the term (expired policies are not valued)")
    dt, v = tabs.dt, (1.0 + tabs.i) ** -tabs.dt
    S = float(sum_insured)
    if method == "net":
        f_exp = e_exp = cr = 0.0
        G = S * tabs.A[ti, sx, ai, 0] / tabs.D[ti, sx, ai, 0]
    elif method == "gross":
        f_exp, e_exp, cr, G = claim_expense, renewal_expense, commission_renewal, float(premium)
    else:
        raise ValueError("reserve method must be 'gross' or 'net'")
    A0, A1 = tabs.A[ti, sx, ai, k], tabs.A[ti, sx, ai, k + 1]
    D0, D1 = tabs.D[ti, sx, ai, k], tabs.D[ti, sx, ai, k + 1]
    C0, C1 = tabs.C[ti, sx, ai, k], tabs.C[ti, sx, ai, k + 1]
    V0 = (S + f_exp) * A0 + e_exp * C0 - G * (D0 - cr * C0)
    V1 = (S + f_exp) * A1 + e_exp * C1 - G * (D1 - cr * C1)
    V0z, V1z = (max(V0, 0.0), max(V1, 0.0)) if zeroise else (V0, V1)
    q = float(tabs.q_step[sx, ai, k])
    instalment = G * dt
    comm = cr * instalment if k >= tabs.spy else 0.0
    renewal = e_exp * dt if k >= tabs.spy else 0.0  # renewal expense starts in the second policy year
    cash = instalment - comm - renewal
    return {
        "method": method, "zeroised": zeroise, "step": k, "years_elapsed": k * dt, "interest": tabs.i, "dt": dt,
        "v_step": v, "q_step": q, "p_step": 1.0 - q, "annual_premium": G, "instalment": instalment,
        "renewal_commission": comm, "renewal_expense": renewal, "net_cash_in": cash,
        "sum_insured": S, "claim_expense": f_exp,
        "A_k": A0, "A_k1": A1, "D_k": D0, "D_k1": D1, "C_k": C0, "C_k1": C1,
        "reserve_before": V0z, "reserve_after": V1z, "reserve_unfloored_before": V0, "reserve_unfloored_after": V1,
        "dsar": S + f_exp - V1z,
        "recursion_lhs": V0 + cash, "recursion_rhs": v * (q * (S + f_exp) + (1.0 - q) * V1),
        "recursion_residual": V0 + cash - v * (q * (S + f_exp) + (1.0 - q) * V1),
    }
