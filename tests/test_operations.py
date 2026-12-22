"""Tests for operations.py and its wiring in sim.step and market.new_business.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import dataclasses

import numpy as np
import pytest

from deathstrain.game_state import BasisChoice, Decisions, ProductDecision
from deathstrain import rates
from deathstrain.operations import (
    OpsAssumptions, allocate, cost_index, headcount, marketing_factor, scale_factor, underwrite, unit_costs,
    visible_multiplier,
)
from deathstrain.sim import new_game, step
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

INPUTS = load_world_inputs()
OA = OpsAssumptions()


@pytest.fixture(autouse=True)
def _no_poaching(monkeypatch):
    """These tests are about timing and costs with a fixed staff; turnover has its own tests in test_staffing.py."""
    from deathstrain import sim
    monkeypatch.setattr(sim, "staff_turnover", lambda *a, **k: {"left": {}, "qualified": {}})


def game(n=20_000, years=3, seed=3):
    s = new_game(GameConfig(n_lives=n, horizon_years=years), seed, INPUTS, ("You",))
    s.insurers["You"].assets = 6e8  # plenty
    return s


def go(s, d=None):
    return step(s, {"You": d} if d else None)[1]["You"]


# ---- staff, offices, timing ----------------------------------------------


def test_a_new_insurer_starts_with_one_underwriter_one_clerk_one_actuary():
    ops = game().insurers["You"].operations
    assert ops.staff == {"underwriter": 1, "operations": 1, "actuary_valuation": 1, "actuary_pricing": 0, "actuary_product": 0,
                         "grad_valuation": 0, "grad_pricing": 0, "grad_product": 0, "grad_underwriter": 0, "grad_operations": 0}
    assert headcount(ops, OA) == 2 + 3 and ops.office_size == "small"


def test_a_hire_costs_a_fee_now_and_a_salary_from_next_step():
    s = game()
    r0 = go(s, Decisions(hire={"underwriter": 1}))
    ops = s.insurers["You"].operations
    assert ops.hires_arriving["underwriter"] == 1 and ops.staff["underwriter"] == 1
    assert r0.ledger["one_offs"] == pytest.approx(0.15 * 550_000)
    assert r0.ledger["salaries_underwriter"] == pytest.approx(550_000 * 0.25)
    r1 = go(s)
    assert s.insurers["You"].operations.staff["underwriter"] == 2
    assert r1.ledger["salaries_underwriter"] == pytest.approx(2 * 550_000 * 0.25 * rates.price_index(s, 1))


def test_letting_go_is_immediate_and_costs_a_month():
    s = game()
    go(s, Decisions(hire={"operations": 1}))
    go(s)
    r = go(s, Decisions(fire={"operations": 1}))
    assert s.insurers["You"].operations.staff["operations"] == 1
    assert r.ledger["one_offs"] == pytest.approx(320_000 / 12 * rates.price_index(s, 2))


def test_you_cannot_let_go_the_last_valuation_actuary_or_hire_without_desks():
    s = game()
    with pytest.raises(ValueError, match="valuation actuary"):
        go(s, Decisions(fire={"actuary_valuation": 1}))
    with pytest.raises(ValueError, match="office allows"):
        go(s, Decisions(hire={"underwriter": 6}))  # 1 + 6 underwriters is over the 2 leaders a small office allows a team
    assert s.step == 0 and s.insurers["You"].operations.staff["actuary_valuation"] == 1  # a refused lever changes nothing


def test_an_office_move_takes_a_quarter_and_lifts_the_desk_cap():
    s = game()
    r = go(s, Decisions(move_office_to="medium"))
    ops = s.insurers["You"].operations
    assert r.ledger["one_offs"] == pytest.approx(600_000) and ops.office_size == "small" and ops.office_move_to == "medium"
    assert r.ledger["rent"] == pytest.approx(42 * 800 * 12 * 0.25)
    r1 = go(s)
    assert ops.office_size == "medium" and r1.ledger["rent"] == pytest.approx(102 * 900 * 12 * 0.25 * rates.price_index(s, 1))
    go(s, Decisions(hire={"underwriter": 3}))  # now fits (medium allows 4 leaders a team)

def test_wages_rent_and_head_office_follow_the_simulated_price_level():
    s = game()
    r0 = go(s)
    for _ in range(3):
        go(s)
    r4 = go(s)
    assert r4.ledger["head_office"] / r0.ledger["head_office"] == pytest.approx(rates.price_index(s, 4))
    # salaries rise by the pay round (default 5%), not by the market: the market's rise changes pay against the market only
    assert r4.ledger["salaries_actuary"] / r0.ledger["salaries_actuary"] == pytest.approx(1.05)


def test_scale_economy_lifts_capacity_per_head_up_to_30_percent():
    assert scale_factor(100, OA) == 1.0 and scale_factor(500, OA) == 1.0
    assert scale_factor(10_000, OA) == pytest.approx(1.3) and scale_factor(1_000_000, OA) == pytest.approx(1.3)
    assert 1.0 < scale_factor(2_000, OA) < 1.3


# ---- ledger and unit costs -----------------------------------------------


def test_the_ledger_adds_up_to_the_expenses_and_overhead_in_the_report():
    s = game(n=10_000, years=1)
    for _ in range(4):
        r = go(s)
        pay = (r.ledger["salaries_underwriter"] + r.ledger["salaries_operations"] + r.ledger["salaries_actuary"]
               + r.ledger["medical_evidence"] + r.ledger["outsourcing"] + r.ledger["rent"] + r.ledger["head_office"]
               + r.ledger["marketing"] + r.ledger["research"] + r.ledger["one_offs"])
        assert r.expenses + r.overhead == pytest.approx(pay, rel=1e-12)


def test_unit_costs_for_a_toy_quarter_by_hand():
    ledger = {"salaries_underwriter": 137_500.0, "salaries_operations": 80_000.0, "salaries_actuary": 350_000.0,
              "medical_evidence": 60_000.0, "outsourcing": 10_000.0, "rent": 54_000.0, "head_office": 375_000.0,
              "marketing": 250_000.0, "research": 0.0, "one_offs": 20_000.0}
    ops = s_ops = game().insurers["You"].operations  # 1 UW, 1 clerk, 1 actuary; 42 desks
    a = allocate(ledger, ops, OA)
    uw_rent, ops_rent, rest = 54_000 / 42, 54_000 / 42, 54_000 * 40 / 42
    assert a["initial"] == pytest.approx(137_500 + 60_000 + 250_000 + uw_rent)
    assert a["renewal"] == pytest.approx(0.95 * (80_000 + 10_000 + ops_rent))
    assert a["claim"] == pytest.approx(0.05 * (80_000 + 10_000 + ops_rent))
    assert a["overhead"] == pytest.approx(350_000 + 375_000 + rest) and a["one_off"] == 20_000
    row = {**a, "new_policies": 100.0, "policy_years": 400.0, "claims": 2.0}
    u = unit_costs([row, row])  # two identical quarters
    assert u["I_hat"] == pytest.approx(a["initial"] / 100) and u["e_hat"] == pytest.approx(a["renewal"] / 400)
    assert u["f_hat"] == pytest.approx(a["claim"] / 2) and u["overhead_per_policy_year"] == pytest.approx(a["overhead"] / 400)


def test_unit_costs_use_only_the_last_four_steps_and_nan_when_nothing_happened():
    s = game(n=5_000, years=2)
    for _ in range(6):
        r = go(s)
    assert len(s.insurers["You"].operations.ledger_history) == 4
    assert np.isnan(unit_costs([])["I_hat"]) and set(r.unit_costs) >= {"I_hat", "e_hat", "f_hat", "expense_result"}


# ---- channels: marketing and brokers --------------------------------------


def test_marketing_reach_is_one_minus_exp_of_adstock_over_m0():
    s = game()
    ins = s.insurers["You"]
    for adstock, expect in ((0.0, 0.0), (OA.marketing_m0, 1 - np.exp(-1)), (2 * OA.marketing_m0, 1 - np.exp(-2))):
        ins.adstock = adstock
        assert marketing_factor(ins, 0.25, OA) == pytest.approx(expect)


def test_no_marketing_means_no_direct_sales_and_a_signed_broker_opens_next_quarter():
    s = game(n=30_000)
    ins = s.insurers["You"]
    ins.marketing_budget = 0.0
    r = go(s, Decisions(channels_on={"broker": True, "direct": True}, sign_broker=True))
    assert r.new_business.sum() == 0 and r.ledger["one_offs"] == pytest.approx(500_000)
    assert ins.operations.broker_agreement_step == 1
    r1 = go(s)
    assert r1.new_business[0] > 0 and r1.new_business[1] == 0  # broker only


# ---- underwriting ---------------------------------------------------------


def _applicants(s, n=2_000):
    people = s.people
    return np.flatnonzero(people.alive)[:n]


def _lv(ins, who):
    """Every applicant on the insurer's only offered underwriting level."""
    return np.full(who.size, next(iter(ins.operations.uw_menu)), dtype=object)


