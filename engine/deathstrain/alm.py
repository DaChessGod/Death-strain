"""Economic scenarios (R5) and the asset-liability matching study (P11), research stage 7.

Assets here are cash-like: they earn the market yield and have no duration, while the reserves are long-dated promises. If rates fall, the
economic value of those promises rises and the assets do not: a duration gap. The scenario report runs five named shocks through your own
book to show what each does to your own funds and cover. The ALM study then offers a matched asset strategy: assets that track the reserve
duration, which hedges most of that gap and lowers a small interest-rate SCR term, at the price of a lower yield.

Claude-assisted (14 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from deathstrain.capital import scr_total
from deathstrain.findings import finding
from deathstrain.state import assumption


@dataclass(frozen=True)
class AlmAssumptions:
    shock: float = assumption(0.015, "A-ALM-SHOCK", "Interest-rate shock (parallel, a fall) behind the interest-rate SCR term, as a share of the duration gap")
    giveup: float = assumption(0.004, "A-ALM-GIVEUP", "Yield a matched strategy gives up a year (longer assets earn a lower running yield than cash in this model)")
    hedge: float = assumption(0.90, "A-ALM-HEDGE", "Share of the reserve duration the matched strategy hedges")
    max_duration: float = assumption(20.0, "A-ALM-DURCAP", "Cap on the measured reserve duration (years): a reserve that is small against the cash flows behind it (a young term book) has a very large relative duration, which would overstate the interest risk")
    default_duration: float = assumption(6.0, "A-ALM-DUR0", "Reserve duration (years) used before the first year end measures it")


AA = AlmAssumptions()
# name, change in rates, change in inflation (both a year ahead, in percentage points as fractions)
SCENARIOS = (
    ("Rates fall 3 points", -0.03, 0.0),
    ("Rates rise 3 points", 0.03, 0.0),
    ("Inflation spike", 0.02, 0.05),
    ("Stagflation", -0.01, 0.06),
    ("Recession and deflation", -0.04, -0.02),
)


def reserve_duration(value, interest: float) -> float:
    """Effective duration of the reserves: -(dV/di) / V, from revaluing at the reserving rate plus and minus half a point.
    `value(i)` is the book's total reserve at reserving interest i (sim.py supplies it)."""
    d = 0.005
    mid = value(interest)
    if mid <= 0:
        return 0.0
    return float(min(max((value(max(interest - d, 0.0)) - value(interest + d)) / (2.0 * d * mid), 0.0), AA.max_duration))


def duration(ins) -> float:
    return ins.res_duration if ins.res_duration > 0 else AA.default_duration


def interest_scr(ins, reserves: float | None = None) -> float:
    """The interest-rate SCR term: the loss from a fall in rates on the unhedged part of the reserve duration."""
    unhedged = 1.0 if ins.asset_strategy == "cash" else 1.0 - AA.hedge
    return AA.shock * duration(ins) * max(ins.reserves if reserves is None else reserves, 0.0) * unhedged


def combine_scr(mortality_scr: float, ins, reserves: float | None = None) -> float:
    """Mortality and interest-rate risks add in quadrature (no correlation)."""
    return math.hypot(mortality_scr, interest_scr(ins, reserves))


def _fmt(x: float) -> str:
    s = "−" if x < 0 else ""
    x = abs(x)
    return f"{s}R{x / 1e6:,.1f}m" if x >= 1e6 else f"{s}R{x / 1e3:,.0f}k"


def scenario_effect(ins, dr: float, dpi: float, annual_expenses: float, strategy: str | None = None) -> dict:
    """One year-ahead effect of a shock on own funds: the economic reserve rises when rates fall (by duration x change), assets that are not matched
    do not move, income follows the rate, and costs follow inflation."""
    strategy = strategy or ins.asset_strategy
    res, assets = max(ins.reserves, 0.0), max(ins.assets, 0.0)
    gap = duration(ins) * res
    hedge = AA.hedge if strategy == "matched" else 0.0
    d_res = -gap * dr
    d_assets = -gap * hedge * dr
    d_income = dr * assets
    d_cost = dpi * annual_expenses
    total = d_assets - d_res + d_income - d_cost
    return {"reserve": d_res, "assets": d_assets, "income": d_income, "cost": d_cost, "total": total,
            "cover_after": (ins.assets - ins.reserves + total) / ins.scr if ins.scr > 0 else float("inf")}


