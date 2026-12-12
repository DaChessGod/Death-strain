"""Tests for engine/deathstrain/population.py and loaders/traits.py.

Claude-assisted (12 Dec 2026), "Build population.py" thread; Devon reviews.
Sampling checks use a z-score bound: |observed - expected| < Z * standard error.
"""

import time
from dataclasses import replace

import numpy as np
import pytest

from deathstrain.population import (
    CONDITION_ORDER,
    N_AGE_BANDS,
    AgeSexShares,
    PopulationAssumptions,
    TraitTables,
    draw_category,
    draw_population,
    entrants_per_year,
    new_entrants,
    trait_age_band,
)
from deathstrain.state import CONDITION_FLAGS, PEOPLE_DTYPES, assumptions, rng_for
from loaders.traits import load_population_assumptions

N = 200_000
Z = 4.5  # many cells are checked, so allow a wide bound (false alarm about 1 in 150,000 per cell)


@pytest.fixture(scope="module")
def pa():
    return load_population_assumptions()


@pytest.fixture(scope="module")
def people(pa):
    return draw_population(N, pa, rng_for(2026, 0, "population"))


def assert_share(hits, total, p, label):
    """hits out of total should be close to probability p."""
    if total == 0:
        return
    se = np.sqrt(p * (1 - p) / total)
    observed = hits / total
    assert abs(observed - p) <= Z * se + 1e-12, f"{label}: observed {observed:.4f}, expected {p:.4f}"


# --- loader -----------------------------------------------------------------


def test_loader_builds_valid_assumptions(pa):
    # TraitTables / AgeSexShares check shapes, 0 to 1 and row sums when built
    assert isinstance(pa.traits, TraitTables)
    assert pa.age_sex.lower[0] == 18 and pa.age_sex.upper[-1] == 110


def test_assumption_ids_are_listed(pa):
    ids = {a["a_id"] for a in assumptions(pa)}
    assert ids == {"A-POP-AGESEX", "A-POP-TRAITS", "A-POP-FRAILTY", "A-POP-OLDAGE", "A-POP-KAPPA"}


# --- input checks -----------------------------------------------------------


def test_trait_table_rejects_rows_not_summing_to_one(pa):
    bad = pa.traits.education.copy()
    bad[0, 0, 0] += 0.1
    with pytest.raises(ValueError, match="sum to 1"):
        replace(pa.traits, education=bad)


def test_trait_table_rejects_wrong_shape(pa):
    with pytest.raises(ValueError, match="shape"):
        replace(pa.traits, smoker=pa.traits.smoker[:, :4])


def test_trait_table_rejects_probability_above_one(pa):
    bad = pa.traits.hiv.copy()
    bad[0, 0, 0] = 1.2
    with pytest.raises(ValueError, match="outside 0 to 1"):
        replace(pa.traits, hiv=bad)


@pytest.mark.parametrize(
    "lower, upper, message",
    [
        ([20, 30], [30, 100], "start at 18"),
        ([18, 40], [30, 100], "no gaps"),
        ([18, 30], [30, 30], "upper > lower"),
    ],
)
def test_age_sex_shares_rejects_bad_groups(lower, upper, message):
    with pytest.raises(ValueError, match=message):
        AgeSexShares(np.array(lower, float), np.array(upper, float), np.full((2, 2), 0.25))


def test_age_sex_shares_must_sum_to_one():
    with pytest.raises(ValueError, match="sum to 1"):
        AgeSexShares(np.array([18.0]), np.array([100.0]), np.array([[0.5, 0.4]]))


@pytest.mark.parametrize("field, value", [("frailty_variance", -0.1), ("propensity_kappa", 1.5)])
def test_assumptions_reject_bad_parameters(pa, field, value):
    with pytest.raises(ValueError):
        replace(pa, **{field: value})


@pytest.mark.parametrize("n", [-1, 2.5, True])
def test_draw_rejects_bad_n(pa, n):
    with pytest.raises(ValueError):
        draw_population(n, pa, rng_for(1, 0, "population"))


# --- the categorical draw ---------------------------------------------------


def test_draw_category_matches_probabilities():
    p = np.array([0.05, 0.30, 0.40, 0.25])
    idx = draw_category(np.random.default_rng(0), np.tile(p, (N, 1)))
    counts = np.bincount(idx, minlength=4)
    for j in range(4):
        assert_share(counts[j], N, p[j], f"category {j}")


def test_draw_category_never_picks_zero_probability():
    p = np.array([0.0, 0.5, 0.0, 0.5])
    idx = draw_category(np.random.default_rng(0), np.tile(p, (N, 1)))
    assert set(np.unique(idx)) == {1, 3}


