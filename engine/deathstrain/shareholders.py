"""shareholders.py: embedded value, share price, dividends, share issues, the board.

Claude-assisted (13 Dec 2026): written in the "Build share price and market cap" thread to Devon's
goal of "biggest market cap" (docs/checklist.md, Shareholders and capital). Logged in docs/AUTHORSHIP.md.

Every number is deterministic (no market noise), so a price can be checked by hand.

Embedded value (EV), per insurer at the end of each step
  net worth  NW = assets - reserves held - mortgage - sub loan
  best estimate: the insurer's pricing table with the multiplier the market can see,
      m_BE = suggested_m = Z (deaths / expected at multiplier 1) + (1 - Z) opening multiplier   (public experience only; the true mortality stays hidden)
  V_BE = gross premium value of the in-force book on that basis, not zeroised, on lapses and real costs:
      w = level yearly lapse rate (each policy's industry rate over its next 8 policy years; 0 for endowments)
      i* = (1 + RDR) / (1 - w) - 1 for premiums, claims and broker renewal commission
      j  = (1 + i*) / (1 + f) - 1 for expenses, which grow with inflation f = a + b theta
      V_BE = V(i*, no expenses) + e_BE V(j, sum insured 0, premium 0, expense 1 a year); i*, j to the nearest 0.5%, the multiplier to the nearest 0.02
      e_BE = (renewal + claim + half of (overhead - research - interest)) / max(policy-years, 8,000 a year),
             over the last year of the ledger. The expenses a player types do not enter.
  PVFP before costs = (1 - t)(V_held - V_BE)
      (if reserves earned the RDR, the profits released from V_held have PV exactly V_held - V_BE)
  reserves earn i (the asset yield), not the RDR, which costs
      cost of reserves = (1 - t)(RDR - i) V_held a
  the SCR is shareholders' money locked up, earning i after tax, which costs
      cost of capital  = (RDR - i (1 - t)) SCR a
  a = sum_{s=1..n} (1 - (s - 1)/n) v^s at i* (the book's average w): both run off in a straight line over n years, the
      sum-insured-weighted mean outstanding term of the book (rounded up)
  VIF = PVFP before costs - cost of reserves - cost of capital;  EV = NW + VIF

Share price (Devon, 13 Dec 2026: spare capital at face value; only the business gets a multiple)
  spare capital  SC = max(0, NW - 1.5 SCR)  (capital above the target cover could be paid out, so it is worth 1:1)
  business EV    BEV = EV - SC             (required capital + VIF)
  histories start on the day the insurer opens: EV = SC = the starting capital
  EV earnings over the last year = EV_now + dividends - capital raised - EV_year_ago   (last steps_per_year steps)
  RoEV  = EV earnings / EV_year_ago                                   (reported; whole company)
  business RoEV = (EV earnings - SC_year_ago ((1 + i (1 - t))^(n / spy) - 1)) / BEV_year_ago
      i.e. take out what the spare capital earned at the asset yield after tax; in the first year, over the
      n steps there are, annualised: (1 + return)^(steps_per_year / n) - 1; undefined when BEV_year_ago <= 0
  payout = dividends / EV earnings, 0..1;  g = clip(business RoEV (1 - payout), 0, 6%)
  raw = (business RoEV - g) / (CoE - g), clipped to -1..3   (the Gordon justified price-to-book, CoE = 12%)
  target = clip(1 + 0.25 (raw - 1), 0.7, 1.4); 1 in the first year and when the return is undefined
  P/EV moves a quarter of the way from where it was (1 at the start) to the target each step
  solvency factor: 1 at SCR cover >= 1.5, 0.8 + 0.4 (cover - 1) from 1 to 1.5, 0.5 under supervision, 0 ruined
  fair value = SC + (BEV x P/EV if BEV > 0 else BEV), floored at 0, x solvency factor
  fair price = fair value / shares;  price moves halfway to it each step (0 when ruined)

  Teaching points: with RoEV < CoE, paying out raises P/EV; with RoEV > CoE, keeping profit raises it.
  A dividend paid from spare capital leaves value created unchanged (cash moves from the company to the holder).

Grounding (realism, Devon 13 Dec 2026: "all recs, as long as they are grounded in realism")
  EV = net worth + VIF - cost of capital is the shape of the EEV / traditional embedded value that JSE life
  insurers (Sanlam, Old Mutual, Momentum) publish; their RDRs sit a few points above the bond yield, here the
  game's 8.5% asset yield + 3.5% = 12% (the profit test's RDR). Real SA RDRs are higher because SA bond yields are.
  P/EV 0.7..1.4 and slow: inside the range listed SA life insurers have traded in (conglomerates near 0.6-0.8, growth
  names above 1). One year's return says little, so the multiple does not jump on it.
  Spare capital at face: how analysts split "free surplus" from "required capital + VIF" in an EV sum of parts.
  Rights issues: JSE rights offers are usually priced at a 10%+ discount; underwriting and advice cost about 2-3%
  of the amount raised (e.g. R80m of fees on Pick n Pay's R4bn in 2024).
  Dividends need solvency after payment: the Prudential Authority expects a cover above the insurer's own
  target (1.5 here) before paying out. Price smoothing stands in for the market digesting results over time.

Dividends: paid in the first step of a year (after the year-end results), only if afterwards free assets
>= 0 and SCR cover >= 1.5. Share issues: any step, at 90% of the price, with 3% costs.
The board fires a human player at a year end under supervision with the price below half its 2-year high.
"""