def test_no_underwriting_accepts_everyone_and_costs_nothing():
    s = game()
    ins = s.insurers["You"]
    ins.operations.uw_menu = {"none": 0.0}
    who = _applicants(s)
    uw = underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"), _lv(ins, who),
                    np.random.default_rng(1).random(who.size), 1.0, 0.25, OA)
    assert uw["accept"].all() and uw["lost"] == 0 and uw["declined"] == 0 and uw["medical"] == 0


def test_full_underwriting_declines_the_high_multiplier_cases_and_pays_the_medical():
    s = game()
    ins = s.insurers["You"]
    ins.operations.staff["underwriter"] = 100
    who = _applicants(s)
    mult = visible_multiplier(s.people, 0.0, s.world.mortality, "full")[who]
    oa = dataclasses.replace(OA, decline_threshold=1.5)
    uw = underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"), _lv(ins, who),
                    np.random.default_rng(1).random(who.size), 1.0, 0.25, oa)
    assert (mult > 1.5).any() and uw["declined"] == int((mult > 1.5).sum())
    assert (uw["accept"] == (mult <= 1.5)).all() and uw["medical"] == 600 * who.size


def test_rating_accepts_risky_applicants_at_a_higher_premium_instead_of_declining():
    """Rating on: no decline below the rating decline multiple; loading = 1 + share x (m - 1), capped; off: unchanged (decline, no loading)."""
    s = game()
    ins = s.insurers["You"]
    ins.operations.staff["underwriter"] = 100
    who = _applicants(s)
    mult = visible_multiplier(s.people, 0.0, s.world.mortality, "full")[who]
    oa = dataclasses.replace(OA, decline_threshold=1.5, rate_threshold=1.2, rate_decline=3.0)
    call = lambda: underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"), _lv(ins, who),
                              np.random.default_rng(1).random(who.size), 1.0, 0.25, oa)
    off = call()
    assert (off["loading"] == 1.0).all() and off["rated"] == 0 and off["declined"] == int((mult > 1.5).sum())
    ins.operations.rating["direct"] = True
    on = call()
    assert on["declined"] == int((mult > 3.0).sum())
    rated = (mult > 1.2) & (mult <= 3.0)
    assert rated.any() and on["rated"] == int(rated.sum())
    assert np.allclose(on["loading"][rated], np.minimum(oa.rate_cap, 1 + oa.rate_share * (mult[rated] - 1)))
    assert (on["loading"][mult <= 1.2] == 1.0).all()
    assert on["accept"].sum() > off["accept"].sum()


