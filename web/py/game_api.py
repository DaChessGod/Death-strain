"""Browser game API: the only module the Web Worker calls (Claude-written, 13 Dec 2026).

Holds one running game in module state. Every public function takes and returns JSON text, so the
worker only moves strings. Engine code is not touched; this calls new_market_game / Market.play.

A save game is {config, seed, history}: the decisions the player gave at each step. `load_save`
replays them, so a save is tiny and exact (the engine is deterministic given the seed).
"""

import copy
import dataclasses
import json
import math

import numpy as np

from deathstrain import rates as _rates
from deathstrain.market import MarketAssumptions
from deathstrain.model_doc import as_json as _model_doc_json
from deathstrain.bots import default_rivals, new_market_game
from deathstrain.game_state import (
    AGE_BANDS,
    OFFICE_SIZES, PROJECT_KINDS, RESEARCH_REPORTS, ROLES, STUDY_TEAMS, TEAMS, TREATY_KINDS, UNDERWRITING_LEVELS,
    BasisChoice, Decisions, PricingAssumptions, ProductDecision, ProfitCriterion, Treaty,
)
from deathstrain.operations import TEAMS_FOR, UW_UNITS
from deathstrain.policies import EXIT_REASONS
from deathstrain.products import PRODUCTS
from deathstrain.profit_test import ModelPoint, run_profit_test, setup_from_insurer
from deathstrain import budget as _budget
from deathstrain.budget import profit_of
from deathstrain import alm, launches, programmes, factors, findings, lapse_studies, quarter_notes, reinsurers, studies
from deathstrain.operations import crowding, trust
from deathstrain.reinsurers import retention_limit
from deathstrain.sim import open_with, quote_book, savings_return, starter_price_list
from deathstrain.shareholders import issue_price, max_dividend
from deathstrain.overview import market_overview
from deathstrain.preview import new_business_value, preview
from deathstrain import forecast as _forecast
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

PLAYER = "You"
SAVE_VERSION = 6  # raise it whenever a change makes old decisions replay differently; older saves are not converted
# 2: new valuation and share price rules (22 Dec 2026); 4: growth costs, product launches and the commission rules; 6: yearly budgets
_inputs = None
G = {"market": None, "cfg": None, "history": [], "log": [], "done": []}


def jsonable(o):
    """Turn engine objects (dataclasses, numpy, inf/nan) into plain JSON values."""
    if isinstance(o, float):
        return None if not math.isfinite(o) else o
    if isinstance(o, (np.floating,)):
        return jsonable(float(o))
    if isinstance(o, (np.integer, np.bool_)):
        return o.item()
    if isinstance(o, np.ndarray):
        return jsonable(o.tolist())
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return {f.name: jsonable(getattr(o, f.name)) for f in dataclasses.fields(o)}
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    return o


def _dumps(o) -> str:
    return json.dumps(jsonable(o), separators=(",", ":"))


# The engine default is 0.08 (A-MKT-SHOP): a market of about 20,000 policies at 500,000 lives, too few for A/E to mean
# anything. The game default is 0.4 (about 90,000 policies after a few years); the Start screen can change it.
DEFAULT_MARKET_ACTIVITY = 0.4


_pre: dict = {}  # prebuilt world: {key, market}


def inputs(market_activity: float = DEFAULT_MARKET_ACTIVITY):
    global _inputs
    if _inputs is None or _inputs[0] != market_activity:
        _inputs = (market_activity, load_world_inputs(market=MarketAssumptions(shop_share=float(market_activity))))
    return _inputs[1]


def options() -> str:
    """What the Start screen can offer: bases, rival list, limits."""
    rivals = default_rivals(4, 8)
    return _dumps({
        "bases": list(inputs().bases),
        # a start-up's habits are drawn from the game's seed, so the Start screen has nothing to tell about them
        "rivals": [{"name": r.name, "entry": r.entry, "kind": None if r.entry == "startup" else r.kind,
                    "margin": None if r.entry == "startup" else r.margin} for r in rivals],
        "n_lives": {"default": 500_000, "min": 10_000, "max": 1_000_000},
        "horizon_years": {"default": 20, "min": 20, "max": 40},
        "dt": [1.0, 0.25],
        "market_activity": {"default": DEFAULT_MARKET_ACTIVITY, "engine_default": 0.08, "min": 0.04, "max": 1.0},
    })


def model_doc() -> str:
    """The Model page: prose sections and the assumption register, generated from the engine (model_doc.py)."""
    return _model_doc_json(inputs())


def _build(cfg: dict):
    config = GameConfig(n_lives=int(cfg.get("n_lives", 500_000)), dt=float(cfg.get("dt", 0.25)),
                        horizon_years=int(cfg.get("horizon_years", 20)))
    rivals = default_rivals(int(cfg.get("n_incumbents", 4)), int(cfg.get("n_startups", 8)))
    market = new_market_game(config, int(cfg.get("seed", 1)), inputs(float(cfg.get("market_activity", DEFAULT_MARKET_ACTIVITY))),
                             (PLAYER,), rivals,
                             warmup_years=int(cfg.get("warmup_years", 3)))
    _seed_stats(market)
    return market


def _canon(cfg_json: str) -> str:
    return json.dumps(json.loads(cfg_json), sort_keys=True)


def prebuild(cfg_json: str) -> str:
    """Build the world for these settings ahead of time, while the player is still on the Start screen. new_game with the
    same settings then takes the finished world, so it starts at once; any other settings build as usual. Same seed,
    same world: nothing about the result changes. It touches no running game."""
    key = _canon(cfg_json)
    if _pre.get("key") != key:
        _pre.clear()
        _pre.update(key=key, market=_build(json.loads(cfg_json)))
    return "true"


def new_game(cfg_json: str) -> str:
    cfg = json.loads(cfg_json)
    if _pre.get("key") == _canon(cfg_json):
        market = _pre["market"]
    else:
        market = _build(cfg)
    _pre.clear()  # a prebuilt world is used once: it moves on as the game
    G["market"], G["cfg"], G["history"], G["log"], G["done"] = market, cfg, [], [], []
    return summary()


def _price_list(assumptions: PricingAssumptions, basis: BasisChoice, product: str = "level_term"):
    st = G["market"].state
    return starter_price_list(st.world, basis, assumptions, st.config.dt, product)


