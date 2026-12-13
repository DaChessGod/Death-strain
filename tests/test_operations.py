"""Tests for operations.py and its wiring in sim.step and market.new_business.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import dataclasses

import numpy as np
import pytest

from deathstrain.game_state import BasisChoice, Decisions, ProductDecision
from deathstrain.operations import (
    OpsAssumptions, allocate, cost_index, headcount, marketing_factor, scale_factor, underwrite, unit_costs,
    visible_multiplier,
)
from deathstrain.sim import new_game, step
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

INPUTS = load_world_inputs()
OA = OpsAssumptions()


def game(n=20_000, years=3, seed=3):
    s = new_game(GameConfig(n_lives=n, horizon_years=years), seed, INPUTS, ("You",))
    s.insurers["You"].assets = 6e8  # plenty
    return s


def go(s, d=None):
    return step(s, {"You": d} if d else None)[1]["You"]


# ---- staff, offices, timing ----------------------------------------------


def test_a_new_insurer_starts_with_one_underwriter_one_clerk_one_actuary():
    ops = game().insurers["You"].operations
    assert ops.staff == {"underwriter": 1, "operations": 1, "actuary_valuation": 1, "actuary_pricing": 0, "actuary_product": 0}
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
    assert r1.ledger["salaries_underwriter"] == pytest.approx(2 * 550_000 * 0.25 * cost_index(1, 0.25, OA))


def test_letting_go_is_immediate_and_costs_a_month():
    s = game()
    go(s, Decisions(hire={"operations": 1}))
    go(s)
    r = go(s, Decisions(fire={"operations": 1}))
    assert s.insurers["You"].operations.staff["operations"] == 1
    assert r.ledger["one_offs"] == pytest.approx(320_000 / 12 * cost_index(2, 0.25, OA))


def test_you_cannot_let_go_the_last_valuation_actuary_or_hire_without_desks():
    s = game()
    with pytest.raises(ValueError, match="valuation actuary"):
        go(s, Decisions(fire={"actuary_valuation": 1}))
    with pytest.raises(ValueError, match="desks"):
        go(s, Decisions(hire={"underwriter": 2}))  # 5 people + 2 hires > 6 desks (head office takes 2)
    assert s.step == 0 and s.insurers["You"].operations.staff["actuary_valuation"] == 1  # a refused lever changes nothing


def test_an_office_move_takes_a_quarter_and_lifts_the_desk_cap():
    s = game()
    r = go(s, Decisions(move_office_to="medium"))
    ops = s.insurers["You"].operations
    assert r.ledger["one_offs"] == pytest.approx(600_000) and ops.office_size == "small" and ops.office_move_to == "medium"
    assert r.ledger["rent"] == pytest.approx(6 * 3_000 * 12 * 0.25)
    r1 = go(s)
    assert ops.office_size == "medium" and r1.ledger["rent"] == pytest.approx(15 * 2_800 * 12 * 0.25 * cost_index(1, 0.25, OA))
    go(s, Decisions(hire={"underwriter": 3}))  # now fits


def test_wages_rent_and_head_office_escalate_a_little():
    s = game()
    r0 = go(s)
    for _ in range(3):
        go(s)
    r4 = go(s)
    assert r4.ledger["head_office"] / r0.ledger["head_office"] == pytest.approx(1.045)
    assert r4.ledger["salaries_actuary"] / r0.ledger["salaries_actuary"] == pytest.approx(1.045)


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
    ops = s_ops = game().insurers["You"].operations  # 1 UW, 1 clerk, 1 actuary; 6 desks
    a = allocate(ledger, ops, OA)
    uw_rent, ops_rent, rest = 54_000 / 6, 54_000 / 6, 54_000 * 4 / 6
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


def test_marketing_reach_is_one_minus_exp_of_budget_over_m0():
    s = game()
    ins = s.insurers["You"]
    for budget, expect in ((0.0, 0.0), (250_000.0, 1 - np.exp(-1)), (500_000.0, 1 - np.exp(-2))):
        ins.marketing_budget = budget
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


def test_no_underwriting_accepts_everyone_and_costs_nothing():
    s = game()
    ins = s.insurers["You"]
    ins.operations.underwriting = {"broker": "none", "direct": "none"}
    who = _applicants(s)
    uw = underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"),
                    np.random.default_rng(1).random(who.size), 1.0, 0.25, OA)
    assert uw["accept"].all() and uw["lost"] == 0 and uw["declined"] == 0 and uw["medical"] == 0


def test_full_underwriting_declines_the_high_multiplier_cases_and_pays_the_medical():
    s = game()
    ins = s.insurers["You"]
    ins.operations.staff["underwriter"] = 100
    who = _applicants(s)
    mult = visible_multiplier(s.people, 0.0, s.world.mortality, "full")[who]
    oa = dataclasses.replace(OA, decline_threshold=1.5)
    uw = underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"),
                    np.random.default_rng(1).random(who.size), 1.0, 0.25, oa)
    assert (mult > 1.5).any() and uw["declined"] == int((mult > 1.5).sum())
    assert (uw["accept"] == (mult <= 1.5)).all() and uw["medical"] == 600 * who.size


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
    uw = underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"), u, 1.0, 0.25, OA)
    assert uw["lost"] == 1_000 - 300 and uw["units_used"] == 300 and uw["capacity"] == pytest.approx(300)
    assessed = np.argsort(u)[:300]  # the first 300 in the random order are the ones assessed
    assert uw["medical"] == 600 * 300 and not uw["accept"][np.setdiff1d(np.arange(1_000), assessed)].any()
    ins.operations.underwriting["direct"] = "simplified"  # four times the throughput
    uw2 = underwrite(ins, s.people, 0.0, s.world.mortality, who, np.full(who.size, "direct"), u, 1.0, 0.25, OA)
    assert uw2["lost"] == 0 and uw2["medical"] == 100 * 1_000


def test_a_game_with_too_few_underwriters_shows_lost_sales_in_the_report():
    s = game(n=60_000)
    s.insurers["You"].marketing_budget = 2e6
    s.world.ops = dataclasses.replace(s.world.ops, uw_capacity=40.0)  # 10 full applications a quarter
    reps = [go(s) for _ in range(4)]
    assert sum(r.lost_sales for r in reps) > 0
    assert all(r.new_business.sum() <= 10 for r in reps)
    assert reps[1].capacity_use["underwriters"] == pytest.approx(1.0)


def test_operations_overflow_is_outsourced_at_r100_a_policy_a_quarter():
    s = game(n=60_000)
    ins = s.insurers["You"]
    ins.operations.underwriting = {"broker": "none", "direct": "none"}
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
    sim.PRODUCT_CODES = ("level_term", "other")
    try:
        r = go(s, Decisions(launches=("other",)))  # step 7 is Q4: only the product actuary is free
        assert r.projects_completed == ["launch"] and "other" not in ins.products
        r = go(s)
        assert r.projects_completed == ["launch"] and ins.products["other"].status == "launching"
    finally:
        sim.PRODUCT_CODES = ("level_term",)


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
        assert headcount(ops, OA) <= OA.office(ops.office_size)[0] or ops.office_move_to is not None
        assert ops.staff["actuary_valuation"] >= 1
    busiest = max(m.bots.values(), key=lambda b: m.state.insurers[b.spec.name].operations.staff["underwriter"])
    assert m.state.insurers[busiest.spec.name].operations.staff["underwriter"] >= 1
