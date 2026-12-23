"""Tests for what makes growth cost something (design stage 2A): marketing memory and trust, the SCR,
endowment demand, cover that rises with inflation, and the calmer inflation.

Claude-assisted (22 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import dataclasses
import json
import math
import sys
from pathlib import Path
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain import rates
from deathstrain.capital import SCR_Z, scr_total
from deathstrain.game_state import Treaty
from deathstrain.market import MarketAssumptions, choice_probabilities
from deathstrain.operations import OpsAssumptions, marketing_factor, next_adstock, trust
from deathstrain.reinsurers import RA, life_scr, net_scr, retention_limit
from deathstrain.sim import basis_tables, escalate, new_game, step
from deathstrain.state import GameConfig
from deathstrain.valuation import age_index, term_index
from loaders.world import load_world_inputs

INPUTS = load_world_inputs()
OA = OpsAssumptions()


def game(**kw):
    return new_game(GameConfig(n_lives=2_000, horizon_years=8), 3, INPUTS, ("You",), **kw)


def test_constant_spend_builds_adstock_to_the_budget_in_first_day_money():
    ins = game().insurers["You"]
    ins.marketing_budget = 1_200_000
    for k in range(60):
        ins.adstock = next_adstock(ins, k, 0.25, OA, index=1.5)
    assert ins.adstock == pytest.approx(800_000)
    assert marketing_factor(ins, 0.25, OA) == pytest.approx(1 - math.exp(-800_000 / OA.marketing_m0))
    assert marketing_factor(ins, 0.25, OA, crowd=2.0) < marketing_factor(ins, 0.25, OA)


def test_trust_starts_at_half_and_rises_with_years_and_awareness():
    ins = game().insurers["You"]
    ins.opened_step = 12
    assert trust(ins, 12, 0.25, OA) == pytest.approx(0.5)
    assert trust(ins, 22, 0.25, OA) == pytest.approx(1 - 0.5 * math.exp(-1))
    ins.awareness = 0.6
    assert trust(ins, 12, 0.25, OA) == pytest.approx(0.8)


def test_life_scr_of_two_policies_by_hand_and_under_a_quota_share():
    q, dsar = np.array([0.001, 0.004]), np.array([1_000_000.0, 500_000.0])
    vol = math.sqrt(4) * SCR_Z * math.sqrt(0.001 * 0.999 * 1e12 + 0.004 * 0.996 * 2.5e11)
    level = 0.15 * 5 * 4 * (1_000.0 + 2_000.0)
    cat = 0.0015 * 1_500_000.0
    assert life_scr(q, dsar, 4) == pytest.approx(math.sqrt(vol**2 + level**2 + cat**2))
    qs = Treaty("quota_share", share=0.3, term_steps=20)
    parts = net_scr([qs], 0, q, dsar, dsar, np.zeros(2, int), ("level_term",), 4)
    assert parts["net"] == pytest.approx(0.7 * parts["gross"])


def test_scr_is_never_below_its_minimum():
    parts = {"interest": 3.0, "expense": 4.0, "operational": 2.0, "minimum": 100.0}
    assert scr_total(12.0, parts) == 100.0
    assert scr_total(120.0, parts) == pytest.approx(math.sqrt(120**2 + 3**2 + 4**2) + 2)
    s = game()
    step(s)
    ins = s.insurers["You"]
    yearly_floor = ins.scr_parts["minimum"]
    assert yearly_floor >= s.world.sim.scr_floor and ins.scr >= yearly_floor


def test_retention_floor_rises_with_prices():
    ins = game().insurers["You"]
    ins.assets = 0.0
    assert retention_limit(ins, index=1.2) == pytest.approx(1.2 * RA.retention_floor)


def test_endowment_buyers_are_very_price_sensitive():
    ma = MarketAssumptions()
    price, ref, risk = np.array([[1.0], [1.05]]), np.array([1.0, 1.0]), np.zeros(2)
    p = choice_probabilities(price, ref, risk, ma, savings=np.array([True, True]))[:, 0]
    odds = p / (1 - p)  # the exponent of the utility, before the "buy nothing" option is weighed in
    assert odds[1] / odds[0] == pytest.approx(math.exp(-10 * math.log(1.05)))


def test_cover_rises_on_the_anniversary_and_leaves_the_net_reserve_alone():
    s = game()
    ins, spy = s.insurers["You"], 4
    ins.products["level_term"].assumptions = dataclasses.replace(
        ins.products["level_term"].assumptions, margin=0.0, commission_renewal=0.0)
    k = 5 * spy
    s.policies.add(person=[0], insurer=ins.id, channel=0, entry_q=0, entry_age=40.0, sex=0, term_q=80,
                   sum_insured=1_000_000.0, premium=5_000.0, escalate=1)
    inflation = rates.price_index(s, k) / rates.price_index(s, k - spy) - 1.0
    tabs = basis_tables(s.world, ins.pricing_basis, s.config.dt)

    def net_reserve():
        t, a = term_index(s.policies.term_q, spy), age_index(s.policies.entry_age)
        cover, premium = float(s.policies.sum_insured[0]), float(s.policies.premium[0])
        return cover * tabs.A[t[0], 0, a[0], k] - premium * tabs.D[t[0], 0, a[0], k]

    before = net_reserve()
    escalate(s, k)
    extra = 1_000_000.0 * inflation
    t, a = term_index(s.policies.term_q, spy)[0], age_index(s.policies.entry_age)[0]
    assert float(s.policies.sum_insured[0]) == pytest.approx(1_000_000.0 + extra, rel=1e-6)
    assert float(s.policies.premium[0]) == pytest.approx(5_000.0 + extra * tabs.A[t, 0, a, k] / tabs.D[t, 0, a, k], rel=1e-5)
    assert net_reserve() == pytest.approx(before, abs=1.0)


def test_no_rise_in_the_last_two_years_or_between_anniversaries():
    s = game()
    ins = s.insurers["You"]
    s.policies.add(person=[0, 1], insurer=ins.id, channel=0, entry_q=[0, 2], entry_age=40.0, sex=0, term_q=[40, 80],
                   sum_insured=1_000_000.0, premium=5_000.0, escalate=1)
    escalate(s, 36)  # the first has one year left, the second is not on an anniversary
    assert list(s.policies.sum_insured) == [1_000_000.0, 1_000_000.0]


def test_inflation_stays_near_the_target():
    ra, n = dataclasses.replace(game().world.sim.rates), 80
    means, high = [], 0
    for seed in range(1500):
        index = rates.price_index_path(seed, n, 0.25, ra)
        yoy = index[4 : n + 1] / index[: n - 3] - 1.0
        means.append(float(yoy.mean()))
        high += bool((yoy > 0.09).any())
    assert 0.032 <= float(np.mean(means)) <= 0.038
    assert high < 0.02 * 1500


def test_players_see_year_on_year_inflation():
    s = game()
    assert rates.inflation_yoy(s, 2) == rates.inflation(s, 2)
    assert rates.inflation_yoy(s, 8) == pytest.approx(rates.price_index(s, 8) / rates.price_index(s, 4) - 1)


def test_decisions_page_gets_the_capital_and_endowment_facts():
    """Stage 2D: setup_view says what makes up the SCR, which rule sets it, and what savings pay an endowment buyer."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
    import game_api

    game_api.new_game(json.dumps({"n_lives": 20_000, "seed": 1}))
    v = json.loads(game_api.setup_view())
    assert v["capital"]["parts"] == {} and v["capital"]["rule"] == "floor"
    assert v["endowment"]["savings_return"] * 200 == pytest.approx(round(v["endowment"]["savings_return"] * 200))
    assert v["ops_info"]["trust_next_year"] > v["ops_info"]["trust"]
    game_api.step("{}")
    c = json.loads(game_api.setup_view())["capital"]
    assert c["rule"] in ("risks", "floor", "expenses")
    assert c["scr"] == pytest.approx(max(c["risks"], c["minimum"]))
