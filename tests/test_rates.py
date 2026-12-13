"""Tests for rates.py (CIR short rate). Claude-assisted, 13 Dec 2026."""
import numpy as np
import pytest

from deathstrain import rates
from deathstrain.rates import RateAssumptions

RA = RateAssumptions()


def test_path_is_deterministic_positive_and_starts_at_the_start_rate():
    a, b = rates.path(5, 80, 0.25, RA), rates.path(5, 80, 0.25, RA)
    assert np.array_equal(a, b) and a[0] == RA.start and (a > 0).all()
    assert not np.array_equal(a, rates.path(6, 80, 0.25, RA))


def test_zero_volatility_is_a_constant_at_theta_when_started_there():
    p = rates.path(1, 40, 0.25, RateAssumptions(start=RA.theta, sigma=0.0))
    assert np.allclose(p, RA.theta)


def test_cir_moments_match_theory():
    """Many one-year transitions from r0: mean = theta + (r0 - theta) e^-k, variance from the CIR formula."""
    rng = np.random.default_rng(0)
    r0, h = 0.12, 1.0
    x = rates._step(rng, np.full(200_000, r0), h, RA)
    e = np.exp(-RA.kappa * h)
    mean = RA.theta + (r0 - RA.theta) * e
    var = r0 * RA.sigma ** 2 * (e - e ** 2) / RA.kappa + RA.theta * RA.sigma ** 2 * (1 - e) ** 2 / (2 * RA.kappa)
    assert x.mean() == pytest.approx(mean, rel=0.01)
    assert x.var() == pytest.approx(var, rel=0.03)


def test_long_run_average_reverts_to_theta():
    p = rates.path(3, 40_000, 0.25, RA)
    assert p.mean() == pytest.approx(RA.theta, rel=0.05)


def test_rate_parameters_are_validated():
    with pytest.raises(ValueError):
        RateAssumptions(kappa=0)
    with pytest.raises(ValueError):
        RateAssumptions(sigma=-1)


def test_inflation_path_is_seeded_centred_near_five_percent_and_the_price_level_starts_at_one():
    a = rates.inflation_path(5, 400, 0.25, RA)
    assert np.array_equal(a, rates.inflation_path(5, 400, 0.25, RA))
    assert not np.array_equal(a, rates.inflation_path(6, 400, 0.25, RA))
    assert 0.03 < a.mean() < 0.07 and a.std() > 0.005
    idx = rates.price_index_path(5, 400, 0.25, RA)
    assert idx[0] == 1.0 and idx.size == a.size
    assert np.allclose(idx[1] / idx[0], np.exp(a[0] * 0.25))
