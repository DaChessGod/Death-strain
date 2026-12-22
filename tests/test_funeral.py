"""Tests for funeral cover live in the sim (research stage 6c).

Claude-assisted (14 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain.game_state import Decisions
from deathstrain import rates
from deathstrain.sim import new_product_line
from deathstrain.valuation import build_basis_tables, equivalence_price_list, reserves, waiting_steps

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 150_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 4, "warmup_years": 3}


@pytest.fixture(scope="module")
def bases():
    from loaders.world import load_world_inputs
    return load_world_inputs().bases["SA85-90 light"]


def test_the_waiting_period_makes_the_cover_cheaper_and_the_price_has_a_zero_reserve_at_issue(bases):
    tabs = build_basis_tables(bases, 1.0, 0.07, 0.25)
    assert waiting_steps(4) == 2
    assert (tabs.A_fun[2, :, :, 0] < tabs.A[2, :, :, 0]).all()
    assert tabs.A_fun[2, 0, 22, 2] == pytest.approx(tabs.A[2, 0, 22, 2])  # after the waiting period the cover is the same
    G = equivalence_price_list(tabs, 30_000.0, 0, 0, 0, 0, 0, 0.0, funeral=True)
    prem = G[0, 22, 2] * 30.0
    kw = dict(sex=[0], entry_age=[40.0], term_steps=[80], sum_insured=[30_000.0], premium=[prem], claim_expense=0.0, renewal_expense=0.0, commission_renewal=0.0, funeral=np.array([True]))
    assert reserves(tabs, "gross", False, elapsed=[0], **kw)[0] == pytest.approx(0.0, abs=0.5)
    L = equivalence_price_list(tabs, 30_000.0, 0, 0, 0, 0, 0, 0.0)
    assert G[0, 22, 2] < L[0, 22, 2]
    heavy = equivalence_price_list(tabs, 30_000.0, 600.0, 120.0, 0, 0.5, 0.05, 0.1, funeral=True)
    assert heavy[0, 22, 2] > 2 * G[0, 22, 2]  # fixed costs weigh on a small policy


@pytest.fixture(scope="module")
def played():
    game_api.new_game(json.dumps(CFG))
    mk = game_api.G["market"]
    marula = mk.state.insurers["Marula Cover"]  # start-ups launch nothing on day one, so put funeral cover on its books
    marula.products["funeral"] = new_product_line(mk.state, marula, "funeral")
    for _ in range(8):
        mk.play({"You": Decisions()})
    return mk


def test_a_bot_sells_funeral_cover_to_lower_incomes_with_small_sums_and_no_medical(played):
    st = played.state
    ma = st.insurers["Marula Cover"]
    pi = list(ma.products).index("funeral")
    pol = st.policies
    m = (pol.insurer == ma.id) & (pol.product == pi)
    assert m.sum() > 100
    assert (st.people.income_band[pol.person[m]] <= 3).all()
    index = np.array([round(rates.price_index(st, int(k)), 1) for k in pol.entry_q[m]])  # cover keeps up with prices
    assert np.isin(np.round(pol.sum_insured[m] / index), st.world.sim.funeral_sums).all()
    assert (pol.uw[m] == 2).all()  # no medical
    r = played.last_reports["Marula Cover"]
    assert r.status == "active" and np.isfinite(r.scr)


def test_funeral_policies_are_not_lapse_compared_with_level_term(played):
    pol = played.state.policies
    ma = played.state.insurers["Marula Cover"]
    m = (pol.insurer == ma.id) & (pol.product == list(ma.products).index("funeral"))
    assert pol.in_force[m].mean() > 0.5