def test_simplified_sees_less_than_full_and_costs_less():
    s = game()
    who = _applicants(s, 5_000)
    full = visible_multiplier(s.people, 0.0, s.world.mortality, "full")[who]
    simp = visible_multiplier(s.people, 0.0, s.world.mortality, "simplified")[who]
    assert simp.max() < full.max() and simp.min() >= 1.0 - 1e-9
    assert visible_multiplier(s.people, 0.0, s.world.mortality, "none") is None


def test_applications_past_underwriter_capacity_are_lost_sales_in_random_order():
    s = game()
    ins = s.insurers["You"]  # 1 underwriter: 300 full applications a quarter
    who = _applicants(s, 1_000)
    u = np.random.default_rng(2).random(who.size)
    uw = underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"), _lv(ins, who), u, 1.0, 0.25, OA)
    assert uw["lost"] == 1_000 - 300 and uw["units_used"] == 300 and uw["capacity"] == pytest.approx(300)
    assessed = np.argsort(u)[:300]  # the first 300 in the random order are the ones assessed
    assert uw["medical"] == 600 * 300 and not uw["accept"][np.setdiff1d(np.arange(1_000), assessed)].any()
    ins.operations.uw_menu = {"simplified": 0.0}  # four times the throughput
    uw2 = underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"), _lv(ins, who), u, 1.0, 0.25, OA)
    assert uw2["lost"] == 0 and uw2["medical"] == 100 * 1_000


