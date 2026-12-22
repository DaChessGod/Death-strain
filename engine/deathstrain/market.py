"""market.py: who shops, who they can reach, and which insurer they buy from (spec §5).

Claude-assisted (13 Dec 2026): written in the "Build market, lapses and rival bots" thread to Devon's
answers (price drives only insurer choice and buy / don't buy; product, sum insured and term come from a
fixed demand profile). Logged in docs/AUTHORSHIP.md.

Each step, every uninsured adult aged 18 to max_buy_age is "in the market" with probability
1-(1-s)^dt. Each shopper is reached by a channel with a probability that depends on income band
(and, for direct, age); an insurer is on the shopper's menu if it has the product live, has the
channel switched on and reaches them through it, and has a rate in the price list. Utility of insurer j:

    V_ij = beta0 - beta_P ln(G_ij / Gbar_i) + beta_B B_j + kappa ln(q_i / qbar_cell(i))      V_i0 = 0

P(i -> j) = exp(V_ij) / (1 + sum_k exp(V_ik)), drawn with ONE uniform per person and cumulative
probabilities. ln(q_i / qbar) is the person's hidden risk against the average person of the same sex and
age: kappa > 0 is the ONLY place anti-selection enters, so the book's mortality rises above the
population's by itself when kappa > 0 and not when kappa = 0. Nothing here reads a policyholder's
hidden risk after the sale.

Operations (operations.py): direct reach is scaled by each insurer's marketing budget, 1 - exp(-M/M0);
the broker channel needs a signed agreement; applications go through underwriting (underwriter time
runs out in random order, then declines above a visible-multiplier threshold).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from deathstrain.commission import paid_by_term
from deathstrain.factors import loading_factor
from deathstrain.game_state import PRICE_TERMS, Insurer, State
from deathstrain.launches import product_trust
from deathstrain.operations import UW_CODE, broker_open, choose_levels, marketing_factor_by_age, crowding, scale_factor, trust, underwrite
from deathstrain.policies import CHANNELS
from deathstrain import programmes, rates
from deathstrain.reinsurers import retained_amount, retention_limit
from deathstrain.state import assumption, rng_for
from deathstrain.valuation import age_index, term_index


@dataclass(frozen=True)
class MarketAssumptions:
    shop_share: float = assumption(0.08, "A-MKT-SHOP", "Share of uninsured adults in the market each year (s)")
    reach_broker: tuple = assumption((0.02, 0.10, 0.25, 0.45, 0.60), "A-MKT-REACHB", "Broker reach by income band 1 to 5")
    reach_direct: tuple = assumption((0.15, 0.20, 0.25, 0.30, 0.35), "A-MKT-REACHD", "Direct reach by income band 1 to 5")
    direct_old_age: float = assumption(55.0, "A-MKT-OLDAGE", "Age from which direct reach is cut")
    direct_old_factor: float = assumption(0.6, "A-MKT-OLDFAC", "Factor on direct reach at and above that age")
    beta0: float = assumption(-1.0, "A-MKT-B0", "Logit intercept: the taste for cover at the reference price")
    end_beta_price: float = assumption(10.0, "A-MKT-ENDBETA", "Price sensitivity of endowment buyers: they compare the premium with saving elsewhere (judgement)")
    end_beta0: float = assumption(0.9, "A-MKT-ENDBETA0", "Appeal of an endowment priced exactly at the savings alternative (judgement)")
    beta_price: float = assumption(3.0, "A-MKT-BP", "Logit price sensitivity (on ln of price over reference price)")
    beta_brand: float = assumption(0.0, "A-MKT-BB", "Logit weight on brand strength (all insurers 0 in the demo)")
    kappa: float = assumption(0.3, "A-MKT-KAPPA", "Self-knowledge: weight of own hidden risk in the decision (0 to 1)")
    beta_commission: float = assumption(0.8, "A-MKT-BCOMM", "Broker reach elasticity to first-year commission relative to the market average (+10% commission, about +8% broker reach)")
    comm_clip: float = assumption(1.5, "A-MKT-COMMCLIP", "The commission effect on broker reach is held between 1/x and x (brokers cannot be bought without limit)")
    end_share: float = assumption(0.20, "A-MKT-PEND", "Share of income bands 4 and 5 who want a savings product (endowment) when an insurer sells it")
    fun_share: float = assumption(0.40, "A-MKT-PFUN", "Share of income bands 1 to 3 who want funeral cover when an insurer sells it (they buy no level term instead)")
    dec_share: float = assumption(0.35, "A-MKT-PDEC", "Share of home-loan holders who want bond cover (decreasing term) when an insurer sells it; they buy no level term instead")
    broker_pref: float = assumption(0.5, "A-MKT-BPREF", "Chance of buying through the broker when both channels reach the person")
    product_mix: tuple = assumption((("level_term", 1.0),), "A-MKT-PMIX", "Demand for each product type among buyers")
    sa_probs_by_band: tuple = assumption(
        ((0.70, 0.25, 0.05, 0.00, 0.00), (0.50, 0.35, 0.13, 0.02, 0.00), (0.40, 0.35, 0.20, 0.04, 0.01),
         (0.25, 0.35, 0.30, 0.09, 0.01), (0.15, 0.30, 0.35, 0.18, 0.02)),
        "A-MKT-SA", "Probability of each sum insured (sim.sum_insured_choices) by income band 1 to 5")
    term_age_cuts: tuple = assumption((35.0, 50.0), "A-MKT-TERMCUT", "Ages that split the term-demand groups")
    term_probs_by_age: tuple = assumption(
        ((0.2, 0.3, 0.5), (0.3, 0.3, 0.4), (0.6, 0.3, 0.1)),
        "A-MKT-TERMP", "Probability of each term (sim.term_choices) for the three age groups")
    ref_margin: float = assumption(0.15, "A-MKT-REFMARGIN", "Loading in the reference price Gbar (the population-basis rate)")

    def __post_init__(self) -> None:
        if not 0 <= self.shop_share <= 1 or not 0 <= self.kappa <= 1:
            raise ValueError("shop_share and kappa must be between 0 and 1")
        if len(self.reach_broker) != 5 or len(self.reach_direct) != 5 or len(self.sa_probs_by_band) != 5:
            raise ValueError("reach and sum-insured tables need one entry per income band (5)")
        if abs(sum(p for _, p in self.product_mix) - 1) > 1e-9:
            raise ValueError("product_mix must add up to 1")
        for row in (*self.sa_probs_by_band, *self.term_probs_by_age):
            if abs(sum(row) - 1) > 1e-9:
                raise ValueError("every sum-insured and term probability row must add up to 1")


def risk_index(state: State, t: float) -> np.ndarray:
    """ln(q_i / mean q of alive people of the same sex and age last birthday), 0 for the dead.

    q_i is the true death probability this step with no selection discount. Hidden: only the market
    and lapse draws read it, never a report."""
    people, w, dt = state.people, state.world, state.config.dt
    q = w.mortality.probabilities(people, t, dt)
    alive = people.alive
    cell = people.sex.astype(int) * 400 + np.floor(people.age(t)).astype(int).clip(0, 399)
    n_cell = np.bincount(cell[alive], minlength=800).astype(float)
    sum_q = np.bincount(cell[alive], weights=q[alive], minlength=800)
    mean_q = np.divide(sum_q, n_cell, out=np.ones(800), where=n_cell > 0)
    ratio = np.maximum(q, 1e-12) / np.maximum(mean_q[cell], 1e-12)
    return np.where(alive, np.log(ratio), 0.0)


def _pick(u: np.ndarray, probs: np.ndarray) -> np.ndarray:
    """Index of the first cumulative probability above u, row by row (probs is n x k)."""
    return np.minimum((u[:, None] >= np.cumsum(probs, axis=1)).sum(axis=1), probs.shape[1] - 1)


def choice_probabilities(price: np.ndarray, ref: np.ndarray, risk: np.ndarray, ma: MarketAssumptions,
                         brand: np.ndarray | None = None, savings: np.ndarray | None = None) -> np.ndarray:
    """P(i -> j) for the shoppers' menus. price is n x J rates (NaN = not offered), ref and risk are
    length n. Returns n x J, so 1 - row sum is the chance of buying nothing. `savings` marks the shoppers
    who want an endowment: they judge value against saving elsewhere, so they are far more price-sensitive."""
    offered = ~np.isnan(price)
    b = np.zeros(price.shape) if brand is None else np.broadcast_to(brand, price.shape)
    with np.errstate(invalid="ignore", divide="ignore"):
        bp = np.where(savings, ma.end_beta_price, ma.beta_price)[:, None] if savings is not None else ma.beta_price
        b0 = np.where(savings, ma.end_beta0, ma.beta0)[:, None] if savings is not None else ma.beta0
        v = b0 - bp * np.log(price / ref[:, None]) + ma.beta_brand * b + ma.kappa * risk[:, None]
    e = np.where(offered, np.exp(np.where(offered, v, 0.0)), 0.0)
    return e / (1.0 + e.sum(axis=1, keepdims=True))


def commission_factor(ma: MarketAssumptions, commission: float, reference: float) -> float:
    """Brokers steer clients to whoever pays more: broker reach is multiplied by (your first-year commission / market average) ^ beta_C."""
    if reference <= 0 or commission <= 0:
        return 1.0 if reference <= 0 else 1.0 / ma.comm_clip
    return float(np.clip((commission / reference) ** ma.beta_commission, 1.0 / ma.comm_clip, ma.comm_clip))


def new_business(state: State, open_ins: list[Insurer], k: int, ref_rates: "np.ndarray | dict[str, np.ndarray]",
                 risk: np.ndarray, *, rng: "np.random.Generator | None" = None, index: float | None = None,
                 write_for: "set[int] | None" = None) -> dict[int, dict]:
    """Write this step's new policies. Returns {insurer id: {"channel": array, "age": array, "lost": n,
    "declined": n, "medical": rand, "uw_units": x, "uw_capacity": x}}.

    ref_rates is the reference price list [sex, age 18..65, term] (Gbar per R1,000); risk comes from
    risk_index. Draws: one stream per decision, each of length n people, so a person's draws don't move
    when others are added.

    The forecast (forecast.py) passes its own `rng` (so it never uses the game's draws), today's price
    level `index` (so it never reads a later one) and `write_for`, the insurers whose sales it wants
    (the others still compete for the shoppers, but their applications are not underwritten or written).
    """
    cfg, w, people, pol = state.config, state.world, state.people, state.policies
    ma, sim = w.market, w.sim
    out = {ins.id: {"channel": np.zeros(0, int), "age": np.zeros(0), "lost": 0, "declined": 0, "rated": 0, "medical": 0.0, "over_retention": 0,
                    "uw_units": 0.0, "uw_capacity": 0.0} for ins in state.insurers.values()}
    if not open_ins:
        return out
    n, t, dt = len(people), state.t, cfg.dt
    age = people.age(t)
    uninsured = pol.count_by_person(n) == 0
    eligible = people.alive & uninsured & (age >= 18) & (np.floor(age) <= sim.max_buy_age)
    rng = rng_for(state.seed, k, "demand") if rng is None else rng
    price_level = rates.price_index(state, k) if index is None else index
    u = {name: rng.random(n) for name in ("shop", "reach_b", "reach_d", "choice", "chan", "prod", "sa", "term", "uw", "uwc")}
    who = np.flatnonzero(eligible & (u["shop"] < 1 - (1 - ma.shop_share) ** dt))
    if not who.size:
        return out

    band = people.income_band[who].astype(int) - 1
    a = age[who]
    reach_d = np.asarray(ma.reach_direct)[band] * np.where(a >= ma.direct_old_age, ma.direct_old_factor, 1.0)
    reach_b = np.asarray(ma.reach_broker)[band]

    # demand profile: product type, sum insured, term (price plays no part)
    codes = [c for c, _ in ma.product_mix]
    prod_code = np.asarray(codes)[_pick(u["prod"][who], np.tile([p for _, p in ma.product_mix], (who.size, 1)))]
    cover_index = round(price_level, 1)  # new cover keeps up with prices since the game began
    sa = cover_index * np.asarray(sim.sum_insured_choices)[_pick(u["sa"][who], np.asarray(ma.sa_probs_by_band)[band])]
    group = np.searchsorted(ma.term_age_cuts, a, side="right")
    terms = np.asarray(sim.term_choices)[_pick(u["term"][who], np.asarray(ma.term_probs_by_age)[group])]
    sex = people.sex[who].astype(int)
    ai = age_index(a)
    ti = term_index(terms * cfg.steps_per_year, cfg.steps_per_year)
    ref_by = ref_rates if isinstance(ref_rates, dict) else {"level_term": ref_rates}
    sold = {c for i in open_ins for c, ln in i.products.items() if ln.status == "live"}
    if "decreasing_term" in sold and "decreasing_term" in ref_by:  # home-loan holders want bond cover where someone sells it
        want = people.home_loan[who] & (u["prod"][who] < ma.dec_share)
        prod_code = np.where(want, "decreasing_term", prod_code)
    if "endowment" in sold and "endowment" in ref_by:  # the better off put some money into savings cover
        saver = (band >= 3) & (u["prod"][who] > 1.0 - ma.end_share) & (prod_code != "decreasing_term")
        prod_code = np.where(saver, "endowment", prod_code)
    if "funeral" in sold and "funeral" in ref_by:  # lower incomes: small sums, no medical
        low = (band <= 2) & (u["prod"][who] > 1.0 - ma.fun_share) & (prod_code == "level_term")
        prod_code = np.where(low, "funeral", prod_code)
        sa = np.where(prod_code == "funeral", cover_index * np.asarray(sim.funeral_sums)[np.minimum((u["sa"][who] * len(sim.funeral_sums)).astype(int), len(sim.funeral_sums) - 1)], sa)
    ref = np.full(who.size, np.nan)
    for code, table in ref_by.items():
        m_ = prod_code == code
        ref[m_] = table[sex[m_], ai[m_], ti[m_]]
    ref = np.where(np.isnan(ref), 1.0, ref)

    # menus: rate of each insurer for each shopper, NaN where it is not on the menu
    price = np.full((who.size, len(open_ins)), np.nan)
    avail = np.zeros((2, who.size, len(open_ins)), bool)  # [broker, direct]
    prod_index = np.full((who.size, len(open_ins)), -1)
    in_force = pol.in_force
    mkt = [marketing_factor_by_age(ins, a, dt, w.ops, crowding(ins, open_ins, w.ops)) for ins in open_ins]  # per shopper: the aim by age band
    tr = [trust(ins, k, dt, w.ops) for ins in open_ins]
    comm_ref = {}  # per product: average first-year commission among the insurers whose broker channel is open
    for code in {c for i in open_ins for c in i.products}:
        cs = [i.products[code].assumptions.commission_initial for i in open_ins if code in i.products and broker_open(i, k)]
        comm_ref[code] = np.mean([paid_by_term(c, code) for c in cs], axis=0) if cs else np.zeros(len(PRICE_TERMS))  # what brokers can legally be paid, by term
    for j, ins in enumerate(open_ins):
        fp = ins.factor_pricing  # pricing by factor: declared traits move the quote; the shopper compares quotes, so loaded groups drift to rivals who do not load them
        decl = {f: t for f, t in fp["loadings"].items() if f != "conditions"} if fp else None
        fmul = loading_factor(people, who, decl) / fp["norm"] if decl else None
        for pi, (code, line) in enumerate(ins.products.items()):
            if line.status != "live":
                continue
            m = prod_code == code
            trj = tr[j] * product_trust(line.on_sale_step, k)  # a newly launched product has its own trust to earn
            paid = paid_by_term(line.assumptions.commission_initial, code)
            pull = np.asarray([commission_factor(ma, c, r) for c, r in zip(paid, comm_ref[code])])[ti]  # per shopper: the term they want
            ch_b = m & (u["reach_b"][who] < np.minimum(1.0, trj * reach_b * (1 + w.ops.brand_lift_broker * ins.awareness) * pull)) & broker_open(ins, k)
            dig = np.where(a < programmes.PA.digital_age, 1.0 + programmes.PA.digital_reach, 1.0) if programmes.live(ins, "digital_platform") else 1.0
            ch_d = m & (u["reach_d"][who] < np.minimum(1.0, trj * reach_d * dig * mkt[j] * (1 + w.ops.brand_lift_direct * ins.awareness))) & ins.channels_on["direct"]
            rate = line.price_list[sex, ai, ti] * (fmul if fmul is not None else 1.0)
            ok = (ch_b | ch_d) & ~np.isnan(rate)
            price[ok, j] = rate[ok]
            avail[0, :, j] |= ch_b & ok
            avail[1, :, j] |= ch_d & ok
            prod_index[ok, j] = pi
    probs = choice_probabilities(price, ref, risk[who], ma, savings=prod_code == "endowment")
    pick = _pick(u["choice"][who], probs)
    bought = u["choice"][who] < probs.sum(axis=1)  # below the total chance of buying anything
    pick = np.where(bought, pick, -1)
    if not bought.any():
        return out

    cols = {c: [] for c in ("person", "insurer", "channel", "entry_age", "sex", "term_q", "sum_insured", "product", "premium", "uw", "reviewable", "escalate")}
    for j, ins in enumerate(open_ins):
        idx = np.flatnonzero(pick == j)
        if not idx.size or (write_for is not None and ins.id not in write_for):
            continue
        both = avail[0, idx, j] & avail[1, idx, j]
        broker = np.where(both, u["chan"][who[idx]] < ma.broker_pref, avail[0, idx, j])
        chan = np.where(broker, CHANNELS["broker"], CHANNELS["direct"])
        levels = choose_levels(ins.operations.uw_menu, risk[who[idx]], u["uwc"][who[idx]], w.ops)
        is_fun = np.asarray([list(ins.products)[p_] == "funeral" if p_ >= 0 else False for p_ in prod_index[idx, j]])
        if is_fun.any():
            levels = np.where(is_fun, "none", levels).astype(object)  # funeral cover has no medical and no underwriter time
        uw = underwrite(ins, people, t, w.mortality, who[idx], np.where(broker, "broker", "direct"), levels,
                        u["uw"][who[idx]], scale_factor(int((in_force & (pol.insurer == ins.id)).sum()), w.ops), dt, w.ops)
        out[ins.id].update(lost=uw["lost"], declined=uw["declined"], rated=uw["rated"], medical=uw["medical"],
                           uw_units=uw["units_used"], uw_capacity=uw["capacity"])
        adj = np.asarray([0.0 if f_ else ins.operations.uw_menu[lv] for lv, f_ in zip(levels, is_fun)])  # the price of the level the applicant chose (funeral has no adjustment)
        loading = (uw["loading"] * (1.0 + adj))[uw["accept"]]
        uw_code = np.asarray([UW_CODE[lv] for lv in levels])[uw["accept"]]
        idx, chan = idx[uw["accept"]], chan[uw["accept"]]
        if ins.factor_pricing and ins.factor_pricing["loadings"].get("conditions") and idx.size:  # a medical finds conditions: they rate the premium at issue
            loading = loading * loading_factor(people, who[idx], {"conditions": ins.factor_pricing["loadings"]["conditions"]}, np.isin(uw_code, (0, 1)))
        if idx.size:  # cover above the retention limit is only written when a treaty takes the excess (reinsurers.py)
            kept = retained_amount(ins.treaties, k, sa[idx].astype(float), prod_index[idx, j], tuple(ins.products))
            ok = kept <= retention_limit(ins, index=price_level)
            out[ins.id]["over_retention"] = int((~ok).sum())
            idx, chan, loading, uw_code = idx[ok], chan[ok], loading[ok], uw_code[ok]
        if not idx.size:
            continue
        rev = np.asarray([1 if line.reviewable else 0 for line in ins.products.values()], dtype=np.uint8)
        for c, v in (("person", who[idx]), ("insurer", ins.id), ("channel", chan), ("entry_age", a[idx]),
                     ("sex", sex[idx]), ("term_q", terms[idx] * cfg.steps_per_year), ("sum_insured", sa[idx]),
                     ("product", prod_index[idx, j]), ("premium", price[idx, j] * sa[idx] / 1000.0 * loading), ("uw", uw_code), ("reviewable", rev[prod_index[idx, j]]), ("escalate", (prod_code[idx] == "level_term") & np.asarray([line.escalate for line in ins.products.values()])[prod_index[idx, j]])):
            cols[c].append(np.broadcast_to(v, idx.size))
        out[ins.id]["channel"], out[ins.id]["age"] = chan, a[idx]
    if not cols["person"]:  # everyone was lost or declined (for example no underwriter on the staff)
        return out
    pol.add(entry_q=k, **{c: np.concatenate(v) for c, v in cols.items()})
    return out


def market_premium(rival_premiums: dict, product: str = "level_term") -> dict | None:
    """Spec §4.3.1 market premium: mean and median of the rivals' published rates per R1,000 for each
    [sex, age 18..65, term], from a Report's `rival_premiums`. A rival that doesn't sell the product, or has
    no rate for a cell, is left out of that cell. Returns None ("no market yet") when no rival sells it.
    The Report already leaves out the reader and ruined insurers."""
    lists = [lists[product] for lists in rival_premiums.values() if product in lists]
    if not lists:
        return None
    stack = np.stack(lists)
    with np.errstate(all="ignore"):
        return {"mean": np.nanmean(stack, axis=0), "median": np.nanmedian(stack, axis=0), "n_rivals": len(lists)}
