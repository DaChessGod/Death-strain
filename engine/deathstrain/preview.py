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

from deathstrain import rates
from deathstrain.launches import FIRST_PRODUCTS
from deathstrain.game_state import CHANNELS, Decisions
from deathstrain.market import choice_probabilities, risk_index
from deathstrain.products import PRODUCTS
from deathstrain.shareholders import apply_shareholder_levers
from deathstrain.profit_test import ModelPoint, run_profit_test, setup_from_insurer
from deathstrain.operations import crowding, extra_products, marketing_factor_by_age, next_adstock
from deathstrain.sim import open_with, _finish_project, apply_decisions, reference_rates, savings_reference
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
            line.price_list if (line is not None and line.status == "live" and ins.status not in ("ruined", "run_off")) else None)
        if pl is None:
            continue
        if n == name:
            mine = len(cols)
        cols.append(pl[sex, ai, ti])
    if mine is None:
        return None
    savings = code == "endowment"
    ref = (savings_reference(state, state.step) if savings else reference_rates(state.world, state.config.dt, code))[sex, ai, ti]
    probs = choice_probabilities(np.stack(cols, axis=1), ref, risk, state.world.market, savings=np.full(sex.size, savings) if savings else None)
    tot = probs.sum()
    return float(probs[:, mine].sum() / tot) if tot > 0 else None


def _cover(ins) -> dict:
    return {"cover_ratio": None if ins.scr <= 0 else float(ins.cover_ratio), "free_assets": float(ins.free_assets)}


def preview(state, name: str, d: Decisions, code: str = "level_term") -> dict:
    ins0 = state.insurers[name]
    k, oa, dt = state.step, state.world.ops, state.config.dt
    ins = copy.deepcopy(ins0)
    setup = ins0.decisions is None
    if d.review:  # a premium review rewrites premiums in the policy table: give it a copy, never the game's
        state = copy.copy(state)
        state.policies = copy.copy(state.policies)
        state.policies.premium = state.policies.premium.copy()
    if setup and d.first_product in FIRST_PRODUCTS:  # compare with that product as it would open
        ins0 = copy.copy(ins0)
        open_with(state, ins0, d.first_product)
        ins = copy.deepcopy(ins0)
    try:
        one_offs = apply_decisions(state, ins, d, k)
        if d.dividend or d.issue_shares:
            apply_shareholder_levers(ins, d.dividend, d.issue_shares, k, state.config.steps_per_year)
    except ValueError as e:
        return {"refused": str(e)}
    if not setup:  # price and basis changes are projects: show the result they will have when done
        queued = {c: pd for c, pd in d.products.items()
                  if any(getattr(pd, a) is not None for a in ("price_list", "assumptions", "criterion", "lapses_in_pricing", "lapse_w"))}
        if queued or d.pricing_basis is not None:
            _finish_project(state, ins, {"what": "reprice", "products": queued, "basis": d.pricing_basis})
        if d.reserving_basis is not None:
            ins.reserving_basis = d.reserving_basis
    ins.assets -= one_offs
    index = rates.price_index(state, k)
    base = copy.copy(ins0)  # both sides of the comparison use the adstock this quarter's budget will give
    base.adstock, ins.adstock = next_adstock(ins0, k, dt, oa, index), next_adstock(ins, k, dt, oa, index)
    running = 0.0
    if d.marketing_budget is not None:
        running += d.marketing_budget - ins0.marketing_budget
    if d.start_sales:  # every product on sale beyond the first has a yearly upkeep
        running += oa.product_upkeep * (extra_products(ins) - extra_products(ins0)) * dt * index
    for role, n in d.hire.items():
        running += n * oa.salary(role, ins0.operations.pay[role]) * dt
    out = {"refused": None, "setup": setup, "takes_effect": "now" if setup else "when the pricing project finishes",
           "one_offs": float(one_offs), "extra_running_cost": float(running), "notes": []}
    if code in ins0.products and ins0.products[code].status == "live":
        p0, p1 = ins0.products[code].price_list, ins.products[code].price_list
        ages = [a - 18 for a in SAMPLE_AGES]
        out["rates"] = {"ages": SAMPLE_AGES, "before": [float(p0[0, a, 2]) for a in ages], "after": [float(p1[0, a, 2]) for a in ages]}
        out["profit_point"] = {"point": POINT, "before": _profit_point(state, ins0, code), "after": _profit_point(state, ins, code)}
        out["share"] = {"before": _share(state, name, p0, code), "after": _share(state, name, p1, code),
                        "assumption": "rivals keep their current rates; share of new sales among uninsured shoppers"}
        out["notes"].append("In-force premiums are fixed when a policy is written, so a price change only affects new business.")
    out["cover"] = {"before": _cover(ins0), "after": _cover(ins)}
    sh = out.get("share") or {}
    ratio = sh["after"] / sh["before"] if sh.get("before") and sh.get("after") is not None else 1.0
    out["inflow"] = _inflow(state, base, ins, ratio)
    return out