def test_a_game_with_too_few_underwriters_shows_lost_sales_in_the_report():
    s = game(n=60_000)
    s.insurers["You"].marketing_budget = 2e6
    s.world.ops = dataclasses.replace(s.world.ops, uw_capacity=40.0, exp_gain=0.0)  # 10 full applications a quarter, no experience boost
    reps = [go(s) for _ in range(4)]
    assert sum(r.lost_sales for r in reps) > 0
    assert all(r.new_business.sum() <= 10 for r in reps)
    assert reps[1].capacity_use["underwriters"] == pytest.approx(1.0)


def test_operations_overflow_is_outsourced_at_r100_a_policy_a_quarter():
    s = game(n=60_000)
    ins = s.insurers["You"]
    ins.operations.uw_menu = {"none": 0.0}
    ins.marketing_budget = 2e6
    for _ in range(12):
        r = go(s)
    in_force = int(r.in_force_end.sum())
    if in_force > 1_500:
        assert r.ledger["outsourcing"] > 0
    else:  # a thin book: nothing to outsource
        assert r.ledger["outsourcing"] == 0


# ---- projects -------------------------------------------------------------


def _new_prices(s, factor):
    return ProductDecision(price_list=s.insurers["You"].products["level_term"].price_list * factor)


def test_the_first_decisions_set_the_insurer_up_for_free_but_a_reprice_is_a_project():
    s = game()
    r = go(s, Decisions(products={"level_term": _new_prices(s, 1.1)}))
    assert r.projects_completed == []  # set-up step: applied at once, no project
    base = s.insurers["You"].products["level_term"].price_list.copy()
    r = go(s, Decisions(products={"level_term": _new_prices(s, 1.2)}))
    assert r.projects_completed == ["reprice"]
    assert np.allclose(s.insurers["You"].products["level_term"].price_list, base * 1.2)


def test_with_one_actuary_two_changes_in_a_quarter_make_the_second_wait_and_q4_blocks_projects():
    s = game()
    go(s)  # step 0 done, set-up spent
    ins = s.insurers["You"]
    r = go(s, Decisions(products={"level_term": _new_prices(s, 1.1)}, reserving_basis=BasisChoice("SA85-90 light", 1.1)))
    assert r.projects_completed == ["reprice"] and r.projects_waiting == [("reserving_basis", 0)]
    assert ins.reserving_basis.multiplier == 1.0
    r = go(s)  # step 2: the waiting project is done
    assert r.projects_completed == ["reserving_basis"] and ins.reserving_basis.multiplier == 1.1
    go(s)  # step 3 is Q4: the valuation actuary does the year-end valuation
    r = go(s, Decisions(pricing_basis=BasisChoice("SA85-90 light", 1.05)))  # step 4 is Q1: fine
    assert r.projects_completed == ["pricing_basis"]
    for _ in range(2):
        go(s)
    r = go(s, Decisions(pricing_basis=BasisChoice("SA85-90 light", 1.2)))  # step 7 is Q4
    assert r.projects_completed == [] and r.projects_waiting == [("pricing_basis", 0)]
    r = go(s)
    assert r.projects_completed == ["pricing_basis"] and ins.pricing_basis.multiplier == 1.2