from __future__ import annotations

import math

import numpy as np

from deathstrain import budget
from deathstrain.capital import TAX_RATE
from deathstrain.game_state import Insurer, ShareReport

COST_OF_EQUITY = 0.12  # = the profit test's default RDR
GROWTH_CAP = 0.06
PEV_FLOOR, PEV_CAP = 0.7, 1.4  # A-SH-PEVBAND
PEV_DAMP = 0.25  # A-SH-PEVDAMP: share of the Gordon multiple's distance from 1 that investors believe
PEV_SPEED = 0.25  # A-SH-PEVSPEED: share of the gap to the target multiple closed each step
RAW_PEV_MIN, RAW_PEV_MAX = -1.0, 3.0  # the Gordon multiple is clipped to this before damping (near RoEV = g it explodes)
EXPENSE_BOOK = 8_000.0  # A-SH-EXPBOOK: policies a start-up's fixed costs are spread over at least
OVERHEAD_TO_BOOK = 0.5  # A-SH-OHSHARE: share of overhead that serves the policies in force (the rest is growth)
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
                   asset_yield: float, rdr: float = COST_OF_EQUITY, tax: float = TAX_RATE, lapse: float = 0.0, savings: float = 0.0) -> ShareReport:
    """EV and its parts (module docstring). Returns a ShareReport with the EV fields filled in."""
    a = runoff_annuity(runoff_years, lapse_loaded_rate(rdr, lapse))
    r = ShareReport(net_worth=net_worth, v_held=v_held, v_best=v_best, runoff_years=runoff_years, runoff_annuity=a)
    r.vif_before_costs = (1 - tax) * (v_held - v_best)
    r.cost_of_reserves = (1 - tax) * (rdr - asset_yield) * (v_held - savings) * a
    r.cost_of_capital = (rdr - asset_yield * (1 - tax)) * scr * a
    r.vif = r.vif_before_costs - r.cost_of_reserves - r.cost_of_capital
    r.ev = net_worth + r.vif
    return r


def net_worth(ins: Insurer) -> float:
    ops = ins.operations
    return ins.assets - ins.reserves - ops.mortgage - ops.sub_loan


def justified_p_ev(roev: float, payout: float, coe: float = COST_OF_EQUITY) -> tuple[float, float]:
    """(target P/EV, g). The Gordon multiple (RoEV - g) / (CoE - g), g = clip(RoEV (1 - payout), 0, 6%), of which
    investors believe only a quarter of the distance from 1. 1 (book value) when the return is undefined."""
    if not math.isfinite(roev):
        return 1.0, 0.0
    g = min(GROWTH_CAP, max(0.0, roev * (1.0 - payout)))
    raw = min(RAW_PEV_MAX, max(RAW_PEV_MIN, (roev - g) / (coe - g)))
    return min(PEV_CAP, max(PEV_FLOOR, 1.0 + PEV_DAMP * (raw - 1.0))), g


def lapse_loaded_rate(rdr: float, w: float) -> float:
    """The discount rate that stands in for a level yearly lapse rate w when nothing is paid on a lapse:
    v^t (1 - w)^t = (1 + i*)^-t."""
    return (1.0 + rdr) / (1.0 - w) - 1.0


