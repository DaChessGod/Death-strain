"""sim.py: new_game and step (one insurer or several), in the order of game-loop.md §4.

Claude-assisted (13 Dec 2026): written in the "Merge batch and build the game loop" thread to
Devon's answers (reserves, new business, expenses, reinsurance, starter product). Logged in
docs/AUTHORSHIP.md.

`step(state, decisions)` changes the State in place (use State.copy() to keep a copy) and returns
(state, reports). One step is dt years (a quarter). Order in a step:
  A  apply decisions (reinsurance, price lists, launches, bases, channels, marketing); designed products are filed
  B  new business (market.py), premiums, commission, expenses, reinsurance premium,
     interest on assets
  C  deaths for everyone alive, claims, reinsurance recoveries, experience (A and E)
  D  expiries and lapses
  E  reserves, death strain, SCR, tax at year end, status, A/E and credibility at year end, reports
  F  trait progression, new 18-year-olds, yearly renormalisation of the mortality model, clock

New business is market.py and lapses are lapses.py. Stubs until the real modules exist (A-SIM assumptions in world.py):
Expenses are the operations ledger (operations.py, growth.md §6): salaries, medical evidence, outsourcing,
rent, head office, marketing, research and one-offs. I, e, f in the pricing assumptions are only what the
player prices with; the ledger is what is paid. A change of price list, assumptions, pricing basis, reserving
basis or a launch is an actuarial PROJECT: each actuary gives one a quarter (valuation actuaries are
generalists except in Q4), so with one actuary a second change waits in the queue. An insurer's first
decisions (its set-up step) apply at once and free.
Loans, buying and selling an office, the standby facility and the product launch pipeline (launches.py) are in. Not applied yet: consumer_research,
marketing_split. Research findings: lapse survey and lapse study (industry lapse rates), industry statistics (market_overview), expense survey; the mortality study is paid for but its findings are not built yet.
`projects` accepts "model_upgrade" (raises the lowest model level among live products); the other kinds
are queued automatically by the changes above.

Pricing uses the pricing basis; A/E and credibility compare with the PRICING basis (m is the
multiplier the player changes); death strain, reserves and SCR use the RESERVING basis.
"""

from __future__ import annotations

import math
import copy
import dataclasses

import numpy as np

from deathstrain.capital import TRUSTEE_TAX_RATE, status_for, tax_due, scr_total
from deathstrain.experience import credibility, suggested_multiplier, wilson_hilferty_interval
from deathstrain.game_state import (
    BasisChoice, DebugReport, Decisions, Insurer, NotableClaim, PRICE_AGES, PRICE_TERMS, PricingAssumptions,
    ProductLine, Report, START_SHARES, Shareholding, State, YearEnd, YearRecord, Experience,
)
from deathstrain.mortality import build_mortality_model
from deathstrain.lapses import best_market_rates, lapse_and_expire, lapse_survey
from deathstrain.market import new_business, risk_index
from deathstrain import rates
from deathstrain.overview import expense_survey, market_overview
from deathstrain.operations import (
    PRICING_KINDS, allocate, apply_finance, apply_levers, interest_this_step, next_awareness, next_adstock, settle_finance, staff_turnover, accrue_experience, annual_pay_round, cost_index, effective_staff, queue_project, run_projects, scale_factor, start_of_step,
    starting_staff, step_ledger, unit_costs,
)
from deathstrain.policies import CHANNELS, Policies, selection_factor
from deathstrain.population import draw_population, new_entrants
from deathstrain.mortality import clear_trait_cache
from deathstrain.progression import progress_traits
from deathstrain.reinsurance import apply_treaties
from deathstrain import budget
from deathstrain.reinsurers import Book, net_scr, retained_amount, settle
from deathstrain import commission as broker_rules, launches, programmes
from deathstrain.alm import alm_study, interest_scr, reserve_duration, scenario_report, AA as ALM
from deathstrain.intel import broker_survey, competitor_intel, price_sensitivity
from deathstrain.factors import cox_gate, cox_study, neutral_norm
from deathstrain.lapse_studies import industry_card, lapse_gate, own_lapse_study
from deathstrain.studies import SOURCES, mortality_gate, exposure, external_card, external_pool, own_study
from deathstrain.shareholders import (
    COST_OF_EQUITY, apply_shareholder_levers, board_fires, embedded_value, lapse_loaded_rate, maintenance_cost,
    net_worth, outstanding_years, update_price,
)
from deathstrain.state import GameConfig, rng_for
from deathstrain.valuation import (
    BasisTables, age_index, benefit_share, waiting_steps, build_basis_tables, equivalence_price_list, reserves, term_index,
)
from deathstrain.world import World, WorldInputs

PRODUCT_CODES = ("level_term", "decreasing_term", "endowment", "funeral")  # live in the sim
DOT_RATIO = 50
AGE_BANDS = (("18-29", 18, 30), ("30-39", 30, 40), ("40-49", 40, 50), ("50-64", 50, 200))


def capital_requirement(w: World, ins: Insurer, parts: dict, ledger: dict, commission: float, endow_reserves: float,
                        other_premiums: float, dt: float) -> float:
    """The SCR at the end of a step, shared by the game and the forecast. `parts` is net_scr's life part and is
    filled in with the rest; `commission` is the step's commission, `other_premiums` the yearly premiums in force
    on everything but endowments."""
    overhead = sum(ledger[x] for x in ("salaries_actuary", "head_office", "research", "interest", "programmes", "product_upkeep"))
    costs = sum(v for x, v in ledger.items() if not x.startswith("commission"))
    yearly = (costs + commission - ledger["one_offs"]) / dt
    maintenance = (ledger["salaries_operations"] + 0.5 * overhead) / dt
    parts["endow_reserves"] = endow_reserves
    parts["interest"] = interest_scr(ins, endow_reserves)
    parts["expense"] = w.sim.scr_expense * maintenance
    parts["operational"] = w.sim.scr_op_premium * other_premiums + w.sim.scr_op_endow * endow_reserves
    parts["minimum"] = max(w.sim.scr_floor, w.sim.scr_expense_floor * yearly)
    return scr_total(parts["scr"], parts)


def basis_tables(world: World, choice: BasisChoice, dt: float) -> BasisTables:
    key = (choice.table, choice.multiplier, choice.interest, dt)
    if key not in world.table_cache:
        if choice.table not in world.bases:
            raise ValueError(f"unknown table {choice.table!r}; known: {sorted(world.bases)}")
        world.table_cache[key] = build_basis_tables(world.bases[choice.table], choice.multiplier,
                                                    choice.interest, dt)
    return world.table_cache[key]


def starter_price_list(world: World, basis: BasisChoice, pa: PricingAssumptions, dt: float, product: str = "level_term") -> np.ndarray:
    if product == "endowment":
        basis = dataclasses.replace(basis, interest=pa.interest if pa.interest is not None else world.sim.end_interest)
    return equivalence_price_list(
        basis_tables(world, basis, dt), world.sim.funeral_ref_sum if product == "funeral" else world.sim.price_ref_sum, pa.initial_expense, pa.renewal_expense,
        pa.claim_expense, broker_rules.paid_by_term(pa.commission_initial, product), pa.commission_renewal, pa.margin, decreasing=(product == "decreasing_term"), endowment=(product == "endowment"), funeral=(product == "funeral"))


def new_product_line(state: State, ins: Insurer, code: str) -> ProductLine:
    """A product approved for sale but not yet on sale: priced at the starter rates on the insurer's own basis and assumptions (the player reprices from there)."""
    w, dt = state.world, state.config.dt
    base = next(iter(ins.products.values()))
    ax = base.assumptions
    if code == "endowment":
        ax = dataclasses.replace(ax, commission_initial=w.sim.end_commission_initial, commission_renewal=w.sim.end_commission_renewal,
                                 margin=w.sim.end_margin, interest=w.sim.end_interest)
    line = ProductLine(code, status="ready", assumptions=ax, criterion=base.criterion)
    line.price_list = starter_price_list(w, ins.pricing_basis, ax, dt, code)
    return line


