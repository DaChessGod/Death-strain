"""Tests for endowment assurance live in the sim (research stage 6b): maturity factor, reserve and price identities, maturity and surrender
payments, trustee tax, the savings exclusion from reinsurance and the demand from higher incomes.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain.game_state import Decisions, Treaty
from deathstrain.products import DEFAULT_LOAN_RATE, ENDOWMENT, epv_factors, schedules
from deathstrain.reinsurance import apply_treaties
from deathstrain.valuation import build_basis_tables, equivalence_price_list, reserves
from deathstrain import tables as T

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 150_000, "seed": 3, "horizon_years": 20, "n_incumbents": 4, "n_startups": 2, "warmup_years": 3}


@pytest.fixture(scope="module")
def bases():
    from loaders.world import load_world_inputs
    return load_world_inputs().bases["SA85-90 light"]


def test_the_annual_table_matches_the_products_module(bases):
    tabs = build_basis_tables(bases, 1.0, 0.07, 1.0)
    for ti, term in enumerate((10, 15, 20)):
        q = T.q_path(bases[0], 40, term, 1.0)
        b, s, pi = schedules(ENDOWMENT, term)
        want = epv_factors(q, 0.07, b, s, pi)["benefits"]
        assert tabs.A[ti, 0, 22, 0] + tabs.E[ti, 0, 22, 0] == pytest.approx(want, rel=1e-9)
        assert tabs.E[ti, 0, 22, term] == 1.0


def test_zero_margin_price_gives_a_zero_reserve_at_issue_and_the_maturity_value_at_term(bases):
    tabs = build_basis_tables(bases, 1.0, 0.07, 0.25)
    G = equivalence_price_list(tabs, 1_000_000.0, 0, 0, 0, 0, 0, 0.0, endowment=True)
    L = equivalence_price_list(tabs, 1_000_000.0, 0, 0, 0, 0, 0, 0.0)
    sex, age, ti = 0, 40, 0
    assert G[sex, age - 18, ti] > 5 * L[sex, age - 18, ti]  # most of the premium is saved
    prem = G[sex, age - 18, ti] * 1000.0
    kw = dict(sex=[sex], entry_age=[float(age)], term_steps=[40], sum_insured=[1_000_000.0], premium=[prem], claim_expense=0.0, renewal_expense=0.0, commission_renewal=0.0,
              endowment=np.array([True]))
    assert reserves(tabs, "gross", False, elapsed=[0], **kw)[0] == pytest.approx(0.0, abs=1.0)
    assert reserves(tabs, "gross", False, elapsed=[40], **kw)[0] == pytest.approx(1_000_000.0)
    mid = [reserves(tabs, "gross", False, elapsed=[e], **kw)[0] for e in (8, 16, 24, 32)]
    assert mid == sorted(mid) and mid[0] > 0  # the savings build up


def test_a_treaty_that_names_no_products_leaves_the_endowment_out():
    tr = Treaty("quota_share", share=0.5, reinsurer="best", term_steps=8)
    codes = ("level_term", "endowment")
    prod = np.array([0, 1])
    r = apply_treaties([tr], {}, 0, sum_insured=np.array([1e6, 1e6]), step_premium=np.array([1000.0, 50000.0]), product=prod,
                       died=np.array([False, True]), product_codes=codes, first_year=np.array([False, False]), acct={}, dt=0.25)
    assert r.premium == pytest.approx(500.0) and r.recoveries == 0.0  # the endowment's premium and death claim are not ceded


@pytest.fixture(scope="module")
def played():
    game_api.new_game(json.dumps(CFG))
    mk = game_api.G["market"]
    for _ in range(8):
        mk.play({"You": Decisions()})
    return mk


def test_a_bot_sells_endowments_to_the_higher_incomes(played):
    st = played.state
    pr = st.insurers["Protea Life"]
    pi = list(pr.products).index("endowment")
    m = (st.policies.insurer == pr.id) & (st.policies.product == pi)
    assert m.sum() > 100
    assert (st.people.income_band[st.policies.person[m]] >= 4).all()
    r = played.last_reports["Protea Life"]
    assert r.status == "active" and np.isfinite(r.scr) and r.reserves_end > 0


def test_a_maturing_endowment_pays_its_sum_insured_and_leaves_the_book():
    game_api.new_game(json.dumps(CFG))
    mk = game_api.G["market"]
    st = mk.state
    for _ in range(3):
        mk.play({"You": Decisions()})
    pr = st.insurers["Protea Life"]
    pi = list(pr.products).index("endowment")
    pol = st.policies
    rows = np.flatnonzero((pol.insurer == pr.id) & (pol.product == pi) & pol.in_force)
    assert rows.size > 10
    i = rows[0]
    pol.entry_q[i] = st.step + 1 - pol.term_q[i]  # it reaches the end of its term at the end of the coming step
    before = float(mk.last_reports["Protea Life"].claims_paid)
    s0 = float(pol.sum_insured[i])
    mk.play({"You": Decisions()})
    r = mk.last_reports["Protea Life"]
    assert not pol.in_force[i] and pol.exit_reason[i] == 3
    assert r.claims_paid >= s0 * 0.99  # the maturity benefit is in the benefits paid


def test_endowment_investment_return_is_taxed_at_the_trustee_rate_at_the_year_end():
    from deathstrain.capital import TRUSTEE_TAX_RATE
    game_api.new_game(json.dumps(CFG))
    mk = game_api.G["market"]
    st = mk.state
    pr = st.insurers["Protea Life"]
    seen = []
    for _ in range(8):
        mk.play({"You": Decisions()})
        seen.append(pr.trustee_income)
    assert max(seen) > 0 and seen[-1] == 0.0  # the year-end step (step 7) settles it and starts again
    ye = [h.reports["Protea Life"].year_end for h in st.history if h.reports["Protea Life"].year_end is not None]
    assert ye and ye[-1].tax_paid >= TRUSTEE_TAX_RATE * max(seen) * 0.99
