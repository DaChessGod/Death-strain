import pytest

from deathstrain.mortality import MortalityAssumptions
from deathstrain.state import assumptions


def test_defaults_and_ids():
    ma = MortalityAssumptions()
    ids = [a["a_id"] for a in assumptions(ma)]
    assert len(ids) == 10 and len(set(ids)) == 10
    assert all(i.startswith("A-MORT-") for i in ids)


@pytest.mark.parametrize(
    "bad",
    [{"income": (1.0, 1.0)}, {"bmi": (1, 1, 1, 1, 0)}, {"smoker_gap": 0}, {"hiv": -1}, {"taper_floor": 1.5}, {"taper_from_age": 90.0}],
)
def test_rejects_bad_values(bad):
    with pytest.raises(ValueError):
        MortalityAssumptions(**bad)


# --- part 2: combined multiplier ------------------------------------------------

import numpy as np

from deathstrain.mortality import norm_age_band, normalisation, raw_multiplier, taper, trait_multiplier
from deathstrain.population import draw_population, trait_age_band
from deathstrain.state import People, rng_for
from loaders.traits import load_population_assumptions


def one_person(**kw):
    p = People.empty(1)
    p.birth_time[:] = -30.0  # age 30 at t = 0, trait band 25-34
    p.alive[:] = True
    p.income_band[:] = 3
    p.bmi_band[:] = 2
    p.occupation_class[:] = 2
    for k, v in kw.items():
        getattr(p, k)[:] = v
    return p


def test_raw_multiplier_hand_worked():
    ma = MortalityAssumptions()
    # Smoker, income band 1, HIV positive, diabetes and heart disease, age 30 (taper 1)
    p = one_person(income_band=1, smoker=True, hiv=True, conditions=1 + 4)
    smoker = 1 + 1.2 * (1.9 - 1)
    assert raw_multiplier(p, 0.0, ma)[0] == pytest.approx(1.4 * smoker * 2.5 * 1.8 * 2.2)


def test_taper_shrinks_the_excess_in_old_age():
    ma = MortalityAssumptions()
    p = one_person(income_band=1, hiv=True)
    p.birth_time[:] = -72.5  # age 72.5: halfway down the taper from 60 to 85, so 1 - 0.6 * 0.5 = 0.7
    assert raw_multiplier(p, 0.0, ma)[0] == pytest.approx((1 + 0.7 * 0.4) * (1 + 0.7 * 1.5))


def test_taper_is_smooth_across_65_and_75_and_flat_at_the_ends():
    ma = MortalityAssumptions()
    ages = np.array([30.0, 60.0, 64.999, 65.0, 74.999, 75.0, 85.0, 99.0])
    s = taper(ages, ma)
    assert s[0] == s[1] == 1.0 and s[6] == s[7] == 0.4
    assert abs(s[3] - s[2]) < 1e-3 and abs(s[5] - s[4]) < 1e-3


def test_smoker_factor_is_not_tapered():
    ma = MortalityAssumptions()
    p = one_person(smoker=True)
    p.birth_time[:] = -90.0  # band 75+, taper at its floor
    assert raw_multiplier(p, 0.0, ma)[0] == pytest.approx(1 + 1.2 * (1.4 - 1))


def test_normalised_multiplier_averages_one_in_every_cell():
    ma = MortalityAssumptions()
    pop = draw_population(50_000, load_population_assumptions(), rng_for(2026, 0, "population"))
    norm = normalisation(pop, 0.0, ma)
    m = trait_multiplier(pop, 0.0, ma, norm)
    band = norm_age_band(pop.age(0.0))
    for b in range(norm.shape[0]):
        for s in range(2):
            cell = (band == b) & (pop.sex == s)
            if cell.any():
                assert m[cell].mean() == pytest.approx(1.0)


# --- part 3: province multiplier ------------------------------------------------

from deathstrain.mortality import calibrate_province, scaled_table
from deathstrain.tables import e_complete
from loaders.mortality import load_gauteng_e0, load_wpp_table


def test_multiplier_one_gives_the_table_back():
    t = load_wpp_table("male")
    assert np.allclose(scaled_table(t, 1.0).qx_table, t.qx_table, rtol=0, atol=1e-15)


def test_children_are_not_scaled():
    t = load_wpp_table("female")
    s = scaled_table(t, 1.3)
    assert np.array_equal(s.qx_table[:18], t.qx_table[:18])
    assert np.all(s.qx_table[18:100] > t.qx_table[18:100])


@pytest.mark.parametrize("sex", ["male", "female"])
def test_calibration_hits_the_gauteng_e0(sex):
    t = load_wpp_table(sex)
    target = load_gauteng_e0()[sex]
    m = calibrate_province(t, target)
    assert e_complete(scaled_table(t, m), "cfm")[0] == pytest.approx(target, abs=1e-6)
    assert 0.5 < m < 1.0  # Gauteng lives longer than South Africa overall


