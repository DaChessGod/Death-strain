"""forecast.py: what the player's company can expect over the next quarters (stage 3, part 3A).

Claude-written (22 Dec 2026), "Forecast what each decision will do" thread, from the planner's prototype
(stage-3-reference-forecast.py). An EXPECTED result, not a hidden run of the game: it never uses the game's
random draws and never reads anything later than today (rates, inflation, rivals).

* sales: market.new_business on a crowd of shoppers picked with the forecast's own random numbers. Rivals keep
  today's prices and hidden health risk is zero. The same crowd serves "before" and "after".
* deaths: the pricing table times the credibility-weighted multiplier the player already sees.
* lapses: industry rates by channel and policy year, times the company's own actual-to-expected ratio once it
  has had 30 lapses in the last year (held between 0.5 and 2).
* costs: the game's own ledger, with staff, office and marketing as they would be. Nobody is expected to leave.
* projects: changes land when the queue says.
* interest drifts from today's rate to its long-run level; inflation stays at today's rate.
* capital: the game's own SCR.

Everything works on copies: a forecast leaves the game exactly as it was. See forecast() for the rows.
"""
from __future__ import annotations

import copy
import dataclasses
import math

import numpy as np

from deathstrain import commission as broker_rules, launches, programmes, rates
from deathstrain.alm import AA as ALM
from deathstrain.capital import TRUSTEE_TAX_RATE, status_for, tax_due
from deathstrain.factors import neutral_norm
from deathstrain.game_state import BasisChoice, Decisions, State
from deathstrain.lapses import base_rates, funeral_mask
from deathstrain.market import new_business
from deathstrain.mortality import clear_trait_cache
from deathstrain.operations import (
    accrue_experience, annual_pay_round, interest_this_step, next_adstock, next_awareness, run_projects, scale_factor,
    settle_finance, start_of_step, step_ledger,
)
from deathstrain.policies import CHANNELS, EXIT_REASONS, Policies
from deathstrain.reinsurance import apply_treaties
from deathstrain.reinsurers import net_scr, retained_amount
from deathstrain.shareholders import apply_shareholder_levers
from deathstrain.sim import (
    PRODUCT_CODES, _finish_project, apply_decisions, basis_tables, capital_requirement, reference_rates, savings_reference,
)
from deathstrain.state import PEOPLE_DTYPES, People
from deathstrain.valuation import age_index, benefit_share, reserves, term_index, waiting_steps

SEED = 990_001  # the forecast's own random numbers, nothing to do with the game's
RANGE_Z = 1.28  # an 80% range
NEW_BUSINESS_SD = 0.15  # of the cash flow from new sales
PREMIUM_SD = 0.05 * 0.3  # of premiums
OWN_LAPSES_NEEDED = 30
NOTES = ("Assumes rivals keep today's prices.", "Assumes nobody leaves your staff.",
         "Tax is taken from assets at the year end; profit is before tax.")

# projects whose result changes the money; studies and reports only inform the player
_LANDS = {"reprice", "pricing_basis", "reserving_basis", "launch", "model_upgrade", "factor_pricing", "brand_campaign",
          *programmes.PROGRAMMES}
_BOOK = ("channel", "entry_age", "sex", "term_q", "sum_insured", "product", "premium", "entry_q", "escalate",
         "commission_paid")
_MONEY_IN = ("premiums", "investment", "reinsurance", "commission_refund")
_MONEY_OUT = ("claims", "commission", "staff", "marketing", "office", "other", "one_off", "reinsurance", "repayments")


class _Shoppers:
    """The policy table as the market reads it: the crowd holds no policies, the company's book has the forecast's
    size (underwriting capacity grows with it) and sales are caught here, not written."""

    def __init__(self, ident: int, book: float):
        self.in_force = np.ones(int(round(book)), bool)
        self.insurer = np.full(self.in_force.size, ident)
        self.sold = None

    def count_by_person(self, n: int) -> np.ndarray:
        return np.zeros(n, int)

    def add(self, **columns) -> None:
        self.sold = columns