def decisions_from(d: dict) -> Decisions:
    """Player decisions from JSON. Unknown names are an error.

    "products": {code: {"assumptions": {...}, "criterion": {...}, "lapses_in_pricing": bool,
    "price_scale": x, "price_age_scale": [4 factors]}}. Assumptions (or a new pricing_basis) are turned into a new price list with the
    equivalence premium, as the pricing screen shows; price_scale then multiplies that list.
    """
    d = dict(d)
    kw = {}
    entry = d.pop("budget", None)
    if entry and "forecast" in entry:  # a draft from the screen carries only the player's edits: _with_budget completes it
        kw["budget"] = entry
    simple = ("marketing_budget", "marketing_age", "brand_budget", "marketing_split", "channels_on", "hire", "fire", "pay", "raise_rate", "study", "uw_menu", "rating", "reviewable", "escalate", "review",
              "first_product", "move_office_to", "buy_office", "sell_office", "borrow_mortgage", "borrow_sub_loan",
              "standby_limit", "retention_programme", "asset_strategy", "brand_campaign", "sign_broker", "note", "dividend", "issue_shares")
    for k in simple:
        if k in d:
            kw[k] = d.pop(k)
    for k in ("launches", "cancel_launch", "start_sales", "consumer_research", "buy_research", "projects", "cancel_treaties", "cox_factors"):
        if k in d:
            kw[k] = tuple(d.pop(k))
    if "factor_loadings" in d:
        kw["factor_loadings"] = {f: {str(v): float(x) for v, x in t.items()} for f, t in d.pop("factor_loadings").items()}
    for k in ("pricing_basis", "reserving_basis"):
        if k in d:
            kw[k] = BasisChoice(**d.pop(k))
    for t in d.get("reinsure", ()):
        _check_treaty_length(t)
    if "reinsure" in d:  # the reinsurer quotes the terms: the player names a reinsurer (or "best"), never a rate
        kw["reinsure"] = tuple(Treaty(**{**{k: v for k, v in t.items() if v is not None and k not in ("rate", "commission", "financing", "interest")},
                                         "products": tuple(t.get("products", ())), "reinsurer": t.get("reinsurer") or "best",
                                         "term_steps": t.get("term_steps") or reinsurers.RA.term})
                                for t in d.pop("reinsure"))
    if "products" in d:
        ins = G["market"].state.insurers[PLAYER]
        basis = kw.get("pricing_basis") or ins.pricing_basis
        first = kw.get("first_product")
        opening = _as_if(ins, first).products if first and ins.decisions is None else ins.products
        out = {}
        for code, pd in d.pop("products").items():
            pd = dict(pd)
            line = opening[code]
            a = PricingAssumptions(**pd.pop("assumptions")) if "assumptions" in pd else None
            scale = pd.pop("price_scale", None)
            age_scale = pd.pop("price_age_scale", None)  # one factor per age band (game_state.AGE_BANDS)
            crit = ProfitCriterion(**pd.pop("criterion")) if "criterion" in pd else None
            lapses = pd.pop("lapses_in_pricing", None)
            lapse_w = pd.pop("lapse_w", None)
            if pd:
                raise ValueError(f"unsupported product fields: {sorted(pd)}")
            pl = None
            if a is not None or scale is not None or age_scale is not None or "pricing_basis" in kw:
                pl = _price_list(a or line.assumptions, basis, code)
                if scale is not None:
                    pl = pl * float(scale)
                if age_scale is not None:
                    from deathstrain.game_state import AGE_BANDS, PRICE_AGES
                    if len(age_scale) != len(AGE_BANDS) or min(age_scale) <= 0:
                        raise ValueError("price_age_scale needs one positive factor per age band")
                    pl = pl.copy()
                    for (lo, hi), f in zip(AGE_BANDS, age_scale):
                        pl[:, (PRICE_AGES >= lo) & (PRICE_AGES < hi), :] *= float(f)
            out[code] = ProductDecision(price_list=pl, assumptions=a, criterion=crit, lapses_in_pricing=lapses,
                                  lapse_w=tuple(float(x) for x in lapse_w) if lapse_w is not None else None)
        kw["products"] = out
    if d:
        raise ValueError(f"unsupported decision fields: {sorted(d)}")
    return Decisions(**kw)


def price_preview(assumptions_json: str, basis_json: str, product: str = "level_term") -> str:
    """Sample rates (per R1,000, term 20) for the pricing screen, without changing anything."""
    a = PricingAssumptions(**json.loads(assumptions_json))
    b = BasisChoice(**json.loads(basis_json))
    pl = _price_list(a, b, product)
    ages = (25, 35, 45, 55)
    return _dumps({"ages": ages, "male": [pl[0, age - 18, 2] for age in ages], "female": [pl[1, age - 18, 2] for age in ages]})


def interest_sensitivity(assumptions_json: str, pricing_json: str, reserving_json: str) -> str:
    """What a change in interest does to a model policy (male 40, 20 years, R500,000): the premium on the pricing basis and
    the net premium reserve at the end of year 10 on the reserving basis, at i - 1 point, i and i + 1 point."""
    from deathstrain.sim import basis_tables
    from deathstrain.valuation import reserves
    st = G["market"].state
    a = PricingAssumptions(**json.loads(assumptions_json))
    pb, rb = BasisChoice(**json.loads(pricing_json)), BasisChoice(**json.loads(reserving_json))
    spy, dt, S = st.config.steps_per_year, st.config.dt, 500_000.0
    out = {"premium": [], "reserve": [], "steps": [-0.01, 0.0, 0.01]}
    for d in out["steps"]:
        out["premium"].append(float(_price_list(a, dataclasses.replace(pb, interest=pb.interest + d))[0, 40 - 18, 2]) * S / 1000.0)
        tabs = basis_tables(st.world, dataclasses.replace(rb, interest=rb.interest + d), dt)
        v = reserves(tabs, "net", False, sex=0, entry_age=40.0, term_steps=20 * spy, elapsed=10 * spy, sum_insured=S,
                     premium=0.0, claim_expense=0.0, renewal_expense=0.0, commission_renewal=0.0)
        out["reserve"].append(float(np.asarray(v).reshape(-1)[0]))
    return _dumps(out)


LAUNCH_INFO = {
    "funeral": ("Funeral cover",
                "Small sums (R10k to R100k) for lower incomes, with no medical and a six-month waiting period (a death in it only refunds the premiums). Fixed costs weigh on small policies, so price and expenses matter. Funeral policies lapse far more often than term cover: the lapse survey shows how often. Modelled as 20-year renewable cover, not whole of life."),
    "endowment": ("Endowment assurance",
                  "Pays the sum insured on death or at the end of the term, and a surrender value if the policy lapses. Premiums are many times those of term cover and most of each one is saved, so reserves and assets grow and investment return matters. Sold to higher incomes, taxed on investment return at the trustee rate. Reinsurance does not cover the savings."),
    "level_term": ("Level term",
                   "Cover for a fixed number of years that pays on death. The standard product: sold to all incomes and compared hard on price."),
    "decreasing_term": ("Decreasing term (bond cover)",
                        "Pays the balance of a home loan, so the benefit falls each year and the premium is lower than level term. Home-loan holders look for it first, so a lender-style niche opens up: fewer rivals sell it. Starts priced on your basis and assumptions; reprice it after launch."),
}


def _as_if(ins, first_product: str):
    """A copy of a new insurer opened with this product instead, for the set-up screen (the engine does the same when the
    quarter is run)."""
    ghost = copy.copy(ins)
    ghost.products = dict(ins.products)
    open_with(G["market"].state, ghost, first_product)
    return ghost


def _launchable(st, ins) -> list:
    """Every product the player does not sell yet, with its launch rule, today's requirements and, once started, where it
    has got to. `ready_step` and `ready_label` are when it can first go on sale."""
    from deathstrain.sim import PRODUCT_CODES
    out = []
    for code in PRODUCT_CODES:
        line = ins.products.get(code)
        if code not in LAUNCH_INFO or (line is not None and line.status == "live"):
            continue
        rule, x = launches.rule(code), ins.launches.get(code)
        name, what = LAUNCH_INFO[code]
        why = "" if x else launches.why_not(st, ins, code, st.step)
        if ins.decisions is None:
            why = "nothing can be launched in the set-up quarter"
        item = {"code": code, "name": name, "what": what, "stage": x["stage"] if x else None, "ok": not x and not why, "why": why,
                "requirements": launches.requirements(st, ins, code, st.step), "fee": 2 * launches.half_fee(st, code, st.step), "upkeep": st.world.ops.product_upkeep * _rates.price_index(st, st.step),
                "design": rule.design, "approval": rule.approval, "cover": rule.cover, "staff": list(rule.staff),
                "paid": x["paid"] if x else 0.0, "can_cancel": launches.can_cancel(ins, code), "hold": "", "design_left": 0}
        if x is None:  # if started now: design as the teams get to it, then filing and the regulator
            item["earliest"] = rule.design + rule.approval
        else:
            left = sum(1 for p in ins.operations.queue_payloads if p.get("what") == "launch" and p.get("code") == code)
            item["design_left"] = left
            if x["stage"] == "design":
                missing = [launches.ROLE_NAMES[r].lower() for r in rule.staff if ins.operations.staff[r] < 1]
                if missing:
                    item["hold"] = f"Work on {name.lower()} has stopped: your {' and '.join(m.removeprefix('a ') for m in missing)} left. Hire another; nothing done so far is lost."
                ready = st.step + left + rule.approval
            elif x["stage"] == "filing":
                item["hold"] = launches.filing_hold(st, ins, code, st.step)
                ready = st.step + 1 + rule.approval
            else:
                ready = x["ready_step"] + 1 if x["stage"] == "approval" else st.step
            item["ready_step"] = ready
            item["ready_label"] = _quarter_label(st, ready - st.start_step)
        out.append(item)
    return out


def _quarter_label(st, played: int) -> str:
    """The name of the quarter that comes after `played` quarters of the player's game."""
    spy = st.config.steps_per_year
    year, q = played // spy + 1, played % spy + 1
    return f"Year {year} Q{q}" if spy > 1 else f"Year {year}"