def test_draw_category_example_from_the_thread():
    # running totals 0.05, 0.35, 0.75, 1.00; u = 0.62 beats two of them -> index 2 (matric)
    class FixedU:
        def random(self, n):
            return np.full(n, 0.62)

    assert draw_category(FixedU(), np.array([[0.05, 0.30, 0.40, 0.25]]))[0] == 2


# --- the drawn population ---------------------------------------------------


def test_dtypes_size_and_values(people):
    assert len(people) == N
    for name, dtype in PEOPLE_DTYPES.items():
        assert getattr(people, name).dtype == dtype
    people.validate_values(0.0)
    assert people.alive.all()
    assert (people.policy_id == -1).all()


def test_ages_stay_inside_their_group(pa, people):
    age = people.age(0.0)
    assert age.min() >= 18 and age.max() < 110


def test_valid_when_drawn_later_in_the_game(pa):
    later = draw_population(10_000, pa, rng_for(5, 0, "population"), t=7.25)
    later.validate_values(7.25)


def test_age_sex_cells_match_shares(pa, people):
    age = people.age(0.0)
    for g, (lo, hi) in enumerate(zip(pa.age_sex.lower, pa.age_sex.upper)):
        for s in (0, 1):
            hits = np.sum((age >= lo) & (age < hi) & (people.sex == s))
            assert_share(hits, N, pa.age_sex.share[g, s], f"group {lo}-{hi}, sex {s}")


def test_age_uniform_within_group(pa, people):
    # mean of a uniform on [lo, hi) is the midpoint; sd is width / sqrt(12)
    age = people.age(0.0)
    for lo, hi in list(zip(pa.age_sex.lower, pa.age_sex.upper))[:-1]:  # the open top group is not uniform
        a = age[(age >= lo) & (age < hi)]
        se = (hi - lo) / np.sqrt(12) / np.sqrt(a.size)
        assert abs(a.mean() - (lo + hi) / 2) < Z * se


def test_top_group_follows_survival_not_a_flat_spread(pa, people):
    age = people.age(0.0)
    top = age[age >= 80]
    assert 84 < top.mean() < 88  # a flat 80-110 spread would average 95
    assert (age >= 100).sum() < (age >= 80).sum() * 0.02  # very few centenarians
    w = pa.old_age_weights[0]
    assert abs(((top >= 80) & (top < 81)).mean() - w[0] / w.sum()) < 0.02  # first year matches its weight


def test_trait_age_band_edges():
    ages = np.array([18.0, 24.999, 25.0, 74.9, 75.0, 99.9], dtype=np.float32)
    assert trait_age_band(ages).tolist() == [0, 0, 1, 5, 6, 6]


def _check_categorical(table, conditioning, values, label):
    """table[cell] is a probability row; conditioning[cell] is a boolean mask of people."""
    for cell, mask in conditioning:
        total = int(mask.sum())
        for j, p in enumerate(table[cell]):
            assert_share(int(np.sum(values[mask] == j)), total, p, f"{label} {cell} category {j}")


def _check_yes_no(table, conditioning, values, label):
    for cell, mask in conditioning:
        assert_share(int(values[mask].sum()), int(mask.sum()), table[cell], f"{label} {cell}")


def _cells(*axes):
    """All combinations of (index, mask) pairs, as (tuple of indices, combined mask)."""
    out = [((), None)]
    for axis in axes:
        out = [
            (idx + (i,), m if prev is None else prev & m)
            for idx, prev in out
            for i, m in axis
        ]
    return out


@pytest.fixture(scope="module")
def masks(people):
    band = trait_age_band(people.age(0.0))
    return {
        "band": [(b, band == b) for b in range(N_AGE_BANDS)],
        "sex": [(s, people.sex == s) for s in range(2)],
        "edu": [(e, people.education == e + 1) for e in range(4)],
        "inc": [(i, people.income_band == i + 1) for i in range(5)],
        "bmi": [(b, people.bmi_band == b + 1) for b in range(5)],
    }


def test_education_given_age_and_sex(pa, people, masks):
    cells = _cells(masks["band"], masks["sex"])
    _check_categorical(pa.traits.education, cells, people.education - 1, "education")


def test_income_and_occupation_given_education(pa, people, masks):
    cells = _cells(masks["edu"])
    _check_categorical(pa.traits.income, cells, people.income_band - 1, "income")
    _check_categorical(pa.traits.occupation, cells, people.occupation_class - 1, "occupation")


def test_smoker_given_sex_and_income(pa, people, masks):
    _check_yes_no(pa.traits.smoker, _cells(masks["sex"], masks["inc"]), people.smoker, "smoker")


def test_bmi_given_age_and_sex(pa, people, masks):
    cells = _cells(masks["band"], masks["sex"])
    _check_categorical(pa.traits.bmi, cells, people.bmi_band - 1, "bmi")