def test_calibration_refuses_an_unreachable_target():
    with pytest.raises(ValueError):
        calibrate_province(load_wpp_table("male"), 90.0)


# --- part 4: draw_deaths ----------------------------------------------------------

from deathstrain.mortality import death_probabilities, draw_deaths
from deathstrain.tables import hqu

ONES = MortalityAssumptions(
    income=(1,) * 5, smoker_ratio=(1,) * 7, bmi=(1,) * 5, conditions=(1,) * 4,
    hiv=1, occupation=(1,) * 4, smoker_gap=1,
)
TABLES = (load_wpp_table("male"), load_wpp_table("female"))


@pytest.fixture(scope="module")
def pop():
    return draw_population(20_000, load_population_assumptions(), rng_for(7, 0, "population"))


def plain(p):
    """Everyone's multiplier switched off: frailty 1, all trait values 1."""
    q = People.empty(0)
    q.append(p)  # append joins copies, so the shared population is left alone
    q.frailty[:] = 1.0
    return q


def test_multiplier_one_gives_hqu(pop):
    p = plain(pop)
    q = death_probabilities(p, 0.0, 0.25, TABLES, (1.0, 1.0), ONES, np.ones((11, 2)))
    exact = p.age(0.0).astype(float)
    for sex in (0, 1):
        cell = p.sex == sex
        assert np.allclose(q[cell], hqu(TABLES[sex], exact[cell], 0.25, "cfm"))


def test_four_quarters_make_one_year(pop):
    p = plain(pop)
    survive = np.ones(len(p))
    for k in range(4):
        survive *= 1 - death_probabilities(p, k / 4, 0.25, TABLES, (1.0, 1.0), ONES, np.ones((11, 2)))
    one_year = death_probabilities(p, 0.0, 1.0, TABLES, (1.0, 1.0), ONES, np.ones((11, 2)))
    assert np.allclose(1 - survive, one_year)


def test_deaths_match_expected_and_the_dead_stay_dead(pop):
    ma = MortalityAssumptions()
    norm = normalisation(pop, 0.0, ma)
    province = (0.78, 0.87)
    counts, expected = [], None
    for seed in range(30):
        p = People.empty(0)
        p.append(pop)  # a copy to kill off
        died, expected = draw_deaths(p, 0.0, 1.0, rng_for(seed, 0, "deaths"), TABLES, province, ma, norm)
        counts.append(died.sum())
        assert not p.alive[died].any()
        again, _ = draw_deaths(p, 1.0, 1.0, rng_for(seed, 1, "deaths"), TABLES, province, ma, norm)
        assert not (again & died).any()  # nobody dies twice
    assert np.mean(counts) == pytest.approx(expected, abs=5 * np.sqrt(expected / 30))


def test_other_streams_and_new_entrants_do_not_change_who_dies(pop):
    ma = MortalityAssumptions()
    norm = normalisation(pop, 0.0, ma)

    def deaths(extra=None, other_stream_first=False):
        people = People.empty(0)  # a fresh copy each time, since drawing kills people
        people.append(pop)
        if extra is not None:
            people.append(extra)
        if other_stream_first:
            rng_for(7, 0, "lapses").random(1000)  # another stream in use: must make no difference
        died, _ = draw_deaths(people, 0.0, 0.25, rng_for(7, 0, "deaths"), TABLES, (0.8, 0.9), ma, norm)
        return died[: len(pop)]

    base = deaths()
    assert np.array_equal(base, deaths(other_stream_first=True))
    entrants = draw_population(500, load_population_assumptions(), rng_for(8, 0, "population"))
    assert np.array_equal(base, deaths(extra=entrants))


def test_model_built_once_matches_the_loose_functions(pop):
    from deathstrain.mortality import build_mortality_model

    e0 = load_gauteng_e0()
    model = build_mortality_model(pop, TABLES, (e0["male"], e0["female"]))
    assert model.province == (calibrate_province(TABLES[0], e0["male"]), calibrate_province(TABLES[1], e0["female"]))
    expected = death_probabilities(pop, 0.0, 0.25, TABLES, model.province, MortalityAssumptions(), model.norm)
    assert np.array_equal(model.probabilities(pop, 0.0, 0.25), expected)


def test_gauteng_2026_target_is_national_2026_plus_the_gauteng_gap():
    from loaders.mortality import load_gauteng_e0_2026

    got = load_gauteng_e0_2026()
    # men: 65.5 + (66.1 - mean(62.4, 64.2, 64.9, 65.3, 65.5)); women: 71.0 + (71.4 - mean(68.2, 70.2, 70.6, 70.8, 71.0))
    assert got["male"] == pytest.approx(65.5 + 66.1 - 64.46)
    assert got["female"] == pytest.approx(71.0 + 71.4 - 70.16)
