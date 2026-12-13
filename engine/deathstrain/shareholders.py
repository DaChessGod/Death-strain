"""shareholders.py: embedded value, share price, dividends, share issues, the board.

Claude-assisted (13 Dec 2026): written in the "Build share price and market cap" thread to Devon's
goal of "biggest market cap" (docs/checklist.md, Shareholders and capital). Logged in docs/AUTHORSHIP.md.

Every number is deterministic (no market noise), so a price can be checked by hand.

Embedded value (EV), per insurer at the end of each step
  net worth  NW = assets - reserves held - mortgage - sub loan
  best estimate: the insurer's pricing table with the multiplier the market can see,
      m_BE = suggested_m = m_pricing (Z A/E + 1 - Z)   (public experience only; the true mortality stays hidden)
  V_BE = gross premium value of the in-force book on that basis at the RDR (12%), not zeroised
  PVFP before costs = (1 - t)(V_held - V_BE)
      (if reserves earned the RDR, the profits released from V_held have PV exactly V_held - V_BE)
  reserves earn i (the asset yield), not the RDR, which costs
      cost of reserves = (1 - t)(RDR - i) V_held a
  the SCR is shareholders' money locked up, earning i after tax, which costs
      cost of capital  = (RDR - i (1 - t)) SCR a
  a = sum_{s=1..n} (1 - (s - 1)/n) v^s at the RDR: both run off in a straight line over n years, the
      sum-insured-weighted mean outstanding term of the book (rounded up)
  VIF = PVFP before costs - cost of reserves - cost of capital;  EV = NW + VIF

Share price (the EV history starts with the starting capital, the EV on the day the insurer opens)
  RoEV = (EV_now + dividends - capital raised - EV_year_ago) / EV_year_ago      (last steps_per_year steps)
      in the first year, over the n steps there are, annualised: (1 + return)^(steps_per_year / n) - 1
  payout = dividends / (EV earnings), 0..1;  g = clip(RoEV (1 - payout), 0, 6%)
  P/EV = (RoEV - g) / (CoE - g), clipped to 0.5..3   (the justified price-to-book of the Gordon model, CoE = 12%)
  solvency factor: 1 at SCR cover >= 1.5, 0.8 + 0.4 (cover - 1) from 1 to 1.5, 0.5 under supervision, 0 ruined
  fair price = max(EV, 0) P/EV x solvency factor / shares;  price moves halfway to it each step (0 when ruined)

  Teaching points: with RoEV < CoE, paying out raises P/EV; with RoEV > CoE, keeping profit raises it.
  Idle surplus capital earns the asset yield after tax (about 6%), below the 12% CoE, so a company sitting
  on too much capital trades below its EV ("lazy capital").

Dividends: paid in the first step of a year (after the year-end results), only if afterwards free assets
>= 0 and SCR cover >= 1.5. Share issues: any step, at 90% of the price, with 3% costs.
The board fires a human player at a year end under supervision with the price below half its 2-year high.
"""

from __future__ import annotations

import math

import numpy as np

from deathstrain.capital import TAX_RATE
from deathstrain.game_state import Insurer, ShareReport

COST_OF_EQUITY = 0.12  # = the profit test's default RDR
GROWTH_CAP = 0.06
PEV_FLOOR, PEV_CAP = 0.5, 3.0  # floor: break-up / takeover value; SA life insurers rarely trade below about 0.5 EV
PRICE_SPEED = 0.5  # share of the gap to the fair price closed each step
TARGET_COVER = 1.5
SUPERVISION_FACTOR = 0.5
ISSUE_DISCOUNT = 0.10
ISSUE_COSTS = 0.03
DIVIDEND_MIN_COVER = 1.5
BOARD_DROP = 0.5  # fired below this share of the 2-year high


def runoff_annuity(n_years: int, rate: float) -> float:
    """sum_{s=1..n} (1 - (s - 1)/n) v^s: PV of 1 a year running off in a straight line over n years."""
    if n_years <= 0:
        return 0.0
    v = 1.0 / (1.0 + rate)
    return float(sum((1.0 - (s - 1) / n_years) * v ** s for s in range(1, n_years + 1)))


def embedded_value(net_worth: float, v_held: float, v_best: float, scr: float, runoff_years: int,
                   asset_yield: float, rdr: float = COST_OF_EQUITY, tax: float = TAX_RATE) -> ShareReport:
    """EV and its parts (module docstring). Returns a ShareReport with the EV fields filled in."""
    a = runoff_annuity(runoff_years, rdr)
    r = ShareReport(net_worth=net_worth, v_held=v_held, v_best=v_best, runoff_years=runoff_years, runoff_annuity=a)
    r.vif_before_costs = (1 - tax) * (v_held - v_best)
    r.cost_of_reserves = (1 - tax) * (rdr - asset_yield) * v_held * a
    r.cost_of_capital = (rdr - asset_yield * (1 - tax)) * scr * a
    r.vif = r.vif_before_costs - r.cost_of_reserves - r.cost_of_capital
    r.ev = net_worth + r.vif
    return r


def net_worth(ins: Insurer) -> float:
    ops = ins.operations
    return ins.assets - ins.reserves - ops.mortgage - ops.sub_loan


def justified_p_ev(roev: float, payout: float, coe: float = COST_OF_EQUITY) -> tuple[float, float]:
    """(P/EV, g) from the Gordon model: P/EV = (RoEV - g) / (CoE - g), g = clip(RoEV (1 - payout), 0, 6%)."""
    if not math.isfinite(roev):
        return PEV_FLOOR, 0.0
    g = min(GROWTH_CAP, max(0.0, roev * (1.0 - payout)))
    return min(PEV_CAP, max(PEV_FLOOR, (roev - g) / (coe - g))), g


