import pytest

from deathstrain.mortality import MortalityAssumptions
from deathstrain.state import assumptions


def test_defaults_and_ids():
    ma = MortalityAssumptions()
    ids = [a["a_id"] for a in assumptions(ma)]
    assert len(ids) == 8 and len(set(ids)) == 8
    assert all(i.startswith("A-MORT-") for i in ids)


@pytest.mark.parametrize(
    "bad",
    [{"income": (1.0, 1.0)}, {"bmi": (1, 1, 1, 1, 0)}, {"smoker_gap": 0}, {"hiv": -1}, {"age_taper": (1, 1, 1, 1, 1, 1.5, 0.4)}],
)
def test_rejects_bad_values(bad):
    with pytest.raises(ValueError):
        MortalityAssumptions(**bad)


# --- part 2: combined multiplier ------------------------------------------------

import numpy as np

from deathstrain.mortality import normalisation, raw_multiplier, trait_multiplier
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
    assert raw_multiplier(p, 0.0, ma)[0] == pytest.approx(1.5 * smoker * 2.5 * 1.8 * 2.2)


def test_taper_shrinks_the_excess_in_old_age():
    ma = MortalityAssumptions()
    p = one_person(income_band=1, hiv=True)
    p.birth_time[:] = -80.0  # band 75+, taper 0.4
    assert raw_multiplier(p, 0.0, ma)[0] == pytest.approx((1 + 0.4 * 0.5) * (1 + 0.4 * 1.5))


def test_normalised_multiplier_averages_one_in_every_cell():
    ma = MortalityAssumptions()
    pop = draw_population(50_000, load_population_assumptions(), rng_for(2026, 0, "population"))
    norm = normalisation(pop, 0.0, ma)
    m = trait_multiplier(pop, 0.0, ma, norm)
    band = trait_age_band(pop.age(0.0))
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