def maintenance_cost(rows: list, dt: float) -> float:
    """Rand per policy a year the market expects the book to cost, from the last year of the expense ledger:
    renewal and claim costs plus OVERHEAD_TO_BOOK of overhead (without research and interest), over at least
    EXPENSE_BOOK policies, so a young company is valued on the unit cost it is heading for."""
    if not rows:
        return 0.0
    years = len(rows) * dt
    s = lambda key: sum(r.get(key, 0.0) for r in rows)  # noqa: E731
    pool = s("renewal") + s("claim") + OVERHEAD_TO_BOOK * (s("overhead") - s("research") - s("interest"))
    return pool / max(s("policy_years"), EXPENSE_BOOK * years)


def solvency_factor(status: str, cover: float) -> float:
    if status == "ruined":
        return 0.0
    if status == "supervision":
        return SUPERVISION_FACTOR
    if cover >= TARGET_COVER:
        return 1.0
    return max(SUPERVISION_FACTOR, 0.8 + 0.4 * (cover - 1.0))


def _annualise(ret: float, n: int, spy: int) -> float:
    if n >= spy:
        return ret
    return (1.0 + ret) ** (spy / n) - 1.0 if ret > -1 else -1.0


def year_returns(ev_history: list[float], flows: list[tuple[float, float]], spy: int,
                 spare_history: list[float] | None = None, spare_yield: float = 0.0) -> tuple[float, float, float]:
    """(RoEV, business RoEV, payout) over the last spy steps, or over the n < spy steps there are, annualised.
    flows[-n:] are the steps' (dividend, raised); spare_history the spare capital at the same ends of steps as
    ev_history (all 0 when not given); spare_yield the after-tax yield a year it earns. nan when undefined."""
    nan = float("nan")
    n = min(spy, len(ev_history) - 1, len(flows))
    if n < 1:
        return nan, nan, 0.0
    start, end = ev_history[-n - 1], ev_history[-1]
    sc0 = spare_history[-n - 1] if spare_history and len(spare_history) >= n + 1 else 0.0
    div = sum(d for d, _ in flows[-n:])
    raised = sum(c for _, c in flows[-n:])
    earnings = end + div - raised - start
    payout = min(1.0, div / earnings) if earnings > 0 else (1.0 if div > 0 else 0.0)
    roev = _annualise(earnings / start, n, spy) if start > 0 else nan
    bev0 = start - sc0
    op = earnings - sc0 * ((1.0 + spare_yield) ** (n / spy) - 1.0)
    business = _annualise(op / bev0, n, spy) if bev0 > 0 else nan
    return roev, business, payout


def update_price(ins: Insurer, r: ShareReport, spy: int, start_capital: float, asset_yield: float = 0.0,
                 tax: float = TAX_RATE) -> ShareReport:
    """Record this step's EV, set the new price and fill in the price fields of r (EV fields already set)."""
    sh = ins.shareholding
    r.required_capital = TARGET_COVER * ins.scr
    r.spare_capital = max(0.0, r.net_worth - r.required_capital)
    r.business_ev = r.ev - r.spare_capital
    sh.ev_history = (sh.ev_history + [r.ev])[-(spy + 1):]
    sh.spare_history = (sh.spare_history + [r.spare_capital])[-(spy + 1):]
    r.roev, r.business_roev, r.payout = year_returns(sh.ev_history, sh.flow_history, spy, sh.spare_history,
                                                     asset_yield * (1 - tax))
    target, r.growth = justified_p_ev(r.business_roev, r.payout)
    if len(sh.price_history) < spy:  # the first year: one price is recorded each step
        target = 1.0  # no track record yet
    target *= budget.price_multiple_factor(sh.confidence)  # through the same smoothing, so a change of mood never jumps
    sh.p_ev += PEV_SPEED * (target - sh.p_ev)
    r.p_ev = sh.p_ev
    r.solvency_factor = solvency_factor(ins.status, ins.cover_ratio)
    business_value = r.business_ev * r.p_ev if r.business_ev > 0 else r.business_ev
    r.fair_value = max(0.0, r.spare_capital + business_value) * r.solvency_factor
    r.fair_price = r.fair_value / sh.shares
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
    return (1.0 - ISSUE_DISCOUNT - budget.issue_discount_change(ins.shareholding.confidence)) * ins.shareholding.price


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