def _crowd(state: State) -> People:
    """The people shopping in one quarter: uninsured adults, picked with the forecast's own random numbers."""
    p, pol, w = state.people, state.policies, state.world
    n, age = len(p), p.age(state.t)
    ok = p.alive & (pol.count_by_person(n) == 0) & (age >= 18) & (np.floor(age) <= w.sim.max_buy_age)
    u = np.random.default_rng([SEED, state.step]).random(n)
    who = np.flatnonzero(ok & (u < 1 - (1 - w.market.shop_share) ** state.config.dt))
    return People(**{c: getattr(p, c)[who] for c in PEOPLE_DTYPES})


def _own_lapse_ratio(state: State, ident: int) -> float:
    """Actual over industry-expected lapses of the company's own policies in the last year (1 until there are enough)."""
    pol, k, spy, dt = state.policies, state.step, state.config.steps_per_year, state.config.dt
    mine = pol.insurer == ident
    if int((mine & (pol.exit_reason == EXIT_REASONS["lapse"]) & (pol.exit_q > k - spy)).sum()) < OWN_LAPSES_NEEDED:
        return 1.0
    start, chan, term = pol.entry_q[mine].astype(int), pol.channel[mine], pol.term_q[mine].astype(int)
    end = np.where(pol.in_force[mine], 10 ** 9, pol.exit_q[mine].astype(int))
    lapse = pol.exit_reason[mine] == EXIT_REASONS["lapse"]
    fun = funeral_mask(pol, state.insurers.values())[mine]
    actual = expected = 0.0
    for j in range(max(0, k - spy), k):
        live = (start <= j) & (end > j) & (start + term != j + 1)
        w = base_rates(state.world.lapse, chan[live].astype(int), (j - start[live]) // spy, fun[live])
        expected += float((1 - (1 - w) ** dt).sum())
        actual += float((live & lapse & (end == j + 1)).sum())
    return float(np.clip(actual / expected, 0.5, 2.0)) if expected > 0 else 1.0


def _copies(state: State, name: str):
    """(a state, the insurer) that may be changed freely: the insurer is a copy, and the policy table holds copies of
    only the company's own policies in force."""
    ins = copy.deepcopy(state.insurers[name])
    pol = state.policies
    mine = pol.in_force & (pol.insurer == ins.id)
    own = copy.copy(state)
    own.policies = Policies(**{f.name: getattr(pol, f.name)[mine].copy() for f in dataclasses.fields(Policies)})
    own.insurers = {**state.insurers, name: ins}
    return own, ins


def _ruined_row(ins) -> dict:
    zero_in = dict.fromkeys((*_MONEY_IN, "total"), 0.0)
    zero_out = dict.fromkeys((*_MONEY_OUT, "total"), 0.0)
    return {"money_in": zero_in, "money_out": zero_out, "reserve_change": 0.0, "profit": 0.0, "profit_low": 0.0,
            "profit_high": 0.0, "assets": ins.assets, "scr": ins.scr, "available_capital": ins.free_assets,
            "cover": ins.cover_ratio, "sales": 0.0, "sales_direct": 0.0, "sales_broker": 0.0, "lost_sales": 0.0, "in_force": 0.0,
            "commission_initial": 0.0, "head_office": 0.0, "policy_years": 0.0,
            "_var": (0.0, 0.0, 0.0)}


def forecast(state: State, name: str, d: Decisions, quarters: int = 4, crowd: People | None = None) -> list[dict]:
    """Expected rows for the next `quarters` quarters if the player decides `d` now and nothing after that.
    Raises ValueError when the game would refuse `d`. The game is not changed."""
    clear_trait_cache()
    try:
        return _run(state, name, d, quarters, crowd or _crowd(state))
    finally:
        clear_trait_cache()


def _run(state: State, name: str, d: Decisions, quarters: int, people: People) -> list[dict]:
    w, dt, spy, k0 = state.world, state.config.dt, state.config.steps_per_year, state.step
    oa, ra = w.ops, w.sim.rates
    lapse_ratio = _own_lapse_ratio(state, state.insurers[name].id)
    own, ins = _copies(state, name)

    # today's values only: the future of the rate and inflation paths is never read
    r0, price0, infl0 = rates.short_rate(state), rates.price_index(state, k0), rates.inflation(state, k0)
    index = lambda k: price0 * math.exp(infl0 * dt * (k - k0))  # noqa: E731
    past_index = lambda k: rates.price_index(state, max(k, 0)) if k <= k0 else index(k)  # noqa: E731
    refs = {c: savings_reference(state, k0) if c == "endowment" else reference_rates(w, dt, c) for c in PRODUCT_CODES}
    shop_world = copy.copy(w)
    shop_world.market = dataclasses.replace(w.market, shop_share=1.0)  # everyone in the crowd is shopping

    rivals = {}
    for n, other in state.insurers.items():
        if n == name or other.status != "active":
            continue
        o = rivals[n] = copy.copy(other)
        if o.decisions is None:  # a start-up about to open: assume both channels and R1m a quarter
            o.operations = copy.copy(o.operations)
            o.operations.broker_agreement_step = k0 + 1
            o.channels_on, o.marketing_budget = {"broker": True, "direct": True}, 1e6

    pol = own.policies
    repaid = 0.0
    if ins.status != "ruined":
        apply_shareholder_levers(ins, d.dividend, d.issue_shares, k0, spy)
    mortgage0 = ins.operations.mortgage
    acct0 = sum(ins.treaty_acct.get(i, 0.0) for i in d.cancel_treaties)
    B: dict[str, np.ndarray] = {}
    W = np.zeros(0)
    V0 = ins.reserves

    # this calendar year so far, for the tax at its end
    first = k0 - k0 % spy
    past = [state.history[j].reports[name] for j in range(first, k0) if name in state.history[j].reports]
    year_income = sum(r.premiums + r.investment_income - r.claims_paid - r.commission + r.commission_refund - r.expenses - r.overhead
                      - r.reinsurance_premium + r.reinsurance_recoveries + r.reinsurance_commission for r in past)
    year_reserves = past[0].reserves_start if past else V0

    rows = []
    for h in range(quarters):
        k = k0 + h
        idx = index(k)
        if k % spy == 0:
            ins.treaty_ytd.clear()
            year_income, year_reserves = 0.0, V0
        if ins.status == "ruined":
            rows.append(_ruined_row(ins))
            continue
        start_of_step(ins)
        accrue_experience(ins, dt)
        if ins.kind == "human":
            annual_pay_round(ins, k - state.start_step, spy, idx, past_index(k - spy), oa)
        one_off = 0.0
        if h == 0:
            one_off = apply_decisions(own, ins, d, k0)  # a premium review changes the copied policy table
            repaid = (mortgage0 if d.sell_office else 0.0) + acct0
            m = pol.in_force
            B = {n: getattr(pol, n)[m].copy() for n in _BOOK}
            W = np.ones(int(m.sum()))
        ins.awareness = next_awareness(ins, dt, oa)
        ins.adstock = next_adstock(ins, k, dt, oa, idx)

        def land(payload, ins=ins):
            if payload["what"] not in _LANDS:
                return
            _finish_project(own, ins, payload)
            if payload["what"] == "factor_pricing" and ins.factor_pricing:
                ins.factor_pricing["norm"] = neutral_norm(state, ins, ins.factor_pricing["loadings"])

        run_projects(ins, k, spy, land, oa)
        one_off += launches.file_waiting(own, ins, k, idx)  # the second half of a launch fee
        for o in rivals.values():
            o.adstock = next_adstock(o, k, dt, oa, idx)

        codes = tuple(ins.products)
        # anniversaries of inflation-linked cover (sim.escalate), on the expected price level
        el = k - B["entry_q"].astype(int)
        due = np.flatnonzero((B["escalate"] == 1) & (el > 0) & (el % spy == 0) & (B["term_q"] - el >= 2 * spy))
        if due.size and k >= spy:
            up = min(w.sim.escalation_cap, max(0.0, idx / past_index(k - spy) - 1.0))
            t = basis_tables(w, ins.pricing_basis, dt)
            at = (term_index(B["term_q"][due], spy), B["sex"][due].astype(int), age_index(B["entry_age"][due]), el[due])
            a = ins.products["level_term"].assumptions
            extra = up * B["sum_insured"][due].astype(float)
            B["premium"] = B["premium"].copy()
            B["sum_insured"] = B["sum_insured"].copy()
            B["premium"][due] = B["premium"][due] + extra * t.A[at] / t.D[at] / (1.0 - a.margin - a.commission_renewal)
            B["sum_insured"][due] = B["sum_insured"][due] + extra

        # new business
        open_ins = [ins if n == name else rivals[n] for n in state.insurers if (n == name and ins.status == "active") or n in rivals]
        shoppers = copy.copy(state)
        shoppers.people, shoppers.world = people, shop_world
        shoppers.policies = _Shoppers(ins.id, float(W.sum()))
        nb = new_business(shoppers, open_ins, k, refs, np.zeros(len(people)), rng=np.random.default_rng([SEED, k0, h]),
                          index=price0, write_for={ins.id})[ins.id]
        sold = shoppers.policies.sold
        if sold is not None:
            n_new = len(sold["person"])
            add = {c: np.broadcast_to(k if c == "entry_q" else sold.get(c, 0.0), n_new) for c in _BOOK}
            B = {c: np.concatenate([B[c], add[c].astype(B[c].dtype)]) for c in _BOOK}
            W = np.concatenate([W, np.ones(n_new)])

        el = k - B["entry_q"].astype(int)
        S0 = B["sum_insured"].astype(float)
        premium = B["premium"].astype(float)
        step_prem = premium * dt
        prod = B["product"].astype(int)
        chan = B["channel"].astype(int)
        term = B["term_q"].astype(int)
        broker = chan == CHANNELS["broker"]
        isnew = el == 0
        lines = [ins.products[c] for c in codes]
        is_code = lambda code: np.array([c == code for c in codes])[prod]  # noqa: E731, B023
        endow, dec, fun = is_code("endowment"), is_code("decreasing_term"), is_code("funeral")

        # money in and out, as sim.step charges it
        P = float((W * step_prem).sum())
        paid = B["commission_paid"].astype(float)  # initial commission, held to the legal cap for each policy's term
        for pi, line in enumerate(lines):
            new = isnew & broker & (prod == pi)
            paid[new] = broker_rules.paid_rate(line.assumptions.commission_initial, term[new] / spy, line.code) * premium[new]
        B["commission_paid"] = paid.astype(np.float32)
        ci = float((W * paid * isnew).sum())
        cr = float((W * np.array([ln.assumptions.commission_renewal for ln in lines])[prod] * step_prem * (broker & (el >= spy))).sum())
        n_force = float(W.sum())
        research = sum(oa.research_fee(x, w.lapse.survey_fee, float((W * premium).sum()))
                       for x, bought in ins.operations.research_bought.items() if bought == k)
        h_rate = ra.theta + (r0 - ra.theta) * math.exp(-ra.kappa * dt * h)
        led = step_ledger(ins, k, dt, oa, index=idx, medical=nb["medical"] * idx, in_force=n_force, scale=scale_factor(n_force, oa),
                          commission_initial=ci, commission_renewal=cr, research=research, one_offs=one_off,
                          interest=interest_this_step(ins, dt, oa, h_rate + ra.prime_spread))

        # claims on the company's own best estimate
        sx, ai, du = B["sex"].astype(int), age_index(B["entry_age"]), np.minimum(el, 20 * spy - 1)
        table = basis_tables(w, BasisChoice(ins.pricing_basis.table, ins.suggested_m, ins.pricing_basis.interest), dt)
        q = table.q_step[sx, ai, du]
        S = S0.copy()
        if dec.any():
            S[dec] = S0[dec] * benefit_share(term[dec], el[dec], spy)
        wait = waiting_steps(spy)
        inwait = fun & (el < wait)
        S[inwait] = step_prem[inwait] * (el[inwait] + 1)
        ins_re = apply_treaties(ins.treaties, ins.treaty_ytd, k, sum_insured=S, step_premium=step_prem * W, product=prod,
                                died=np.zeros(S.size, bool), product_codes=codes, first_year=el < spy, acct=ins.treaty_acct, dt=dt)
        kept = retained_amount(ins.treaties, k, S, prod, codes)
        claims = float((W * q * S).sum())
        recovered = float((W * q * np.maximum(S - kept, 0.0)).sum())
        claim_var = float((W * q * np.square(kept)).sum())
        if programmes.live(ins, "claims_management"):
            early = el < programmes.PA.claims_years * spy
            claims -= programmes.PA.claims_recover * float((W * q * S)[early].sum())
            ins.awareness *= math.exp(-programmes.PA.claims_rep * dt)

        # who is still there at the end of the quarter
        expiring = el + 1 == term
        lapse_w = base_rates(w.lapse, chan, el // spy, fun) * lapse_ratio
        if ins.operations.retention:
            lapse_w = np.where(el // spy < 2, lapse_w * (1.0 - oa.retention_cut), lapse_w)
        lq = np.where(expiring, 0.0, 1 - (1 - np.minimum(lapse_w, 0.95)) ** dt)
        el1 = el + 1
        V = np.zeros(S.size)
        res_tab = basis_tables(w, ins.reserving_basis, dt)
        for pi, line in enumerate(lines):
            sel = (prod == pi) & (el1 <= term)
            if not sel.any():
                continue
            a = line.assumptions
            V[sel] = reserves(
                res_tab, w.sim.reserve_method, w.sim.zeroise, sex=sx[sel], entry_age=B["entry_age"][sel], term_steps=term[sel],
                elapsed=el1[sel], sum_insured=S0[sel], premium=B["premium"][sel], claim_expense=a.claim_expense,
                renewal_expense=a.renewal_expense, commission_renewal=a.commission_renewal,
                decreasing=dec[sel] if dec[sel].any() else None, endowment=endow[sel] if endow[sel].any() else None,
                funeral=fun[sel] if fun[sel].any() else None)
        claims += float((W * (1 - q) * S0 * (endow & expiring)).sum())  # maturities
        claims += float((W * (1 - q) * lq * (1.0 - w.sim.surrender_penalty) * np.maximum(V, 0.0) * endow).sum())  # surrenders
        W1 = W * (1 - q) * (1 - lq) * ~expiring
        months = (el + 1) * 12 / spy
        refund = sum(float((W * (1 - q) * lq * paid * broker_rules.refund_share(months, line.code))[prod == pi].sum())
                     for pi, line in enumerate(lines))  # brokers pay back unearned commission on lapses

        # the balance sheet
        costs = sum(v for x, v in led.items() if not x.startswith("commission"))
        commission = ci + cr
        pre = ins.assets + P - commission + refund - costs - ins_re.premium + ins_re.commission
        earned = h_rate + ra.asset_spread - (ALM.giveup if ins.asset_strategy == "matched" else 0.0)
        invest = pre * ((1 + earned) ** dt - 1)
        ins.assets = pre + invest - claims + recovered
        V1 = float((W1 * V).sum())
        endow_v = float((W1 * V * endow).sum())
        ins.trustee_income += endow_v * ((1 + h_rate + ra.asset_spread) ** dt - 1)
        S_next = S0.copy()
        if dec.any():
            S_next[dec] = S0[dec] * benefit_share(term[dec], np.minimum(el1[dec], term[dec] - 1), spy)
        nw = fun & (el1 < wait)
        S_next[nw] = step_prem[nw] * (el1[nw] + 1)
        ins.reserves = V1
        parts = net_scr(ins.treaties, k + 1, res_tab.q_step[sx, ai, np.minimum(el1, 20 * spy - 1)], S_next,
                        np.maximum(S_next - V, 0.0), prod, codes, spy, weight=W1)
        ins.scr = capital_requirement(w, ins, parts, led, commission, endow_v, float((W1 * premium * ~endow).sum()), dt)
        fin = settle_finance(ins, spy, dt, oa)
        repayments = repaid + fin["mortgage_repaid"] + fin["sub_repaid"]
        repaid = 0.0

        before_tax = P + invest - claims - commission + refund - costs - ins_re.premium + recovered + ins_re.commission
        year_income += before_tax
        if (k + 1) % spy == 0:
            tax, ins.assessed_loss = tax_due(year_income - (V1 - year_reserves) - ins.trustee_income, ins.assessed_loss)
            ins.assets -= tax + TRUSTEE_TAX_RATE * ins.trustee_income
            ins.trustee_income = 0.0
        ins.status = status_for(ins.assets - ins.operations.mortgage, ins.reserves, ins.free_assets, ins.status)

        money_in = {"premiums": P, "investment": invest, "reinsurance": recovered + ins_re.commission,
                    "commission_refund": refund}
        money_out = {
            "claims": claims, "commission": commission,
            "staff": led["salaries_underwriter"] + led["salaries_operations"] + led["salaries_actuary"],
            "marketing": led["marketing"], "office": led["rent"] + led["building_upkeep"],
            "other": sum(led[x] for x in ("medical_evidence", "outsourcing", "interest", "head_office", "research", "retention", "programmes", "product_upkeep")),
            "one_off": led["one_offs"], "reinsurance": ins_re.premium, "repayments": repayments}
        money_in["total"] = sum(money_in.values())
        money_out["total"] = sum(money_out.values())
        reserve_change = V1 - V0
        profit = before_tax - reserve_change
        cash_new = float((W * step_prem * isnew).sum()) - ci - led["medical_evidence"]
        var = (claim_var, cash_new, P)
        sales = float(W[isnew].sum())
        direct = float(W[isnew & ~broker].sum())
        rows.append({
            "money_in": money_in, "money_out": money_out, "reserve_change": reserve_change, "profit": profit,
            **_range(profit, var), "assets": ins.assets, "scr": ins.scr, "available_capital": ins.free_assets,
            "cover": ins.cover_ratio, "sales": sales, "sales_direct": direct, "sales_broker": sales - direct,
            "lost_sales": float(nb["lost"]), "in_force": float(W1.sum()), "commission_initial": ci,
            "head_office": led["head_office"], "policy_years": n_force * dt, "_var": var})

        keep = W1 > 0
        B = {c: v[keep] for c, v in B.items()}
        W, V0 = W1[keep], V1
    return rows


def _range(profit: float, var: tuple) -> dict:
    """The 80% range. Claims luck adds up as a variance over quarters (var[0]); the new-business and premium
    errors (var[1], var[2], as totals over the period) scale with the period itself."""
    sd = math.sqrt(var[0] + (NEW_BUSINESS_SD * var[1]) ** 2 + (PREMIUM_SD * var[2]) ** 2)
    return {"profit_low": profit - RANGE_Z * sd, "profit_high": profit + RANGE_Z * sd}


def total(rows: list[dict]) -> dict:
    """Several quarters as one row: flows added up, the balance sheet as at the end."""
    last = rows[-1]
    out = {x: last[x] for x in ("assets", "scr", "available_capital", "cover", "in_force")}
    for side in ("money_in", "money_out"):
        out[side] = {x: sum(r[side][x] for r in rows) for x in last[side]}
    for x in ("reserve_change", "profit", "sales", "sales_direct", "sales_broker", "lost_sales",
              "commission_initial", "head_office", "policy_years"):
        out[x] = sum(r[x] for r in rows)
    var = tuple(sum(r["_var"][i] for r in rows) for i in range(3))
    return {**out, **_range(out["profit"], var), "_var": var}


def public(rows: list[dict]) -> dict:
    """{"rows", "year"} as the screen gets them."""
    strip = lambda r: {x: v for x, v in r.items() if not x.startswith("_")}  # noqa: E731
    return {"rows": [strip(r) for r in rows], "year": strip(total(rows))}


# ---------------------------------------------------------------------------
# why: the biggest changes to profit, in words
# ---------------------------------------------------------------------------


def _rand(x: float) -> str:
    x = abs(x)
    return f"R{x / 1e6:,.1f}m" if x >= 1e6 else f"R{x / 1e3:,.0f}k" if x >= 1e3 else f"R{x:,.0f}"


def why(before: dict, after: dict, d: Decisions, top: int = 3) -> list[dict]:
    """The `top` biggest changes to profit between two totals, in plain words with the cause. Applications lost for
    lack of underwriters are always reported."""
    sold = after["sales"] - before["sales"]
    repriced = any(p.price_list is not None for p in d.products.values())
    volume = (f"you sell about {abs(sold):,.0f} {'more' if sold > 0 else 'fewer'} policies" if abs(sold) >= 0.5
              else "your book is different")
    cause = f"of your new prices and because {volume}" if repriced else volume
    one_off = [text for on, text in (
        (d.hire, "recruitment"), (d.fire, "severance"), (d.move_office_to, "the office move"), (d.sell_office, "selling the office"),
        (d.sign_broker, "the broker agreement"), (d.brand_campaign, "the brand campaign"), (d.projects, "new programmes"),
        (d.launches, "the launch fee")) if on]
    g = lambda r, side, x: r[side][x]  # noqa: E731
    diff = lambda side, x: g(after, side, x) - g(before, side, x)  # noqa: E731
    changes = []

    def add(key: str, effect: float, text: str) -> None:
        if abs(effect) >= 1000:
            changes.append({"key": key, "change": effect, "text": text})

    x = diff("money_in", "premiums")
    add("premiums", x, f"Premiums are {_rand(x)} {'higher' if x > 0 else 'lower'} because {cause}.")
    x = diff("money_out", "claims")
    add("claims", -x, f"Expected claims are {_rand(x)} {'higher' if x > 0 else 'lower'}.")
    x = diff("money_in", "investment")
    add("investment", x, f"Investment income is {_rand(x)} {'higher' if x > 0 else 'lower'}.")
    x = diff("money_in", "commission_refund")
    add("commission_refund", x, f"Brokers pay back {_rand(x)} {'more' if x > 0 else 'less'} on lapsed policies.")
    for key, label in (("commission", "Broker commission costs"), ("staff", "Staff costs"), ("marketing", "Marketing costs"),
                       ("office", "The office costs"), ("other", "Other running costs are")):
        x = diff("money_out", key)
        add(key, -x, f"{label} {_rand(x)} {'more' if x > 0 else 'less'}.")
    x = diff("money_out", "one_off")
    add("one_off", -x, f"One-off costs are {_rand(x)} {'higher' if x > 0 else 'lower'}" + (f" ({', '.join(one_off)})." if one_off else "."))
    x = diff("money_in", "reinsurance") - diff("money_out", "reinsurance")
    add("reinsurance", x, f"Reinsurance {'gains' if x > 0 else 'costs'} you {_rand(x)} {'more' if x > 0 else 'net'}.")
    x = after["reserve_change"] - before["reserve_change"]
    add("reserves", -x, f"You set aside {_rand(x)} {'more' if x > 0 else 'less'} as reserves.")
    changes.sort(key=lambda c: -abs(c["change"]))
    out = changes[:top]
    if after["lost_sales"] >= 0.5:
        lost = {"key": "lost_sales", "change": 0.0,
                "text": f"About {after['lost_sales']:,.0f} applications would be lost for lack of underwriters."}
        out = [*out[:top - 1], lost] if len(out) >= top else [*out, lost]
    return out
