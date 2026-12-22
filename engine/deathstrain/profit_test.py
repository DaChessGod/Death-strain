"""profit_test.py: the profit test for one model point (docs/products.md §4, §5).

Claude-assisted (13 Dec 2026): written in the "Build profit test and experience analysis" thread
to products.md §4 and Devon's design answers (13 Dec). Logged in docs/AUTHORSHIP.md.

Per policy IN FORCE AT THE START of policy year t (t = 1..n), timing as products.md §4.1:
premium, commission and expenses at the start of the year; deaths at the end of the year;
lapses at the end of the year among the survivors (none at the last year-end, where the policy
expires). Reserves are net premium reserves on the player's RESERVING basis (no lapses), floored at 0;
projections use the PRICING basis mortality, the player's assumed lapses and the earned rate i_A.

  PR_t = V_{t-1} + prem_t - comm_t - exp_t + i_A (V_{t-1} + prem_t - comm_t - exp_t)
         - q_t (S b_t + f) - p_t S s_t - p_t w_t SV_t - p_t (1 - w_t) V_t
  Pi_t = (ap)_{t-1} PR_t          (profit signature; (ap)_{t-1} = prod_{u<t} p_u (1 - w_u))

The profit is linear in the premium G (reserves don't depend on G), so the premium that meets a margin,
NPV or IRR target has a closed form; payback and zeroisation (which makes profit non-linear) use
bisection.

Tax (growth.md §4.8, Devon 13 Dec: in now): risk products pay 27% of each year's profit PR_t (premiums + investment income
- claims - commission - expenses - increase in reserves is exactly PR_t), with a loss carried forward as an assessed loss
and set off against later profit with the capital.tax_due cap. The R1m floor belongs to a whole company, so for one model
point it is 0 and the cap is 80% of the year's profit.
Individual-fund products (endowments) pay 30% of the investment income instead (trustee principle). The tax is taken
from the profit signature in expected (in-force weighted) terms. `after_tax` says which signature the measures use.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Callable

import numpy as np

from deathstrain.capital import TAX_RATE, TRUSTEE_TAX_RATE, scr_per_policy, tax_due
from deathstrain.commission import paid_rate
from deathstrain.game_state import BasisChoice, PricingAssumptions, ProfitCriterion
from deathstrain.products import DEFAULT_LOAN_RATE, Product, schedules
from deathstrain.tables import Basis, q_path

A_PT_STRESS = (  # A-PT-STRESS: the Level 2 stress set: label, kwargs of stress_assumptions
    ("Mortality +10%", {"mortality": 0.10}),
    ("Mortality -10%", {"mortality": -0.10}),
    ("Lapses +25%", {"lapses": 0.25}),
    ("Lapses -25%", {"lapses": -0.25}),
    ("Expenses +10%", {"expenses": 0.10}),
    ("Earned rate -1 point", {"interest": -0.01}),
)


@dataclass(frozen=True)
class ModelPoint:
    """(product, sex, entry age, term, sum insured, annual premium). Sex: 0 male, 1 female."""

    product: Product
    sex: int
    age: int
    term: int
    sum_insured: float
    premium: float  # annual gross premium G in rand (rate per R1,000 x S / 1,000)
    loan_rate: float = DEFAULT_LOAN_RATE


@dataclass(frozen=True)
class ProfitAssumptions:
    """Everything the player assumes (never the hidden truth). All arrays have length n."""

    q: np.ndarray  # projection mortality, pricing basis x multiplier
    q_res: np.ndarray  # reserving basis mortality
    i_res: float  # reserving interest
    i_earn: float  # earned rate i_A
    rdr: float  # risk discount rate r
    lapse: np.ndarray  # assumed w_t at the end of year t (the last is forced to 0)
    surrender_penalty: float
    initial_expense: float
    renewal_expense: float
    claim_expense: float
    commission_initial: float
    commission_renewal: float
    zeroise: bool = False  # Level 2: remove negative profits from year 2 on by extra reserves
    after_tax: bool = True  # measures and G* use the after-tax signature (the pre-tax one is always shown too)

    def __post_init__(self) -> None:
        n = len(self.q)
        for name in ("q_res", "lapse"):
            if len(getattr(self, name)) != n:
                raise ValueError(f"{name} must have the same length as q")
        if not (0 <= self.surrender_penalty <= 1):
            raise ValueError("surrender penalty must be between 0 and 1")


@dataclass(frozen=True)
class ProfitSetup:
    """What a player's product line says: bases, loadings, criterion, earned rate, lapses.

    pricing_bases / reserving_bases are (male, female) tables for the chosen table names;
    `lapse` is the assumed w by policy year (None = no lapses; a shorter array is padded with its last value).
    """

    pricing_bases: tuple[Basis, Basis]
    reserving_bases: tuple[Basis, Basis]
    pricing: BasisChoice
    reserving: BasisChoice
    pa: PricingAssumptions
    criterion: ProfitCriterion
    i_earn: float = 0.085
    lapse: tuple[float, ...] | None = None
    surrender_penalty: float = 0.10  # A-PT-SURR: placeholder, products.md §5
    zeroise: bool = False
    after_tax: bool = True
    product: str = "level_term"  # decides whether the legal commission cap applies

    def assumptions(self, sex: int, age: int, n: int) -> ProfitAssumptions:
        q = q_path(self.pricing_bases[sex], age, n, self.pricing.multiplier)
        q_res = q_path(self.reserving_bases[sex], age, n, self.reserving.multiplier)
        if self.lapse is None:
            w = np.zeros(n)
        else:
            w = np.resize(np.asarray(self.lapse, dtype=float), n) if len(self.lapse) >= n else np.concat(
                (self.lapse, np.full(n - len(self.lapse), self.lapse[-1])))
        return ProfitAssumptions(
            q=q, q_res=q_res, i_res=self.reserving.interest, i_earn=self.i_earn, rdr=self.criterion.rdr,
            lapse=w, surrender_penalty=self.surrender_penalty, initial_expense=self.pa.initial_expense,
            renewal_expense=self.pa.renewal_expense, claim_expense=self.pa.claim_expense,
            commission_initial=float(paid_rate(self.pa.commission_initial, n, self.product)), commission_renewal=self.pa.commission_renewal,
            zeroise=self.zeroise, after_tax=self.after_tax)


def setup_from_insurer(world, insurer, product_code: str, i_earn: float | None = None) -> ProfitSetup:
    """A ProfitSetup from an Insurer's pricing/reserving bases and one of its product lines."""
    line = insurer.products[product_code]
    return ProfitSetup(
        pricing_bases=world.bases[insurer.pricing_basis.table], reserving_bases=world.bases[insurer.reserving_basis.table],
        pricing=insurer.pricing_basis, reserving=insurer.reserving_basis, pa=line.assumptions,
        criterion=line.criterion, product=product_code, i_earn=world.sim.asset_yield if i_earn is None else i_earn,
        lapse=tuple(line.lapse_w) if line.lapses_in_pricing else None)


