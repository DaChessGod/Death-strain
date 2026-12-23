"""overview.py: the market as an outsider sees it (niche finder, industry statistics, expense survey).

Claude-assisted (13 Dec 2026): written in the "Build operations: staff, offices and costs" thread to spec
§4.1.2 and growth.md §5. Logged in docs/AUTHORSHIP.md.

Observable aggregates only: who sells what through which channels, published rate cards, insured share and
average price by age band x income band x product, and the industry's unit costs. Nothing here reads
frailty, the hidden risk index or any one policyholder's traits beyond age and income band.
"""

from __future__ import annotations

import numpy as np

from deathstrain.game_state import BasisChoice, PricingAssumptions, ProfitCriterion, State
from deathstrain.policies import CHANNELS

SEGMENT_AGE_BANDS = (("18-29", 18, 30), ("30-39", 30, 40), ("40-49", 40, 50), ("50-64", 50, 65))
INCOME_BANDS = (1, 2, 3, 4, 5)
SIZE_BANDS = (("under 500 policies", 0, 500), ("500 to 2,000", 500, 2_000), ("over 2,000", 2_000, 10 ** 9))
UNDER_SERVED_SHARE = 0.5  # insured share below this fraction of the market's overall share
UNDER_SERVED_PRICE = 0.9  # and rivals not pricing more than 10% below the fair price (below that, a profitable entrant cannot compete on price)


FAIR_CRITERION = (0.10, 0.12)  # A-FAIR-PROFIT: profit margin (NPV / PV of premiums) and risk discount rate of a "fair price"
_FAIR_CACHE: dict = {}


def fair_price(w, basis: BasisChoice, dt: float, age: int) -> float:
    """The "fair price" at an entry age, rand per R1,000 a year: the price at which a policy earns a reasonable profit
    (after-tax profit margin 10% at a 12% risk discount rate, so NPV above zero), on the engine's starter expense and
    commission assumptions and the given basis. Averaged over sex and the 10, 15 and 20 year terms, the same way the
    market's average price mixes them. Solved with the profit-test premium solver, cached per world."""
    from deathstrain.profit_test import ModelPoint, ProfitSetup, solve_premium
    from deathstrain.products import PRODUCTS

    key = (id(w), basis, age)
    hit = _FAIR_CACHE.get(key)
    if hit is not None and hit[0] is w:
        return hit[1]
    sim = w.sim
    pa = PricingAssumptions(initial_expense=sim.initial_expense, renewal_expense=sim.renewal_expense, claim_expense=sim.claim_expense,
                            commission_initial=0.5, commission_renewal=0.05, margin=sim.starter_margin)
    setup = ProfitSetup(pricing_bases=w.bases[basis.table], reserving_bases=w.bases[basis.table], pricing=basis, reserving=basis, pa=pa,
                        criterion=ProfitCriterion("margin", FAIR_CRITERION[0], FAIR_CRITERION[1]), i_earn=sim.asset_yield)
    rates = []
    for sex in (0, 1):
        for term in (10, 15, 20):
            mp = ModelPoint(PRODUCTS["level_term"], sex, age, term, sim.price_ref_sum, 1.0)
            g = solve_premium(mp, setup.assumptions(sex, age, term), setup.criterion)
            if g is not None:
                rates.append(g / sim.price_ref_sum * 1000.0)
    out = float(np.mean(rates)) if rates else float("nan")
    _FAIR_CACHE[key] = (w, out)
    return out


