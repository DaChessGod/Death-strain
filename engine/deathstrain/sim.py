"""sim.py: new_game and step (one insurer or several), in the order of game-loop.md §4.

Claude-assisted (13 Dec 2026): written in the "Merge batch and build the game loop" thread to
Devon's answers (reserves, new business, expenses, reinsurance, starter product). Logged in
docs/AUTHORSHIP.md.

`step(state, decisions)` changes the State in place (use State.copy() to keep a copy) and returns
(state, reports). One step is dt years (a quarter). Order in a step:
  A  apply decisions (reinsurance, price lists, launches, bases, channels, marketing)
  B  new business (stub buyer, see below), premiums, commission, expenses, reinsurance premium,
     interest on assets
  C  deaths for everyone alive, claims, reinsurance recoveries, experience (A and E)
  D  expiries and lapses
  E  reserves, death strain, SCR, tax at year end, status, A/E and credibility at year end, reports
  F  trait progression, new 18-year-olds, yearly renormalisation of the mortality model, clock

Stubs until the real modules exist (all A-SIM / A-STUB assumptions in world.py and policies.py):
  - new business: a fixed share of eligible uninsured adults buys each step, spread evenly over
    the insurers that are open for business (market.py replaces this);
  - expenses: actual cost per new policy, per policy per year, per claim, plus a fixed overhead
    (operations.py replaces this);
  - lapses: flat rate (lapses.py replaces this).
Decision fields not applied yet (operations.py, projects): hire, fire, underwriting,
move_office_to, buy_office, borrow_*, standby_limit, sign_broker, buy_research, projects,
consumer_research, marketing_split. Bases change at once (no Pricing/Valuation project delay yet).

Pricing uses the pricing basis; A/E and credibility compare with the PRICING basis (m is the
multiplier the player changes); death strain, reserves and SCR use the RESERVING basis.
"""

from __future__ import annotations

import dataclasses

import numpy as np

from deathstrain.capital import scr_proxy, status_for, tax_due
from deathstrain.experience import credibility, suggested_multiplier, wilson_hilferty_interval
from deathstrain.game_state import (
    BasisChoice, DebugReport, Decisions, Insurer, NotableClaim, PRICE_AGES, PRICE_TERMS, PricingAssumptions,
    ProductLine, Report, State, YearEnd, YearRecord, Experience,
)
from deathstrain.mortality import build_mortality_model
from deathstrain.policies import CHANNELS, Policies, selection_factor, stub_lapse_and_expire
from deathstrain.population import draw_population, new_entrants
from deathstrain.progression import progress_traits
from deathstrain.reinsurance import apply_treaties
from deathstrain.state import GameConfig, rng_for
from deathstrain.valuation import (
    BasisTables, age_index, build_basis_tables, equivalence_price_list, reserves, term_index,
)
from deathstrain.world import World, WorldInputs

PRODUCT_CODES = ("level_term",)
DOT_RATIO = 50
AGE_BANDS = (("18-29", 18, 30), ("30-39", 30, 40), ("40-49", 40, 50), ("50-64", 50, 200))


def basis_tables(world: World, choice: BasisChoice, dt: float) -> BasisTables:
    key = (choice.table, choice.multiplier, choice.interest, dt)
    if key not in world.table_cache:
        if choice.table not in world.bases:
            raise ValueError(f"unknown table {choice.table!r}; known: {sorted(world.bases)}")
        world.table_cache[key] = build_basis_tables(world.bases[choice.table], choice.multiplier,
                                                    choice.interest, dt)
    return world.table_cache[key]


def starter_price_list(world: World, basis: BasisChoice, pa: PricingAssumptions, dt: float) -> np.ndarray:
    return equivalence_price_list(
        basis_tables(world, basis, dt), world.sim.price_ref_sum, pa.initial_expense, pa.renewal_expense,
        pa.claim_expense, pa.commission_initial, pa.commission_renewal, pa.margin)