# ---------------------------------------------------------------------------
# Reserves
# ---------------------------------------------------------------------------


def net_premium_reserves(b: np.ndarray, s: np.ndarray, pi: np.ndarray, q: np.ndarray, i: float,
                         floor: bool = True) -> tuple[float, np.ndarray]:
    """(net premium P per unit S, V_t per unit S for t = 0..n) on a mortality-only basis.

    Backward recursion (products.md §3): (V_{t-1} + P pi_{t-1})(1 + i) = q_t b_t + p_t (s_t + V_t), V_n = 0
    after any maturity payment. Equivalently V_t = A_t - P D_t. P makes V_0 = 0. Negative reserves
    are set to 0 when floor is True (A-PT-FLOOR).
    """
    n = len(q)
    v = 1.0 / (1.0 + i)
    A, D = np.zeros(n + 1), np.zeros(n + 1)  # values at time t of future benefits / premium annuity
    for t in range(n, 0, -1):
        p = 1.0 - q[t - 1]
        A[t - 1] = v * (q[t - 1] * b[t - 1] + p * (s[t - 1] + A[t]))
        D[t - 1] = pi[t - 1] + v * p * D[t]
    if D[0] <= 0:
        raise ValueError("no premiums are paid: cannot set a net premium")
    P = A[0] / D[0]
    V = A - P * D
    V[0] = 0.0
    return P, (np.maximum(V, 0.0) if floor else V)