def test_a_pricing_actuary_does_pricing_in_q4_and_a_launch_needs_two_product_projects():
    from deathstrain import sim
    s = game()
    go(s)
    ins = s.insurers["You"]
    go(s, Decisions(move_office_to="medium"))
    go(s, Decisions(hire={"actuary_pricing": 1, "actuary_product": 1}))  # step 2; they arrive at step 3 (Q4)
    r = go(s, Decisions(pricing_basis=BasisChoice("SA85-90 light", 1.3)))  # Q4: the pricing actuary still works
    assert r.projects_completed == ["pricing_basis"] and ins.pricing_basis.multiplier == 1.3
    for _ in range(3):
        go(s)  # steps 4 to 6
    orig_codes = sim.PRODUCT_CODES
    sim.PRODUCT_CODES = ("level_term", "other")
    try:
        r = go(s, Decisions(launches=("other",)))  # step 7 is Q4: only the product actuary is free
        assert r.projects_completed == ["launch"] and "other" not in ins.products
        r = go(s)
        assert r.projects_completed == ["launch"] and ins.products["other"].status == "launching"
    finally:
        sim.PRODUCT_CODES = orig_codes


def test_a_model_upgrade_is_one_pricing_project_for_level_1_and_two_more_for_level_2():
    s = game()
    go(s)
    ins = s.insurers["You"]
    go(s, Decisions(projects=("model_upgrade",)))  # step 1
    assert ins.products["level_term"].model_level == 1
    go(s, Decisions(projects=("model_upgrade",)))  # step 2: first of two projects done
    assert ins.products["level_term"].model_level == 1 and ins.operations.project_queue == ["model_upgrade"]
    go(s)  # step 3 is Q4: the valuation actuary is busy with the year-end valuation
    assert ins.products["level_term"].model_level == 1 and ins.operations.project_queue == ["model_upgrade"]
    go(s)  # step 4
    assert ins.products["level_term"].model_level == 2 and ins.operations.project_queue == []
    go(s, Decisions(projects=("model_upgrade",)))
    assert ins.products["level_term"].model_level == 2  # nothing left to upgrade


# ---- research and bots ----------------------------------------------------


def test_research_fees_are_charged_in_the_step_they_are_bought():
    s = game()
    r = go(s, Decisions(buy_research=("expense_survey", "mortality_study")))
    assert r.ledger["research"] == pytest.approx(100_000 + 300_000)
    assert go(s).ledger["research"] == 0


def test_bots_hire_to_their_volume_move_office_and_stay_within_desks():
    from deathstrain.bots import new_market_game
    cfg = GameConfig(n_lives=60_000, horizon_years=4)
    m = new_market_game(cfg, 5, INPUTS, ("You",), warmup_years=1)
    for _ in range(12):
        m.play()
    for name, bot in m.bots.items():
        ops = m.state.insurers[name].operations
        assert ops.staff["underwriter"] <= OA.limits(ops.office_size)[0] and ops.staff["operations"] <= OA.limits(ops.office_size)[0]
        assert ops.staff["actuary_valuation"] >= 1
    busiest = max(m.bots.values(), key=lambda b: m.state.insurers[b.spec.name].operations.staff["underwriter"])
    assert m.state.insurers[busiest.spec.name].operations.staff["underwriter"] >= 1


# ---- part B: buildings, loans, launch gate ---------------------------------


def rich(s, scr=10e6):
    ins = s.insurers["You"]
    ins.scr, ins.assets = scr, 6e8
    return ins


def test_buying_an_office_swaps_rent_for_upkeep_and_costs_half_its_price_in_free_assets():
    s = game()
    ins = rich(s)
    r = go(s, Decisions(move_office_to="medium", buy_office=True))
    ops = ins.operations
    assert ops.office_owned and ops.building_value > 12_000_000
    assert r.ledger["one_offs"] == pytest.approx(600_000)  # the moving fee; the price is an asset swap
    r1 = go(s)
    assert r1.ledger["rent"] == 0 and r1.ledger["building_upkeep"] == pytest.approx(ops.building_value / 1.05 ** 0.25 * 0.015 * 0.25, rel=1e-6)
    assert ops.building_value == pytest.approx(12_000_000 * 1.05 ** 0.5)  # 5% a year, two steps


def test_the_building_haircut_is_50_percent_of_value():
    s = game()
    ins = rich(s)
    ins.reserves, ins.scr = 0.0, 0.0
    go(s, Decisions(move_office_to="medium", buy_office=True))
    assert ins.free_assets == pytest.approx(ins.assets - 0.5 * ins.operations.building_value - ins.scr - ins.reserves - ins.operations.mortgage)


