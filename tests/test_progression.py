import numpy as np
import pytest

from deathstrain.mortality import MortalityAssumptions, build_mortality_model, raw_multiplier
from deathstrain.population import draw_population, trait_age_band
from deathstrain.progression import ProgressionAssumptions, build_progression_rates, progress_traits
from deathstrain.state import rng_for
from loaders.mortality import SEXES, load_gauteng_e0_2026, load_wpp_table
from loaders.traits import load_population_assumptions

PA = load_population_assumptions()
RATES = build_progression_rates(PA.traits)


def test_incidence_from_the_prevalence_step():
    p = PA.traits.conditions
    c, b, s, m = 0, 2, 0, 2  # diabetes, 35-44, men, BMI 25-30
    expected = (p[c, b + 1, s, m] - p[c, b, s, m]) / (1 - p[c, b, s, m]) / 10.0
    assert RATES.condition[c, b, s, m] == pytest.approx(max(expected, 0.0))


def test_rates_never_negative_and_oldest_band_copies_the_one_before():
    assert (RATES.condition >= 0).all() and (RATES.bmi_up >= 0).all() and (RATES.bmi_down >= 0).all()
    assert np.array_equal(RATES.condition[:, 6], RATES.condition[:, 5])


def test_nobody_is_cured_hiv_stops_at_the_age_cut_off_and_bmi_moves_one_band():
    people = draw_population(30_000, PA, rng_for(3, 0, "population"))
    cond0, hiv0, bmi0 = people.conditions.copy(), people.hiv.copy(), people.bmi_band.copy()
    for step in range(8):
        progress_traits(people, step * 0.25, 0.25, rng_for(3, step, "progression"), RATES)
    assert ((people.conditions & cond0) == cond0).all()  # every old flag still set
    assert (people.hiv | ~hiv0).all()
    assert np.abs(people.bmi_band.astype(int) - bmi0).max() <= 8
    assert (people.conditions != cond0).any() and (people.hiv != hiv0).any()
    # nobody aged 50+ at the start caught HIV
    old = people.age(0.0) >= 50
    assert not (people.hiv & ~hiv0 & old).any()


def test_dead_people_do_not_change():
    people = draw_population(5_000, PA, rng_for(4, 0, "population"))
    people.alive[:2_500] = False
    cond0, hiv0, bmi0 = people.conditions.copy(), people.hiv.copy(), people.bmi_band.copy()
    progress_traits(people, 0.0, 1.0, rng_for(4, 0, "progression"), RATES, ProgressionAssumptions(hiv_incidence=1.0))
    assert (people.conditions[:2_500] == cond0[:2_500]).all()
    assert (people.hiv[:2_500] == hiv0[:2_500]).all()
    assert (people.bmi_band[:2_500] == bmi0[:2_500]).all()


def test_renormalised_pulls_each_cell_average_back_to_one():
    people = draw_population(20_000, PA, rng_for(5, 0, "population"))
    tables = tuple(load_wpp_table(s) for s in SEXES)
    e0 = load_gauteng_e0_2026()
    model = build_mortality_model(people, tables, tuple(e0[s] for s in SEXES))
    for step in range(40):  # 10 years of progression with no deaths and no new people: traits drift
        progress_traits(people, step * 0.25, 0.25, rng_for(5, step, "progression"), RATES)
    ma = MortalityAssumptions()
    band = trait_age_band(people.age(10.0))
    raw = raw_multiplier(people, 10.0, ma)
    new = model.renormalised(people, 10.0)
    cell = (band == 3) & (people.sex == 0)
    assert (raw[cell] / new.norm[3, 0]).mean() == pytest.approx(1.0)
    assert new.province == model.province