def solvency_factor(status: str, cover: float) -> float:
    if status == "ruined":
        return 0.0
    if status == "supervision":
        return SUPERVISION_FACTOR
    if cover >= TARGET_COVER:
        return 1.0
    return max(SUPERVISION_FACTOR, 0.8 + 0.4 * (cover - 1.0))


def year_returns(ev_history: list[float], flows: list[tuple[float, float]], spy: int) -> tuple[float, float]:
    """(RoEV a year, payout) over the last spy steps, or over the n < spy steps there are, annualised.
    (nan, 0) with no step yet or when the starting EV is not positive. flows[-n:] are the steps' (dividend, raised)."""
    n = min(spy, len(ev_history) - 1, len(flows))
    if n < 1:
        return float("nan"), 0.0
    start, end = ev_history[-n - 1], ev_history[-1]
    div = sum(d for d, _ in flows[-n:])
    raised = sum(c for _, c in flows[-n:])
    earnings = end + div - raised - start
    if start <= 0:
        return float("nan"), 0.0
    payout = min(1.0, div / earnings) if earnings > 0 else (1.0 if div > 0 else 0.0)
    ret = earnings / start
    if n < spy:
        ret = (1.0 + ret) ** (spy / n) - 1.0 if ret > -1 else -1.0
    return ret, payout


def update_price(ins: Insurer, r: ShareReport, spy: int, start_capital: float) -> ShareReport:
    """Record this step's EV, set the new price and fill in the price fields of r (EV fields already set)."""
    sh = ins.shareholding
    sh.ev_history = (sh.ev_history + [r.ev])[-(spy + 1):]
    r.roev, r.payout = year_returns(sh.ev_history, sh.flow_history, spy)
    r.p_ev, r.growth = justified_p_ev(r.roev, r.payout)
    r.solvency_factor = solvency_factor(ins.status, ins.cover_ratio)
    r.fair_price = max(r.ev, 0.0) * r.p_ev * r.solvency_factor / sh.shares
    sh.price = 0.0 if ins.status == "ruined" else sh.price + PRICE_SPEED * (r.fair_price - sh.price)
    sh.price_history = (sh.price_history + [sh.price])[-(2 * spy + 1):]
    r.price, r.shares = sh.price, sh.shares
    r.market_cap = sh.price * sh.shares
    r.dividends_paid, r.capital_raised = sh.dividends_paid, sh.capital_raised
    r.value_created = r.market_cap + sh.dividends_paid - sh.capital_raised - start_capital
    return r


# ---------------------------------------------------------------------------
# Levers: dividends and share issues (applied at the start of a step)
# ---------------------------------------------------------------------------


def max_dividend(ins: Insurer) -> float:
    """Largest dividend that leaves free assets >= 0 and SCR cover >= 1.5 (0 when ruined or under supervision)."""
    if ins.status != "active":
        return 0.0
    by_cover = ins.assets - ins.reserves - DIVIDEND_MIN_COVER * ins.scr
    return max(0.0, min(ins.free_assets, by_cover))


def issue_price(ins: Insurer) -> float:
    return (1.0 - ISSUE_DISCOUNT) * ins.shareholding.price


def apply_shareholder_levers(ins: Insurer, dividend: float, issue: float, k: int, spy: int) -> tuple[float, float, float]:
    """Pay a dividend and/or issue shares now. Returns (dividend paid, gross raised, new shares).
    Raises ValueError when a lever is refused (nothing changes then)."""
    sh = ins.shareholding
    new_shares = 0.0
    if dividend > 0:
        if k % spy != 0 or len(sh.ev_history) < 2:
            raise ValueError("dividends are declared in the first step of a year, after the year-end results")
        cap = max_dividend(ins)
        if dividend > cap + 1e-6:
            raise ValueError(f"{ins.name}: the largest dividend allowed is R{cap:,.0f} "
                             f"(free assets must stay >= 0 and SCR cover >= {DIVIDEND_MIN_COVER})")
    if issue > 0:
        if ins.status == "ruined" or sh.price <= 0:
            raise ValueError(f"{ins.name}: no one will buy shares in a ruined insurer")
        new_shares = issue / issue_price(ins)
    ins.assets += issue * (1.0 - ISSUE_COSTS) - dividend
    sh.shares += new_shares
    sh.dividends_paid += dividend
    sh.capital_raised += issue
    sh.flow_history = (sh.flow_history + [(dividend, issue)])[-spy:]
    return dividend, issue, new_shares


def board_fires(ins: Insurer) -> bool:
    """At a year end: under supervision and the price below half its high over the last 2 years."""
    sh = ins.shareholding
    if ins.kind != "human" or ins.status != "supervision" or not sh.price_history:
        return False
    return sh.price < BOARD_DROP * max(sh.price_history)


def outstanding_years(term_steps: np.ndarray, elapsed: np.ndarray, sum_insured: np.ndarray, spy: int) -> int:
    """Sum-insured-weighted mean outstanding term of a book, in whole years rounded up (0 for no book)."""
    if len(sum_insured) == 0 or sum_insured.sum() <= 0:
        return 0
    left = (term_steps - elapsed) / spy
    return int(math.ceil(float((left * sum_insured).sum() / sum_insured.sum()) - 1e-9))
