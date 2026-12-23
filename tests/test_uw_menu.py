"""Applicant-chosen underwriting (Devon, 13 Dec 2026): a menu per insurer, premium adjustments, rivals with menus.
Claude-assisted; logged in docs/AUTHORSHIP.md."""

import numpy as np
import pytest

from deathstrain.bots import BOT_MENUS, default_rivals, new_market_game
from deathstrain.game_state import Decisions
from deathstrain.operations import OpsAssumptions, apply_levers, choose_levels
from deathstrain.sim import new_game, step
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

OA = OpsAssumptions()
MENU = {"full": -0.08, "simplified": 0.0, "none": 0.15}


def test_one_offered_level_means_everyone_gets_it():
    r = np.linspace(-1, 1, 50)
    out = choose_levels({"simplified": 0.0}, r, np.random.default_rng(1).random(50), OA)
    assert (out == "simplified").all()


def test_healthy_applicants_take_the_medical_and_risky_ones_skip_it():
    rng = np.random.default_rng(2)
    healthy, risky = np.full(4000, -1.0), np.full(4000, 1.0)
    h = choose_levels(MENU, healthy, rng.random(4000), OA)
    k = choose_levels(MENU, risky, rng.random(4000), OA)
    assert (h == "full").mean() > 0.6 > (k == "full").mean() + 0.3
    assert (k == "none").mean() > (h == "none").mean() + 0.2


def test_a_bigger_discount_draws_more_full_medicals():
    rng = np.random.default_rng(3)
    r = np.zeros(6000)
    small = choose_levels({**MENU, "full": -0.02}, r, rng.random(6000), OA)
    big = choose_levels({**MENU, "full": -0.15}, r, rng.random(6000), OA)
    assert (big == "full").mean() > (small == "full").mean()


def test_menu_is_set_by_a_decision_and_validated():
    s = new_game(GameConfig(n_lives=5_000, horizon_years=3), 3, load_world_inputs(), ("You",))
    ins = s.insurers["You"]
    assert ins.operations.uw_menu == {"full": 0.0}
    apply_levers(ins, Decisions(uw_menu=MENU), 0, 0.25, OA)
    assert ins.operations.uw_menu == MENU
    with pytest.raises(ValueError):
        Decisions(uw_menu={"sometimes": 0.0})
    with pytest.raises(ValueError):
        Decisions(uw_menu={"full": -0.9})


def test_premium_follows_the_chosen_level_and_the_policy_records_it():
    s = new_game(GameConfig(n_lives=20_000, horizon_years=3), 3, load_world_inputs(), ("You",))
    ins = s.insurers["You"]
    ins.assets = 6e8
    ins.operations.staff["underwriter"] = 5
    ins.marketing_budget = ins.adstock = 1e7
    ins.opened_step = -1000  # long established, so enough people buy for the averages to mean something
    step(s, {"You": Decisions(uw_menu=MENU)})
    for _ in range(3):
        step(s)
    pol = s.policies
    mine = pol.insurer == ins.id
    assert {0, 1, 2} <= set(np.unique(pol.uw[mine]).tolist())
    prem = pol.premium[mine].astype(float) / pol.sum_insured[mine].astype(float)
    adj = np.asarray([MENU[lv] for lv in ("full", "simplified", "none")])[pol.uw[mine]]
    # same age and term cells: a discounted policy is cheaper per rand than a loaded one on average
    assert prem[adj < 0].mean() < prem[adj > 0].mean()


def test_rivals_offer_menus_too():
    mk = new_market_game(GameConfig(n_lives=8_000, horizon_years=2), 3, load_world_inputs(), ("You",), default_rivals(), warmup_years=1)
    inc = [r.name for r in default_rivals() if r.entry == "incumbent"]
    assert inc and all(mk.state.insurers[n].operations.uw_menu == BOT_MENUS["incumbent"] for n in inc)