# ---------------------------------------------------------------------------
# The grid
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProfitGrid:
    """One row per policy year, per policy in force at the START of that year (rand)."""

    year: np.ndarray
    in_force: np.ndarray  # (ap)_{t-1}
    reserve_start: np.ndarray  # V_{t-1} (reserving basis, includes any extra reserve)
    premium: np.ndarray
    commission: np.ndarray
    expenses: np.ndarray
    interest: np.ndarray  # at i_A
    investment_spread: np.ndarray  # the part of interest above the reserving rate, (i_A - i) x base
    death_claims: np.ndarray
    survival: np.ndarray
    surrenders: np.ndarray
    reserve_cf: np.ndarray  # reserve carried forward, p (1 - w) V_t
    extra_reserve_cf: np.ndarray  # zeroisation (0 unless zeroised)
    extra_reserve_release: np.ndarray
    profit: np.ndarray  # PR_t
    signature: np.ndarray  # Pi_t used by the measures: after tax if the assumptions say so, else pre-tax
    pretax_signature: np.ndarray  # (ap)_{t-1} PR_t
    tax: np.ndarray  # tax in expected terms (same units as the signature)
    reserve: np.ndarray  # V_t for t = 0..n per policy (net premium reserve, floored)
    extra_reserve: np.ndarray  # Z_t for t = 0..n (zeroisation)
    net_premium: float  # P on the reserving basis


def project(mp: ModelPoint, a: ProfitAssumptions, premium: float | None = None) -> ProfitGrid:
    n, S = mp.term, mp.sum_insured
    G = mp.premium if premium is None else premium
    if len(a.q) != n:
        raise ValueError("assumption arrays must have the model point's term as length")
    b, s, pi = schedules(mp.product, n, mp.loan_rate)
    P, v_unit = net_premium_reserves(b, s, pi, a.q_res, a.i_res)
    V = S * v_unit
    t = np.arange(1, n + 1)
    p = 1.0 - a.q
    w = a.lapse.astype(float).copy()
    w[-1] = 0.0  # the policy expires at the last year-end
    prem = G * pi
    comm = a.commission_renewal * prem
    comm[0] = a.commission_initial * prem[0]
    exp_ = np.full(n, a.renewal_expense)
    exp_[0] = a.initial_expense
    V0, V1 = V[:-1], V[1:]
    base = V0 + prem - comm - exp_
    interest = a.i_earn * base
    spread = (a.i_earn - a.i_res) * base
    death = a.q * (S * b + a.claim_expense)
    surv = p * S * s
    sv = (1.0 - a.surrender_penalty) * V1 if mp.product.surrender else np.zeros(n)
    surr = p * w * sv
    cf = p * (1.0 - w) * V1
    profit = base + interest - death - surv - surr - cf
    # zeroisation: backward over t = n..2, an extra reserve Z_{t-1} (per policy in force at time t-1)
    # funded from the year before makes the year-t profit 0 whenever it would be negative
    Z = np.zeros(n + 1)
    z_cf, z_rel = np.zeros(n), np.zeros(n)
    if a.zeroise:
        for tt in range(n, 1, -1):
            z_cf[tt - 1] = p[tt - 1] * (1.0 - w[tt - 1]) * Z[tt]
            Z[tt - 1] = max(0.0, -(profit[tt - 1] - z_cf[tt - 1]) / (1.0 + a.i_earn))
            z_rel[tt - 1] = Z[tt - 1] * (1.0 + a.i_earn)
        z_cf[0] = p[0] * (1.0 - w[0]) * Z[1]  # year 1 pays for Z_1 but can't be zeroised itself
    profit = profit - z_cf + z_rel
    surv_prob = np.concat(([1.0], np.cumprod(p * (1.0 - w))[:-1]))
    pre = surv_prob * profit
    tax = np.zeros(n)
    if mp.product.tax_regime == "individual":
        tax = TRUSTEE_TAX_RATE * surv_prob * interest
    else:
        loss = 0.0
        for k in range(n):
            tax[k], loss = tax_due(float(pre[k]), loss, floor=0.0)
    return ProfitGrid(
        year=t, in_force=surv_prob, reserve_start=V0 + Z[:-1], premium=prem, commission=comm, expenses=exp_,
        interest=interest, investment_spread=spread, death_claims=death, survival=surv, surrenders=surr,
        reserve_cf=cf, extra_reserve_cf=z_cf, extra_reserve_release=z_rel, profit=profit,
        signature=pre - tax if a.after_tax else pre, pretax_signature=pre, tax=tax, reserve=V, extra_reserve=Z, net_premium=P * S)


