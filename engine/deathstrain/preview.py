"""preview.py: what a set of draft decisions would do, before the quarter is run (Decisions screen impact preview).

Claude-written (13 Dec 2026), GUI overhaul thread (docs/ui-plan.md, stage 4). Everything here is an engine
calculation on a COPY of the insurer; nothing in the game changes. Each figure is "expected" and states its assumption:

* rates and profit test: the new price list and assumptions run through the same profit test the Profit screen uses,
  for one model point (male, 40, 20-year term, R500,000). Level 0 insurers only get undiscounted totals.
* new-business share: the market's own choice model (market.choice_probabilities) on a fixed sample of uninsured
  adults, rivals keeping their current rates, every live insurer on every shopper's menu (channel reach and
  underwriting capacity ignored). Compares the player's share of sales at current and proposed rates.
* cover after the change: the real SCR cover and free assets after one-off costs and loan proceeds, before the quarter trades.
"""
from __future__ import annotations

import copy

import numpy as np

from deathstrain.game_state import Decisions
from deathstrain.market import choice_probabilities, risk_index
from deathstrain.products import PRODUCTS
from deathstrain.shareholders import apply_shareholder_levers
from deathstrain.profit_test import ModelPoint, run_profit_test, setup_from_insurer
from deathstrain.sim import _finish_project, apply_decisions, reference_rates
from deathstrain.valuation import age_index, term_index

POINT = {"sex": 0, "age": 40, "term": 20, "sum_insured": 500_000.0}
SAMPLE = 4000
SAMPLE_AGES = (25, 35, 45, 55)
_risk: dict = {}


def _profit_point(state, ins, code: str) -> dict:
    line = ins.products[code]
    rate = float(line.price_list[POINT["sex"], POINT["age"] - 18, (10, 15, 20).index(POINT["term"])])
    if rate != rate:
        return {"available": False}
    mp = ModelPoint(PRODUCTS[code], POINT["sex"], POINT["age"], POINT["term"], POINT["sum_insured"], rate * POINT["sum_insured"] / 1000.0)
    a = setup_from_insurer(state.world, ins, code).assumptions(POINT["sex"], POINT["age"], POINT["term"])
    res = run_profit_test(mp, a, line.criterion, line.model_level)
    out = {"available": True, "level": line.model_level, "premium": mp.premium, "rate": rate,
           "profit_after_tax": res.summary.profit_after_tax, "claims_ratio": res.summary.claims_ratio}
    if res.metrics is not None:
        out.update(npv=res.metrics.npv, irr=res.metrics.irr, margin=res.metrics.margin, g_star=res.g_star)
    return out


def _sample(state):
    """Fixed sample of uninsured adults: sex, age index, risk. Cached per step."""
    key = (state.seed, state.step)
    if key not in _risk:
        people, pol, t = state.people, state.policies, state.t
        n = len(people)
        age = people.age(t)
        ok = np.flatnonzero(people.alive & (pol.count_by_person(n) == 0) & (age >= 18) & (np.floor(age) <= state.world.sim.max_buy_age))
        rng = np.random.default_rng(12345 + state.step)
        who = rng.choice(ok, size=min(SAMPLE, ok.size), replace=False) if ok.size else ok
        risk = risk_index(state, t)[who]
        _risk.clear()
        _risk[key] = (people.sex[who].astype(int), age_index(age[who]), risk)
    return _risk[key]


def _share(state, name: str, player_prices: np.ndarray | None, code: str = "level_term") -> float | None:
    sex, ai, risk = _sample(state)
    if not sex.size:
        return None
    ti = np.full(sex.size, 2)  # 20-year term, the reference product
    cols, mine = [], None
    for n, ins in state.insurers.items():
        line = ins.products.get(code)
        pl = player_prices if (n == name and player_prices is not None) else (
            line.price_list if (line is not None and line.status == "live" and ins.status != "ruined") else None)
        if pl is None:
            continue
        if n == name:
            mine = len(cols)
        cols.append(pl[sex, ai, ti])
    if mine is None:
        return None
    ref = reference_rates(state.world, state.config.dt)[sex, ai, ti]
    probs = choice_probabilities(np.stack(cols, axis=1), ref, risk, state.world.market)
    tot = probs.sum()
    return float(probs[:, mine].sum() / tot) if tot > 0 else None


def _cover(ins) -> dict:
    return {"cover_ratio": None if ins.scr <= 0 else float(ins.cover_ratio), "free_assets": float(ins.free_assets)}


def preview(state, name: str, d: Decisions, code: str = "level_term") -> dict:
    ins0 = state.insurers[name]
    k, oa, dt = state.step, state.world.ops, state.config.dt
    ins = copy.deepcopy(ins0)
    setup = ins0.decisions is None
    try:
        one_offs = apply_decisions(state, ins, d, k)
        if d.dividend or d.issue_shares:
            apply_shareholder_levers(ins, d.dividend, d.issue_shares, k, state.config.steps_per_year)
    except ValueError as e:
        return {"refused": str(e)}
    if not setup:  # price and basis changes are projects: show the result they will have when done
        queued = {c: pd for c, pd in d.products.items()
                  if any(getattr(pd, a) is not None for a in ("price_list", "assumptions", "criterion", "lapses_in_pricing"))}
        if queued or d.pricing_basis is not None:
            _finish_project(state, ins, {"what": "reprice", "products": queued, "basis": d.pricing_basis})
        if d.reserving_basis is not None:
            ins.reserving_basis = d.reserving_basis
    ins.assets -= one_offs
    running = 0.0
    if d.marketing_budget is not None:
        running += d.marketing_budget - ins0.marketing_budget
    for role, n in d.hire.items():
        running += n * oa.salary(role) * dt
    out = {"refused": None, "setup": setup, "takes_effect": "now" if setup else "when the pricing project finishes",
           "one_offs": float(one_offs), "extra_running_cost": float(running), "notes": []}
    if code in ins0.products and ins0.products[code].status == "live":
        p0, p1 = ins0.products[code].price_list, ins.products[code].price_list
        ages = [a - 18 for a in SAMPLE_AGES]
        out["rates"] = {"ages": SAMPLE_AGES, "before": [float(p0[0, a, 2]) for a in ages], "after": [float(p1[0, a, 2]) for a in ages]}
        out["profit_point"] = {"point": POINT, "before": _profit_point(state, ins0, code), "after": _profit_point(state, ins, code)}
        out["share"] = {"before": _share(state, name, None, code), "after": _share(state, name, p1, code),
                        "assumption": "rivals keep their current rates; share of new sales among uninsured shoppers"}
        out["notes"].append("In-force premiums are fixed when a policy is written, so a price change only affects new business.")
    out["cover"] = {"before": _cover(ins0), "after": _cover(ins)}
    return out
