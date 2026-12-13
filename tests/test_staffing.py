"""Actuarial teams with graduates, chosen pay and poaching (Devon, 13 Dec 2026). Claude-assisted; logged in docs/AUTHORSHIP.md."""

import numpy as np
import pytest

from deathstrain.game_state import Decisions
from deathstrain.operations import OpsAssumptions, apply_levers, staff_turnover, step_ledger, team_capacity
from deathstrain.sim import new_game
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

OA = OpsAssumptions()


def ins_():
    s = new_game(GameConfig(n_lives=5_000, horizon_years=3), 3, load_world_inputs(), ("You",))
    return s.insurers["You"]


def test_a_graduate_adds_two_fifths_of_a_project_less_study_time():
    ops = ins_().operations
    ops.staff["grad_pricing"] = 5
    assert team_capacity(ops, OA, "pricing") == 0.0  # no qualified actuary: nothing finishes
    ops.staff["actuary_pricing"] = 1
    ops.study["pricing"] = "off"
    assert team_capacity(ops, OA, "pricing") == pytest.approx(1 + 0.4 * 3)  # supervision cap: 3 per actuary
    ops.study["pricing"] = "standard"
    assert team_capacity(ops, OA, "pricing") == pytest.approx(1 + 0.4 * 3 * 0.9)


def test_better_pay_means_fewer_leave_and_a_higher_wage_bill():
    assert OA.quit_chance("actuary_pricing", 1.3, "off") < OA.quit_chance("actuary_pricing", 1.0, "off") < OA.quit_chance("actuary_pricing", 0.8, "off")
    assert OA.quit_chance("grad_pricing", 1.0, "standard") < OA.quit_chance("grad_pricing", 1.0, "off")
    i = ins_()
    led = lambda: step_ledger(i, 0, 0.25, OA, medical=0, in_force=0, scale=1, commission_initial=0, commission_renewal=0, research=0, one_offs=0)["salaries_actuary"]
    base = led()
    i.operations.pay["actuary_valuation"] = 1.5
    assert led() == pytest.approx(1.5 * base)


def test_pay_and_study_are_set_by_decisions_and_hiring_fee_follows_pay():
    i = ins_()
    cost0 = apply_levers(i, Decisions(hire={"grad_pricing": 1}), 0, 0.25, OA)
    assert cost0 == pytest.approx(450_000 * 0.15)
    i2 = ins_()
    cost1 = apply_levers(i2, Decisions(hire={"grad_pricing": 1}, pay={"grad_pricing": 1.2}, study={"pricing": "full"}), 0, 0.25, OA)
    assert cost1 == pytest.approx(450_000 * 1.2 * 0.15)
    assert i2.operations.study["pricing"] == "full" and i2.operations.pay["grad_pricing"] == 1.2


def test_graduates_qualify_over_time_only_with_exam_support():
    rng = np.random.default_rng(1)
    for level, expect_some in (("off", False), ("full", True)):
        i = ins_()
        i.operations.staff["grad_pricing"] = 40
        i.operations.study["pricing"] = level
        qualified = sum(staff_turnover(i, rng, 0.25, OA)["qualified"].get("pricing", 0) for _ in range(4))
        assert (qualified > 0) == expect_some
        if expect_some:
            assert i.operations.staff["actuary_pricing"] > 0 and i.operations.staff["grad_pricing"] < 40


def test_people_leave_more_at_low_pay():
    rng = np.random.default_rng(2)
    gone = {}
    for pay in (0.7, 1.5):
        i = ins_()
        i.operations.staff["underwriter"] = 400
        i.operations.pay["underwriter"] = pay
        gone[pay] = staff_turnover(i, rng, 1.0, OA)["left"].get("underwriter", 0)
    assert gone[0.7] > gone[1.5]


def test_founders_never_leave_but_other_staff_can():
    i = ins_()
    assert i.operations.founders["underwriter"] == 1 and i.operations.founders["actuary_valuation"] == 1
    rng = np.random.default_rng(5)
    i.operations.pay = {r: 0.5 for r in i.operations.pay}  # the worst pay: everyone not protected goes
    i.operations.staff["underwriter"] = 31
    for _ in range(40):
        staff_turnover(i, rng, 1.0, OA)
    assert i.operations.staff["underwriter"] >= 1 and i.operations.staff["operations"] == 1 and i.operations.staff["actuary_valuation"] == 1


