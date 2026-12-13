"""Tests for decreasing term live in the sim (research stage 6a): the falling benefit in the valuation tables, the reserve and price
identities, the home-loan market and the launch rules.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain import tables as T
from deathstrain.game_state import PRICE_AGES, Decisions
from deathstrain.products import DECREASING_TERM, DEFAULT_LOAN_RATE, epv_factors, schedules
from deathstrain.sim import apply_decisions
from deathstrain.valuation import benefit_share, build_basis_tables, equivalence_price_list, reserves, term_index

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 150_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 3}


@pytest.fixture(scope="module")
def bases():
    from loaders.world import load_world_inputs
    return load_world_inputs().bases["SA85-90 light"]


def test_the_annual_table_matches_the_products_module(bases):
    """With one step a year the valuation factor is exactly products.epv_factors' benefits for the loan-balance schedule."""
    tabs = build_basis_tables(bases, 1.0, 0.07, 1.0)
    for term in (10, 15, 20):
        ti = {10: 0, 15: 1, 20: 2}[term]
        age = 35
        q = T.q_path(bases[0], age, term, 1.0)
        b, s, pi = schedules(DECREASING_TERM, term, DEFAULT_LOAN_RATE)
        want = epv_factors(q, 0.07, b, s, pi)["benefits"]
        assert tabs.A_dec[ti, 0, age - 18, 0] == pytest.approx(want, rel=1e-9)
        assert tabs.A_dec[ti, 0, age - 18, 0] < tabs.A[ti, 0, age - 18, 0]  # a falling benefit costs less


def test_the_benefit_share_follows_the_loan_balance():
    spy = 4
    term = np.full(3, 20 * spy)
    got = benefit_share(term, np.array([0, 4 * spy, 19 * spy + 3]), spy)
    b = schedules(DECREASING_TERM, 20, DEFAULT_LOAN_RATE)[0]
    assert got == pytest.approx([b[0], b[4], b[19]]) and got[0] == pytest.approx(1.0) and got[2] < 0.15


def test_a_price_at_zero_margin_and_no_expenses_has_a_zero_reserve_at_issue_and_the_dsar_falls(bases):
    tabs = build_basis_tables(bases, 1.0, 0.07, 0.25)
    G = equivalence_price_list(tabs, 1_000_000.0, 0, 0, 0, 0, 0, 0.0, decreasing=True)  # per R1000
    sex, age, ti = 0, 40, 2
    prem = G[sex, age - 18, ti] * 1000.0
    kw = dict(sex=[sex], entry_age=[float(age)], term_steps=[80], sum_insured=[1_000_000.0], premium=[prem], claim_expense=0.0, renewal_expense=0.0, commission_renewal=0.0)
    v0 = reserves(tabs, "gross", False, elapsed=[0], decreasing=np.array([True]), **kw)[0]
    assert v0 == pytest.approx(0.0, abs=1.0)
    # the level price is dearer than the decreasing price
    L = equivalence_price_list(tabs, 1_000_000.0, 0, 0, 0, 0, 0, 0.0)
    assert G[sex, age - 18, ti] < L[sex, age - 18, ti]
    # reserves of a decreasing policy stay below the benefit now payable
    for el in (8, 40, 70):
        v = reserves(tabs, "gross", False, elapsed=[el], decreasing=np.array([True]), **kw)[0]
        assert v < 1_000_000.0 * benefit_share(np.array([80]), np.array([el]), 4)[0]


@pytest.fixture(scope="module")
def played():
    game_api.new_game(json.dumps(CFG))
    mk = game_api.G["market"]
    for _ in range(8):
        mk.play({"You": Decisions()})
    return mk


def test_a_bot_sells_decreasing_term_to_home_loan_holders_only(played):
    st = played.state
    hv = st.insurers["Highveld Mutual"]
    pi = list(hv.products).index("decreasing_term")
    m = (st.policies.insurer == hv.id) & (st.policies.product == pi)
    assert m.sum() > 100
    assert st.people.home_loan[st.policies.person[m]].all()
    assert not any("decreasing_term" in i.products for n, i in st.insurers.items() if n in ("Karoo Life", "Aloe Cover", "Baobab Life"))


def test_the_book_with_decreasing_term_is_valued_and_the_scr_is_finite(played):
    r = played.last_reports["Highveld Mutual"]
    assert np.isfinite(r.scr) and r.scr >= played.state.world.sim.scr_floor and r.reserves_end > 0 and r.status == "active"


def test_one_launch_at_a_time_and_a_launched_line_starts_priced(monkeypatch):
    import deathstrain.sim as sim_
    monkeypatch.setattr(sim_, "PRODUCT_CODES", (*sim_.PRODUCT_CODES, "endowment"))
    game_api.new_game(json.dumps(CFG))
    st = game_api.G["market"].state
    ins = st.insurers["You"]
    game_api.G["market"].play({"You": Decisions()})  # the set-up quarter: after it a launch is a project
    ins.assets, ins.scr = 1e9, 15e6
    assert ins.cover_ratio > 1.5
    apply_decisions(st, ins, Decisions(launches=("decreasing_term",)), st.step)
    assert ins.operations.project_queue.count("launch") == 2
    with pytest.raises(ValueError, match="one product launch at a time"):
        apply_decisions(st, ins, Decisions(launches=("endowment",)), st.step)
    from deathstrain.sim import new_product_line
    line = new_product_line(st, ins, "decreasing_term")
    assert np.isfinite(line.price_list[0, 10, 2]) and line.price_list[0, 10, 2] < ins.products["level_term"].price_list[0, 10, 2]