def new_game(config: GameConfig, seed: int, inputs: WorldInputs, names: tuple[str, ...] = ("You",),
             default_basis: str | None = None) -> State:
    """Step 0: draw the population, calibrate mortality, create insurers from scratch.

    Each insurer gets starting capital, one live product (level_term) with a starter price list from
    the equivalence premium on the default basis, and no policies.
    """
    people = draw_population(config.n_lives, inputs.population, rng_for(seed, 0, "population"))
    model = build_mortality_model(people, inputs.wpp_tables, inputs.e0_targets)
    world = World(model, inputs.population, inputs.progression_rates, inputs.progression, dict(inputs.bases),
                  inputs.selection, inputs.stub, inputs.sim)
    table = default_basis or ("SA85-90 light" if "SA85-90 light" in world.bases else next(iter(world.bases)))
    basis = BasisChoice(table)
    pa = PricingAssumptions(
        initial_expense=inputs.sim.initial_expense, renewal_expense=inputs.sim.renewal_expense,
        claim_expense=inputs.sim.claim_expense, commission_initial=0.5, commission_renewal=0.05,
        margin=inputs.sim.starter_margin)
    price_list = np.full((2, PRICE_AGES.size, len(PRICE_TERMS)), np.nan)
    insurers = {}
    for i, name in enumerate(names):
        if name in insurers:
            raise ValueError(f"duplicate insurer name {name!r}")
        line = ProductLine("level_term", marketing_share=1.0, assumptions=pa)
        line.price_list = starter_price_list(world, basis, pa, config.dt)
        insurers[name] = Insurer(i, name, "human" if i == 0 else "naive_bot", pricing_basis=basis,
                                 reserving_basis=basis, products={"level_term": line},
                                 assets=inputs.sim.start_capital)
    dot_rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(0, 99)))
    dots = np.sort(dot_rng.choice(len(people), size=len(people) // DOT_RATIO, replace=False)).astype(np.int32)
    state = State(config, seed, people, Policies.empty(), insurers, 0, [], dots, False, world=world)
    state.check()
    return state


# ---------------------------------------------------------------------------
# A: decisions
# ---------------------------------------------------------------------------


def apply_decisions(state: State, ins: Insurer, d: Decisions, k: int) -> None:
    if ins.status == "ruined":
        return
    for code, pd in d.products.items():
        if code not in ins.products:
            raise ValueError(f"{ins.name} has no product {code!r}")
        line = ins.products[code]
        for attr in ("price_list", "assumptions", "criterion", "lapses_in_pricing"):
            value = getattr(pd, attr)
            if value is not None:
                setattr(line, attr, value.copy() if attr == "price_list" else value)
    for code in d.launches:
        if code not in PRODUCT_CODES:
            raise ValueError(f"unknown product {code!r}; known: {PRODUCT_CODES}")
        if code in ins.products:
            raise ValueError(f"{ins.name} already has {code!r}")
        n = state.world.sim.launch_steps
        ins.products[code] = ProductLine(code, status="launching", launch_countdown=n)
    if d.pricing_basis is not None:
        basis_tables(state.world, d.pricing_basis, state.config.dt)  # fails early on an unknown table
        ins.pricing_basis = d.pricing_basis
    if d.reserving_basis is not None:
        basis_tables(state.world, d.reserving_basis, state.config.dt)
        ins.reserving_basis = d.reserving_basis
    if d.channels_on is not None:
        ins.channels_on = dict(d.channels_on)
    if d.marketing_budget is not None:
        ins.marketing_budget = d.marketing_budget
    for idx in d.cancel_treaties:
        tr = ins.treaties[idx]
        ins.treaties[idx] = dataclasses.replace(tr, term_steps=max(1, k - tr.start_step))
    for tr in d.reinsure:
        ins.treaties.append(dataclasses.replace(tr, start_step=max(tr.start_step, k)))
    ins.decisions = d


# ---------------------------------------------------------------------------
# B: new business (stub)
# ---------------------------------------------------------------------------


def _new_business(state: State, open_ins: list[Insurer], k: int) -> dict[int, dict]:
    """Write this step's new policies. Returns {insurer id: {"channel": array, "age": array}}."""
    cfg, w, people, pol = state.config, state.world, state.people, state.policies
    out = {ins.id: {"channel": np.zeros(0, int), "age": np.zeros(0)} for ins in state.insurers.values()}
    if not open_ins:
        return out
    n = len(people)
    t = state.t
    age = people.age(t)
    covered = pol.count_by_person(n) > 0
    eligible = people.alive & ~covered & (age >= 18) & (np.floor(age) <= w.sim.max_buy_age)
    rng = rng_for(state.seed, k, "demand")
    u_buy, u_chan, u_ins, u_prod, u_sa, u_term = (rng.random(n) for _ in range(6))
    who = np.flatnonzero(eligible & (u_buy < w.stub.buy_share))
    if not who.size:
        return out
    ins_pick = np.minimum((u_ins[who] * len(open_ins)).astype(int), len(open_ins) - 1)
    chan = np.where(u_chan[who] < w.stub.broker_share, CHANNELS["broker"], CHANNELS["direct"])
    sa = np.asarray(w.sim.sum_insured_choices)[np.searchsorted(np.cumsum(w.sim.sum_insured_probs), u_sa[who], side="right").clip(0, len(w.sim.sum_insured_choices) - 1)]
    terms = np.asarray(w.sim.term_choices)[np.searchsorted(np.cumsum(w.sim.term_probs), u_term[who], side="right").clip(0, len(w.sim.term_choices) - 1)]
    ai = age_index(age[who])
    sex = people.sex[who].astype(int)
    ti = term_index(terms * cfg.steps_per_year, cfg.steps_per_year)
    cols = {c: [] for c in ("person", "insurer", "channel", "entry_age", "sex", "term_q", "sum_insured", "product", "premium")}
    for j, ins in enumerate(open_ins):
        live = [(pi, line) for pi, line in enumerate(ins.products.values()) if line.status == "live"]
        mine = ins_pick == j
        if not live or not mine.any():
            continue
        prod = np.minimum((u_prod[who] * len(live)).astype(int), len(live) - 1)
        for lj, (pi, line) in enumerate(live):
            m = mine & (prod == lj) & np.array([ins.channels_on[c] for c in ("broker", "direct")])[chan]
            if not m.any():
                continue
            rate = line.price_list[sex[m], ai[m], ti[m]]
            ok = ~np.isnan(rate)
            idx = np.flatnonzero(m)[ok]
            if not idx.size:
                continue
            for c, v in (("person", who[idx]), ("insurer", ins.id), ("channel", chan[idx]),
                         ("entry_age", age[who[idx]]), ("sex", sex[idx]),
                         ("term_q", terms[idx] * cfg.steps_per_year), ("sum_insured", sa[idx]),
                         ("product", pi), ("premium", rate[ok] * sa[idx] / 1000.0)):
                cols[c].append(np.broadcast_to(v, idx.size))
            out[ins.id]["channel"], out[ins.id]["age"] = (
                np.concatenate([out[ins.id]["channel"], chan[idx]]), np.concatenate([out[ins.id]["age"], age[who[idx]]]))
    if cols["person"]:
        pol.add(entry_q=k, **{c: np.concatenate(v) for c, v in cols.items()})
    return out


# ---------------------------------------------------------------------------
# step
# ---------------------------------------------------------------------------


def _by_channel(values: np.ndarray, channel: np.ndarray, mask: np.ndarray) -> np.ndarray:
    return np.bincount(channel[mask], weights=values[mask] if values is not None else None, minlength=2).astype(float)


def step(state: State, decisions: dict[str, Decisions] | None = None) -> tuple[State, dict[str, Report]]:
    if state.game_over:
        raise ValueError("the game is over")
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
    for ins in insurers:
        apply_decisions(state, ins, decisions.get(ins.name, Decisions()), k)
    for ins in insurers:  # products finish launching
        for line in ins.products.values():
            if line.status == "launching":
                line.launch_countdown -= 1
                if line.launch_countdown == 0:
                    line.status = "live"
    reserves_start = {ins.id: ins.reserves for ins in insurers}
    free_start = {ins.id: ins.free_assets for ins in insurers}

    # --- B: money in -----------------------------------------------------
    open_ins = [i for i in insurers if i.status == "active"]
    new = _new_business(state, open_ins, k)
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
        commission = 0.0
        for pi, line in enumerate(ins.products.values()):
            a = line.assumptions
            pm = (pol.product == pi) & broker
            commission += a.commission_initial * float(pol.premium[newp & pm].astype(float).sum())
            commission += a.commission_renewal * float(step_premium[renewal_mask & mine & pm].sum())
        n_new, n_mine = int(newp.sum()), int(mine.sum())
        sim = w.sim
        expenses = (sim.initial_expense * n_new + sim.renewal_expense * dt * n_mine + ins.marketing_budget)
        overhead = sim.overhead * dt
        money[ins.id] = dict(mine=mine, newp=newp, premiums=premiums, commission=commission, expenses=expenses,
                             overhead=overhead)
    # --- C: deaths -------------------------------------------------------
    m_sel = selection_factor(len(people), pol, k, dt, w.selection)
    died, expected_all = w.mortality.draw_deaths(people, t, dt, rng_for(state.seed, k, "deaths"), m_sel)
    died_pol = live & died[pol.person]
    pol.close_deaths(died, k)
    S = pol.sum_insured.astype(float)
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
    stub_lapse_and_expire(pol, k, dt, rng_for(state.seed, k, "lapses"), w.stub)
    exited = before & ~pol.in_force
    expired = exited & (pol.exit_reason == 3)
    lapsed = exited & (pol.exit_reason == 2)

    # --- E: valuation, results -------------------------------------------
    elapsed_end = k + 1 - pol.entry_q.astype(int)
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
                                 product=pol.product[mine], died=died_pol[mine], product_codes=product_codes[ins.id])
        # reserves and strain on the policies that were in force at the start
        V = np.zeros(len(pol))
        for pi, line in enumerate(ins.products.values()):
            sel = mine & (pol.product == pi) & (elapsed_end <= pol.term_q)
            if not sel.any():
                continue
            a = line.assumptions
            V[sel] = reserves(
                tabs_res[ins.id], w.sim.reserve_method, w.sim.zeroise, sex=pol.sex[sel], entry_age=pol.entry_age[sel],
                term_steps=pol.term_q[sel], elapsed=elapsed_end[sel], sum_insured=S[sel], premium=pol.premium[sel],
                claim_expense=a.claim_expense, renewal_expense=a.renewal_expense, commission_renewal=a.commission_renewal)
        dsar = np.maximum(S - V, 0.0)
        eds = float((q_res[mine] * dsar[mine]).sum())
        ads = float(dsar[died_m].sum())
        still = mine & pol.in_force
        # next step's q on the reserving basis, for the SCR
        nxt = np.minimum(elapsed_end, 20 * spy - 1)
        q_next = tabs_res[ins.id].q_step[pol.sex[still].astype(int), ages_i[still], nxt[still]]
        scr = scr_proxy(q_next, dsar[still])
        new_reserves = float(V[still].sum())

        mn["re_prem"], mn["re_comm"] = res_ins.premium, res_ins.commission
        claims = float(S[died_m].sum())
        claim_costs = w.sim.claim_expense * int(died_m.sum())
        expenses = mn["expenses"] + claim_costs
        pre_invest = ins.assets + mn["premiums"] - mn["commission"] - expenses - mn["overhead"] - mn["re_prem"] + mn["re_comm"]
        invest = pre_invest * ((1 + w.sim.asset_yield) ** dt - 1)
        ins.assets = pre_invest + invest - claims + res_ins.recoveries
        ins.reserves = new_reserves
        ins.scr = scr

        # experience: actual and expected deaths on the pricing basis, by channel
        ex = Experience(
            actual_n=n_ch(died_m), expected_n=_by_channel(q_price, pol.channel, mine),
            actual_amt=_by_channel(S, pol.channel, died_m), expected_amt=_by_channel(q_price * S, pol.channel, mine))
        ins.exp_last.add(ex)
        ins.exp_cum.add(ex)

        rep = Report(step=k, insurer=ins.id)
        rep.in_force_start = n_ch(mine & (pol.entry_q < k))
        rep.new_business = n_ch(newp)
        rep.new_by_age_band = {lab: int(((new[ins.id]["age"] >= lo) & (new[ins.id]["age"] < hi)).sum()) for lab, lo, hi in AGE_BANDS}
        rep.deaths, rep.lapses, rep.expiries = n_ch(died_m), n_ch(mine & lapsed), n_ch(mine & expired)
        rep.in_force_end = n_ch(still)
        rep.expected_deaths, rep.expected_amount = ex.expected_n, ex.expected_amt
        rep.claims_amount = ex.actual_amt
        rep.ae_count, rep.ae_amount = ex.ae_count(), ex.ae_amount()
        rep.premiums, rep.claims_paid, rep.commission = mn["premiums"], claims, mn["commission"]
        rep.expenses, rep.overhead, rep.investment_income = expenses, mn["overhead"], invest
        rep.reinsurance_premium, rep.reinsurance_recoveries, rep.reinsurance_commission = mn["re_prem"], res_ins.recoveries, mn["re_comm"]
        rep.eds, rep.ads = eds, ads
        rep.ledger = {"commission_initial": mn["commission"], "marketing": ins.marketing_budget,
                      "reinsurance_premium": mn["re_prem"], "one_offs": 0.0}
        rep.reserves_start, rep.reserves_end = reserves_start[ins.id], new_reserves
        rep.free_assets_start = free_start[ins.id]
        rep.lost_sales = 0
        notable = np.flatnonzero(died_m & (S >= w.sim.notable_claim))
        rep.notable_claims = [NotableClaim(float(S[i]), int(np.floor(pol.entry_age[i] + (k - pol.entry_q[i]) * dt)),
                                           int(pol.sex[i]), int(pol.channel[i]), int(k - pol.entry_q[i])) for i in notable[:5]]
        rep.market_share = float(still.sum()) / total_in_force_end if total_in_force_end else 0.0
        reports[ins.name] = rep

        # year end: tax, status, A/E, credibility
        past = [state.history[j].reports[ins.name] for j in range(first_of_year, k)] if year_end else []
        if year_end:
            rs = past + [rep]
            pretax = sum(r.premiums + r.investment_income - r.claims_paid - r.commission - r.expenses - r.overhead
                         - r.reinsurance_premium + r.reinsurance_recoveries + r.reinsurance_commission for r in rs)
            pretax -= new_reserves - rs[0].reserves_start
            tax, ins.assessed_loss = tax_due(pretax, ins.assessed_loss)
            ins.assets -= tax
            rep.ledger["tax"] = tax
            exp_cum = ins.exp_cum
            e_n, a_n = float(exp_cum.expected_n.sum()), float(exp_cum.actual_n.sum())
            ae = exp_cum.ae_count()
            ins.credibility = credibility(e_n)
            ins.suggested_m = suggested_multiplier(ins.pricing_basis.multiplier, ae, ins.credibility)
            ye = YearEnd(eds=sum(r.eds for r in rs), ads=sum(r.ads for r in rs))
            ye.mortality_profit = ye.eds - ye.ads
            ye.ae_count_cum, ye.ae_amount_cum = ae, exp_cum.ae_amount()
            ye.ae_count_interval = wilson_hilferty_interval(a_n, e_n)
            ye.credibility, ye.suggested_m, ye.tax_paid = ins.credibility, ins.suggested_m, tax
            rep.year_end = ye
        ins.status = status_for(ins.assets, ins.reserves, ins.free_assets, ins.status)
        rep.assets, rep.scr, rep.reserves_end = ins.assets, ins.scr, ins.reserves
        rep.free_assets_end, rep.cover_ratio, rep.status = ins.free_assets, ins.cover_ratio, ins.status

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
    state.game_over = state.step >= cfg.n_steps or all(i.status == "ruined" for i in insurers)
    return state, reports