def market_overview(state: State, viewer: str | None = None, basis: BasisChoice | None = None, top: int = 5) -> dict:
    """What anyone can see about the market now. `viewer` is left out of the rival list (you know yourself).
    `basis` (default SA85-90 light) prices the fair price the average prices are compared with."""
    w, people, pol, t = state.world, state.people, state.policies, state.t
    rivals = {}
    for name, ins in state.insurers.items():
        if name == viewer or ins.status == "ruined":
            continue
        live = {} if ins.status == "run_off" else {c: ln for c, ln in ins.products.items() if ln.status == "live"}
        book = pol.in_force & (pol.insurer == ins.id)
        rivals[name] = {
            "products": sorted(live), "channels": {c: bool(on) for c, on in ins.channels_on.items()},
            "in_force": int(book.sum()), "status": ins.status,
            "rate_card": {c: ln.price_list.copy() for c, ln in live.items()},
        }
    total = sum(r["in_force"] for r in rivals.values()) or 1
    for r in rivals.values():
        r["market_share"] = r["in_force"] / total

    # segments: age band x income band x product
    age = np.floor(people.age(t))
    adult = people.alive & (age >= 18) & (age <= w.sim.max_buy_age)
    codes = {ins.id: tuple(ins.products) for ins in state.insurers.values()}
    book = np.flatnonzero(pol.in_force)
    code_of = np.asarray([codes[int(i)][int(p)] for i, p in zip(pol.insurer[book], pol.product[book])]) if book.size else np.asarray([])
    own_basis = basis or BasisChoice("SA85-90 light" if "SA85-90 light" in w.bases else next(iter(w.bases)))
    product_codes = sorted({c for c, _ in w.market.product_mix})
    segments = []
    for lab, lo, hi in SEGMENT_AGE_BANDS:
        in_age = adult & (age >= lo) & (age < hi)
        mid = int((lo + min(hi, 66) - 1) // 2)
        for inc in INCOME_BANDS:
            cell = in_age & (people.income_band == inc)
            n_adults = int(cell.sum())
            for code in product_codes:
                sel = book[(code_of == code) & cell[pol.person[book]]] if book.size else book
                insured = len(np.unique(pol.person[sel])) if sel.size else 0
                sum_ins = float(pol.sum_insured[sel].astype(float).sum()) if sel.size else 0.0
                avg_price = float(pol.premium[sel].astype(float).sum()) / sum_ins * 1000.0 if sum_ins > 0 else float("nan")
                own = fair_price(w, own_basis, state.config.dt, mid)
                segments.append({"age_band": lab, "income_band": inc, "product": code, "adults": n_adults, "insured": insured,
                                 "insured_share": insured / n_adults if n_adults else float("nan"),
                                 "avg_price": avg_price, "benchmark_price": own,
                                 "price_ratio": avg_price / own if own > 0 else float("nan")})
    overall = sum(s["insured"] for s in segments) / max(sum(s["adults"] for s in segments), 1)
    for s in segments:
        s["under_served"] = bool(s["adults"] >= 50 and s["insured_share"] < UNDER_SERVED_SHARE * overall
                                 and (np.isnan(s["price_ratio"]) or s["price_ratio"] >= UNDER_SERVED_PRICE))
    ranked = sorted((s for s in segments if s["under_served"]),
                    key=lambda s: -(overall - s["insured_share"]) * s["adults"])
    return {"step": state.step, "rivals": rivals, "segments": segments, "overall_insured_share": overall,
            "under_served": ranked[:top]}


def _ratios(state: State, name: str) -> dict[str, float]:
    """Trailing-year commission, expense and total cost as a share of premium for one insurer (observable from its reports)."""
    spy = state.config.steps_per_year
    reps = [h.reports[name] for h in state.history[-spy:] if name in h.reports]
    prem = sum(r.premiums for r in reps)
    if prem <= 0:
        return {"commission_ratio": float("nan"), "expense_ratio": float("nan"), "cost_ratio": float("nan")}
    comm = sum(r.commission for r in reps)
    exp = sum(r.expenses + r.overhead for r in reps)
    return {"commission_ratio": comm / prem, "expense_ratio": exp / prem, "cost_ratio": (comm + exp) / prem}


def expense_survey(state: State, viewer: str | None = None) -> dict:
    """Average unit costs of the rivals by size of book (observable: each insurer's own trailing-year
    I-hat, e-hat, f-hat and overhead per policy-year from its last report), like an ASISA expense survey.
    Also the overall cost picture the player has to match: commission, expenses and overhead as a share of premium over the
    last year, per size band, and the viewer's own figures (Devon, 13 Dec: an industry benchmark for expenses and commission)."""
    if not state.history:
        return {"step": state.step, "by_size": {}}
    last = state.history[-1].reports
    rows = []
    for name, rep in last.items():
        if name == viewer or state.insurers[name].status in ("ruined", "run_off"):
            continue
        uc = rep.unit_costs
        rows.append((float(rep.in_force_end.sum()), {**uc, **_ratios(state, name)}))
    out = {}
    for label, lo, hi in SIZE_BANDS:
        grp = [uc for n, uc in rows if lo <= n < hi]
        stats = {}
        for key in ("I_hat", "e_hat", "f_hat", "overhead_per_policy_year", "commission_ratio", "expense_ratio", "cost_ratio"):
            vals = [u[key] for u in grp if key in u and np.isfinite(u[key])]
            stats[key] = float(np.mean(vals)) if vals else float("nan")
        out[label] = {"insurers": len(grp), **stats}
    own = None
    if viewer in last:
        n = float(last[viewer].in_force_end.sum())
        own = {"size_band": next((lab for lab, lo, hi in SIZE_BANDS if lo <= n < hi), SIZE_BANDS[-1][0]), "in_force": n,
               **{k: last[viewer].unit_costs.get(k, float("nan")) for k in ("I_hat", "e_hat", "f_hat", "overhead_per_policy_year")}, **_ratios(state, viewer)}
    return {"step": state.step, "by_size": out, "own": own}
