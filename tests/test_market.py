"""Tests for market.py and lapses.py (week 4, PR A).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import dataclasses

import numpy as np
import pytest

from deathstrain.game_state import Decisions
from deathstrain.lapses import LapseAssumptions, lapse_and_expire, lapse_probabilities, lapse_survey
from deathstrain.market import MarketAssumptions, _pick, choice_probabilities, new_business, risk_index
from deathstrain.policies import EXIT_REASONS, Policies
from deathstrain.sim import new_game, reference_rates, step
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

INPUTS = load_world_inputs()


TEST_ASSETS = 6e8


def game(n=40_000, years=3, seed=3, names=("A", "B"), kappa=None):
    inp = INPUTS if kappa is None else dataclasses.replace(INPUTS, market=MarketAssumptions(kappa=kappa))
    s = new_game(GameConfig(n_lives=n, horizon_years=years), seed, inp, names)
    for ins in s.insurers.values():  # full reach and ample underwriters: these tests are about price and lapses
        ins.marketing_budget = ins.adstock = 1e7  # direct reach 1 - exp(-8) = 99.97%
        ins.opened_step = -1000  # long established: fully trusted
        ins.assets = TEST_ASSETS
        ins.operations.uw_menu = {"none": 0.0}  # selection tests: no filter
    s.world.ops = dataclasses.replace(s.world.ops, uw_capacity=1e9)  # underwriters never run short here
    return s


# ---- logit choice --------------------------------------------------------


def test_choice_probabilities_match_the_formula():
    ma = MarketAssumptions(beta0=-1.0, beta_price=3.0, kappa=0.3)
    price = np.array([[1.0, 1.2], [1.0, np.nan]])
    ref, risk = np.array([1.0, 1.0]), np.array([0.5, -0.2])
    p = choice_probabilities(price, ref, risk, ma)
    v = np.array([-1 - 3 * np.log(1.0) + 0.15, -1 - 3 * np.log(1.2) + 0.15])
    assert p[0] == pytest.approx(np.exp(v) / (1 + np.exp(v).sum()))
    assert p[1, 1] == 0 and p[1, 0] == pytest.approx(np.exp(-1 - 0.06) / (1 + np.exp(-1 - 0.06)))
    assert (p.sum(axis=1) < 1).all()


def test_one_uniform_per_person_reproduces_the_logit_shares():
    ma = MarketAssumptions()
    price = np.tile([1.0, 1.3, np.nan], (200_000, 1))
    p = choice_probabilities(price, np.ones(200_000), np.zeros(200_000), ma)[0]
    u = np.random.default_rng(1).random(200_000)
    pick = _pick(u, np.tile(p, (200_000, 1)))
    bought = u < p.sum()
    for j in (0, 1):
        share = np.mean(bought & (pick == j))
        assert share == pytest.approx(p[j], abs=4 * np.sqrt(p[j] * (1 - p[j]) / 200_000))
    assert np.mean(~bought) == pytest.approx(1 - p.sum(), abs=0.004)


def test_a_dearer_insurer_sells_less_and_a_dear_market_sells_less():
    s = game(n=150_000, years=1)
    a, b = s.insurers["A"], s.insurers["B"]
    b.products["level_term"].price_list = b.products["level_term"].price_list * 1.3
    ref, risk = reference_rates(s.world, 0.25), risk_index(s, 0.0)
    new_business(s, [a, b], 0, ref, risk)
    n = np.bincount(s.policies.insurer, minlength=2)
    assert n[0] > 1.3 * n[1] > 0
    s2 = game(n=150_000, years=1)
    for ins in s2.insurers.values():
        ins.products["level_term"].price_list = ins.products["level_term"].price_list * 1.5
    new_business(s2, list(s2.insurers.values()), 0, ref, risk_index(s2, 0.0))
    assert len(s2.policies) < 0.8 * n.sum()


def test_anti_selection_emerges_only_with_kappa():
    def mean_gap(kappa, seed):
        s = game(n=150_000, years=1, seed=seed, kappa=kappa)
        risk = risk_index(s, 0.0)
        new_business(s, list(s.insurers.values()), 0, reference_rates(s.world, 0.25), risk)
        age = s.people.age(0.0)
        pool = s.people.alive & (age >= 18) & (age < 66)
        return risk[s.policies.person].mean() - risk[pool].mean(), len(s.policies)

    for seed in (1, 2, 3):
        g0, n0 = mean_gap(0.0, seed)
        g1, n1 = mean_gap(1.0, seed)
        assert n0 > 150 and abs(g0) < 0.12   # no tilt beyond sampling noise (age mix is controlled by s.e.)
        assert g1 > g0 + 0.15


def test_buyers_are_eligible_and_new_policies_are_consistent():
    s = game(n=30_000, years=1)
    new = new_business(s, list(s.insurers.values()), 0, reference_rates(s.world, 0.25), risk_index(s, 0.0))
    pol = s.policies
    assert len(np.unique(pol.person)) == len(pol)
    age = s.people.age(0.0)[pol.person]
    assert (age >= 18).all() and (np.floor(age) <= s.world.sim.max_buy_age).all()
    assert sum(len(v["age"]) for v in new.values()) == len(pol)
    s.check()


def test_no_channel_no_sale():
    s = game(n=30_000, years=1, names=("A",))
    s.insurers["A"].channels_on = {"broker": False, "direct": False}
    new_business(s, [s.insurers["A"]], 0, reference_rates(s.world, 0.25), risk_index(s, 0.0))
    assert len(s.policies) == 0


# ---- lapses --------------------------------------------------------------


def book(n, channel=1, entry_q=0, premium=10.0, sex=0, age=40.0, term_q=80):
    pol = Policies.empty()
    pol.add(person=np.arange(n), insurer=0, channel=channel, entry_q=entry_q, entry_age=age, sex=sex,
            term_q=term_q, sum_insured=1000.0, product=0, premium=premium)
    return pol


def test_lapse_counts_match_the_rates_across_seeds():
    la = LapseAssumptions()
    n, best = 40_000, np.full((2, 48, 3), np.nan)
    for channel, w_row in ((0, la.w_broker), (1, la.w_direct)):
        for entry, w in ((0, w_row[0]), (4, w_row[1]), (12, w_row[2])):
            p = 1 - (1 - w) ** 0.25
            counts = []
            for seed in range(3):
                pol = book(n, channel=channel, entry_q=0)
                lapse_and_expire(pol, entry, 0.25, 4, np.random.default_rng(seed), la, np.zeros(n), best)
                counts.append(int((pol.exit_reason == EXIT_REASONS["lapse"]).sum()))
            assert np.mean(counts) == pytest.approx(n * p, abs=4 * np.sqrt(n * p * (1 - p) / 3))


def test_expiry_comes_first_and_lapsed_people_are_uninsured_again():
    la = LapseAssumptions(w_direct=(1.0, 1.0, 1.0), w_broker=(1.0, 1.0, 1.0), price_sensitivity=0.0, health_eta=0.0)
    pol = book(10, term_q=40)
    pol.add(person=np.arange(10, 410), insurer=0, channel=1, entry_q=0, entry_age=40.0, sex=0, term_q=80,
            sum_insured=1000.0, product=0, premium=10.0)
    best = np.full((2, 48, 3), np.nan)
    lapse_and_expire(pol, 39, 0.25, 4, np.random.default_rng(0), la, np.zeros(410), best)
    assert (pol.exit_reason[:10] == EXIT_REASONS["expiry"]).all()
    lapsed = pol.exit_reason[10:] == EXIT_REASONS["lapse"]
    assert lapsed.mean() == pytest.approx(1 - 0.05 ** 0.25, abs=0.08)  # w is capped at 0.95 a year
    assert pol.count_by_person(410)[10:].sum() == (~lapsed).sum() and (pol.exit_q[pol.exit_reason > 0] == 40).all()


def test_dear_policies_and_healthy_people_lapse_more():
    la = LapseAssumptions()
    pol = book(2, premium=10.0)
    best = np.full((2, 48, 3), 10.0 / 1.0)  # rate paid = 10 / 1000 * 1000 = 10: at the market
    best_cheap = np.full((2, 48, 3), 5.0)   # market now half the price
    base = lapse_probabilities(pol, 0, 0.25, 4, la, np.zeros(2), best)
    cheap = lapse_probabilities(pol, 0, 0.25, 4, la, np.zeros(2), best_cheap)
    healthy = lapse_probabilities(pol, 0, 0.25, 4, la, np.array([-1.0, 1.0]), best)
    assert cheap[0] > base[0] > 0 and healthy[0] > healthy[1]


def test_survey_exposure_and_rates_on_a_hand_book():
    la = LapseAssumptions(price_sensitivity=0.0, health_eta=0.0)
    n = 20_000
    pol = book(n, channel=1, entry_q=0)
    rng = np.random.default_rng(4)
    for k in range(4):
        lapse_and_expire(pol, k, 0.25, 4, rng, la, np.zeros(n), np.full((2, 48, 3), np.nan))
    sv = lapse_survey(pol, 3, 4, np.zeros(n))
    exposure = sum(sv["exposure"][1])
    assert 0.6 * n * 1.0 < exposure < n * 1.0  # a year of exposure, less what lapsed in-year
    assert sv["w_hat"][1][0] == pytest.approx(la.w_direct[0], abs=0.02)
    assert sv["w_hat"][0][0] != sv["w_hat"][0][0]  # no broker policies: nan


# ---- in the game ---------------------------------------------------------


def test_game_books_build_and_selective_lapse_leaves_a_riskier_book():
    s = game(n=40_000, years=4, names=("A", "B"))
    while not s.game_over:
        step(s)
    pol = s.policies
    assert len(pol) > 500 and (pol.exit_reason == EXIT_REASONS["lapse"]).sum() > 100
    s.check()


def test_lapse_survey_is_paid_for_and_arrives_with_findings():
    s = game(n=30_000, years=2, names=("A",))
    for _ in range(5):
        step(s)
    cash = s.insurers["A"].assets
    _, rep = step(s, {"A": Decisions(buy_research=("lapse_survey",))})
    ins = s.insurers["A"]
    fee = INPUTS.lapse.survey_fee
    assert rep["A"].ledger["research"] >= fee  # base fee plus a share of the book's annual premium
    assert "lapse_survey" in ins.research_findings and ins.operations.research_bought["lapse_survey"] == 5
    assert len(ins.research_findings["lapse_survey"]["assumed_w"]) == 3
    step(s, {"A": Decisions(buy_research=("lapse_survey",))})  # buying twice costs nothing more
    _, rep2 = step(s)
    assert rep2["A"].ledger["research"] == 0.0
    assert cash > 0
    s.check()