def setup_view(first_product: str = "") -> str:
    """Everything the Decisions screen shows: the player's current set-up and the choices open to them."""
    st = G["market"].state
    ins = st.insurers[PLAYER]
    if ins.decisions is None and first_product:
        ins = _as_if(ins, first_product)
    w = st.world
    oa = w.ops
    ops = ins.operations
    people, pol = st.people, st.policies
    age = np.floor(people.age(st.t))
    open_ = people.alive & (pol.count_by_person(len(people.alive)) == 0) & (age >= 18) & (age <= w.sim.max_buy_age)
    old = open_ & (age >= w.market.direct_old_age)
    pool = {"adults": [int((open_ & (people.income_band == b)).sum()) for b in range(1, 6)],
            "adults_old": [int((old & (people.income_band == b)).sum()) for b in range(1, 6)],
            "age_band_adults": [int((open_ & (age >= lo) & (age < hi)).sum()) for lo, hi in AGE_BANDS]}
    ann_prem = float(pol.premium[pol.in_force & (pol.insurer == ins.id)].astype(float).sum())
    pl = {}
    for code, line in ins.products.items():
        p = line.price_list
        pl[code] = {
            "status": line.status, "model_level": line.model_level,
            "assumptions": line.assumptions, "criterion": line.criterion, "lapses_in_pricing": line.lapses_in_pricing, "lapse_w": list(line.lapse_w),
            "reviewable": line.reviewable, "escalate": line.escalate, "last_review_step": line.last_review_step,
            "review_ok_now": st.step - line.last_review_step >= st.config.steps_per_year,
            "band_rates": [float(p[0, (lo + hi - 1) // 2 - 18, 2]) for lo, hi in AGE_BANDS],  # male 20-year rate at each band's middle age
            "rates_term20": {"ages": (25, 35, 45, 55),
                             "male": [p[0, a - 18, 2] for a in (25, 35, 45, 55)],
                             "female": [p[1, a - 18, 2] for a in (25, 35, 45, 55)]},
        }
    return _dumps({
        "first_set_up": ins.decisions is None,  # the first decisions are free and immediate
        "starter_plan": STARTER_PLAN if ins.decisions is None else None,
        "first_products": [{"code": c, "name": LAUNCH_INFO[c][0], "what": LAUNCH_INFO[c][1]} for c in launches.FIRST_PRODUCTS],
        "step": st.step, "status": ins.status,
        "pricing_basis": ins.pricing_basis, "reserving_basis": ins.reserving_basis, "bases": list(w.bases),
        "products": pl, "launchable": _launchable(st, ins), "channels_on": ins.channels_on, "marketing_budget": ins.marketing_budget, "marketing_age": ins.marketing_age, "age_bands": AGE_BANDS, "brand_budget": ins.brand_budget, "awareness": ins.awareness,
        "staffing": staffing_view(st, ins),
        "work": work_view(st, ins),
        "uw_stats": uw_stats(st, ins),
        "staff": ops.staff, "hires_arriving": ops.hires_arriving, "hire_arrives": _quarter_label(st, st.step - st.start_step + 1), "uw_menu": ops.uw_menu, "rating": ops.rating,
        "office": {"size": ops.office_size, "owned": ops.office_owned, "moving_to": ops.office_move_to,
                   "building_value": ops.building_value},
        "loans": {"mortgage": ops.mortgage, "sub_loan": ops.sub_loan, "standby_limit": ops.standby_limit},
        "broker_agreement_step": ops.broker_agreement_step,
        "research_bought": ops.research_bought, "project_queue": ops.project_queue,
        "queue_names": [p_.get("report") or k_ for k_, p_ in zip(ops.project_queue, ops.queue_payloads)],
        "reports_waiting": [p_["report"] for p_ in ops.queue_payloads if p_.get("report")],
        "project_info": {"teams_for": TEAMS_FOR, "carry": ops.team_carry},
        "gates": {"alm_study": {"ok": "economic_scenarios" in ins.research_findings, "why": "" if "economic_scenarios" in ins.research_findings else "Buy the economic scenario report first: it shows whether the duration gap matters."}, "own_mortality_study": studies.mortality_gate(ins), "own_lapse_study": lapse_studies.lapse_gate(st, ins)},
        "cox": {"factors": {f: {"name": sp["name"], "how": sp["how"], "levels": [[val, lab] for val, lab in sp["levels"]], "terms": len(sp["levels"]) - (0 if f == "conditions" else 1)} for f, sp in factors.FACTORS.items()},
                "min_deaths": factors.CA.min_deaths, "per_term": factors.CA.deaths_per_term, "have_deaths": float(((pol.insurer == ins.id) & (pol.exit_reason == EXIT_REASONS["death"])).sum()),
                "gate": factors.cox_gate(st, ins), "queued": "cox_model" in ins.operations.project_queue, "pricing_queued": "factor_pricing" in ins.operations.project_queue,
                "have_model": "cox_model" in ins.research_findings, "refit_growth": factors.CA.refit_growth,
                "last_deaths": (ins.research_findings.get("cox_model") or {}).get("summary", {}).get("deaths"), "mortality_done": "own_mortality_study" in ins.research_findings, "active": ins.factor_pricing},
        "alm": {"strategy": ins.asset_strategy, "duration": alm.duration(ins), "measured": ins.res_duration > 0, "interest_scr": ins.scr_parts.get("interest", 0.0), "giveup": alm.AA.giveup,
                "hedge": alm.AA.hedge, "have_scenarios": "economic_scenarios" in ins.research_findings, "have_study": "alm_study" in ins.research_findings,
                "queued": "alm_study" in ins.operations.project_queue},
        "programmes": {"items": [{"key": n, "name": nm, "build": b, "run": r, "live": n in ops.programmes, "queued": n in ops.project_queue} for n, (nm, b, r) in programmes.PROGRAMMES.items()],
                       "uw_cut": programmes.PA.uw_cut, "recover": programmes.PA.claims_recover, "claims_years": programmes.PA.claims_years, "digital_reach": programmes.PA.digital_reach, "digital_age": programmes.PA.digital_age,
                       "campaign": {"min": programmes.PA.campaign_min, "max": programmes.PA.campaign_max, "b0": programmes.PA.campaign_b0, "awareness": ins.awareness, "queued": "brand_campaign" in ops.project_queue},
                       "renegotiation": {"ok": "own_mortality_study" in ins.research_findings and any(t.reinsurer and t.active_at(st.step) for t in ins.treaties),
                                         "why": ("Needs an own mortality investigation first." if "own_mortality_study" not in ins.research_findings else "" if any(t.reinsurer and t.active_at(st.step) for t in ins.treaties) else "Needs a running treaty with a reinsurer."),
                                         "queued": "treaty_renegotiation" in ops.project_queue}},
        "retention_programme": {"on": ins.operations.retention, "cost": oa.retention_cost, "cut": oa.retention_cut},
        "treaties": ins.treaties,
        "findings": [v["card"] for v in ins.research_findings.values() if isinstance(v, dict) and "card" in v],
        "finding_steps": {v["card"]["key"]: v["card"]["as_at"] for v in ins.research_findings.values() if isinstance(v, dict) and "card" in v},
        "has_treaty": any(t.reinsurer and t.active_at(st.step) for t in ins.treaties),
        "reins": {"retention_limit": retention_limit(ins, index=_rates.price_index(st)), "scr_floor": w.sim.scr_floor, "scr": ins.scr,
                  "panel": [{"name": n, "about": reinsurers.DESCRIPTIONS[n], "pd": pd} for n, _, _, pd in reinsurers.RA.panel],
                  "financing": {"advance": reinsurers.RA.fin_advance, "term": reinsurers.RA.fin_term, "spread": reinsurers.RA.fin_spread},
                  "turned_away": (lambda r: r.over_retention if r else 0)(G["market"].last_reports.get(PLAYER))},
        "choices": {"roles": ROLES, "office_sizes": OFFICE_SIZES, "underwriting": UNDERWRITING_LEVELS,
                    "projects": PROJECT_KINDS, "research": RESEARCH_REPORTS, "treaty_kinds": TREATY_KINDS,
                    "profit_criteria": ["margin", "npv", "irr", "payback"]},
        "costs": {"salary": {"underwriter": oa.salary_underwriter, "operations": oa.salary_operations,
                             "actuary_valuation": oa.salary_actuary, "actuary_pricing": oa.salary_actuary,
                             "actuary_product": oa.salary_actuary},
                  "offices": oa.offices, "broker_fee": oa.broker_fee, "launch_cover": launches.rule("funeral").cover,
                  "mortgage_ltv": oa.mortgage_ltv, "mortgage_years": oa.mortgage_years},
        # facts the Decisions tabs explain (marketing reach, channels, underwriting, staff capacity), straight from the assumptions
        "adv_info": {
            "fees": {r: oa.research_fee(r, w.lapse.survey_fee, ann_prem) for r in RESEARCH_REPORTS},
            "base_fees": {r: oa.research_fee(r, w.lapse.survey_fee) for r in RESEARCH_REPORTS}, "fee_scale": oa.fee_scale, "annual_premium": ann_prem,
            "offices": [{"size": o[0], "leaders": o[1], "juniors_per_leader": o[2], "juniors": o[1] * o[2], "desks": oa.office(o[0])[0], "move": o[3],
                        "rent_desk_month": o[4], "price": dict(oa.purchase_prices).get(o[0])} for o in oa.offices],
            "team_now": {t: {"leaders": ops.staff[f"actuary_{t}" if t in TEAMS else t] + ops.hires_arriving[f"actuary_{t}" if t in TEAMS else t],
                             "juniors": ops.staff[f"grad_{t}"] + ops.hires_arriving[f"grad_{t}"]} for t in STUDY_TEAMS},
            "desks_used": oa.head_office_desks + sum(ops.staff.values()) + sum(ops.hires_arriving.values()), "head_office_desks": oa.head_office_desks,
            "prime": _rates.prime(st), "mortgage_margin": oa.mortgage_margin, "mortgage_ltv": oa.mortgage_ltv, "mortgage_years": oa.mortgage_years,
            "sub_spreads": list(oa.sub_spreads), "sub_cap": oa.sub_cap, "sub_years": oa.sub_years, "standby_fee": oa.standby_fee, "standby_min_cover": oa.standby_min_cover,
            "maintenance": oa.maintenance, "property_growth": oa.property_growth, "sell_cost": oa.sell_cost, "launch_cover": launches.rule("funeral").cover,
            "scr": ins.scr, "year_start": st.step % st.config.steps_per_year == 0},
        "capital": capital_view(st, ins),
        "endowment": {"savings_return": savings_return(st, st.step), "pricing_interest": w.sim.end_interest, "savings_fee": w.sim.savings_fee, "savings_tax": w.sim.savings_tax},
        "ops_info": {"trust_next_year": trust(ins, st.step + st.config.steps_per_year, st.config.dt, oa), "crowd_norm": oa.crowd_norm, "adstock": ins.adstock, "adstock_keep": oa.adstock_keep, "price_index": _rates.price_index(st), "trust": trust(ins, st.step, st.config.dt, oa),
                     "crowding": crowding(ins, [i for i in st.insurers.values() if i.status == "active"], oa), "review_guarantee_years": oa.review_guarantee_years, "review_max": oa.review_max, "pool": pool, "marketing_m0": oa.marketing_m0, "brand_b0": oa.brand_b0, "brand_build": oa.brand_build, "brand_decay": oa.brand_decay, "brand_lift_direct": oa.brand_lift_direct, "brand_lift_broker": oa.brand_lift_broker, "reach_broker": list(w.market.reach_broker), "reach_direct": list(w.market.reach_direct),
                     "direct_old_age": w.market.direct_old_age, "direct_old_factor": w.market.direct_old_factor, "broker_pref": w.market.broker_pref,
                     "grad_output": oa.grad_output, "inflation": oa.inflation, "uw_capacity": oa.uw_capacity, "ops_capacity": oa.ops_capacity, "outsource_fee": oa.outsource_fee,
                     "medical_full": oa.medical_full, "medical_simplified": oa.medical_simplified, "decline_threshold": oa.decline_threshold, "rate_threshold": oa.rate_threshold, "rate_share": oa.rate_share, "rate_cap": oa.rate_cap, "rate_decline": oa.rate_decline,
                     "uw_units": dict(UW_UNITS), "uw_hassle": dict(oa.uw_hassle), "uw_default_menu": {"full": -0.08, "simplified": 0.0, "none": 0.15}, "dt": st.config.dt, "recruit_share": oa.recruit_share, "severance_months": oa.severance_months,
                     "scale_max": oa.scale_max, "lapse_broker": list(w.lapse.w_broker), "lapse_direct": list(w.lapse.w_direct)},
        "cover_ratio": ins.cover_ratio, "free_assets": ins.free_assets, "assets": ins.assets,
        "shares": {"price": ins.shareholding.price, "shares": ins.shareholding.shares, "max_dividend": max_dividend(ins),
                   "issue_price": issue_price(ins), "dividend_allowed_now": st.step % st.config.steps_per_year == 0 and len(ins.shareholding.ev_history) >= 2},
    })


def capital_view(st, ins) -> dict:
    """What makes up the SCR after the last quarter and which rule sets it (empty parts before the first quarter)."""
    s = st.world.sim
    p = ins.scr_parts
    out = {"scr": ins.scr, "floor": s.scr_floor, "expense_share": s.scr_expense_floor, "parts": {}, "rule": "floor"}
    if not p:
        return out
    risks = math.sqrt(p.get("scr", 0.0) ** 2 + p.get("interest", 0.0) ** 2 + p.get("expense", 0.0) ** 2) + p.get("operational", 0.0)
    minimum = p.get("minimum", 0.0)
    out["parts"] = {"claims": p.get("scr", 0.0), "interest": p.get("interest", 0.0), "expense": p.get("expense", 0.0), "operational": p.get("operational", 0.0),
                    "gross_claims": p.get("gross", 0.0), "counterparty": p.get("counterparty", 0.0)}
    out["risks"], out["minimum"] = risks, minimum
    out["rule"] = "risks" if risks >= minimum else "floor" if minimum <= s.scr_floor else "expenses"
    return out


def uw_stats(st, ins) -> dict:
    """The player's book by the underwriting level each buyer chose: policies written, share of last quarter's sales and deaths per 1,000
    policy-years so far (crude, not age-adjusted). Shown on the Underwriting tab so the menu can be judged on results."""
    from deathstrain.operations import UW_CODE
    pol, dt, k = st.policies, st.config.dt, st.step
    mine = pol.insurer == ins.id
    last = mine & (pol.entry_q == k - 1)
    out = {}
    for lv, code in UW_CODE.items():
        m = mine & (pol.uw == code)
        n = int(m.sum())
        end = np.where(pol.exit_q[m] >= 0, pol.exit_q[m], k).astype(float)
        years = float(((end - pol.entry_q[m].astype(float)).clip(0)).sum() * dt)
        deaths = int((m & (pol.exit_reason == 1)).sum())
        out[lv] = {"written": n, "last_quarter": int((last & (pol.uw == code)).sum()), "policy_years": years, "deaths": deaths,
                   "deaths_per_1000": (1000.0 * deaths / years) if years >= 50 else None}
    return out


def staffing_view(st, ins) -> dict:
    """What the Staffing tab needs: pay against the market, study support, team capacity, leaving chances, last quarter's events."""
    from deathstrain.operations import cost_index, experience_boost, team_capacity
    from deathstrain.game_state import TEAMS
    oa, ops = st.world.ops, ins.operations
    idx = _rates.price_index(st)
    ratios = (0.8, 0.9, 1.0, 1.1, 1.2, 1.4)
    return {"founders": ops.founders, "tenure_avg": {r: (ops.tenure[r] / ops.staff[r] if ops.staff[r] else 0.0) for r in ROLES},
            "boost": {r: experience_boost(ops, oa, r) for r in ROLES}, "exp_gain": oa.exp_gain, "exp_tau": oa.exp_tau,
            "raise_rate": ops.raise_rate, "last_raise": ops.last_raise,
            "inflation_now": _rates.inflation_yoy(st), "market_growth_last_year": (idx / _rates.price_index(st, max(st.step - st.config.steps_per_year, 0)) - 1.0) if st.step >= st.config.steps_per_year else None,
            "next_round_in": (-(st.step - st.start_step)) % st.config.steps_per_year or (st.config.steps_per_year if st.step == st.start_step else 0), "steps_per_year": st.config.steps_per_year,
            "quit_base": dict(oa.quit_base), "pay_sens": oa.pay_sensitivity, "pay": ops.pay, "study": ops.study, "events": ops.staff_events,
            "market_pay": {r: oa.salary(r) * idx for r in ROLES},
            "your_pay": {r: oa.salary(r, ops.pay[r]) * idx for r in ROLES},
            "team_capacity": {t: team_capacity(ops, oa, t) for t in TEAMS},
            "quit_chance": {r: oa.quit_chance(r, ops.pay[r], ops.study.get(r.split("_", 1)[-1], "off")) for r in ROLES},
            "quit_by_pay": {"ratios": ratios, "actuary": [oa.quit_chance("actuary_pricing", x, "off") for x in ratios],
                            "underwriter": [oa.quit_chance("underwriter", x, "off") for x in ratios],
                            "operations": [oa.quit_chance("operations", x, "off") for x in ratios],
                            "graduate": [oa.quit_chance("grad_pricing", x, "standard") for x in ratios]},
            "study_levels": [{"level": n, "cost": c, "work": w, "chance": ch} for n, c, w, ch in oa.study_levels],
            "grad_output": oa.grad_output, "grad_per_actuary": oa.ratio(ops.office_size)}


def _check_treaty_length(t: dict) -> None:
    """Only a financing treaty runs longer than the usual term: a price fixed today must not last for years."""
    if t.get("kind") != "financing_quota_share" and (t.get("term_steps") or 0) > reinsurers.RA.term:
        raise ValueError(f"a treaty runs for at most {reinsurers.RA.term} quarters; renew it when it ends")


def reinsurance_quotes(treaty_json: str) -> str:
    """The reinsurers' quotes for a treaty the player is thinking of, as a findings card (findings.py), or null."""
    t = json.loads(treaty_json)
    if not t.get("kind"):
        return "null"
    _check_treaty_length(t)
    st = G["market"].state
    ins = st.insurers[PLAYER]
    kind = t["kind"]
    share = t.get("share") or (0.3 if "quota" in kind else 0.0)
    ret, lim = t.get("retention") or 0.0, t.get("limit")
    if kind == "surplus":
        ret = ret or 1_000_000.0
    if kind in ("xol_per_risk", "xol_per_event", "aggregate_xol"):
        ret, lim = ret or 2_000_000.0, lim or 4_000_000.0
    if kind == "aggregate_quota_share":
        lim = lim or 10_000_000.0
    proto = Treaty(kind=kind, share=share, retention=ret, limit=lim or float("inf"), term_steps=t.get("term_steps") or reinsurers.RA.term)
    book = quote_book(st, ins, st.step)
    return _dumps(findings.reinsurance_quotes(st, ins, proto, book, _rates.prime(st, st.step), st.world.sim.scr_floor))


def research_view() -> str:
    """What the player has bought: the report findings the Decisions page shows (expense survey), with the fee and step bought."""
    st = G["market"].state
    ins = st.insurers[PLAYER]
    return _dumps({"bought": ins.operations.research_bought, "expense_survey": ins.research_findings.get("expense_survey"),
                   "fee_expense_survey": st.world.ops.fee_expense_survey, "step": st.step})


def table_stats() -> str:
    """Death rates per 1,000 of each pricing table at a few entry ages, policy year 1 and year 5, male and female (for the pricing basis aid)."""
    from deathstrain.tables import q_path
    w = G["market"].state.world
    ages = (25, 35, 45, 55, 65)
    out = {}
    for name, (m, f) in w.bases.items():
        out[name] = {sx: {str(a): [float(q_path(b, a, 5)[0]) * 1000, float(q_path(b, a, 5)[4]) * 1000] for a in ages} for sx, b in (("male", m), ("female", f))}
    return _dumps({"ages": ages, "tables": out})


def rate_view() -> str:
    """The interest-rate picture: current short rate, asset yield and prime, the history since the game began, the long-run level,
    and (once the rate outlook report is bought) the model's forecast fan."""
    st = G["market"].state
    ins = st.insurers[PLAYER]
    ra = st.world.sim.rates
    k = st.step
    bought = ins.operations.research_bought.get("rate_outlook")
    fc = ins.research_findings.get("rate_outlook")
    return _dumps({
        "step": k, "dt": st.config.dt, "short_rate": _rates.short_rate(st), "asset_yield": _rates.asset_yield(st), "prime": _rates.prime(st),
        "long_run_yield": ra.theta + ra.asset_spread, "asset_spread": ra.asset_spread, "kappa": ra.kappa, "sigma": ra.sigma,
        "history": _rates.history(st), "inflation": _rates.inflation_yoy(st), "inflation_history": _rates.inflation_history(st),
        "price_index": _rates.price_index(st), "inflation_long_run": ra.infl_a + ra.infl_b * ra.theta, "outlook": fc, "outlook_step": bought, "outlook_fee": st.world.ops.fee_rate_outlook,
    })


def work_view(st, ins) -> dict:
    """How busy each team was last quarter, the projects under way and the finished ones (Staffing tab)."""
    from deathstrain.operations import forecast_projects, project_name
    ops, spy = ins.operations, st.config.steps_per_year
    r = G["market"].last_reports.get(PLAYER)
    when = forecast_projects(ops, st.step, spy, st.world.ops)
    return {
        "played": r is not None,
        "teams": r.project_work if r else {},
        "use": {k: (None if v != v else v) for k, v in r.capacity_use.items()} if r else {},
        "lost_sales": r.lost_sales if r else 0,
        "next_year_end": (st.step + 1) % spy == 0,
        "queue": [{"kind": k, "name": project_name(p), "waited": st.step - p["queued"], "ahead": ahead, "team": team}
                  for k, p, (ahead, team) in zip(ops.project_queue, ops.queue_payloads, when)],
        "launching": [{"code": c, "stage": x["stage"]} for c, x in ins.launches.items()],
        "done": [{"year": row["year"], "q": row["q"], "items": row["projects_done"]} for row in G["log"] if row["projects_done"]],
    }


# Ranking (stage 1): for the first years the player is ranked against the companies that opened when they did, then against
# everyone. RANK_MODE = "full" ranks against the whole market from the first quarter instead.
RANK_TABLE_YEARS = 3
RANK_MODE = "startup_first"  # or "full"


def _score(sh) -> float:
    """Shareholder value: market cap + dividends paid - capital raised. A dividend or a share issue does not move it."""
    return sh.market_cap + sh.dividends_paid - sh.capital_raised


def _standing(reports, state, n: int) -> dict:
    """Where the player stands this quarter, in both tables. A company that has not sold a policy is in neither."""
    spy = state.config.steps_per_year
    if not G["log"]:
        G["sold"], G["ahead"] = set(), set()  # who has sold a policy; established insurers that have been above the player
    G["sold"] |= {k for k in state.insurers if sum(reports[k].new_business) > 0 or sum(reports[k].in_force_end) > 0}
    bots = G["market"].bots
    entry = {k: bots[k].spec.entry for k in state.insurers if k in bots}
    ranked = [k for k, i in state.insurers.items() if k != PLAYER and i.status != "ruined" and k in G["sold"]]
    startups = [k for k in ranked if entry.get(k) == "startup"]
    score = _score(reports[PLAYER].shares)
    sold = PLAYER in G["sold"]
    closed = {k for k, i in state.insurers.items() if i.status == "run_off"}  # shown below every company still open
    place = lambda others: 1 + sum(1 for k in others if k not in closed and _score(reports[k].shares) > score) if sold else None  # noqa: E731
    incumbents = [k for k in ranked if entry.get(k) == "incumbent"]
    overtook = sold and any(k in G["ahead"] and _score(reports[k].shares) < score for k in incumbents)
    if sold:
        G["ahead"] |= {k for k in incumbents if _score(reports[k].shares) > score}
    last = RANK_TABLE_YEARS * spy  # the last quarter of the start-up table
    table = "startup" if RANK_MODE == "startup_first" and n <= last else "full"
    rank = {"startup": place(startups), "full": place(ranked)}
    size = {"startup": len(startups) + sold, "full": len(ranked) + sold}
    return {
        "score": score, "sold": sold, "table": table, "rank": rank[table], "n_ranked": size[table],
        "rank_startup": rank["startup"], "n_startup": size["startup"], "rank_full": rank["full"], "n_full": size["full"],
        "year_end": n % spy == 0, "full_years": n > last, "overtook": overtook,
        "switch_soon": table == "startup" and n > last - min(2, spy), "switched": RANK_MODE == "startup_first" and n == last + 1,
    }


def _log(reports, state) -> None:
    """One compact row per quarter, kept for the post-mortem, trend charts and the dashboard."""
    r = reports[PLAYER]
    spy = state.config.steps_per_year
    n = state.step - state.start_step
    sh = {k: reports[k].shares for k in state.insurers}
    live = [k for k, i in state.insurers.items() if i.status != "ruined"]
    rivals = [k for k in live if k != PLAYER]
    mine = sh[PLAYER]
    avg = lambda f: float(np.mean([f(k) for k in rivals])) if rivals else None  # noqa: E731
    G["log"].append({
        "n": n, "year": (n - 1) // spy + 1, "q": (n - 1) % spy + 1, "assets": r.assets, "reserves": r.reserves_end,
        "scr": r.scr, "free_assets": r.free_assets_end, "cover_ratio": r.cover_ratio, "premiums": r.premiums,
        "claims": r.claims_paid, "expenses": r.expenses + r.overhead, "ae_count": r.ae_count, "status": r.status,
        "in_force": float(sum(r.in_force_end)), "market_share": r.market_share,
        "profit": profit_of(r), "asset_yield": _rates.asset_yield(state, state.step - 1), "prime": _rates.prime(state, state.step - 1), "ev": mine.ev, "market_cap": mine.market_cap, "share_price": mine.price,
        "value_created": mine.value_created, **_standing(reports, state, n),
        "industry_profit": avg(lambda k: profit_of(reports[k])), "industry_cap": avg(lambda k: sh[k].market_cap),
        "top_rival_cap": max((sh[k].market_cap for k in rivals), default=None),
        "top_rival_created": max((sh[k].value_created for k in rivals), default=None),
        "industry_share": float(np.mean([reports[k].market_share for k in rivals])) if rivals else None,
        "top_rival_share": max((reports[k].market_share for k in rivals), default=None),
        "new_business": float(sum(r.new_business)), "lost_sales": r.lost_sales,
        "projects_done": [d for d in r.project_work.get("done", []) if d["final"]],
    })


def _play(dec) -> dict:
    """Run one quarter and record it: the log row, and what finished (projects, research, launches)."""
    m = G["market"]
    ins = m.state.insurers[PLAYER]
    before = quarter_notes.snapshot(ins)
    reports = m.play({PLAYER: dec})
    ins = m.state.insurers[PLAYER]
    after = quarter_notes.snapshot(ins)
    _log(reports, m.state)
    row = G["log"][-1]
    covers = {(t.kind, t.products) for t in ins.treaties if t.start_step + t.term_steps > m.state.step + 1}
    row["treaty_ending"] = any(t.start_step + t.term_steps == m.state.step + 1 and (t.kind, t.products) not in covers for t in ins.treaties)
    row["stopped"] = [launches.PRODUCT_NAMES[c] for c, x in ins.launches.items() if x["stage"] == "design"
                      and any(ins.operations.staff[role] < 1 for role in launches.rule(c).staff)]
    row["rate40"] = float(next(iter(ins.products.values())).price_list[0, 40 - 18, quarter_notes.TERM20])  # the first product's
    items = (quarter_notes.changes(before, after, reports[PLAYER].projects_completed) + quarter_notes.approved(before, after)
             + quarter_notes.arrived(ins, reports[PLAYER].step))
    if items:
        G["done"].append({"n": row["n"], "year": row["year"], "q": row["q"], "items": items})
    return reports


def completions() -> str:
    """Every quarter in which something finished, with what it changed (before and after)."""
    return _dumps(G["done"])


def quarter_report(n: int = 0) -> str:
    """The report of played quarter n (1 = the first; 0 = the last), with what got worse and where to look."""
    st = G["market"].state
    rows = G["log"]
    if not rows:
        return "null"
    n = int(n) or len(rows)
    if not 1 <= n <= len(rows):
        raise ValueError("no such quarter")
    at = lambda i: st.history[st.start_step + i - 1].reports[PLAYER]  # noqa: E731
    r, p = at(n), at(n - 1) if n > 1 else None
    everyone = lambda i: st.history[st.start_step + i - 1].reports  # noqa: E731
    news = quarter_notes.rival_news(everyone(n), everyone(n - 1), PLAYER, launches.PRODUCT_NAMES) if n > 1 else []
    report = {f.name: getattr(r, f.name) for f in dataclasses.fields(r) if f.name != "rival_premiums"}
    return _dumps({"n": n, "year": rows[n - 1]["year"], "q": rows[n - 1]["q"], "report": report,
                   "worse": quarter_notes.quarter_check(r, p, rows[n - 1], rows[n - 2] if n > 1 else None), "news": news})


def last_report() -> str:
    r = G["market"].last_reports.get(PLAYER)
    return _dumps(r)


def decision_history() -> str:
    """The raw decisions given at each played step, for the History screen's event markers."""
    return _dumps(G["history"])


def log() -> str:
    return _dumps(G["log"])


# What a new company does in its first quarter unless the player says otherwise. The set-up screen shows these values.
STARTER_PLAN = {"marketing_budget": 1_000_000, "sign_broker": True, "channels_on": {"broker": True, "direct": True},
                "move_office_to": "large"}


def _with_starter_plan(raw: dict) -> dict:
    """The decisions as they are played. At set-up each part of the starter plan holds unless `raw` sets it, so changing
    one thing keeps the rest; to drop a part the draft says so (no marketing 0, no agreement False, no move None)."""
    if G["market"].state.insurers[PLAYER].decisions is not None:
        return raw
    out = {**STARTER_PLAN, **raw}
    if "sign_broker" not in raw and not out["channels_on"].get("broker"):
        out["sign_broker"] = False  # no fee for a channel the player has switched off
    if set(raw) <= {"first_product"}:
        out["note"] = "starter defaults"
    return out


# ---------------------------------------------------------------------------
# The yearly budget (budget.py)
# ---------------------------------------------------------------------------


def _year_quarter() -> tuple[int, int, int]:
    """(game year from 1, quarter of it from 0, quarters in a year) for the quarter about to be played."""
    st = G["market"].state
    spy = st.config.steps_per_year
    year, quarter = divmod(st.step - st.start_step, spy)
    return year + 1, quarter, spy


def _reports(year: int) -> list:
    """The player's reports of the quarters of game year `year` already played."""
    st = G["market"].state
    spy = st.config.steps_per_year
    first = st.start_step + (year - 1) * spy
    return [st.history[j].reports[PLAYER] for j in range(max(first, st.start_step), min(first + spy, st.step))]


def _with_budget(raw: dict) -> dict:
    """The quarter's decisions with its budget entry worked out: at the start of a year (or at the third quarter's
    reforecast) the forecast of these very decisions, with the player's own figures where they typed any. The figures
    go into the decision log, so a reload judges the year against the same ones."""
    raw = dict(raw)
    asked = raw.pop("budget", None) or {}
    st = G["market"].state
    ins = st.insurers[PLAYER]
    year, quarter, spy = _year_quarter()
    reforecast = bool(asked.get("reforecast"))
    if ins.status == "ruined" or not (quarter == 0 or reforecast):
        return _with_starter_plan(raw)
    raw = _with_starter_plan(raw)
    if reforecast and quarter != 0 and (quarter != spy // 2 or ins.budget.get("reforecast_used")):
        raise ValueError("one reforecast is allowed, in the third quarter of the year")
    ahead = _budget.figures(_forecast.total(_forecast.forecast(st, PLAYER, decisions_from(raw), spy - quarter)))
    if quarter:
        ahead = _budget.add(_budget.actuals(_reports(year)), ahead)
    return {**raw, "budget": _budget.make(ahead, asked.get("plan"), reforecast=quarter != 0)}


_LEVEL_TEXT = {
    "high": "While it is 75 or more, new shares are 2 points cheaper to issue and investors pay 5% more for your business.",
    "normal": "At 75 or more, new shares get cheaper to issue and your price multiple rises 5%. Under 40, both go the other "
              "way and the board refuses more than R3m of one-off spending that was not in your budget.",
    "low": "New shares cost 5 points more to issue, your price multiple is 5% lower and more than R3m of unplanned one-off "
           "spending is refused. Under 20 at a year end brings a final warning.",
    "final": "Under 20 at a year end is a final warning. Under 20 again a year later and the board replaces you.",
}


def budget_view(decisions_json: str = "{}") -> str:
    """The Budget page and the board card: this year's plan (or the one proposed for it), the year so far, what the
    draft decisions make of the full year, last year, and the board's confidence. Changes nothing."""
    st = G["market"].state
    ins = st.insurers[PLAYER]
    year, quarter, spy = _year_quarter()
    b = ins.budget
    done_reports = _reports(year)
    done = _budget.actuals(done_reports) if done_reports else None
    raw = _raw_draft(decisions_json)
    refused = None
    try:
        rows = _forecast.forecast(st, PLAYER, decisions_from(_with_starter_plan(raw)), spy - quarter)
    except (ValueError, TypeError, KeyError) as e:
        refused, rows = str(e), _baseline_rows(spy - quarter)
    ahead = _budget.figures(_forecast.total(rows))
    expected = {x: ahead[x] + (done[x] if done else 0.0) for x in _budget.FIGURES}
    has_plan = b.get("year") == year
    conf = ins.shareholding.confidence
    last = _reports(year - 1) if year > 1 else []
    return _dumps({
        "year": year, "quarter": quarter + 1, "lines": [[x, _budget.NAMES[x]] for x in _budget.PLAN_LINES],
        "plan": b["plan"] if has_plan else {x: expected[x] for x in _budget.PLAN_LINES},
        "proposed": not has_plan, "forecast": b["forecast"] if has_plan else expected,
        "actual_to_date": done, "expected": expected, "refused": refused,
        "reforecast_figures": _budget.add(done, ahead) if done else expected,  # claims luck so far taken out
        "last_year": _budget.actuals(last) if last else None,
        "confidence": conf, "level": _budget.level(conf), "level_text": _LEVEL_TEXT[_budget.level(conf)],
        "why": b.get("last_reason"), "history": b.get("history", []),
        "warned": b.get("warned_year") == year - 1, "fired": ins.shareholding.fired,
        "can_set": quarter == 0 and not st.game_over,
        "can_reforecast": quarter == spy // 2 and has_plan and not b.get("reforecast_used") and not st.game_over,
        "reforecast_cost": _budget.REFORECAST_POINTS,
    })


def _over_budget(before: list, after: list) -> list[str]:
    """What the draft would put the year over budget on, in words (the money bar)."""
    ins = G["market"].state.insurers[PLAYER]
    year, quarter, spy = _year_quarter()
    if ins.budget.get("year") != year:
        return []
    done = _budget.actuals(_reports(year)) if quarter else {}
    was, now = (_budget.figures(_forecast.total(r[:spy - quarter])) for r in (before, after))
    out = []
    for x, what in (("marketing", "marketing"), ("running", "running cost"), ("one_off", "one-off spending")):
        over = done.get(x, 0.0) + now[x] - ins.budget["plan"][x]
        if over > _budget.COST_IGNORE and now[x] - was[x] > 50_000:
            out.append(f"This puts you {_forecast._rand(over)} over your {what} budget.")
    return out


def impact_preview(decisions_json: str = "{}", code: str | None = None) -> str:
    """Expected effect of the draft decisions, from engine calculations on a copy (preview.py). Changes nothing."""
    raw = json.loads(decisions_json or "{}")
    raw.pop("budget", None)
    raw = _with_starter_plan(raw)
    try:
        dec = decisions_from(raw)
    except (ValueError, TypeError, KeyError) as e:
        return _dumps({"refused": str(e)})
    main = dec.first_product or next(iter(G["market"].state.insurers[PLAYER].products))
    return _dumps(preview(G["market"].state, PLAYER, dec, code or next(iter(dec.products), main)))


_baseline: dict = {}  # "change nothing" for the current step: {key, rows}


def _baseline_rows(quarters: int) -> list:
    """The forecast with no draft: the same for every edit of a step, so it is worked out once."""
    m = G["market"]
    key = (id(m), m.state.seed, m.state.step, len(G["history"]))
    if _baseline.get("key") != key or len(_baseline["rows"]) < quarters:
        rows = _forecast.forecast(m.state, PLAYER, decisions_from(_with_starter_plan({})), quarters)
        _baseline.clear()
        _baseline.update(key=key, rows=rows)
    return _baseline["rows"][:quarters]


def _raw_draft(decisions_json: str) -> dict:
    raw = json.loads(decisions_json or "{}")
    raw.pop("note", None)
    raw.pop("budget", None)  # a plan changes no money
    return raw


def forecast(decisions_json: str = "{}", quarters: int = 1) -> str:
    """Expected quarters if nothing changes ("before") and with the draft ("after"), and why they differ
    (forecast.py). A draft the game would refuse gives the reason and "before". Changes nothing."""
    quarters = max(1, min(int(quarters), 4))
    before = _baseline_rows(quarters)
    out = {"refused": None, "quarters": quarters, "before": _forecast.public(before), "after": None, "why": [],
           "notes": list(_forecast.NOTES)}
    raw = _raw_draft(decisions_json)
    try:
        dec = decisions_from(_with_starter_plan(raw))
        after = before if not raw else _forecast.forecast(G["market"].state, PLAYER, dec, quarters)
    except (ValueError, TypeError, KeyError) as e:
        out["refused"] = str(e)
        return _dumps(out)
    out["after"] = _forecast.public(after)
    if raw and quarters == 4:
        out["over_budget"] = _over_budget(before, after)
    if raw:
        out["why"] = _forecast.why(_forecast.total(before), _forecast.total(after), dec)
    return _dumps(out)


_SETTING_NAMES = {
    "marketing_age": "Who marketing is aimed at", "channels_on": "Sales channels", "pay": "Staff pay", "raise_rate": "Yearly pay rise",
    "study": "Exam support", "uw_menu": "Underwriting levels", "rating": "Rating risky applicants", "reviewable": "Reviewable premiums",
    "escalate": "Cover that rises with inflation", "review": "Premium review", "sign_broker": "Sign the broker agreement",
    "buy_office": "Buy the office", "sell_office": "Sell the office", "standby_limit": "Standby loan facility",
    "retention_programme": "Retention programme", "asset_strategy": "Asset strategy", "reinsure": "New reinsurance",
    "cancel_treaties": "Cancel reinsurance", "buy_research": "Research reports", "projects": "Actuarial projects",
    "cox_factors": "Cox model", "factor_loadings": "Pricing by factor", "pricing_basis": "Pricing basis",
    "reserving_basis": "Reserving basis", "dividend": "Dividend", "issue_shares": "Issue shares",
}


def _setting_text(key: str, value) -> str:
    """One changed setting, in a few words."""
    ins = G["market"].state.insurers[PLAYER]
    if key == "sign_broker" and not value:
        return "No broker agreement"
    if key == "move_office_to" and not value:
        return "Stay in the small office"
    if key in ("marketing_budget", "brand_budget"):
        now = getattr(ins, key)
        label = "Marketing" if key == "marketing_budget" else "Brand spending"
        return f"{label} {'up' if value > now else 'down' if value < now else 'set'} to {_forecast._rand(value)}"
    if key in ("hire", "fire"):
        who = ", ".join(f"{n} {role.replace('_', ' ')}" for role, n in value.items())
        return f"{'Hire' if key == 'hire' else 'Let go'} {who}"
    if key == "move_office_to":
        return f"Move to the {str(value).replace('_', ' ')} office"
    if key in ("borrow_mortgage", "borrow_sub_loan"):
        return f"Borrow {_forecast._rand(value)} ({'mortgage' if key == 'borrow_mortgage' else 'subordinated loan'})"
    if key in ("launches", "cancel_launch", "start_sales"):
        what = {"launches": "Launch", "cancel_launch": "Cancel the launch of", "start_sales": "Start selling"}[key]
        return f"{what} " + ", ".join(str(c).replace("_", " ") for c in value)
    if key == "first_product":
        return f"Open with {str(value).replace('_', ' ')}"
    return _SETTING_NAMES.get(key, key.replace("_", " ").capitalize())


def _changes(raw: dict) -> list:
    """[(what it is, the draft with only that change)] on top of what would happen with no draft (at set-up, the
    starter plan)."""
    base = _with_starter_plan({})
    base.pop("note", None)
    out = []
    if raw:
        raw = _with_starter_plan(raw)
        raw.pop("note", None)
    for key, value in raw.items():
        if key == "products":
            for code, pd in value.items():
                only = {**base, "products": {code: pd}}
                if "pricing_basis" in raw:
                    only["pricing_basis"] = raw["pricing_basis"]
                out.append((f"New prices for {code.replace('_', ' ')}", only))
        elif base.get(key) != value:
            out.append((_setting_text(key, value), {**base, key: value}))
    return out


def forecast_split(decisions_json: str = "{}") -> str:
    """Each changed setting applied on its own: what it does to a year's profit and to available capital, compared
    with changing nothing. A setting that cannot be made on its own is left out."""
    before = _forecast.total(_baseline_rows(4))
    items = []
    for text, only in _changes(_raw_draft(decisions_json)):
        try:
            rows = _forecast.forecast(G["market"].state, PLAYER, decisions_from(only), 4)
        except (ValueError, TypeError, KeyError):
            continue
        after = _forecast.total(rows)
        profit, capital = after["profit"] - before["profit"], after["available_capital"] - before["available_capital"]
        if abs(profit) >= 500 or abs(capital) >= 500:
            items.append({"text": text, "profit": profit, "available_capital": capital})
    return _dumps({"items": sorted(items, key=lambda x: -abs(x["profit"]))})


def new_business(code: str = "") -> str:
    """Value of new business over the last quarter's sales (preview.new_business_value)."""
    code = code or next(iter(G["market"].state.insurers[PLAYER].products))
    return _dumps(new_business_value(G["market"].state, PLAYER, code))


def step(decisions_json: str = "{}") -> str:
    m = G["market"]
    if m is None:
        raise RuntimeError("no game running")
    raw = _with_budget(json.loads(decisions_json or "{}"))
    dec = decisions_from(raw)
    before = copy.deepcopy(m)  # about 30 ms: a refused quarter must leave no trace, or the save would replay differently
    try:
        reports = _play(dec)
    except Exception:
        G["market"] = before
        raise
    G["history"].append(raw)
    return _dumps({"summary": json.loads(summary()), "report": reports[PLAYER]})


def summary() -> str:
    m = G["market"]
    s = m.state
    ins = s.insurers[PLAYER]
    r = m.last_reports.get(PLAYER)
    spy = s.config.steps_per_year
    played = s.step - s.start_step
    return _dumps({
        "step": s.step, "played_steps": played, "steps_per_year": spy,
        "total_steps": s.config.n_steps - s.start_step,
        "year": played // spy + 1, "quarter": played % spy + 1,
        "game_over": s.game_over, "status": ins.status,
        "cash": getattr(r, "assets", None), "free_assets": getattr(r, "free_assets_end", None),
        "cover_ratio": getattr(r, "cover_ratio", None), "market_share": getattr(r, "market_share", None),
        "seed": s.seed, "n_insurers": len(s.insurers),
        # shareholders.py: price, market cap, value created, what a dividend may be now
        "share_price": ins.shareholding.price, "shares": ins.shareholding.shares,
        "market_cap": ins.shareholding.price * ins.shareholding.shares,
        "value_created": getattr(getattr(r, "shares", None), "value_created", None),
        "dividend_allowed_now": s.step % spy == 0 and len(ins.shareholding.ev_history) >= 2,
        "max_dividend": max_dividend(ins), "issue_price": issue_price(ins), "fired": ins.shareholding.fired,
    })


def profit_test(code: str, sex: int, age: int, term: int, sum_insured: float, level: int | None = None) -> str:
    """Profit test of one model point at your current price list. `level` defaults to the product's model level
    (0 totals only, 1 by-year grid and measures, 2 adds stresses and capital)."""
    st = G["market"].state
    ins = st.insurers[PLAYER]
    line = ins.products[code]
    if term not in (10, 15, 20):
        raise ValueError("term must be 10, 15 or 20")
    if not 18 <= age <= 65:
        raise ValueError("entry age must be 18 to 65")
    rate = float(line.price_list[int(sex), int(age) - 18, (10, 15, 20).index(int(term))])
    if rate != rate:
        raise ValueError("no rate for that age and term")
    mp = ModelPoint(PRODUCTS[code], int(sex), int(age), int(term), float(sum_insured), rate * float(sum_insured) / 1000.0)
    setup = setup_from_insurer(st.world, ins, code)
    a = setup.assumptions(int(sex), int(age), int(term))
    lvl = line.model_level if level is None else int(level)
    res = run_profit_test(mp, a, line.criterion, lvl, n_policies=max(1, int(ins.operations.staff.get("operations", 1)) * 100))
    out = jsonable(res)
    out["premium"] = mp.premium
    out["rate_per_1000"] = rate
    out["model_level"] = line.model_level
    return json.dumps(out, separators=(",", ":"))


def _seed_stats(market) -> None:
    """The player's first industry-statistics edition is free, so the Market page works from day one. After that it ages
    until the player buys a fresh edition (R150k a year, Decisions > Research)."""
    st = market.state
    snap = market_overview(st, PLAYER)
    snap["step"] = st.step - 1  # an edition is as of the END of a step (the engine's bought editions are); this one is as of day one
    st.insurers[PLAYER].research_findings["industry_stats"] = snap


def market_view(top: int = 5) -> str:
    """Niche finder and market overview for the screen: rate cards cut to sample ages (term 20).
    Rivals' published rates, channels and policy counts are public and always live. The heatmap (insured share and price by
    age, income and product) and the key opportunity come from the player's latest industry-statistics edition, which ages."""
    st = G["market"].state
    ov = market_overview(st, PLAYER, None, int(top))
    snap = st.insurers[PLAYER].research_findings.get("industry_stats")
    fee = st.world.ops.fee_industry_stats
    if snap is not None:
        for k in ("segments", "under_served", "overall_insured_share"):
            ov[k] = snap[k]
        ov["stats"] = {"available": True, "step": snap["step"], "age_years": (st.step - 1 - snap["step"]) * st.config.dt, "fee": fee}
    else:
        ov["segments"] = [{k: v for k, v in sg.items() if k in ("age_band", "income_band", "product", "adults")} for sg in ov["segments"]]
        ov["under_served"], ov["overall_insured_share"] = [], None
        ov["stats"] = {"available": False, "fee": fee}
    ages = (25, 35, 45, 55)
    for r in ov["rivals"].values():
        card = r.pop("rate_card")
        r["rates"] = {c: [float(pl[0, a - 18, 2]) for a in ages] for c, pl in card.items()}
        if "level_term" in card:  # the same cut by the age bands of niche pricing
            r["band_rates"] = [float(card["level_term"][0, (lo + hi - 1) // 2 - 18, 2]) for lo, hi in AGE_BANDS]
    ov["rate_ages"] = ages
    return _dumps(ov)


def save() -> str:
    return json.dumps({"version": SAVE_VERSION, "config": G["cfg"], "history": G["history"]})


def load_save(save_json: str) -> str:
    """Rebuild a game by replaying the saved decisions. Returns the summary."""
    sv = json.loads(save_json)
    if sv.get("version") != SAVE_VERSION:
        raise ValueError("This save is from an older version of the game and cannot be opened. Start a new game.")
    G["market"], G["cfg"], G["history"], G["log"], G["done"] = _build(sv["config"]), sv["config"], [], [], []
    for raw in sv["history"]:
        _play(decisions_from(raw))
        G["history"].append(raw)
    return summary()