def test_conditions_given_age_sex_and_bmi(pa, people, masks):
    cells = _cells(masks["band"], masks["sex"], masks["bmi"])
    for c, name in enumerate(CONDITION_ORDER):
        has_it = (people.conditions & CONDITION_FLAGS[name]) != 0
        _check_yes_no(pa.traits.conditions[c], cells, has_it, name)


def test_condition_bits_match_state_flags():
    # draw_population sets bit c for CONDITION_ORDER[c]; state.py must agree
    assert [CONDITION_FLAGS[name] for name in CONDITION_ORDER] == [1, 2, 4, 8]


def test_hiv_given_age_sex_and_income(pa, people, masks):
    cells = _cells(masks["band"], masks["sex"], masks["inc"])
    _check_yes_no(pa.traits.hiv, cells, people.hiv, "hiv")


def test_dependants_given_age_and_sex(pa, people, masks):
    cells = _cells(masks["band"], masks["sex"])
    _check_categorical(pa.traits.dependants, cells, people.dependants, "dependants")


def test_home_loan_given_age_and_income(pa, people, masks):
    cells = _cells(masks["band"], masks["inc"])
    _check_yes_no(pa.traits.home_loan, cells, people.home_loan, "home loan")


# --- frailty and propensity -------------------------------------------------


def test_frailty_mean_one_and_variance_sigma2(pa, people):
    var = pa.frailty_variance
    z = people.frailty.astype(np.float64)
    assert abs(z.mean() - 1) < Z * np.sqrt(var / N)
    # gamma(k, 1/k): Var of the sample variance is about (2 + 6/k) var^2 / N, with k = 1/var
    assert abs(z.var() - var) < Z * var * np.sqrt((2 + 6 * var) / N)
    assert (z > 0).all()


def test_zero_frailty_variance_gives_everyone_one(pa):
    p = draw_population(1_000, replace(pa, frailty_variance=0.0), rng_for(1, 0, "population"))
    assert (p.frailty == 1).all()
    assert np.isfinite(p.propensity).all()


@pytest.mark.parametrize("kappa", [0.0, 0.15, 0.5, -0.3])
def test_propensity_correlation_is_kappa(pa, kappa):
    p = draw_population(N, replace(pa, propensity_kappa=kappa), rng_for(3, 0, "population"))
    eta = p.propensity.astype(np.float64)
    assert abs(eta.mean()) < Z / np.sqrt(N)
    assert abs(eta.std() - 1) < 0.01
    # standard error of a sample correlation is about (1 - rho^2) / sqrt(N)
    assert abs(np.corrcoef(p.frailty, eta)[0, 1] - kappa) < Z * (1 - kappa**2) / np.sqrt(N) + 0.005


# --- seeds ------------------------------------------------------------------


def _same(a, b):
    return all(np.array_equal(getattr(a, c), getattr(b, c), equal_nan=True) for c in PEOPLE_DTYPES)


def test_same_seed_same_people(pa):
    a = draw_population(5_000, pa, rng_for(7, 0, "population"))
    b = draw_population(5_000, pa, rng_for(7, 0, "population"))
    assert _same(a, b)


def test_different_seed_different_people(pa):
    a = draw_population(5_000, pa, rng_for(7, 0, "population"))
    b = draw_population(5_000, pa, rng_for(8, 0, "population"))
    assert not np.array_equal(a.birth_time, b.birth_time)


def test_changing_frailty_variance_leaves_other_traits_alone(pa):
    # each trait has its own child generator, so this only moves frailty and propensity
    a = draw_population(5_000, pa, rng_for(7, 0, "population"))
    b = draw_population(5_000, replace(pa, frailty_variance=0.25), rng_for(7, 0, "population"))
    for col in PEOPLE_DTYPES:
        if col in ("frailty", "propensity"):
            assert not np.array_equal(getattr(a, col), getattr(b, col))
        else:
            assert np.array_equal(getattr(a, col), getattr(b, col), equal_nan=True), col


def test_zero_people(pa):
    p = draw_population(0, pa, rng_for(1, 0, "population"))
    assert len(p) == 0


# --- speed ------------------------------------------------------------------


def test_500k_lives_draw_in_under_two_seconds(pa):
    start = time.perf_counter()
    draw_population(500_000, pa, rng_for(1, 0, "population"))
    assert time.perf_counter() - start < 2.0


# --- new 18-year-olds --------------------------------------------------------


def test_entrants_per_year_from_the_first_group(pa):
    # the 18-19 group (2/5 of Stats SA's 15-19, both sexes) holds 4.0605% of adults, over 2 ages
    first = (246762 + 242937) / 12_060_082
    assert entrants_per_year(pa, 500_000) == pytest.approx(500_000 * first / 2, rel=1e-4)


