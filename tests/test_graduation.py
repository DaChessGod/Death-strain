"""Tests for graduation.py. Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md."""

import math

import numpy as np
import pytest

from deathstrain.exposure import Exposure
from deathstrain.graduation import binomial_two_sided, chi2_upper_tail, graduation_tests, normal_cdf

AGES = np.arange(30, 66)
Q = 0.0004 * np.exp(0.085 * (AGES - 30))  # a Gompertz-like table from age 30
MU = -np.log1p(-Q)
FIRST = 30


def data(rng, scale=1.0, shape=0.0, central=60_000.0):
    """Deaths drawn Poisson from the table's own force times `scale` (and a slope change `shape` per year)."""
    mu = MU * scale * np.exp(shape * (AGES - 47))
    ec = np.full(AGES.size, central)
    a = rng.poisson(ec * mu).astype(float)
    return Exposure(AGES, ec, ec + a / 2, a)


def test_tail_functions_against_known_values():
    # chi-square critical values from the standard table, and the exact binomial by hand
    assert chi2_upper_tail(18.307, 10) == pytest.approx(0.05, abs=0.002)
    assert chi2_upper_tail(37.566, 20) == pytest.approx(0.01, abs=0.001)
    assert chi2_upper_tail(124.342, 100) == pytest.approx(0.05, abs=0.002)
    assert normal_cdf(1.96) == pytest.approx(0.975, abs=1e-4)
    assert binomial_two_sided(7, 10) == pytest.approx(0.34375)  # R: binom.test(7, 10)$p.value
    assert binomial_two_sided(5, 10) == 1.0 and binomial_two_sided(0, 10) == pytest.approx(2 / 1024)


def test_pooling_makes_groups_with_enough_expected_deaths_and_keeps_the_totals():
    rng = np.random.default_rng(0)
    exp = data(rng, central=2_000.0)
    res = graduation_tests(exp, Q, FIRST)
    assert all(g.expected >= 5 for g in res.groups)
    assert sum(g.actual for g in res.groups) == pytest.approx(exp.deaths.sum())
    assert sum(g.expected for g in res.groups) == pytest.approx((exp.central * MU).sum())
    assert res.groups[0].age_lo == 30 and res.groups[-1].age_hi == 65


def rejection_rates(make, n_seeds=600):
    names = ["chi-square", "standardised deviations", "signs", "cumulative deviations", "grouping of signs", "serial correlation"]
    fails = {n: 0 for n in names}
    for seed in range(n_seeds):
        res = graduation_tests(make(np.random.default_rng(seed)), Q, FIRST)
        for n in names:
            fails[n] += res.test(n).failed
    return {n: v / n_seeds for n, v in fails.items()}


def test_data_from_the_table_itself_fails_each_test_in_about_five_percent_of_seeds():
    rates = rejection_rates(lambda rng: data(rng))
    for name, r in rates.items():
        assert 0.01 <= r <= 0.09, (name, r)  # about 5%; the signs and deviations tests are discrete and sit lower
    assert rates["chi-square"] == pytest.approx(0.05, abs=0.025)
    assert rates["cumulative deviations"] == pytest.approx(0.05, abs=0.025)


def test_a_table_scaled_by_1_3_fails_chi_square_and_signs():
    rates = rejection_rates(lambda rng: data(rng, scale=1.3), n_seeds=100)  # true deaths are 1.3 x the table
    assert rates["chi-square"] > 0.95 and rates["signs"] > 0.7 and rates["cumulative deviations"] > 0.95


def test_verdicts_say_which_way_and_where():
    res = graduation_tests(data(np.random.default_rng(1), scale=1.3), Q, FIRST)
    assert "too light overall" in res.verdicts[0] and res.overall_ae == pytest.approx(1.3, abs=0.05)
    res = graduation_tests(data(np.random.default_rng(1), scale=0.7), Q, FIRST)
    assert "too heavy overall" in res.verdicts[0]
    clean = graduation_tests(data(np.random.default_rng(2)), Q, FIRST)
    assert not any(t.failed for t in clean.tests) and "consistent" in clean.verdicts[0]
    # a table 40% too light only at ages 40-49 is found as a local bias
    rng = np.random.default_rng(3)
    mu = MU.copy()
    mu[(AGES >= 40) & (AGES < 50)] *= 1.4
    ec = np.full(AGES.size, 60_000.0)
    a = rng.poisson(ec * mu).astype(float)
    res = graduation_tests(Exposure(AGES, ec, ec, a), Q, FIRST)
    assert any("40" in v or "4" in v for v in res.verdicts) and res.test("chi-square").failed


def test_a_wrong_slope_is_called_too_smooth():
    res = graduation_tests(data(np.random.default_rng(4), shape=0.03), Q, FIRST)
    assert res.test("grouping of signs").failed or res.test("serial correlation").failed
    assert any("too smooth" in v for v in res.verdicts)


def test_bad_inputs_are_refused():
    exp = data(np.random.default_rng(0))
    with pytest.raises(ValueError):
        graduation_tests(exp, Q[:5], FIRST)
    with pytest.raises(ValueError):
        graduation_tests(exp, Q * 1000, FIRST)
    tiny = Exposure(AGES[:2], np.array([10.0, 10.0]), np.array([10.0, 10.0]), np.array([0.0, 0.0]))
    with pytest.raises(ValueError):
        graduation_tests(tiny, Q, FIRST)


def test_works_on_a_simulated_game_book():
    """The tests run on real exposure from a played game and give a verdict (the point is the plumbing)."""
    from deathstrain.bots import new_market_game
    from deathstrain.exposure import exposure
    from deathstrain.state import GameConfig
    from loaders.world import load_world_inputs

    m = new_market_game(GameConfig(n_lives=60_000, horizon_years=4), 11, load_world_inputs(), ("You",), warmup_years=2)
    while not m.state.game_over:
        m.play()
    s = m.state
    exp = exposure(s.policies, s.step, s.config.dt)
    assert exp.deaths.sum() > 20
    q = 0.0004 * np.exp(0.085 * (np.arange(exp.ages.min(), exp.ages.max() + 1) - 30))
    res = graduation_tests(exp, q, int(exp.ages.min()), min_expected=3.0)
    assert len(res.tests) == 6 and res.verdicts