def test_letting_a_founder_go_gives_up_the_protection():
    i = ins_()
    i.operations.staff["underwriter"] = 2
    apply_levers(i, Decisions(fire={"underwriter": 2}), 0, 0.25, OA)
    assert i.operations.founders["underwriter"] == 0


def test_trainee_underwriters_and_clerks_add_capacity_and_can_qualify():
    from deathstrain.operations import effective_staff
    i = ins_()
    ops = i.operations
    assert effective_staff(ops, OA, "underwriter") == 1
    ops.staff["grad_underwriter"] = 2
    ops.study["underwriter"] = "off"
    assert effective_staff(ops, OA, "underwriter") == pytest.approx(1 + 0.4 * 2)
    ops.study["underwriter"] = "full"
    rng = np.random.default_rng(3)
    ops.staff["grad_underwriter"] = 30
    q = sum(staff_turnover(i, rng, 0.25, OA)["qualified"].get("underwriter", 0) for _ in range(8))
    assert q > 0 and ops.staff["underwriter"] > 1


def test_experience_raises_output_with_time_in_the_job_and_leavers_take_it_with_them():
    from deathstrain.operations import accrue_experience, experience_boost
    i = ins_()
    ops = i.operations
    assert experience_boost(ops, OA, "underwriter") == 1.0
    for _ in range(12):  # three years
        accrue_experience(i, 0.25)
    b3 = experience_boost(ops, OA, "underwriter")
    assert b3 == pytest.approx(1 + 0.4 * (1 - np.exp(-1)), rel=1e-9) and b3 > 1.2
    ops.staff["underwriter"] = 3  # two new hires arrive: average tenure falls
    assert experience_boost(ops, OA, "underwriter") < b3
    cost = apply_levers(i, Decisions(fire={"underwriter": 2}), 0, 0.25, OA)
    assert ops.staff["underwriter"] == 1 and experience_boost(ops, OA, "underwriter") < 1.4  # average is kept for those who stay
    assert team_capacity(ops, OA, "valuation") == pytest.approx(experience_boost(ops, OA, "actuary_valuation"))


def test_a_qualifying_graduate_keeps_their_experience():
    i = ins_()
    ops = i.operations
    ops.staff["grad_pricing"] = 10
    ops.tenure["grad_pricing"] = 20.0
    ops.study["pricing"] = "full"
    rng = np.random.default_rng(11)
    for _ in range(12):
        out = staff_turnover(i, rng, 0.25, OA)
        if out["qualified"]:
            break
    assert ops.staff["actuary_pricing"] > 0 and ops.tenure["actuary_pricing"] > 0


def test_office_size_limits_leaders_and_juniors_in_each_team():
    from deathstrain.operations import OpsAssumptions
    oa = OpsAssumptions()
    assert oa.limits("small") == (2, 6) and oa.ratio("small") == 3
    assert oa.limits("medium")[0] > oa.limits("small")[0] and oa.ratio("large") > oa.ratio("small")
    assert oa.office("medium")[0] > oa.office("small")[0]  # a bigger office has more desks, so more rent
    assert oa.study("full")[2] == 0.30


def test_pay_rise_below_inflation_lowers_pay_against_the_market_and_rivals_are_untouched():
    from deathstrain import rates
    from deathstrain.operations import annual_pay_round, OpsAssumptions
    ins = ins_()
    ins.operations.raise_rate = 0.02
    annual_pay_round(ins, 2, 4, 1.0, 1.0, OpsAssumptions())  # not a year start after the first: nothing
    assert ins.operations.pay["underwriter"] == 1.0
    annual_pay_round(ins, 4, 4, 1.08, 1.0, OpsAssumptions())  # market up 8%, rise 2%
    assert ins.operations.pay["underwriter"] == pytest.approx(1.02 / 1.08)
    assert ins.operations.last_raise["raise"] == 0.02 and ins.operations.last_raise["market"] == pytest.approx(0.08)
    ins.operations.raise_rate = 0.3
    for _ in range(6):
        annual_pay_round(ins, 4, 4, 1.0, 1.0, OpsAssumptions())
    assert ins.operations.pay["underwriter"] == 2.0  # capped at twice the market