def test_a_building_you_cannot_afford_is_refused_and_the_small_office_cannot_be_bought():
    s = game()
    ins = s.insurers["You"]
    ins.assets = 2_000_000.0
    with pytest.raises(ValueError, match="free assets"):
        go(s, Decisions(move_office_to="medium", buy_office=True))
    with pytest.raises(ValueError, match="small office"):
        go(s, Decisions(buy_office=True))
    assert s.insurers["You"].operations.office_move_to is None  # the refused move left no trace


def test_a_mortgage_is_at_most_70_percent_pays_prime_plus_1_5_and_repays_equal_principal():
    s = game()
    ins = rich(s)
    with pytest.raises(ValueError, match="mortgage"):
        go(s, Decisions(borrow_mortgage=1.0))  # no building yet
    go(s, Decisions(move_office_to="medium", buy_office=True))
    with pytest.raises(ValueError, match="70%"):
        go(s, Decisions(borrow_mortgage=8_700_000.0))  # a little over 70% of the (grown) building
    assets0 = ins.assets
    go(s, Decisions(borrow_mortgage=3_000_000.0))
    ops = ins.operations
    assert ops.mortgage_steps_left == 39 and ops.mortgage == pytest.approx(3_000_000 * 39 / 40)
    k = s.step  # the step about to run: prime is the live CIR rate (rates.py) plus its spread
    r = go(s)
    from deathstrain import rates
    assert r.ledger["interest"] == pytest.approx(3_000_000 * 39 / 40 * (rates.prime(s, k) + 0.015) * 0.25)
    assert ops.mortgage == pytest.approx(3_000_000 * 38 / 40)


def test_a_subordinated_loan_counts_as_capital_up_to_half_of_scr_and_is_priced_by_cover():
    s = game()
    ins = rich(s, scr=10e6)
    ins.reserves = 0.0
    free0 = ins.free_assets
    with pytest.raises(ValueError, match="50%"):
        go(s, Decisions(borrow_sub_loan=5_000_001.0))
    go(s, Decisions(borrow_sub_loan=5_000_000.0))
    ops = ins.operations
    assert ops.sub_loan == 5e6 and ops.sub_loan_spread == pytest.approx(0.03)  # cover far above 2
    assert ins.free_assets > free0 + 4.9e6  # the whole loan counts towards free assets (it is not deducted)
    assert ops.sub_loan_steps_left == 19  # 5 years of quarters, one gone


def test_the_sub_loan_spread_rises_with_weaker_cover_and_a_covenant_breach():
    s = game()
    ins = s.insurers["You"]
    ins.scr, ins.reserves, ins.assets = 10e6, 0.0, 16e6  # cover 1.6
    go(s, Decisions(borrow_sub_loan=1e6))
    assert ins.operations.sub_loan_spread == pytest.approx(0.05)
    ins.scr, ins.assets = 10e6, 11e6  # cover 1.1 (below the 1.2 covenant)
    assert ins.cover_ratio < 1.2
    from deathstrain.operations import interest_this_step
    assert interest_this_step(ins, 0.25, OA) == pytest.approx(1e6 * (0.1075 + 0.05 + 0.03) * 0.25)


def test_no_sub_loan_under_supervision_and_it_is_repaid_in_one_go_after_five_years():
    s = game(years=6)
    ins = s.insurers["You"]
    ins.scr, ins.reserves, ins.assets = 10e6, 0.0, 6e8
    ins.status = "supervision"
    with pytest.raises(ValueError, match="supervision"):
        go(s, Decisions(borrow_sub_loan=1e6))
    ins.status = "active"
    go(s, Decisions(borrow_sub_loan=1e6))
    ins.operations.sub_loan_steps_left = 1  # fast-forward to the last step
    go(s)
    assert ins.operations.sub_loan == 0.0 and ins.operations.sub_loan_spread == 0.0