# ---------------------------------------------------------------------------
# Measures
# ---------------------------------------------------------------------------


def npv(signature: np.ndarray, rate: float) -> float:
    return float((signature / (1.0 + rate) ** np.arange(1, len(signature) + 1)).sum())


def epv_premiums(grid: ProfitGrid, rate: float) -> float:
    """EPV at `rate` of the premiums actually expected (premium due at time t-1, in force at that time)."""
    return float((grid.in_force * grid.premium / (1.0 + rate) ** (grid.year - 1)).sum())


def irr(signature: np.ndarray) -> float | None:
    """Rate r with NPV = 0, by bisection; None if the signature never changes sign."""
    if not ((signature > 0).any() and (signature < 0).any()):
        return None
    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(signature, lo), npv(signature, hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(signature, mid)
        if f_lo * f_mid <= 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def discounted_payback(signature: np.ndarray, rate: float) -> int | None:
    """First year after which the cumulative discounted profit stays >= 0 (None if it never recovers)."""
    cum = np.cumsum(signature / (1.0 + rate) ** np.arange(1, len(signature) + 1))
    if cum[-1] < -1e-9:
        return None
    neg = np.flatnonzero(cum < -1e-9)
    return int(neg[-1] + 2) if neg.size else 1


@dataclass(frozen=True)
class ProfitMetrics:
    npv: float
    margin: float  # NPV / EPV of premiums, both at the RDR
    irr: float | None
    payback: int | None
    epv_premiums: float


def metrics(grid: ProfitGrid, rdr: float) -> ProfitMetrics:
    n_ = npv(grid.signature, rdr)
    e = epv_premiums(grid, rdr)
    return ProfitMetrics(n_, n_ / e if e > 0 else math.nan, irr(grid.signature),
                         discounted_payback(grid.signature, rdr), e)


# ---------------------------------------------------------------------------
# Solve for the premium
# ---------------------------------------------------------------------------


def _meets(grid: ProfitGrid, crit: ProfitCriterion) -> bool:
    if crit.kind == "margin":
        m = metrics(grid, crit.rdr)
        return m.margin >= crit.target
    if crit.kind == "npv":
        return npv(grid.signature, crit.rdr) >= crit.target
    if crit.kind == "irr":  # NPV at the target rate >= 0 (a single sign change in the signature)
        return npv(grid.signature, crit.target) >= 0
    pb = discounted_payback(grid.signature, crit.rdr)
    return pb is not None and pb <= crit.target


def solve_premium(mp: ModelPoint, a: ProfitAssumptions, crit: ProfitCriterion) -> float | None:
    """Smallest annual premium G* that meets the player's criterion, or None if none does.

    margin and NPV (and IRR, via the NPV at the target rate): profit is linear in G, so
    NPV(G) = a0 + b G and EPV premiums = c G, giving G* = -a0 / (b - target c) (margin),
    (T - a0) / b (NPV), -a0 / b (IRR at the target rate); these are the pre-tax solutions. Payback, or any criterion with zeroisation on (profit no longer linear in G)
    or after tax (assessed losses make tax non-linear in G), is found by bisection on a monotone yes/no test.
    """
    if crit.kind in ("margin", "npv", "irr") and not a.zeroise and not a.after_tax:
        g0, g1 = project(mp, a, 0.0), project(mp, a, 1.0)
        rate = crit.target if crit.kind == "irr" else crit.rdr
        a0 = npv(g0.signature, rate)
        b0 = npv(g1.signature, rate) - a0
        if crit.kind == "margin":
            b0 -= crit.target * epv_premiums(g1, rate)
            num = -a0
        elif crit.kind == "npv":
            num = crit.target - a0
        else:
            num = -a0
        if b0 <= 1e-12:
            return None
        return max(num / b0, 0.0)
    hi = max(mp.premium, 1.0)
    for _ in range(80):
        if _meets(project(mp, a, hi), crit):
            break
        hi *= 2.0
    else:
        return None
    lo = 0.0
    if _meets(project(mp, a, lo), crit):
        return 0.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if _meets(project(mp, a, mid), crit) else (mid, hi)
    return hi


# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Level0Summary:
    """Free, no by-year detail and no discounting (products.md §5): totals over the expected life of one policy."""

    premiums: float
    claims: float  # deaths + maturities + surrenders
    commission: float
    expenses: float
    interest: float
    profit: float  # undiscounted expected profit, before tax
    tax: float
    profit_after_tax: float
    claims_ratio: float  # claims / premiums
    shares: dict[str, float]  # breakdown bar: share of expected premium (claims, commission, expenses, interest, profit)


def level0_summary(grid: ProfitGrid) -> Level0Summary:
    w = grid.in_force
    prem = float((w * grid.premium).sum())
    claims = float((w * (grid.death_claims + grid.survival + grid.surrenders)).sum())
    comm, exp_ = float((w * grid.commission).sum()), float((w * grid.expenses).sum())
    inter = float((w * grid.interest).sum())
    profit, tax = float(grid.pretax_signature.sum()), float(grid.tax.sum())
    shares = ({"claims": claims / prem, "commission": comm / prem, "expenses": exp_ / prem,
               "interest": -inter / prem, "tax": tax / prem, "profit": (profit - tax) / prem} if prem > 0 else {})
    return Level0Summary(prem, claims, comm, exp_, inter, profit, tax, profit - tax, claims / prem if prem > 0 else math.nan, shares)


def stress_assumptions(a: ProfitAssumptions, *, mortality: float = 0.0, lapses: float = 0.0,
                       expenses: float = 0.0, interest: float = 0.0) -> ProfitAssumptions:
    """Stress the PROJECTION only (the reserving basis stays as the player set it): q x (1 + mortality),
    w x (1 + lapses), I, e, f x (1 + expenses), i_A + interest."""
    return replace(
        a, q=np.minimum(a.q * (1.0 + mortality), 1.0), lapse=np.clip(a.lapse * (1.0 + lapses), 0.0, 1.0),
        initial_expense=a.initial_expense * (1.0 + expenses), renewal_expense=a.renewal_expense * (1.0 + expenses),
        claim_expense=a.claim_expense * (1.0 + expenses), i_earn=a.i_earn + interest)


def stress_table(mp: ModelPoint, a: ProfitAssumptions, crit: ProfitCriterion,
                 stresses=A_PT_STRESS) -> list[dict]:
    """Level 2: NPV, margin and the premium G* under each stress (first row is the base case)."""
    rows = []
    for label, kw in (("Base", {}),) + tuple(stresses):
        sa = stress_assumptions(a, **kw)
        m = metrics(project(mp, sa), crit.rdr)
        rows.append({"label": label, "npv": m.npv, "margin": m.margin, "irr": m.irr, "payback": m.payback,
                     "g_star": solve_premium(mp, sa, crit)})
    return rows


def margin_strip(setup: ProfitSetup, product: Product, term: int, sum_insured: float, rates: np.ndarray,
                 ages: np.ndarray, loan_rate: float = DEFAULT_LOAN_RATE) -> np.ndarray:
    """Level 2: the profit margin at every entry age and both sexes for the current price list.

    rates[sex, k] is the rate per R1,000 at ages[k] for this term. Returns margins of shape (2, len(ages));
    NaN where there is no rate.
    """
    out = np.full((2, len(ages)), np.nan)
    for sex in (0, 1):
        for k, age in enumerate(ages):
            if np.isnan(rates[sex, k]):
                continue
            mp = ModelPoint(product, sex, int(age), term, sum_insured, rates[sex, k] * sum_insured / 1000.0, loan_rate)
            out[sex, k] = metrics(project(mp, setup.assumptions(sex, int(age), term)), setup.criterion.rdr).margin
    return out


@dataclass(frozen=True)
class CapitalView:
    """Level 2. Capital K_{t-1} held at the START of year t per policy in force: the SCR proxy of one year's
    claim risk (capital.scr_per_policy, for a book of `n_policies` identical policies). The reserve is already in the profit."""

    scr: np.ndarray  # K_{t-1}, t = 1..n
    pv_capital: float  # sum (ap)_{t-1} K_{t-1} / (1 + r)^(t-1)
    return_on_capital: float  # NPV / PV of capital
    new_business_strain: float  # max(0, -PR_1) + K_0: cash needed per policy at issue


def capital_view(mp: ModelPoint, a: ProfitAssumptions, grid: ProfitGrid, n_policies: int) -> CapitalView:
    b, _, _ = schedules(mp.product, mp.term, mp.loan_rate)
    dsar = mp.sum_insured * b - grid.reserve[1:]  # sum at risk if death in year t (reserving basis V_t)
    scr = scr_per_policy(a.q_res, dsar, n_policies)
    disc = (1.0 + a.rdr) ** -np.arange(0, mp.term)
    pv_cap = float((grid.in_force * scr * disc).sum())
    n_ = npv(grid.signature, a.rdr)
    return CapitalView(scr, pv_cap, n_ / pv_cap if pv_cap > 0 else math.nan,
                       max(0.0, -float(grid.profit[0])) + float(scr[0]))


@dataclass
class ProfitTestResult:
    """What the player sees at each model level (products.md §5). Fields above the level are None."""

    level: int
    summary: Level0Summary
    equivalence_premium: float | None = None
    grid: ProfitGrid | None = None
    metrics: ProfitMetrics | None = None
    g_star: float | None = None
    stresses: list[dict] | None = None
    capital: CapitalView | None = None
    notes: list[str] = field(default_factory=list)


def run_profit_test(mp: ModelPoint, a: ProfitAssumptions, crit: ProfitCriterion, level: int,
                    n_policies: int = 1_000, price_fn: Callable[[], float] | None = None) -> ProfitTestResult:
    """One call for the UI: what Level 0, 1 or 2 shows. Level 0 has no by-year or discounted field."""
    if level not in (0, 1, 2):
        raise ValueError("model level must be 0, 1 or 2")
    grid = project(mp, a)
    res = ProfitTestResult(level=level, summary=level0_summary(grid),
                           equivalence_premium=None if price_fn is None else price_fn())
    if level >= 1:
        res.grid, res.metrics, res.g_star = grid, metrics(grid, crit.rdr), solve_premium(mp, a, crit)
    if level >= 2:
        res.stresses = stress_table(mp, a, crit)
        res.capital = capital_view(mp, a, grid, n_policies)
    return res
