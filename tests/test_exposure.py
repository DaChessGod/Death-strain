import numpy as np
import pytest

from deathstrain.exposure import exposure
from deathstrain.policies import Policies, StubAssumptions, run_stub_book
from test_policies import plain_model, plain_people, TABLES


def toy_book():
    """Three policies worked by hand (dt = 1/4; valuation at step 8 = 2 years).

    A: enters step 0 at 40.5, dies in step 3 (mid-step, 0.875 years in): ages 40.5 to 41.375
    B: enters step 0 at 40.9, lapses at the start of step 6 (1.5 years): ages 40.9 to 42.4
    C: enters step 2 (0.5 years in) at 41.0, still in force at 2.0: ages 41.0 to 42.5
    """
    p = Policies.empty()
    p.add(person=[0, 1, 2], insurer=0, channel=0, entry_q=[0, 0, 2],
          entry_age=[40.5, 40.9, 41.0], sex=0, term_q=40, sum_insured=1.0)
    p.exit_q[0], p.exit_reason[0] = 3, 1
    p.exit_q[1], p.exit_reason[1] = 6, 2
    return p


def test_toy_book_alb_by_hand():
    e = exposure(toy_book(), 8)
    assert list(e.ages) == [40, 41, 42]
    assert e.central == pytest.approx([0.5 + 0.1, 0.375 + 1.0 + 1.0, 0.4 + 0.5], abs=1e-5)
    assert e.deaths.tolist() == [0, 1, 0]
    # A's death at 41.375 is run on to age 42: 0.625 more initial exposure
    assert e.initial == pytest.approx([0.6, 2.375 + 0.625, 0.9], abs=1e-5)
    assert e.crude_q[1] == pytest.approx(1 / 3.0, abs=1e-5)
    assert e.crude_mu[1] == pytest.approx(1 / 2.375, abs=1e-5)


def test_toy_book_anb_and_nearest_shift_the_cells():
    anb = exposure(toy_book(), 8, age_def="anb")  # [x-1, x): ages 40.5..41.375 are 41 then 42
    assert list(anb.ages) == [41, 42, 43]
    assert anb.central == pytest.approx([0.6, 2.375, 0.9], abs=1e-5)
    nearest = exposure(toy_book(), 8, age_def="nearest")  # [x-.5, x+.5)
    assert nearest.central.sum() == pytest.approx(anb.central.sum())
    assert list(nearest.ages) == [41, 42]  # cell 41 is [40.5, 41.5), cell 42 is [41.5, 42.5)
    assert nearest.central == pytest.approx([0.875 + 0.6 + 0.5, 0.9 + 1.0], abs=1e-5)
    with pytest.raises(ValueError):
        exposure(toy_book(), 8, age_def="exact")


def test_valuation_date_censors():
    e = exposure(toy_book(), 3)  # before A dies; B and C censored at 0.75 years
    assert e.deaths.sum() == 0
    assert e.central.sum() == pytest.approx(0.75 + 0.75 + 0.25, abs=1e-5)


@pytest.fixture(scope="module")
def sim():
    people = plain_people(60_000, seed=21)
    n_steps = 16
    policies, _ = run_stub_book(people, plain_model(), n_steps, seed=2, sa=StubAssumptions(buy_share=0.10, term_years=3))
    return policies, n_steps


def test_central_exposure_equals_the_census(sim):
    policies, n = sim
    in_force = policies.in_force_at_start(n)
    n_deaths = np.bincount(policies.exit_q[(policies.exit_reason == 1) & (policies.exit_q < n)], minlength=n)
    # each step: everyone in force at its start for 1/4, except deaths who stop mid-step
    census = 0.25 * (in_force - 0.5 * n_deaths).sum()
    for age_def in ("alb", "anb", "nearest"):
        assert exposure(policies, n, age_def=age_def).central.sum() == pytest.approx(census, rel=1e-4)


@pytest.mark.parametrize("sex", [0, 1])
def test_crude_rates_recover_the_table_when_everything_is_off(sim, sex):
    policies, n = sim
    e = exposure(policies, n, select=policies.sex == sex)
    table = TABLES[sex]
    ok = (e.ages >= 25) & (e.ages <= 64) & (e.central > 0)
    mu = -np.log(1 - np.array([table.qx(a) for a in e.ages[ok]]))  # constant force inside each year of age
    expected = (e.central[ok] * mu).sum()
    observed = e.deaths[ok].sum()
    assert observed > 30  # enough deaths for the test to mean something
    assert abs(observed - expected) < 4 * np.sqrt(expected)  # Poisson, 4 standard errors