def _new_insurer(world: World, dt: float, ident: int, name: str, kind: str, default_basis: str | None = None) -> Insurer:
    """A from-scratch insurer: starting capital, one live product with the starter price list."""
    table = default_basis or ("SA85-90 light" if "SA85-90 light" in world.bases else next(iter(world.bases)))
    basis = BasisChoice(table)
    s = world.sim
    pa = PricingAssumptions(initial_expense=s.initial_expense, renewal_expense=s.renewal_expense,
                            claim_expense=s.claim_expense, commission_initial=0.5, commission_renewal=0.05,
                            margin=s.starter_margin)
    line = ProductLine("level_term", marketing_share=1.0, assumptions=pa)
    line.price_list = starter_price_list(world, basis, pa, dt)
    ins = Insurer(ident, name, kind, pricing_basis=basis, reserving_basis=basis,
                  products={"level_term": line}, assets=s.start_capital)
    ins.operations.staff = starting_staff()
    ins.operations.founders = dict(ins.operations.staff)  # the founding team cannot be poached
    ins.shareholding = Shareholding(price=s.start_capital / START_SHARES, ev_history=[s.start_capital],
                                    spare_history=[s.start_capital])
    return ins


def open_with(state: State, ins: Insurer, code: str) -> None:
    """Make `code` the one product a new insurer opens with (before it has sold anything)."""
    if code not in launches.FIRST_PRODUCTS:
        raise ValueError(f"the first product is one of {launches.FIRST_PRODUCTS}, not {code!r}")
    old = next(iter(ins.products.values()))
    if old.code == code:
        return
    line = ProductLine(code, marketing_share=1.0, assumptions=old.assumptions, criterion=old.criterion)
    line.price_list = starter_price_list(state.world, ins.pricing_basis, line.assumptions, state.config.dt, code)
    ins.products = {code: line}


def mortality_level(w: World, seed: int) -> float:
    """This game's true death rates as a multiple of the usual ones. Hidden: only the draw of deaths reads it, never a
    forecast, preview or rival, so it has to be learnt from claims."""
    z = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(0, 102))).normal()
    return float(np.clip(np.exp(w.sim.mortality_level_sd * z), *w.sim.mortality_level_range))