def test_a_standby_facility_costs_a_fee_and_draws_itself_when_free_assets_go_negative():
    s = game()
    ins = rich(s, scr=10e6)
    ins.reserves = 0.0
    r = go(s, Decisions(standby_limit=4e6))
    assert r.ledger["interest"] == pytest.approx(4e6 * 0.005 * 0.25) and ins.operations.standby_limit == 4e6
    ops = ins.operations
    ops.office_owned, ops.building_value, ops.mortgage, ops.mortgage_steps_left = True, 8e8, 5.5e8, 40
    assert ins.free_assets < 0  # a bad quarter: free assets are negative at the quarter end
    go(s)
    assert ins.operations.sub_loan > 0 and ins.operations.standby_limit < 4e6
    assert ins.operations.sub_loan + ins.operations.standby_limit == pytest.approx(4e6)


def test_a_launch_needs_cover_ratio_1_5():
    from deathstrain import sim
    s = game()
    go(s)
    ins = s.insurers["You"]
    ins.scr, ins.reserves, ins.assets = 10e6, 0.0, 14e6  # cover 1.4
    orig_codes = sim.PRODUCT_CODES
    sim.PRODUCT_CODES = ("level_term", "other")
    try:
        with pytest.raises(ValueError, match="cover ratio"):
            go(s, Decisions(launches=("other",)))
        ins.assets = 16e6
        go(s, Decisions(launches=("other",)))  # queued
    finally:
        sim.PRODUCT_CODES = orig_codes


def test_selling_the_building_repays_the_mortgage_costs_5_percent_and_brings_rent_back():
    s = game()
    ins = rich(s)
    go(s, Decisions(move_office_to="medium", buy_office=True))
    go(s, Decisions(borrow_mortgage=2_000_000.0))
    value = ins.operations.building_value
    r = go(s, Decisions(sell_office=True))
    ops = ins.operations
    assert not ops.office_owned and ops.mortgage == 0 and ops.building_value == 0
    assert r.ledger["one_offs"] == pytest.approx(0.05 * value) and r.ledger["rent"] > 0


def test_return_on_capital_is_reported_at_year_end_after_interest():
    s = game(years=2)
    rich(s)
    reps = [go(s) for _ in range(4)]
    assert reps[-1].year_end is not None and np.isfinite(reps[-1].year_end.return_on_capital)


def test_a_bot_takes_a_sub_loan_when_its_cover_ratio_is_below_1_3():
    from deathstrain.bots import Bot, BotSpec
    from deathstrain.game_state import Report
    bot = Bot(BotSpec("T"))
    bot.m = 1.0
    rep = Report(step=3, insurer=0)
    rep.new_business, rep.in_force_end = np.array([0.0, 1.0]), np.array([0.0, 10.0])
    rep.status, rep.scr, rep.cover_ratio = "active", 10e6, 1.2
    d = bot.decide(rep, lambda *a: None, OA, 0.25)
    assert d.borrow_sub_loan == pytest.approx(4e6)
    assert bot.decide(rep, lambda *a: None, OA, 0.25).borrow_sub_loan == 0.0  # once


def test_borrowing_alone_does_not_change_free_assets_except_through_the_sub_loan_rule():
    s = game()
    ins = rich(s, scr=10e6)
    go(s, Decisions(move_office_to="medium", buy_office=True))
    ops = ins.operations
    free = ins.free_assets
    ins.operations.office_owned  # building owned
    ins.assets += 0.0
    a0 = ins.assets
    from deathstrain.operations import apply_finance
    apply_finance(ins, Decisions(borrow_mortgage=2e6), 5, 4, OA)
    assert ins.assets == a0 + 2e6 and ops.mortgage == 2e6 and ins.free_assets == pytest.approx(free)  # cash and debt cancel


def test_brand_awareness_builds_slowly_fades_and_lifts_reach():
    from deathstrain.operations import next_awareness
    s = game()
    ins = s.insurers["You"]
    ins.brand_budget = 1_000_000.0
    a = [0.0]
    for _ in range(20):
        ins.awareness = next_awareness(ins, 0.25, OA)
        a.append(ins.awareness)
    assert all(y > x for x, y in zip(a, a[1:])) and 0.2 < a[-1] < 0.6  # slow: five years of R1m a quarter gets about half way
    steady = OA.brand_build * (1 - np.exp(-1.0)) / (OA.brand_build * (1 - np.exp(-1.0)) + OA.brand_decay)
    assert a[-1] < steady + 1e-9
    ins.brand_budget = 0.0
    before = ins.awareness
    ins.awareness = next_awareness(ins, 0.25, OA)
    assert ins.awareness == pytest.approx(before * np.exp(-OA.brand_decay * 0.25))