def scenario_report(state, ins, k: int) -> dict:
    """R5: five named shocks run through your own book."""
    annual_exp = ins.annual_cost
    rows, worst = [], None
    for name, dr, dpi in SCENARIOS:
        e = scenario_effect(ins, dr, dpi, annual_exp)
        rows.append([name, f"{dr:+.0%} / {dpi:+.0%}", _fmt(e["reserve"]), _fmt(e["assets"]), _fmt(e["income"] - e["cost"]), _fmt(e["total"]), f"{e['cover_after']:.2f}"])
        if worst is None or e["total"] < worst[1]["total"]:
            worst = (name, e)
    gap = duration(ins) * max(ins.reserves, 0.0)
    means = (f"Your reserves are about {duration(ins):.1f} years long (duration), so a one-point fall in rates raises their economic value by about {_fmt(gap * 0.01)} while "
             f"{'your cash-like assets do not move' if ins.asset_strategy == 'cash' else 'your matched assets move with them'}. The worst of the five is {worst[0]}: it moves your own funds by {_fmt(worst[1]['total'])} "
             f"and your cover ratio to {worst[1]['cover_after']:.2f}. "
             + ("A rate fall is the danger for a long book on cash: an asset-liability matching study can hedge most of it, at a lower yield. " if ins.asset_strategy == "cash" else
                "You already hold a matched strategy, which is why the rate scenarios are small. ")
             + "Where the inflation scenarios hurt most, your premiums are fixed while costs rise: consider reviewable premiums.")
    use = ({"label": "Queue an asset-liability matching study", "decision": "projects", "prefill": {"project": "alm_study"}} if ins.asset_strategy == "cash" else None)
    return {"finding": finding("economic_scenarios", "Economic scenarios on your book", k,
                               ["Scenario", "Rates / inflation", "Reserve value", "Assets", "Income less costs", "Own funds", "Cover after"], rows, means, use,
                               ["Economic reserve = the reserve revalued at the reserving rate moved by the shock, so its change is -duration x reserve x change in rates. Cash-like assets keep their value and earn the new rate; matched assets move with the reserve.",
                                "A year-ahead, first-order view: it does not re-run mortality or new business. Inflation raises costs by the change times a year of expenses; your premiums and benefits are fixed.",
                                "Cover after = (assets - reserves + own funds change) / SCR, the same cover ratio as on the Results page."]), "worst": worst[0]}


def alm_study(state, ins, k: int) -> dict:
    """P11: what a matched asset strategy would do to the interest-rate SCR, the yield and a rate fall."""
    now_strategy = ins.asset_strategy
    parts = ins.scr_parts
    held = parts.get("endow_reserves", ins.reserves)  # the SCR charges interest risk on endowment reserves only
    life = parts.get("scr", max(ins.scr, 0.0))
    gap = duration(ins) * max(ins.reserves, 0.0)

    def scr_for(strategy: str) -> float:
        unhedged = 1.0 if strategy == "cash" else 1.0 - AA.hedge
        return AA.shock * duration(ins) * max(held, 0.0) * unhedged

    annual_exp = ins.annual_cost
    rows = []
    cost = AA.giveup * max(ins.assets, 0.0)
    for strat in ("cash", "matched"):
        e = scenario_effect(ins, -0.03, 0.0, annual_exp, strat)
        rows.append([strat, _fmt(scr_for(strat)), _fmt(scr_total(life, {**parts, "interest": scr_for(strat)})), "0" if strat == "cash" else f"−{AA.giveup:.1%} a year ({_fmt(cost)})", _fmt(e["total"])])
    saved = scr_for("cash") - scr_for("matched")
    means = (f"Your reserves have a duration of {duration(ins):.1f} years on {_fmt(ins.reserves)}. On cash assets the interest-rate part of the SCR is {_fmt(scr_for('cash'))}; matched, it is {_fmt(scr_for('matched'))}, "
             f"which saves {_fmt(saved)} of interest-rate capital before it is combined with the other risks (they add in quadrature, so the total falls by less). Only endowment reserves carry this charge. "
             f"The price is about {_fmt(cost)} a year of yield. A 3-point rate fall costs you {_fmt(scenario_effect(ins, -0.03, 0.0, 0.0, 'cash')['total'])} on cash and {_fmt(scenario_effect(ins, -0.03, 0.0, 0.0, 'matched')['total'])} matched. "
             + ("Switch to matched if you want that protection and the capital." if now_strategy == "cash" else "You are already matched."))
    use = {"label": "Switch to a matched asset strategy", "decision": "asset_strategy", "prefill": {"asset_strategy": "matched"}} if now_strategy == "cash" else None
    return {"finding": finding("alm_study", "Asset-liability matching study", k, ["Strategy", "Interest-rate SCR", "Total SCR", "Yield given up", "Effect of a 3-point fall"], rows, means, use,
                               ["Matched means assets whose duration tracks the reserves'. It hedges a share of the gap (A-ALM-HEDGE) and gives up some yield (A-ALM-GIVEUP).",
                                "The interest-rate SCR is the loss from a parallel fall of A-ALM-SHOCK on the unhedged duration of the endowment reserves. It adds to the other risks in quadrature, and the minimum SCR still applies."],
                               stale_after=8), "gap": gap, "scr_saved": saved}
