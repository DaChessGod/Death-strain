"""Tests for experience.py additions, products.loss_moments and valuation.explain_policy.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import math

import numpy as np
import pytest

from deathstrain import tables as T
from deathstrain.experience import (ae_table, exact_poisson_interval, parameter_risk_width, premium_sensitivity,
                                    process_risk_per_policy, wilson_hilferty_interval, credibility, suggested_multiplier)
from deathstrain.game_state import Experience
from deathstrain.products import DECREASING_TERM, ENDOWMENT, LEVEL_TERM, equivalence_premium, loss_moments, schedules
from deathstrain.valuation import build_basis_tables, explain_policy, reserves
from loaders.mortality import load_select_table

I4 = 0.04


@pytest.fixture(scope="module")
def am92():
    return load_select_table("am92", "AM92")


def test_wilson_hilferty_close_to_exact_and_zero_deaths():
    for a, e in ((0, 3.0), (1, 2.0), (5, 6.0), (20, 18.0), (100, 90.0)):
        lo, hi = wilson_hilferty_interval(a, e)
        elo, ehi = exact_poisson_interval(a, e)
        assert hi == pytest.approx(ehi, rel=0.03) and lo == pytest.approx(elo, rel=0.06, abs=0.02)
    lo, hi = wilson_hilferty_interval(0, 5.0)
    assert lo == 0.0 and hi == pytest.approx(3.69 / 5, rel=0.01)  # exact upper limit for 0 deaths is 3.689
    assert exact_poisson_interval(10, 10.0)[0] == pytest.approx(0.4795, abs=1e-3)  # Garwood 4.795 / 10
    assert math.isnan(wilson_hilferty_interval(3, 0.0)[0])


def test_interval_covers_truth_about_95_percent_of_2000_seeds():
    rng = np.random.default_rng(2026)
    for expected in (8.0, 40.0, 200.0):
        actual = rng.poisson(expected, size=2000)
        cover = np.mean([lo <= 1.0 <= hi for lo, hi in (wilson_hilferty_interval(a, expected) for a in actual)])
        assert 0.93 <= cover <= 0.975, (expected, cover)


def test_ae_table_by_channel_and_total():
    ex = Experience(actual_n=np.array([10.0, 30.0]), expected_n=np.array([8.0, 40.0]),
                    actual_amt=np.array([1.0e6, 2.0e6]), expected_amt=np.array([0.8e6, 4.0e6]))
    t = ae_table(ex)
    assert t["broker"]["ae_count"] == pytest.approx(1.25) and t["direct"]["ae_amount"] == pytest.approx(0.5)
    assert t["total"]["ae_count"] == pytest.approx(40 / 48) and t["total"]["interval"][0] < t["total"]["ae_count"] < t["total"]["interval"][1]
    empty = ae_table(Experience())
    assert math.isnan(empty["total"]["ae_count"])
    z0 = ae_table(Experience(actual_n=np.zeros(2), expected_n=np.array([3.0, 0.0]), actual_amt=np.zeros(2), expected_amt=np.array([1.0, 0.0])))
    assert z0["broker"]["ae_count"] == 0.0 and z0["broker"]["interval"][0] == 0.0 and z0["broker"]["interval"][1] > 0


def _price(am92, x=40, n=20):
    q0 = T.q_path(am92, x, n)
    b, s, pi = schedules(LEVEL_TERM, n)

    def price(m):
        return equivalence_premium(200_000, np.minimum(q0 * m, 1.0), I4, b, s, pi, initial_expense=1500,
                                   renewal_expense=100, claim_expense=300, commission_initial=0.5, commission_renewal=0.05)
    return price


def test_premium_sensitivity_ordered_and_edge_cases(am92):
    price = _price(am92)
    lo, hi = wilson_hilferty_interval(60, 50.0)
    ae = 60 / 50
    r = premium_sensitivity(price, 1.0, ae, (lo, hi), credibility(50.0))
    assert r["g_low"] <= r["g_point"] <= r["g_high"]
    assert r["g_low"] <= r["g_credibility"] <= r["g_high"]
    assert r["m_credibility"] == pytest.approx(suggested_multiplier(1.0, ae, credibility(50.0)))
    none = premium_sensitivity(price, 1.0, math.nan, (math.nan, math.nan), 0.0)
    assert none["g_low"] == none["g_high"] == price(1.0)
    a0 = premium_sensitivity(price, 1.0, 0.0, wilson_hilferty_interval(0, 5.0), credibility(5.0))
    assert a0["g_low"] == price(0.0) and a0["g_low"] < a0["g_high"]


def test_parameter_risk_shrinks_with_deaths_and_process_risk_with_policies(am92):
    price = _price(am92)
    w = [parameter_risk_width(price, 1.0, d) for d in (10, 40, 160, 640)]
    assert all(a > b for a, b in zip(w, w[1:]))
    assert w[0] / w[2] == pytest.approx(4.0, rel=0.25)  # about 1 / sqrt(deaths)
    assert math.isnan(parameter_risk_width(price, 1.0, 0))
    sd = process_risk_per_policy(4.0e8, np.array([100, 400, 10_000]))
    assert sd == pytest.approx([2.0e3, 1.0e3, 200.0])


@pytest.mark.parametrize("product", [LEVEL_TERM, DECREASING_TERM, ENDOWMENT])
def test_loss_moments_mean_zero_at_equivalence_and_variance_matches_simulation(am92, product):
    x, n, S = 45, 15, 100_000.0
    q = T.q_path(am92, x, n)
    b, s, pi = schedules(product, n)
    kw = dict(initial_expense=1000.0, renewal_expense=80.0, claim_expense=200.0, commission_initial=0.4, commission_renewal=0.05)
    G = equivalence_premium(S, q, I4, b, s, pi, **kw)
    e, var = loss_moments(S, G, q, I4, b, s, pi, **kw)
    assert e == pytest.approx(0.0, abs=1e-6) and var > 0
    # independent simulation of deaths, building L0 outcome by outcome from the definition
    rng = np.random.default_rng(5)
    u = rng.random(200_000)
    surv = np.cumprod(1 - q)
    k = np.searchsorted(-surv, -u) + 1  # year of death (n + 1 if no death by n)
    v = 1 / (1 + I4)
    L = np.empty(u.size)
    for kk in range(1, n + 2):
        m = k == kk
        if not m.any():
            continue
        yrs = min(kk, n)
        prem_exp = sum(v ** (t - 1) * ((1000.0 + 0.4 * G if t == 1 else 80.0 + 0.05 * G) - G) for t in range(1, yrs + 1))
        sv = sum(S * s[t - 1] * v ** t for t in range(1, min(kk - 1, n) + 1)) if kk <= n else sum(S * s[t - 1] * v ** t for t in range(1, n + 1))
        ben = v ** kk * (S * b[kk - 1] + 200.0) if kk <= n else 0.0
        L[m] = prem_exp + sv + ben
    assert L.mean() == pytest.approx(0.0, abs=4 * L.std() / math.sqrt(L.size))
    assert L.var() == pytest.approx(var, rel=0.05)


def test_explain_policy_recursion_and_reserve_agree_with_reserves():
    from loaders.world import load_world_inputs
    bases = load_world_inputs().bases["SA85-90 light"]
    tabs = build_basis_tables(bases, 1.1, 0.04, 0.25)
    kw = dict(sex=1, entry_age=41.0, term_steps=80, sum_insured=300_000.0, premium=5_000.0, claim_expense=300.0,
              renewal_expense=100.0, commission_renewal=0.05)
    for method in ("gross", "net"):
        for k in (0, 3, 4, 40, 79):
            ex = explain_policy(tabs, method, False, elapsed=k, **kw)
            assert ex["recursion_residual"] == pytest.approx(0.0, abs=1e-6)
            ref = reserves(tabs, method, False, sex=[1], entry_age=[41.0], term_steps=[80], elapsed=[k],
                           sum_insured=[300_000.0], premium=[5_000.0], claim_expense=300.0, renewal_expense=100.0,
                           commission_renewal=0.05)
            assert ex["reserve_before"] == pytest.approx(ref[0])
    last = explain_policy(tabs, "net", False, elapsed=79, **kw)
    assert last["reserve_after"] == 0.0 and last["dsar"] == pytest.approx(kw["sum_insured"])
    first = explain_policy(tabs, "net", False, elapsed=0, **kw)
    assert first["reserve_before"] == pytest.approx(0.0, abs=1e-6)
    with pytest.raises(ValueError):
        explain_policy(tabs, "net", False, elapsed=80, **kw)