def _inflow(state, ins0, ins, share_ratio: float) -> dict:
    """Expected cash in for the coming quarter: premiums on the book you hold (known), premiums on new business
    (last quarter's sales scaled by your share of sales and your direct reach), and investment income on your assets.
    Before lapses, claims and costs: this is money in, not profit."""
    pol, dt, k = state.policies, state.config.dt, state.step
    book = pol.in_force & (pol.insurer == ins0.id) & (pol.entry_q < k)
    book_prem = float(pol.premium[book].astype(float).sum()) * dt
    last = (pol.insurer == ins0.id) & (pol.entry_q == k - 1)
    direct = last & (pol.channel == CHANNELS["direct"])
    nb_direct = float(pol.premium[direct].astype(float).sum()) * dt
    nb_broker = float(pol.premium[last & ~direct].astype(float).sum()) * dt
    oa = state.world.ops

    from deathstrain.game_state import AGE_BANDS
    ages = np.asarray([(lo + hi) / 2 for lo, hi in AGE_BANDS])
    wts = np.asarray([float(pol.premium[direct & (pol.entry_age >= lo) & (pol.entry_age < hi)].astype(float).sum()) for lo, hi in AGE_BANDS])
    wts = wts / wts.sum() if wts.sum() > 0 else np.full(len(AGE_BANDS), 1.0 / len(AGE_BANDS))

    open_ins = [i for i in state.insurers.values() if i.status == "active"]

    def reach(i):  # the aim by age band, averaged over where last quarter's direct sales came from
        return float((marketing_factor_by_age(i, ages, dt, oa, crowding(i, open_ins, oa)) * wts).sum()) * (1.0 + oa.brand_lift_direct * i.awareness)

    r0 = reach(ins0)
    direct_ratio = reach(ins) / r0 if r0 > 0 else 1.0
    nb_before = nb_direct + nb_broker
    nb_after = (nb_direct * direct_ratio * bool(ins.channels_on.get("direct")) + nb_broker * bool(ins.channels_on.get("broker"))) * share_ratio
    y = (1.0 + rates.asset_yield(state, k)) ** dt - 1.0

    def parts(i, nb):
        return {"book": book_prem, "new_business": nb, "investment": max(0.0, float(i.assets)) * y}
    before, after = parts(ins0, nb_before), parts(ins, nb_after)
    for d in (before, after):
        d["total"] = d["book"] + d["new_business"] + d["investment"]
    return {"before": before, "after": after,
            "assumption": "Book premiums are certain (before lapses); new business is last quarter's sales scaled by your share of sales and direct reach, if rivals keep their prices; investment is on assets today at the current asset yield. Money in, not profit."}


def new_business_value(state, name: str, code: str = "level_term") -> dict:
    """Value of new business: the profit test over every policy the insurer actually sold in the last played quarter,
    on its current assumptions. Policies are grouped by (sex, age, term, sum insured) and weighted by count.
    Level 0 insurers only see undiscounted totals; level 1 and 2 also see NPV, IRR and margin (products.md §5)."""
    from deathstrain.profit_test import irr as _irr, metrics as _metrics, project, level0_summary

    ins, pol, spy = state.insurers[name], state.policies, state.config.steps_per_year
    line = ins.products.get(code)
    k = state.step - 1
    if line is None or k < state.start_step:
        return {"n": 0, "level": None}
    pi = list(ins.products).index(code)
    new = (pol.insurer == ins.id) & (pol.entry_q == k) & (pol.product == pi)
    n = int(new.sum())
    if n == 0:
        return {"n": 0, "level": line.model_level}
    sex, age = pol.sex[new].astype(int), np.floor(pol.entry_age[new]).astype(int)
    term, S = (pol.term_q[new] // spy).astype(int), pol.sum_insured[new].astype(float)
    prem = pol.premium[new].astype(float)
    cells: dict = {}
    for s_, a_, t_, sa_, pr_ in zip(sex, age, term, S, prem):
        c = cells.setdefault((int(s_), int(a_), int(t_), float(sa_)), [0, 0.0])
        c[0] += 1
        c[1] += float(pr_)
    setup = setup_from_insurer(state.world, ins, code)
    rdr = line.criterion.rdr
    tot = {"premiums": 0.0, "claims": 0.0, "commission": 0.0, "expenses": 0.0, "interest": 0.0, "tax": 0.0, "profit_after_tax": 0.0}
    npv = epv = 0.0
    sig = np.zeros(20)
    for (s_, a_, t_, sa_), (cnt, prem_sum) in cells.items():
        mp = ModelPoint(PRODUCTS[code], s_, a_, t_, sa_, prem_sum / cnt)
        grid = project(mp, setup.assumptions(s_, a_, t_))
        l0 = level0_summary(grid)
        for key in tot:
            tot[key] += cnt * getattr(l0, key)
        m = _metrics(grid, rdr)
        npv += cnt * m.npv
        epv += cnt * m.epv_premiums
        sig[: grid.signature.size] += cnt * grid.signature
    out = {"n": n, "level": line.model_level, "annual_premium": float(prem.sum()), "totals": tot,
           "rdr": rdr, "assumption": "Your current assumptions and price list applied to the policies sold last quarter"}
    if line.model_level >= 1:
        out.update(npv=npv, margin=npv / epv if epv > 0 else None, irr=_irr(sig), npv_per_policy=npv / n)
    return out