@pytest.mark.parametrize("dt", [0.25, 1.0])
def test_entrant_ages_uniform_just_over_18_at_t_plus_dt(pa, dt):
    t = 3.0
    e = new_entrants(t, dt, 500_000, pa, rng_for(5, 1, "population"))
    e.validate_values(t + dt)
    age = e.age(t + dt)
    assert age.min() >= 18 and age.max() < 18 + dt + 1e-5
    assert abs(age.mean() - (18 + dt / 2)) < Z * dt / np.sqrt(12) / np.sqrt(len(e))
    assert e.alive.all() and (e.policy_id == -1).all()


def test_entrants_are_not_adults_yet_at_the_start_of_the_step(pa):
    # at time t they are 18 - dt to 18 years old, so they appear only at t + dt
    e = new_entrants(2.0, 0.25, 500_000, pa, rng_for(5, 1, "population"))
    age_before = e.age(2.0)
    assert age_before.max() <= 18 and age_before.min() >= 17.75 - 1e-5


@pytest.mark.parametrize("dt", [0.25, 1.0])
def test_entrant_counts_are_poisson_around_the_rate(pa, dt):
    mean = entrants_per_year(pa, 500_000) * dt
    counts = np.array([len(new_entrants(0.0, dt, 500_000, pa, rng_for(9, k, "population"))) for k in range(60)])
    # mean of 60 Poisson draws has standard error sqrt(mean / 60)
    assert abs(counts.mean() - mean) < Z * np.sqrt(mean / 60)
    # variance of a Poisson equals its mean; allow wide sampling error
    assert 0.4 * mean < counts.var(ddof=1) < 2.0 * mean
    assert counts.min() != counts.max()  # not a fixed number each turn


def test_entrants_zero_population_gives_none(pa):
    assert len(new_entrants(0.0, 0.25, 0, pa, rng_for(1, 1, "population"))) == 0


def test_entrant_traits_use_the_18_to_24_rows(pa):
    e = new_entrants(0.0, 1.0, 5_000_000, pa, rng_for(11, 1, "population"))
    n = len(e)
    # sex split from the first age group
    assert_share(int(e.sex.sum()), n, pa.age_sex.share[0, 1] / pa.age_sex.share[0].sum(), "female")
    # education | 18-24 band, by sex
    for s in (0, 1):
        m = e.sex == s
        for j in range(4):
            assert_share(int((e.education[m] == j + 1).sum()), int(m.sum()), pa.traits.education[0, s, j], f"edu {s} {j}")
    # smoker | sex, income
    for s in (0, 1):
        for i in range(5):
            m = (e.sex == s) & (e.income_band == i + 1)
            assert_share(int(e.smoker[m].sum()), int(m.sum()), pa.traits.smoker[s, i], f"smoker {s} {i}")


def test_entrants_frailty_and_propensity_like_everyone_else(pa):
    e = new_entrants(0.0, 1.0, 5_000_000, pa, rng_for(12, 1, "population"))
    z = e.frailty.astype(np.float64)
    assert abs(z.mean() - 1) < Z * np.sqrt(pa.frailty_variance / len(e))
    assert abs(np.corrcoef(z, e.propensity)[0, 1] - pa.propensity_kappa) < 0.02


def test_entrants_same_seed_same_people_and_other_steps_differ(pa):
    a = new_entrants(0.0, 0.25, 500_000, pa, rng_for(3, 4, "population"))
    b = new_entrants(0.0, 0.25, 500_000, pa, rng_for(3, 4, "population"))
    c = new_entrants(0.25, 0.25, 500_000, pa, rng_for(3, 5, "population"))
    assert _same(a, b)
    assert not (len(a) == len(c) and np.array_equal(a.frailty, c.frailty))


def test_entrants_append_keeps_existing_people_in_place(pa):
    pop = draw_population(1_000, pa, rng_for(1, 0, "population"))
    before = pop.birth_time.copy()
    e = new_entrants(0.0, 0.25, 500_000, pa, rng_for(1, 1, "population"))
    pop.append(e)
    assert np.array_equal(pop.birth_time[:1_000], before)
    assert len(pop) == 1_000 + len(e)
    pop.validate_values(0.25)


@pytest.mark.parametrize("dt", [0, -0.25, float("nan")])
def test_entrants_reject_bad_dt(pa, dt):
    with pytest.raises(ValueError, match="dt"):
        new_entrants(0.0, dt, 1_000, pa, rng_for(1, 1, "population"))


def test_everyone_stays_at_least_18_even_late_in_the_game(pa):
    # float32 rounding is coarsest at large t; nobody may read as 17.99999
    t = 39.75
    e = new_entrants(t, 0.25, 5_000_000, pa, rng_for(21, 160, "population"))
    assert e.age(t + 0.25).min() >= 18
    old = draw_population(500_000, pa, rng_for(22, 0, "population"), t=t)
    assert old.age(t).min() >= 18