def book_lapse_rate(w: World, pol: Policies, sel: np.ndarray, elapsed_end: np.ndarray, spy: int, funeral: bool = False) -> float:
    """One level yearly lapse rate for a book: each policy's average industry rate over its next 8 policy years."""
    if not sel.any():
        return 0.0
    la = w.lapse
    tab = np.array([[(sum(r[d:]) + r[2] * (5 + d)) / 8.0 for d in range(3)] for r in ((la.w_funeral, la.w_funeral) if funeral else (la.w_broker, la.w_direct))])
    return float(tab[pol.channel[sel].astype(int), np.minimum(elapsed_end[sel] // spy, 2)].mean())


def _v_best(w: World, ins: Insurer, pol: Policies, still: np.ndarray, elapsed_end: np.ndarray, S: np.ndarray,
            dt: float) -> tuple[float, float]:
    """(V_BE, average lapse rate) of the insurer's in-force book on the market's best estimate (shareholders.py):
    its pricing table with the credibility-weighted multiplier, industry lapses and the costs in its ledger."""
    if not still.any():
        return 0.0, 0.0
    spy, ra = round(1 / dt), w.sim.rates
    cost = maintenance_cost(ins.operations.ledger_history, dt)
    f = ra.infl_a + ra.infl_b * ra.theta
    grid = lambda x: min(round(x * 200) / 200, 0.25)  # rates to the nearest 0.5%  # noqa: E731
    m = round(ins.suggested_m * 50) / 50  # multiplier to the nearest 0.02: each new (m, rate) pair costs a cached table
    total, wsum = 0.0, 0.0
    for pi, line in enumerate(ins.products.values()):
        sel = still & (pol.product == pi)
        if not sel.any():
            continue
        n = int(sel.sum())
        # an endowment pays a surrender value on a lapse, so lapses do not take value out of it
        wl = 0.0 if line.code == "endowment" else book_lapse_rate(w, pol, sel, elapsed_end, spy, line.code == "funeral")
        wsum += wl * n
        i_star = w.sim.end_interest if line.code == "endowment" else lapse_loaded_rate(COST_OF_EQUITY, wl)  # endowments: valued at their pricing rate
        j = (1.0 + i_star) / (1.0 + f) - 1.0
        tabs = lambda i: basis_tables(w, BasisChoice(ins.pricing_basis.table, m, grid(i)), dt)  # noqa: E731, B023
        kw = dict(sex=pol.sex[sel], entry_age=pol.entry_age[sel], term_steps=pol.term_q[sel], elapsed=elapsed_end[sel])
        is_ = lambda code: np.ones(n, bool) if line.code == code else None  # noqa: E731, B023
        broker = pol.channel[sel] == CHANNELS["broker"]
        # premiums, claims and broker renewal commission; expenses follow separately, at their own rate
        total += float(reserves(
            tabs(i_star), "gross", False, sum_insured=S[sel], premium=pol.premium[sel], claim_expense=0.0,
            renewal_expense=0.0, commission_renewal=np.where(broker, line.assumptions.commission_renewal, 0.0),
            decreasing=is_("decreasing_term"), endowment=is_("endowment"), funeral=is_("funeral"), **kw).sum())
        # the value of R1 a year per policy still in force, times the cost per policy
        total += cost * float(reserves(
            tabs(j), "gross", False, sum_insured=np.zeros(n), premium=np.zeros(n), claim_expense=0.0,
            renewal_expense=1.0, commission_renewal=0.0, **kw).sum())
    return total, wsum / int(still.sum())


def add_insurer(state: State, name: str, kind: str = "naive_bot") -> Insurer:
    """Open a new from-scratch insurer in a running game (start-up rivals and the player after a warm-up)."""
    if name in state.insurers:
        raise ValueError(f"duplicate insurer name {name!r}")
    ins = _new_insurer(state.world, state.config.dt, 1 + max((i.id for i in state.insurers.values()), default=-1), name, kind)
    ins.opened_step = state.step
    state.insurers[name] = ins
    return ins


def new_game(config: GameConfig, seed: int, inputs: WorldInputs, names: tuple[str, ...] = ("You",),
             default_basis: str | None = None) -> State:
    """Step 0: draw the population, calibrate mortality, create insurers from scratch.

    Each insurer gets starting capital, one live product (level_term) with a starter price list from
    the equivalence premium on the default basis, and no policies.
    """
    clear_trait_cache()
    people = draw_population(config.n_lives, inputs.population, rng_for(seed, 0, "population"))
    model = build_mortality_model(people, inputs.wpp_tables, inputs.e0_targets)
    world = World(model, inputs.population, inputs.progression_rates, inputs.progression, dict(inputs.bases),
                  inputs.selection, inputs.stub, inputs.sim, market=inputs.market, lapse=inputs.lapse, ops=inputs.ops)
    insurers = {}
    for i, name in enumerate(names):
        if name in insurers:
            raise ValueError(f"duplicate insurer name {name!r}")
        insurers[name] = _new_insurer(world, config.dt, i, name, "human" if i == 0 else "naive_bot", default_basis)
    dot_rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(0, 99)))
    dots = np.sort(dot_rng.choice(len(people), size=len(people) // DOT_RATIO, replace=False)).astype(np.int32)
    state = State(config, seed, people, Policies.empty(), insurers, 0, [], dots, False, world=world)
    state.check()
    return state


# ---------------------------------------------------------------------------
# A: decisions
# ---------------------------------------------------------------------------


def _own_exposure(state: State, ins: Insurer):
    pol, spy = state.policies, state.config.steps_per_year
    q = basis_tables(state.world, ins.pricing_basis, state.config.dt).q_step
    return q, exposure(pol, pol.insurer == ins.id, q, state.step, spy)


def _pool_source(state: State, ins: Insurer, src: str) -> None:
    q, own = _own_exposure(state, ins)
    pool = external_pool(state, ins, src, q, own)
    ins.research_findings[src] = {"data": pool, "card": external_card(pool, own, state.step)}


def _finish_project(state: State, ins: Insurer, payload: dict) -> None:
    """Carry out a finished project's change (the payload was checked when it was queued)."""
    what = payload["what"]
    if what == "reprice":
        for code, pd in payload["products"].items():
            line = ins.products.get(code)
            if line is None:
                continue
            for attr in ("price_list", "assumptions", "criterion", "lapses_in_pricing", "lapse_w"):
                value = getattr(pd, attr)
                if value is not None:
                    setattr(line, attr, value.copy() if attr == "price_list" else value)
        if payload.get("basis") is not None:
            ins.pricing_basis = payload["basis"]
    elif what == "pricing_basis":
        ins.pricing_basis = payload["basis"]
    elif what == "reserving_basis":
        ins.reserving_basis = payload["basis"]
    elif what == "launch":
        launches.design_done(ins, payload["code"])
    elif what == "report":  # an analyst has digested the report: the findings open in this step's results
        ins.operations.digest_done[payload["report"]] = state.step
    elif what == "own_mortality_study":
        q, _ = _own_exposure(state, ins)
        res = own_study(state, ins, q, ins.pricing_basis.multiplier, float(ins.exp_last.expected_n.sum()))
        ins.research_findings["own_mortality_study"] = {"card": res["finding"], "summary": {k_: v for k_, v in res.items() if k_ != "finding"}}
    elif what == "cox_model":
        res = cox_study(state, ins, list(payload["factors"]))
        ins.research_findings["cox_model"] = {"card": res["finding"], "summary": {k_: v for k_, v in res.items() if k_ != "finding"}}
    elif what == "factor_pricing":
        loads = {f: {str(v): float(x) for v, x in t.items()} for f, t in payload["loadings"].items() if t}
        ins.factor_pricing = {"loadings": loads, "norm": neutral_norm(state, ins, loads), "step": state.step} if loads else None
    elif what in programmes.PROGRAMMES:
        ins.operations.programmes[what] = state.step
    elif what == "brand_campaign":
        ins.awareness = programmes.brand_jump(ins.awareness, payload["spend"])
    elif what == "treaty_renegotiation":
        res = programmes.renegotiate(state, ins, state.step, quote_book, rates.prime(state, state.step))
        ins.research_findings["treaty_renegotiation"] = {"card": res["finding"], "summary": {c: v for c, v in res.items() if c != "finding"}}
    elif what == "alm_study":
        res = alm_study(state, ins, state.step)
        ins.research_findings["alm_study"] = {"card": res["finding"], "summary": {k_: v for k_, v in res.items() if k_ != "finding"}}
    elif what == "own_lapse_study":
        industry = next((ins.research_findings[x] for x in ("lapse_study", "lapse_survey") if x in ins.research_findings), None)
        res = own_lapse_study(state, ins, best_market_rates([i for i in state.insurers.values() if i.status == "active"] or list(state.insurers.values())), industry)
        ins.research_findings["own_lapse_study"] = {"card": res["finding"], "summary": {k_: v for k_, v in res.items() if k_ != "finding"}}
    elif what == "model_upgrade":
        line = ins.products.get(payload["code"])
        if line is not None and line.model_level < 2:
            line.model_level += 1


def apply_decisions(state: State, ins: Insurer, d: Decisions, k: int) -> float:
    """Apply one insurer's decisions for step k. Returns the one-off costs paid this step."""
    if ins.status == "ruined":
        return 0.0
    w, dt = state.world, state.config.dt
    if d.close:  # closed to new business for good: any launch not yet on sale is dropped
        ins.status = "run_off"
        for code in [c for c, x in ins.launches.items() if x["stage"] != "ready"]:
            launches.cancel(ins, code)
    setup = ins.decisions is None  # the first decisions set the insurer up: no project needed
    if d.first_product is not None:
        if not setup:
            raise ValueError(f"{ins.name}: the first product is chosen in the set-up quarter; launch any other product")
        open_with(state, ins, d.first_product)
    # a rival decides on last quarter's report: if its money has moved since and a launch no longer passes the rules,
    # it is dropped (the rival asks again another quarter) rather than turning the whole quarter down
    if ins.kind != "human" and d.launches and (setup or any(launches.why_not(state, ins, c, k, starting=False) for c in d.launches)):
        d = dataclasses.replace(d, launches=())
    if setup and d.launches:
        raise ValueError(f"{ins.name}: nothing can be launched at set-up; you open with one product and earn the others")
    queued_products: dict[str, object] = {}
    ready_products: dict[str, object] = {}  # not on sale yet: their prices change at once
    for code, pd in d.products.items():
        if code not in ins.products:
            raise ValueError(f"{ins.name} has no product {code!r}")
        if any(getattr(pd, a) is not None for a in ("price_list", "assumptions", "criterion", "lapses_in_pricing", "lapse_w")):
            (ready_products if ins.products[code].status == "ready" else queued_products)[code] = pd
    launches.validate(state, ins, d.launches, d.cancel_launch, d.start_sales, k, PRODUCT_CODES)
    for basis in (d.pricing_basis, d.reserving_basis):
        if basis is not None:
            basis_tables(w, basis, dt)  # fails early on an unknown table
    for r in d.buy_research:
        if any(p_.get("report") == r for p_ in ins.operations.queue_payloads):
            raise ValueError(f"{r.replace('_', ' ')} is already waiting for an analyst")
    if d.cox_factors:
        g = cox_gate(state, ins, list(d.cox_factors))
        if not g["ok"]:
            raise ValueError("Cox model: " + g["why"])
        if "cox_model" in ins.operations.project_queue:
            raise ValueError("a Cox model is already waiting for an analyst")
    if d.factor_loadings is not None and d.factor_loadings:
        if "cox_model" not in ins.research_findings:
            raise ValueError("pricing by factor needs a Cox model first")
        if "factor_pricing" in ins.operations.project_queue:
            raise ValueError("pricing by factor is already waiting for an analyst")
    pa = programmes.PA
    for kind in ("automated_uw", "claims_management", "digital_platform"):
        if kind in d.projects:
            if kind in ins.operations.programmes or kind in ins.operations.project_queue:
                raise ValueError(f"{programmes.PROGRAMMES[kind][0]}: already running or waiting for an analyst")
            if ins.decisions is not None and ins.assets < programmes.PROGRAMMES[kind][1]:
                raise ValueError(f"{programmes.PROGRAMMES[kind][0]}: needs {programmes.PROGRAMMES[kind][1]:,.0f} of assets for the build")
    if d.brand_campaign:
        if not pa.campaign_min <= d.brand_campaign <= pa.campaign_max:
            raise ValueError(f"a brand campaign costs between {pa.campaign_min:,.0f} and {pa.campaign_max:,.0f}")
        if "brand_campaign" in ins.operations.project_queue:
            raise ValueError("a brand campaign is already waiting")
    if "treaty_renegotiation" in d.projects:
        if "own_mortality_study" not in ins.research_findings:
            raise ValueError("renegotiating a treaty needs an own mortality investigation first: the reinsurer reprices from your credible experience")
        if not any(t.reinsurer and t.active_at(k) for t in ins.treaties):
            raise ValueError("renegotiating a treaty needs a running treaty with a reinsurer")
        if "treaty_renegotiation" in ins.operations.project_queue:
            raise ValueError("a renegotiation is already waiting for an analyst")
    if d.asset_strategy is not None:
        if d.asset_strategy not in ("cash", "matched"):
            raise ValueError("asset strategy is cash or matched")
        if d.asset_strategy == "matched" and ins.asset_strategy != "matched" and "alm_study" not in ins.research_findings:
            raise ValueError("a matched asset strategy needs an asset-liability matching study first")
    if "alm_study" in d.projects:
        if "economic_scenarios" not in ins.research_findings:
            raise ValueError("asset-liability matching study: buy the economic scenario report first")
        if "alm_study" in ins.operations.project_queue:
            raise ValueError("an asset-liability matching study is already waiting for an analyst")
    if "own_lapse_study" in d.projects and not lapse_gate(state, ins)["ok"]:
        raise ValueError("own lapse investigation: " + lapse_gate(state, ins)["why"])
    if "own_mortality_study" in d.projects and not mortality_gate(ins)["ok"]:
        raise ValueError("own mortality investigation: " + mortality_gate(ins)["why"])
    if "mortality_data_reinsurer" in d.buy_research and not any(t.reinsurer and t.active_at(k) for t in [*ins.treaties, *d.reinsure]):
        raise ValueError("the reinsurer's data comes with a treaty: take one out first")
    snapshot = (copy.deepcopy(ins.operations), ins.assets)
    try:  # staff, offices, loans: a refused lever changes none of them
        one_offs = apply_levers(ins, d, k, dt, w.ops, rates.price_index(state, k)) + apply_finance(ins, d, k, state.config.steps_per_year, w.ops)
    except ValueError:
        ins.operations, ins.assets = snapshot
        raise
    if setup:  # free, immediate
        pay = {"what": "reprice", "products": queued_products, "basis": d.pricing_basis}
        _finish_project(state, ins, pay)
        if d.reserving_basis is not None:
            ins.reserving_basis = d.reserving_basis
    else:
        for code in d.cancel_launch:
            launches.cancel(ins, code)
        if ready_products:
            _finish_project(state, ins, {"what": "reprice", "products": ready_products, "basis": None})
        for code in d.start_sales:
            ins.products[code].status, ins.products[code].on_sale_step = "live", k
            ins.launches.pop(code, None)
        if queued_products:  # one reprice project per product; the basis rides on the first
            for i, (code, pd) in enumerate(queued_products.items()):
                queue_project(ins, "reprice", {"what": "reprice", "products": {code: pd},
                                               "basis": d.pricing_basis if i == 0 else None}, k)
        elif d.pricing_basis is not None:
            queue_project(ins, "pricing_basis", {"what": "pricing_basis", "basis": d.pricing_basis}, k)
        if d.reserving_basis is not None:
            queue_project(ins, "reserving_basis", {"what": "reserving_basis", "basis": d.reserving_basis}, k)
        for code in d.launches:  # design work is queued and the first half of the fee paid
            one_offs += launches.start(state, ins, code, k)
    spy = state.config.steps_per_year
    for code, flag in d.reviewable.items():
        if code not in ins.products:
            raise ValueError(f"{ins.name} has no product {code!r}")
        ins.products[code].reviewable = bool(flag)
    for code, flag in d.escalate.items():
        if code not in ins.products:
            raise ValueError(f"{ins.name} has no product {code!r}")
        ins.products[code].escalate = bool(flag)
    for code, pct in d.review.items():
        line = ins.products.get(code)
        if line is None:
            raise ValueError(f"{ins.name} has no product {code!r}")
        if pct > w.ops.review_max:
            raise ValueError(f"a premium review can raise premiums by at most {w.ops.review_max:.0%}")
        if k - line.last_review_step < spy:
            raise ValueError(f"{code}: premiums were reviewed less than a year ago")
        pol = state.policies
        hit = (pol.in_force & (pol.insurer == ins.id) & (pol.product == list(ins.products).index(code))
               & (pol.reviewable == 1) & ((k - pol.entry_q.astype(int)) >= w.ops.review_guarantee_years * spy))
        pol.premium[hit] = (pol.premium[hit].astype(float) * (1.0 + pct)).astype(pol.premium.dtype)
        line.last_review_step = k
    if "own_lapse_study" in d.projects and "own_lapse_study" not in ins.operations.project_queue:
        queue_project(ins, "own_lapse_study", {"what": "own_lapse_study"}, k)
    if "own_mortality_study" in d.projects and "own_mortality_study" not in ins.operations.project_queue:
        queue_project(ins, "own_mortality_study", {"what": "own_mortality_study"}, k)
    if d.cox_factors:
        queue_project(ins, "cox_model", {"what": "cox_model", "factors": list(d.cox_factors), "final": False}, k)  # two actuary-quarters: the model lands with the second
        queue_project(ins, "cox_model", {"what": "cox_model", "factors": list(d.cox_factors)}, k)
    if d.factor_loadings is not None:
        lives = [c for c, ln in ins.products.items() if ln.status == "live"] or [None]
        for i, _ in enumerate(lives):  # one actuary-quarter per live product; the change lands with the last one
            queue_project(ins, "factor_pricing", {"what": "factor_pricing", "loadings": d.factor_loadings, "final": i == len(lives) - 1}, k)
    if "model_upgrade" in d.projects:
        live = [ln for ln in ins.products.values() if ln.status == "live" and ln.model_level < 2]
        if live:
            line = min(live, key=lambda ln: ln.model_level)
            units = 1 if line.model_level == 0 else 2  # products.md §5: level 1 is 1 project, level 2 is 2 more
            for i in range(units):  # the level goes up when the last project finishes
                queue_project(ins, "model_upgrade", {"what": "model_upgrade", "code": line.code, "final": i == units - 1}, k)
    for kind in ("automated_uw", "claims_management", "digital_platform", "treaty_renegotiation"):
        if kind in d.projects and kind not in ins.operations.project_queue:
            queue_project(ins, kind, {"what": kind}, k)
            if kind in programmes.PROGRAMMES:
                one_offs += programmes.PROGRAMMES[kind][1] * cost_index(k, dt, w.ops, rates.price_index(state, k))
    if d.brand_campaign:
        queue_project(ins, "brand_campaign", {"what": "brand_campaign", "spend": d.brand_campaign}, k)
        one_offs += d.brand_campaign
    if "alm_study" in d.projects and "alm_study" not in ins.operations.project_queue:
        queue_project(ins, "alm_study", {"what": "alm_study"}, k)
    if d.asset_strategy is not None:
        ins.asset_strategy = d.asset_strategy
    if d.retention_programme is not None:
        ins.operations.retention = d.retention_programme
    if d.channels_on is not None:
        ins.channels_on = dict(d.channels_on)
    if d.marketing_budget is not None:
        ins.marketing_budget = d.marketing_budget
    if d.marketing_age is not None:
        ins.marketing_age = tuple(float(x) for x in d.marketing_age)
    if d.brand_budget is not None:
        ins.brand_budget = d.brand_budget
    for idx in d.cancel_treaties:
        tr = ins.treaties[idx]
        ins.treaties[idx] = dataclasses.replace(tr, term_steps=max(1, k - tr.start_step))
        ins.assets -= ins.treaty_acct.pop(idx, 0.0)  # a financing treaty cancelled early: the unrecouped allowance is repaid in cash
    if any(tr.reinsurer for tr in d.reinsure):
        book = quote_book(state, ins, k)
    for tr in d.reinsure:
        # the same cover chosen in the old treaty's last quarter is its renewal: it starts when that one ends, so the
        # two never pay out together and the capital requirement already counts it
        start = max([old.start_step + old.term_steps for old in ins.treaties
                     if old.kind == tr.kind and old.products == tr.products and old.start_step + old.term_steps == k + 1] + [tr.start_step])
        if tr.reinsurer:  # the reinsurer writes the terms (the quote the player saw on the Decisions page)
            new = settle(tr, book, ins, rates.prime(state, k), state.config.steps_per_year, k)
        else:
            new = tr
        ins.treaties.append(dataclasses.replace(new, start_step=max(start, k)))
    for r in d.buy_research:  # each purchase is a fresh edition (and a fresh fee); an analyst must digest it before the findings open
        ins.operations.research_bought[r] = k
        queue_project(ins, "report", {"what": "report", "report": r}, k)
    if ins.kind == "human":
        year, quarter = divmod(k - state.start_step, spy)
        if d.budget is not None:
            budget.set_plan(ins, d.budget, year + 1, quarter, spy)
        if one_offs > 0:  # a board that has lost patience will not pay for what was not in the plan
            paid = sum(state.history[j].reports[ins.name].ledger.get("one_offs", 0.0) for j in range(k - quarter, k))
            budget.check_one_off(ins, year + 1, paid + one_offs)
    ins.decisions = d
    return one_offs


def quote_book(state: State, ins: Insurer, k: int) -> Book:
    """The insurer's policies in force as a reinsurer sees them: sum insured, premium, and the year's chance of
    death on the insurer's pricing basis."""
    w, pol, dt = state.world, state.policies, state.config.dt
    spy = state.config.steps_per_year
    mine = pol.in_force & (pol.insurer == ins.id)
    codes = tuple(ins.products)
    if not mine.any():
        z = np.zeros(0)
        return Book(z, z, z, np.zeros(0, int), codes)
    tabs = basis_tables(w, ins.pricing_basis, dt)
    dur = np.minimum(k - pol.entry_q[mine].astype(int), 20 * spy - 1)
    q = tabs.q_step[pol.sex[mine].astype(int), age_index(pol.entry_age[mine]), dur] * spy
    return Book(pol.sum_insured[mine].astype(float), pol.premium[mine].astype(float), np.minimum(q, 1.0), pol.product[mine].astype(int), codes)


def savings_return(state, k) -> float:
    """What ordinary savings pay a year after charges and tax, from the asset yield over the last year (nearest 0.5%)."""
    s = state.world.sim
    y = np.mean([rates.asset_yield(state, max(k - j, 0)) for j in range(state.config.steps_per_year)])
    return round((y - s.savings_fee) * (1 - s.savings_tax) * 200) / 200


def savings_reference(state, k):
    """Premium per R1,000 that would buy the same benefits if the money earned the after-tax return on ordinary savings."""
    w, dt = state.world, state.config.dt
    alt = savings_return(state, k)
    key = ("sav", alt)
    if key not in w.table_cache:
        t = "SA85-90 light" if "SA85-90 light" in w.bases else next(iter(w.bases))
        w.table_cache[key] = equivalence_price_list(basis_tables(w, BasisChoice(t, 1.0, alt), dt), w.sim.price_ref_sum, 0, 0, 0, 0, 0, 0, endowment=True)
    return w.table_cache[key]


def reference_rates(world: World, dt: float, product: str = "level_term") -> np.ndarray:
    """Gbar per R1,000 for [sex, age, term]: the population-basis rate shoppers judge prices against
    (default table, starter loading A-MKT-REFMARGIN). Cached."""
    key = "ref_rates" if product == "level_term" else "ref_rates_" + product
    if key not in world.table_cache:
        table = "SA85-90 light" if "SA85-90 light" in world.bases else next(iter(world.bases))
        s = world.sim
        pa = PricingAssumptions(initial_expense=s.initial_expense, renewal_expense=s.renewal_expense,
                                claim_expense=s.claim_expense, commission_initial=0.5, commission_renewal=0.05,
                                margin=world.market.ref_margin)
        world.table_cache[key] = starter_price_list(world, BasisChoice(table), pa, dt, product)
    return world.table_cache[key]


# ---------------------------------------------------------------------------
# step
# ---------------------------------------------------------------------------


def escalate(state: State, k: int) -> None:
    """Anniversaries of inflation-linked policies with two years or more to run: cover rises by last year's
    inflation (0 to the cap) and the extra cover is charged at the attained-age rate for the rest of the term,
    so the net reserve does not change at that moment."""
    w, pol, dt = state.world, state.policies, state.config.dt
    spy = round(1 / dt)
    if k < spy:
        return
    e = min(w.sim.escalation_cap, max(0.0, rates.price_index(state, k) / rates.price_index(state, k - spy) - 1.0))
    el = k - pol.entry_q.astype(int)
    due = pol.in_force & (pol.escalate == 1) & (el > 0) & (el % spy == 0) & (pol.term_q - el >= 2 * spy)
    for ins in state.insurers.values():
        m = np.flatnonzero(due & (pol.insurer == ins.id))
        if not m.size or ins.status == "ruined":
            continue
        t = basis_tables(w, ins.pricing_basis, dt)
        ti, ai, sx = term_index(pol.term_q[m], spy), age_index(pol.entry_age[m]), pol.sex[m].astype(int)
        A, D = t.A[ti, sx, ai, el[m]], t.D[ti, sx, ai, el[m]]
        a = ins.products["level_term"].assumptions
        extra = e * pol.sum_insured[m].astype(float)
        pol.premium[m] = (pol.premium[m] + extra * A / D / (1.0 - a.margin - a.commission_renewal)).astype(pol.premium.dtype)
        pol.sum_insured[m] = (pol.sum_insured[m] + extra).astype(pol.sum_insured.dtype)


def _by_channel(values: np.ndarray, channel: np.ndarray, mask: np.ndarray) -> np.ndarray:
    return np.bincount(channel[mask], weights=values[mask] if values is not None else None, minlength=2).astype(float)


def step(state: State, decisions: dict[str, Decisions] | None = None) -> tuple[State, dict[str, Report]]:
    if state.game_over:
        raise ValueError("the game is over")
    clear_trait_cache()  # the memoised trait multiplier only lives within one step
    cfg, w, people, pol = state.config, state.world, state.people, state.policies
    k, dt, spy, t = state.step, cfg.dt, cfg.steps_per_year, state.t
    decisions = decisions or {}
    unknown = set(decisions) - set(state.insurers)
    if unknown:
        raise ValueError(f"decisions for unknown insurers: {sorted(unknown)}")
    insurers = list(state.insurers.values())

    # --- A: set-up -------------------------------------------------------
    if k % spy == 0:
        for ins in insurers:
            ins.treaty_ytd.clear()
            ins.exp_last = Experience()
    one_offs: dict[int, float] = {}
    done_projects: dict[int, tuple] = {}
    work: dict[int, dict] = {}  # who did which project
    flows: dict[int, tuple[float, float, float]] = {}
    for ins in insurers:  # dividends and share issues first: the dividend test uses last step's balance sheet
        d = decisions.get(ins.name, Decisions())
        if ins.status == "ruined":
            ins.shareholding.flow_history = (ins.shareholding.flow_history + [(0.0, 0.0)])[-spy:]
            flows[ins.id] = (0.0, 0.0, 0.0)
        else:
            flows[ins.id] = apply_shareholder_levers(ins, d.dividend, d.issue_shares, k, spy)
    for ins in insurers:
        start_of_step(ins)
        accrue_experience(ins, dt)
        if ins.kind == "human" and ins.status != "ruined":  # the rivals pay the market rate, i.e. their pay rise matches wage growth
            # counted from the quarter the player's game starts: the world's warm-up years must not give a rise in the first quarter
            annual_pay_round(ins, k - state.start_step, spy, rates.price_index(state, k), rates.price_index(state, max(k - spy, 0)), w.ops)
        if ins.kind == "human" and ins.status != "ruined":  # only the player's staff is poached and studies (rivals' staff follow fixed rules)
            ins.operations.staff_events = staff_turnover(ins, rng_for(state.seed, k, "staff"), dt, w.ops)
        one_offs[ins.id] = apply_decisions(state, ins, decisions.get(ins.name, Decisions()), k)
        ins.awareness = next_awareness(ins, dt, w.ops)
        ins.adstock = next_adstock(ins, k, dt, w.ops, rates.price_index(state, k))
        work[ins.id] = {}
        done_projects[ins.id] = (
            run_projects(ins, k, spy, lambda payload, ins=ins: _finish_project(state, ins, payload), w.ops, work[ins.id])
            if ins.status != "ruined" else ([], []))
        if ins.status != "ruined":
            one_offs[ins.id] += launches.file_waiting(state, ins, k)
    reserves_start = {ins.id: ins.reserves for ins in insurers}
    free_start = {ins.id: ins.free_assets for ins in insurers}

    # --- B: money in -----------------------------------------------------
    open_ins = [i for i in insurers if i.status == "active"]
    risk = risk_index(state, t)  # hidden: used by the market and lapse draws only
    escalate(state, k)
    new = new_business(state, open_ins, k, {c: savings_reference(state, k) if c == "endowment" else reference_rates(w, dt, c) for c in PRODUCT_CODES}, risk)
    live = pol.in_force.copy()  # in force at the start of the step, new business included
    elapsed0 = k - pol.entry_q.astype(int)
    ages_i = age_index(pol.entry_age)
    step_premium = np.where(live, pol.premium.astype(float) * dt, 0.0)
    renewal_mask = live & (elapsed0 >= spy)
    broker = pol.channel == CHANNELS["broker"]
    product_codes = {ins.id: tuple(ins.products) for ins in insurers}
    tabs_price = {ins.id: basis_tables(w, ins.pricing_basis, dt) for ins in insurers}
    tabs_res = {ins.id: basis_tables(w, ins.reserving_basis, dt) for ins in insurers}

    reports: dict[str, Report] = {}
    money: dict[int, dict] = {}
    for ins in insurers:
        mine = live & (pol.insurer == ins.id)
        newp = mine & (pol.entry_q == k)
        premiums = float(step_premium[mine].sum())
        comm_init = comm_ren = 0.0
        for pi, line in enumerate(ins.products.values()):
            a = line.assumptions
            pm = (pol.product == pi) & broker
            sold = newp & pm  # initial commission: paid up front, held to the legal cap for each policy's term
            paid = broker_rules.paid_rate(a.commission_initial, pol.term_q[sold] / spy, line.code) * pol.premium[sold].astype(float)
            pol.commission_paid[sold] = paid.astype(pol.commission_paid.dtype)
            comm_init += float(paid.sum())
            comm_ren += a.commission_renewal * float(step_premium[renewal_mask & mine & pm].sum())
        commission = comm_init + comm_ren
        n_new, n_mine = int(newp.sum()), int(mine.sum())
        ops, oa, nb = ins.operations, w.ops, new[ins.id]
        ann_prem = float(pol.premium[mine].astype(float).sum())  # the book's annual premium: research fees scale with it
        research = sum(oa.research_fee(r, w.lapse.survey_fee, ann_prem) for r, bought in ops.research_bought.items() if bought == k)
        scale = scale_factor(n_mine, oa)
        led = step_ledger(ins, k, dt, oa, index=rates.price_index(state, k), medical=nb["medical"] * rates.price_index(state, k), in_force=n_mine, scale=scale, commission_initial=comm_init,
                          commission_renewal=comm_ren, research=research, one_offs=one_offs[ins.id],
                          interest=interest_this_step(ins, dt, oa, rates.prime(state, k)))
        expenses = (led["salaries_underwriter"] + led["salaries_operations"] + led["medical_evidence"] + led["outsourcing"]
                    + led["rent"] + led["building_upkeep"] + led["marketing"] + led["one_offs"] + led["retention"])  # programmes (running costs of automated UW etc.) sit in overhead
        overhead = led["salaries_actuary"] + led["head_office"] + led["research"] + led["interest"] + led["programmes"] + led["product_upkeep"]
        ops_cap = effective_staff(ops, oa, "operations") * oa.ops_capacity * scale
        use = {"underwriters": nb["uw_units"] / nb["uw_capacity"] if nb["uw_capacity"] > 0 else float("nan"),
               "operations": n_mine / ops_cap if ops_cap > 0 else float("nan")}
        money[ins.id] = dict(mine=mine, newp=newp, premiums=premiums, commission=commission, expenses=expenses,
                             overhead=overhead, ledger=led, n_new=n_new, n_mine=n_mine, use=use, nb=nb)
    # --- C: deaths -------------------------------------------------------
    m_sel = selection_factor(len(people), pol, k, dt, w.selection) * mortality_level(w, state.seed)
    died, expected_all = w.mortality.draw_deaths(people, t, dt, rng_for(state.seed, k, "deaths"), m_sel)
    died_pol = live & died[pol.person]
    pol.close_deaths(died, k)
    S0 = pol.sum_insured.astype(float)
    dec = np.zeros(len(pol), bool)  # decreasing term policies: the benefit follows a loan balance
    endow = np.zeros(len(pol), bool)  # endowments: a maturity benefit and a surrender value
    fun = np.zeros(len(pol), bool)  # funeral cover: small sums, no medical, a waiting period
    for ins_ in insurers:
        for pi_, code_ in enumerate(product_codes[ins_.id]):
            if code_ == "decreasing_term":
                dec |= (pol.insurer == ins_.id) & (pol.product == pi_)
            elif code_ == "endowment":
                endow |= (pol.insurer == ins_.id) & (pol.product == pi_)
            elif code_ == "funeral":
                fun |= (pol.insurer == ins_.id) & (pol.product == pi_)
    S = S0.copy()  # what a death in this step pays (a decreasing term follows its loan balance)
    wait = waiting_steps(spy)
    if dec.any():
        S[dec] = S0[dec] * benefit_share(pol.term_q[dec], elapsed0[dec], spy)
    inwait = fun & (elapsed0 < wait)  # a death in the waiting period only gets the premiums back
    S[inwait] = pol.premium[inwait].astype(float) * dt * (elapsed0[inwait] + 1)
    q_price = np.zeros(len(pol))
    q_res = np.zeros(len(pol))
    dur_steps = np.minimum(elapsed0, 20 * spy - 1)
    for ins in insurers:
        mine = money[ins.id]["mine"]
        sx = pol.sex[mine].astype(int)
        q_price[mine] = tabs_price[ins.id].q_step[sx, ages_i[mine], dur_steps[mine]]
        q_res[mine] = tabs_res[ins.id].q_step[sx, ages_i[mine], dur_steps[mine]]

    # --- D: exits --------------------------------------------------------
    before = pol.in_force.copy()
    keeps = np.zeros(max(i.id for i in insurers) + 1, bool)
    for i_ in insurers:
        keeps[i_.id] = i_.operations.retention
    lapse_and_expire(pol, k, dt, spy, rng_for(state.seed, k, "lapses"), w.lapse, risk, best_market_rates(open_ins or insurers),
                     keeps[pol.insurer], w.ops.retention_cut, w.ops.retention_eta,
                     [(dec, best_market_rates(open_ins or insurers, "decreasing_term")), (endow, best_market_rates(open_ins or insurers, "endowment")), (fun, best_market_rates(open_ins or insurers, "funeral"))], funeral=fun)
    for ins in insurers:  # bought research arrives this step, after the year's exits
        bought = ins.operations.digest_done  # findings open the step an analyst has digested the report
        for key in ("lapse_survey", "lapse_study"):  # the same industry-wide numbers, as the survey and as the study
            if bought.get(key) == k:
                raw = lapse_survey(pol, k, spy, risk, fun)
                raw["card"] = industry_card(raw, ins, next(iter(ins.products.values())), k, spy, key)
                ins.research_findings[key] = raw
        if bought.get("rate_outlook") == k:
            ins.research_findings["rate_outlook"] = rates.forecast(state)
        for key, fn in (("broker_survey", broker_survey), ("competitor_intel", competitor_intel), ("price_sensitivity", price_sensitivity)):
            if bought.get(key) == k:
                res = fn(state, ins, k)
                ins.research_findings[key] = {"card": res["finding"], "summary": {c: v for c, v in res.items() if c != "finding"}}
        if bought.get("reinsurance_survey") == k:
            res = programmes.reinsurance_survey(state, ins, k, quote_book, rates.prime(state, k))
            ins.research_findings["reinsurance_survey"] = {"card": res["finding"], "summary": {}}
        if bought.get("economic_scenarios") == k:
            res = scenario_report(state, ins, k)
            ins.research_findings["economic_scenarios"] = {"card": res["finding"], "summary": {c: v for c, v in res.items() if c != "finding"}}
        if bought.get("industry_stats") == k:
            ins.research_findings["industry_stats"] = market_overview(state, ins.name)
        if bought.get("expense_survey") == k:
            ins.research_findings["expense_survey"] = expense_survey(state, ins.name)
        for src in SOURCES:  # external mortality data to pool with your own (studies.py)
            if bought.get(src) == k:
                _pool_source(state, ins, src)
    exited = before & ~pol.in_force
    expired = exited & (pol.exit_reason == 3)
    lapsed = exited & (pol.exit_reason == 2)

    # --- E: valuation, results -------------------------------------------
    elapsed_end = k + 1 - pol.entry_q.astype(int)
    S_next = S0.copy()  # what a death in the next step would pay
    if dec.any():
        S_next[dec] = S0[dec] * benefit_share(pol.term_q[dec], np.minimum(elapsed_end[dec], pol.term_q[dec] - 1), spy)
    nw = fun & (elapsed_end < wait)
    S_next[nw] = pol.premium[nw].astype(float) * dt * (elapsed_end[nw] + 1)
    total_in_force_end = int(pol.in_force.sum())
    year_end = state.is_year_end_step
    first_of_year = k - (k % spy)
    for ins in insurers:
        mn = money[ins.id]
        mine, newp = mn["mine"], mn["newp"]
        n_ch = lambda mask: _by_channel(None, pol.channel, mask)  # noqa: E731
        died_m = mine & died_pol
        # reinsurance, with the claims
        res_ins = apply_treaties(ins.treaties, ins.treaty_ytd, k, sum_insured=S[mine], step_premium=step_premium[mine],
                                 product=pol.product[mine], died=died_pol[mine], product_codes=product_codes[ins.id],
                                 first_year=(elapsed0 < spy)[mine], acct=ins.treaty_acct, dt=dt)
        # reserves and strain on the policies that were in force at the start
        V = np.zeros(len(pol))
        for pi, line in enumerate(ins.products.values()):
            sel = mine & (pol.product == pi) & (elapsed_end <= pol.term_q)
            if not sel.any():
                continue
            a = line.assumptions
            V[sel] = reserves(
                tabs_res[ins.id], w.sim.reserve_method, w.sim.zeroise, sex=pol.sex[sel], entry_age=pol.entry_age[sel],
                term_steps=pol.term_q[sel], elapsed=elapsed_end[sel], sum_insured=S0[sel], premium=pol.premium[sel],
                claim_expense=a.claim_expense, renewal_expense=a.renewal_expense, commission_renewal=a.commission_renewal,
                decreasing=dec[sel] if dec[sel].any() else None, endowment=endow[sel] if endow[sel].any() else None, funeral=fun[sel] if fun[sel].any() else None)
        dsar = np.maximum(S_next - V, 0.0)
        eds = float((q_res[mine] * dsar[mine]).sum())
        ads = float(dsar[died_m].sum())
        still = mine & pol.in_force
        # next step's q on the reserving basis, for the SCR
        nxt = np.minimum(elapsed_end, 20 * spy - 1)
        q_next = tabs_res[ins.id].q_step[pol.sex[still].astype(int), ages_i[still], nxt[still]]
        parts = net_scr(ins.treaties, k + 1, q_next, S_next[still], dsar[still], pol.product[still], product_codes[ins.id], spy)  # net of reinsurance
        new_reserves = float(V[still].sum())
        if year_end:  # reserve duration, from revaluing the in-force book at the reserving rate +/- 0.5 points
            def _book_value(i_rate, _ins=ins, _still=still):
                tabs_i = basis_tables(w, BasisChoice(_ins.reserving_basis.table, _ins.reserving_basis.multiplier, i_rate), dt)
                tot = 0.0
                for pi_, line_ in enumerate(_ins.products.values()):
                    sel_ = _still & (pol.product == pi_) & (elapsed_end <= pol.term_q)
                    if not sel_.any():
                        continue
                    a_ = line_.assumptions
                    tot += float(reserves(tabs_i, w.sim.reserve_method, w.sim.zeroise, sex=pol.sex[sel_], entry_age=pol.entry_age[sel_], term_steps=pol.term_q[sel_],
                                          elapsed=elapsed_end[sel_], sum_insured=S0[sel_], premium=pol.premium[sel_], claim_expense=a_.claim_expense,
                                          renewal_expense=a_.renewal_expense, commission_renewal=a_.commission_renewal,
                                          decreasing=dec[sel_] if dec[sel_].any() else None, endowment=endow[sel_] if endow[sel_].any() else None,
                                          funeral=fun[sel_] if fun[sel_].any() else None).sum())
                return tot
            ins.res_duration = reserve_duration(_book_value, ins.reserving_basis.interest)
        end_v = float(V[still & endow].sum())
        scr = capital_requirement(w, ins, parts, mn["ledger"], mn["commission"], end_v, float(pol.premium[still & ~endow].astype(float).sum()), dt)
        ins.scr_parts = {key_: float(x_) for key_, x_ in parts.items()}
        if ins.kind == "human":  # kept so the Decisions page can price a treaty's effect on the SCR before it is bought
            ins.scr_cache = dict(step=k + 1, q_next=q_next, S=S_next[still], dsar=dsar[still], product=pol.product[still], codes=product_codes[ins.id])
        new_reserves = float(V[still].sum())

        mn["re_prem"], mn["re_comm"] = res_ins.premium, res_ins.commission
        claims = float(S[died_m].sum())
        if programmes.live(ins, "claims_management"):  # early-duration claims are investigated: a few per cent are recovered (non-disclosure)
            claims -= programmes.PA.claims_recover * float(S[died_m & (elapsed0 < programmes.PA.claims_years * spy)].sum())
            ins.awareness *= math.exp(-programmes.PA.claims_rep * dt)
        if ins.kind == "human":  # claims luck: what the board does not hold against the player (budget.py)
            table = basis_tables(w, BasisChoice(ins.pricing_basis.table, ins.suggested_m, ins.pricing_basis.interest), dt)
            expected = table.q_step[pol.sex[mine].astype(int), ages_i[mine], dur_steps[mine]] * retained_amount(
                ins.treaties, k, S[mine], pol.product[mine], product_codes[ins.id])
            if programmes.live(ins, "claims_management"):
                expected = expected * np.where(elapsed0[mine] < programmes.PA.claims_years * spy, 1.0 - programmes.PA.claims_recover, 1.0)
            money[ins.id]["death_claims"] = (claims - res_ins.recoveries, float(expected.sum()))
        matured = mine & expired & endow  # the endowment pays its sum insured to the survivors; a lapse pays the surrender value (1 - penalty) x reserve
        surrendered = mine & lapsed & endow
        maturity = float(S0[matured].sum())
        surrender = float(((1.0 - w.sim.surrender_penalty) * np.maximum(V[surrendered], 0.0)).sum())
        expenses = mn["expenses"]  # claims handling is inside the operations salaries
        refund = 0.0  # brokers pay back unearned commission on the policies that lapsed
        for pi, line in enumerate(ins.products.values()):
            gone = mine & lapsed & (pol.product == pi)
            months = (k + 1 - pol.entry_q[gone].astype(int)) * 12 / spy
            refund += float((pol.commission_paid[gone] * broker_rules.refund_share(months, line.code)).sum())
        pre_invest = ins.assets + mn["premiums"] - mn["commission"] + refund - expenses - mn["overhead"] - mn["re_prem"] + mn["re_comm"]
        earned = rates.asset_yield(state, k) - (ALM.giveup if ins.asset_strategy == "matched" else 0.0)  # matched assets earn a little less (A-ALM-GIVEUP)
        invest = pre_invest * ((1 + earned) ** dt - 1)  # the CIR path, not a fixed rate
        ins.assets = pre_invest + invest - claims - maturity - surrender + res_ins.recoveries
        ins.trustee_income += float(V[still & endow].sum()) * ((1 + rates.asset_yield(state, k)) ** dt - 1)  # investment return on endowment reserves: taxed at the trustee rate
        ins.reserves = new_reserves
        ins.annual_cost = (expenses + mn["overhead"]) / dt if dt > 0 else 0.0
        ins.scr = scr
        fin = settle_finance(ins, spy, dt, w.ops)

        # experience: actual and expected deaths on the pricing basis, by channel
        ex = Experience(
            actual_n=n_ch(died_m), expected_n=_by_channel(q_price, pol.channel, mine),
            actual_amt=_by_channel(S, pol.channel, died_m), expected_amt=_by_channel(q_price * S, pol.channel, mine))
        ins.exp_last.add(ex)
        ins.exp_cum.add(ex)
        ins.opening_m = ins.opening_m or ins.pricing_basis.multiplier
        for table in w.bases:  # kept for every table, so changing the pricing table never needs the past recounted
            unit = basis_tables(w, BasisChoice(table, 1.0, ins.pricing_basis.interest), dt)
            expected = unit.q_step[pol.sex[mine].astype(int), ages_i[mine], dur_steps[mine]]
            ins.unit_expected[table] = ins.unit_expected.get(table, 0.0) + float(expected.sum())

        rep = Report(step=k, insurer=ins.id)
        rep.in_force_start = n_ch(mine & (pol.entry_q < k))
        rep.new_business = n_ch(newp)
        rep.new_by_age_band = {lab: int(((new[ins.id]["age"] >= lo) & (new[ins.id]["age"] < hi)).sum()) for lab, lo, hi in AGE_BANDS}
        rep.deaths, rep.lapses, rep.expiries = n_ch(died_m), n_ch(mine & lapsed), n_ch(mine & expired)
        rep.in_force_end = n_ch(still)
        rep.expected_deaths, rep.expected_amount = ex.expected_n, ex.expected_amt
        rep.claims_amount = ex.actual_amt
        rep.ae_count, rep.ae_amount = ex.ae_count(), ex.ae_amount()
        rep.premiums, rep.claims_paid, rep.commission = mn["premiums"], claims + maturity + surrender, mn["commission"]
        rep.expenses, rep.overhead, rep.investment_income = expenses, mn["overhead"], invest
        rep.commission_refund = refund
        rep.net_death_claims, rep.expected_net_claims = mn.get("death_claims", (0.0, 0.0))
        rep.reinsurance_premium, rep.reinsurance_recoveries, rep.reinsurance_commission = mn["re_prem"], res_ins.recoveries, mn["re_comm"]
        rep.eds, rep.ads = eds, ads
        led, ops, oa = dict(mn["ledger"]), ins.operations, w.ops
        led["reinsurance_premium"] = mn["re_prem"]
        led["commission_refund"] = refund
        rep.ledger = led
        alloc = allocate(led, ops, oa)
        counts = {"new_policies": float(mn["n_new"]), "policy_years": mn["n_mine"] * dt, "claims": float(died_m.sum())}
        ops.ledger_history = (ops.ledger_history + [{**{k_: v for k_, v in led.items() if k_ != "reinsurance_premium"}, **alloc, **counts}])[-4:]
        rep.unit_costs = unit_costs(ops.ledger_history)
        a0 = next(iter(ins.products.values())).assumptions
        assumed = a0.initial_expense * counts["new_policies"] + a0.renewal_expense * counts["policy_years"] + a0.claim_expense * counts["claims"]
        rep.unit_costs["expense_result"] = assumed - alloc["initial"] - alloc["renewal"] - alloc["claim"] - alloc["overhead"] - alloc["one_off"]
        n_direct = n_ch(newp)[CHANNELS["direct"]]
        rep.marketing_per_direct_policy = led["marketing"] / n_direct if n_direct > 0 else float("nan")
        rep.lost_sales, rep.declined, rep.capacity_use = mn["nb"]["lost"], mn["nb"]["declined"], mn["use"]
        rep.over_retention, rep.scr_gross, rep.counterparty = mn["nb"]["over_retention"], parts["gross"], parts["counterparty"]
        rep.rated = mn["nb"].get("rated", 0)
        rep.awareness = ins.awareness
        rep.projects_completed, rep.projects_waiting = done_projects[ins.id]
        rep.project_work = work[ins.id]
        rep.reserves_start, rep.reserves_end = reserves_start[ins.id], new_reserves
        rep.free_assets_start = free_start[ins.id]
        notable = np.flatnonzero(died_m & (S >= w.sim.notable_claim))
        rep.notable_claims = [NotableClaim(float(S[i]), int(np.floor(pol.entry_age[i] + (k - pol.entry_q[i]) * dt)),
                                           int(pol.sex[i]), int(pol.channel[i]), int(k - pol.entry_q[i])) for i in notable[:5]]
        rep.market_share = float(still.sum()) / total_in_force_end if total_in_force_end else 0.0
        reports[ins.name] = rep

        # year end: tax, status, A/E, credibility
        past = [state.history[j].reports[ins.name] for j in range(first_of_year, k)] if year_end else []
        if year_end:
            rs = past + [rep]
            pretax = sum(r.premiums + r.investment_income - r.claims_paid - r.commission + r.commission_refund - r.expenses - r.overhead
                         - r.reinsurance_premium + r.reinsurance_recoveries + r.reinsurance_commission for r in rs)
            pretax -= new_reserves - rs[0].reserves_start
            trustee = TRUSTEE_TAX_RATE * ins.trustee_income  # endowment funds pay tax on their investment return, not on profit
            tax, ins.assessed_loss = tax_due(pretax - ins.trustee_income, ins.assessed_loss)
            tax += trustee
            ins.trustee_income = 0.0
            ins.assets -= tax
            rep.ledger["tax"] = tax
            exp_cum = ins.exp_cum
            e_n, a_n = float(exp_cum.expected_n.sum()), float(exp_cum.actual_n.sum())
            ae = exp_cum.ae_count()
            ins.credibility = credibility(e_n)
            ins.suggested_m = suggested_multiplier(ins.opening_m, a_n, ins.unit_expected.get(ins.pricing_basis.table, 0.0), ins.credibility)
            ye = YearEnd(eds=sum(r.eds for r in rs), ads=sum(r.ads for r in rs))
            ye.mortality_profit = ye.eds - ye.ads
            ye.ae_count_cum, ye.ae_amount_cum = ae, exp_cum.ae_amount()
            ye.ae_count_interval = wilson_hilferty_interval(a_n, e_n)
            ye.credibility, ye.suggested_m, ye.tax_paid = ins.credibility, ins.suggested_m, tax
            own = ins.assets - ins.reserves - ins.operations.mortgage - ins.operations.sub_loan
            ye.return_on_capital = (pretax - tax) / own if own > 0 else float("nan")  # profit after interest and tax, on own capital
            ye.profit_after_tax = pretax - tax
            rep.year_end = ye
        ins.status = status_for(ins.assets - ins.operations.mortgage, ins.reserves, ins.free_assets, ins.status)  # ruin ignores the sub loan, not the mortgage
        rep.assets, rep.scr, rep.reserves_end = ins.assets, ins.scr, ins.reserves
        rep.free_assets_end, rep.cover_ratio, rep.status = ins.free_assets, ins.cover_ratio, ins.status
        if year_end and ins.kind == "human":  # the board judges the year's budget before the market prices the shares
            verdict = budget.judge(ins, (k - state.start_step) // spy + 1, rs, ins.status == "supervision")
            if verdict:
                rep.year_end.board = verdict
                ins.shareholding.fired = ins.shareholding.fired or verdict["replaced"]

        # embedded value and share price (shareholders.py)
        v_best, book_w = _v_best(w, ins, pol, still, elapsed_end, S0, dt)
        n_years = outstanding_years(pol.term_q[still], elapsed_end[still], S_next[still], spy)
        sr = embedded_value(net_worth(ins), ins.reserves, v_best, ins.scr, n_years, w.sim.asset_yield, lapse=book_w, savings=float(V[still & endow].sum()))
        sr.dividend, sr.raised, sr.new_shares = flows[ins.id]
        sr.dividend_per_share = sr.dividend / (ins.shareholding.shares - sr.new_shares) if sr.dividend else 0.0
        sr.issue_price = sr.raised / sr.new_shares if sr.new_shares else 0.0
        update_price(ins, sr, spy, w.sim.start_capital, w.sim.asset_yield)
        if year_end and board_fires(ins):
            ins.shareholding.fired = True
        sr.fired = ins.shareholding.fired
        rep.shares = sr

    # published price lists: what every rival can see (observable, nothing hidden)
    published = {i.name: {c: ln.price_list.copy() for c, ln in i.products.items() if ln.status == "live"}
                 for i in insurers if i.status not in ("ruined", "run_off")}
    for name, rep in reports.items():
        rep.rival_premiums = {n: lists for n, lists in published.items() if n != name}

    for ins in insurers:  # the regulator approves: the product can be priced, and put on sale, from next quarter
        for code, x in ins.launches.items():
            if x["stage"] == "approval" and k >= x["ready_step"] and ins.status not in ("ruined", "run_off"):
                x["stage"] = "ready"
                ins.products[code] = new_product_line(state, ins, code)

    # --- F: clock --------------------------------------------------------
    debug = {}
    for ins in insurers:
        book = pol.in_force & (pol.insurer == ins.id)
        fr = people.frailty
        debug[ins.name] = DebugReport(
            k, ins.id, frailty_mean_book=float(fr[pol.person[book]].mean()) if book.any() else float("nan"),
            frailty_mean_population=float(fr[people.alive].mean()))
    progress_traits(people, t, dt, rng_for(state.seed, k, "progression"), w.progression_rates, w.progression)
    people.append(new_entrants(t, dt, cfg.n_lives, w.population, rng_for(state.seed, k, "population")))
    if year_end:
        w.mortality = w.mortality.renormalised(people, t + dt)
    state.history.append(YearRecord(k, {ins.name: ins.decisions or Decisions() for ins in insurers}, reports, debug))
    state.step = k + 1
    humans = [i for i in insurers if i.kind == "human"]
    state.game_over = (state.step >= cfg.n_steps or all(i.status == "ruined" for i in insurers)
                       or (bool(humans) and all(i.shareholding.fired or i.status == "ruined" for i in humans)))
    clear_trait_cache()
    return state, reports