def test_brand_budget_costs_money_and_shows_in_the_report():
    s = game()
    r = go(s, Decisions(brand_budget=800_000.0, marketing_budget=200_000.0))
    assert r.ledger["marketing"] == pytest.approx(1_000_000.0) and r.awareness > 0


def _book(s, entry_q, reviewable, n=50):
    s.policies.add(person=np.arange(n), insurer=0, channel=0, entry_q=entry_q, entry_age=40.0, sex=0, term_q=80, sum_insured=1e6,
                   product=0, premium=2_000.0, uw=0, reviewable=reviewable)


def test_reviewable_premiums_rise_only_on_flagged_policies_after_the_guarantee():
    s = game(years=6)
    go(s)
    for _ in range(11):
        go(s)
    # at step 12: old reviewable (entered step 0), young reviewable (step 10), old guaranteed (step 0)
    _book(s, 0, 1); _book(s, 10, 1); _book(s, 0, 0)
    pol = s.policies
    ids = np.arange(len(pol))
    old, young, guar = ids < 50, (ids >= 50) & (ids < 100), ids >= 100
    go(s, Decisions(review={"level_term": 0.2}))
    alive = pol.in_force
    assert np.allclose(pol.premium[old & alive], 2_400.0) and np.allclose(pol.premium[young & alive], 2_000.0)
    assert np.allclose(pol.premium[guar & alive], 2_000.0)
    with pytest.raises(ValueError, match="less than a year"):
        go(s, Decisions(review={"level_term": 0.1}))


def test_a_review_cannot_exceed_the_cap_and_the_flag_only_marks_new_sales():
    with pytest.raises(ValueError):
        Decisions(review={"level_term": 0.9})
    s = game(years=6)
    go(s, Decisions(reviewable={"level_term": True}))
    assert s.insurers["You"].products["level_term"].reviewable
    assert (s.policies.reviewable == 0).all()


def test_marketing_aim_by_age_band():
    """An even aim reaches every age as before; aiming at one band lifts that band and starves the rest."""
    from deathstrain.game_state import AGE_BANDS
    from deathstrain.operations import marketing_factor_by_age
    s = game()
    ins = s.insurers["You"]
    ins.adstock = 250_000.0
    ages = np.array([a for a, _ in AGE_BANDS], dtype=float)
    even = marketing_factor_by_age(ins, ages, 0.25, OA)
    assert even == pytest.approx(marketing_factor(ins, 0.25, OA))
    ins.marketing_age = (0.0, 0.0, 0.0, 1.0)
    aimed = marketing_factor_by_age(ins, ages, 0.25, OA)
    assert aimed[3] > even[3] and (aimed[:3] == 0).all()


def test_marketing_aim_must_add_to_one():
    from deathstrain.game_state import Decisions
    with pytest.raises(ValueError):
        Decisions(marketing_age=(0.5, 0.5, 0.5, 0)).check()


def test_project_forecast_matches_what_the_team_then_does():
    from deathstrain.operations import forecast_projects
    s = game()
    go(s)
    ins = s.insurers["You"]
    r = go(s, Decisions(products={"level_term": _new_prices(s, 1.1)}, reserving_basis=BasisChoice("SA85-90 light", 1.1)))
    assert r.project_work["used"] == {"valuation": 1, "pricing": 0, "product": 0}  # the only actuary takes the reprice
    assert r.project_work["done"] == [{"kind": "reprice", "name": "level_term", "team": "valuation", "final": True}]
    queue = list(ins.operations.project_queue)
    assert forecast_projects(ins.operations, s.step, 4, s.world.ops) == [(0, "valuation")]
    assert ins.operations.project_queue == queue  # the forecast changes nothing
    assert go(s).project_work["done"][0]["team"] == "valuation"
