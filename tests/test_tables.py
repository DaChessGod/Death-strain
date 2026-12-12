"""Tests for engine/deathstrain/tables.py.

Claude-written draft (12 Dec 2026), reviewed by Devon. Logged in docs/AUTHORSHIP.md.
These are the validation, property and identity tests. The AM92 oracle tests
against Formulae and Tables are Devon's, at the bottom of this file.

Tests for kpx, hqu and e_complete are skipped if those functions are missing.
They assume these signatures:
    kpx(table, x, n)                -> array of shape (len(x), n + 1)
    hqu(table, u, h, method)        -> h_q_u for exact age u, any h >= 0; "udd" or "cfm"
    e_complete(table, method)       -> array of e̊_x, one per age in the table
If you design a different interface, change the calls here to match.
"""

from dataclasses import FrozenInstanceError
from pathlib import Path

import numpy as np
import pytest

from deathstrain import tables
from deathstrain.tables import LifeTable

DATA = Path(__file__).resolve().parent.parent / "data" / "tables"


def load_ultimate(filename, name):
    """Read an `age, q_x` CSV into a LifeTable (stand-in until the loader lands)."""
    raw = np.loadtxt(DATA / filename, delimiter=",", skiprows=1)
    return LifeTable(qx_table=raw[:, 1], ages=raw[:, 0], name=name)


@pytest.fixture(scope="module")
def am92():
    return load_ultimate("am92_ultimate.csv", "AM92")


@pytest.fixture(scope="module")
def sa8590_light():
    return load_ultimate("sa8590_light_ultimate.csv", "SA85-90 light")


def toy(q, start=40, name="toy"):
    """A small table starting at `start` with the given q values."""
    q = np.asarray(q, dtype=float)
    return LifeTable(qx_table=q, ages=np.arange(start, start + q.size), name=name)


def needs(func_name):
    """Skip a test until tables.py defines `func_name`."""
    return pytest.mark.skipif(
        not hasattr(tables, func_name),
        reason=f"tables.{func_name} not written yet",
    )


# ---------------------------------------------------------------------------
# LifeTable: building a valid table
# ---------------------------------------------------------------------------

def test_am92_loads_with_expected_age_range(am92):
    # Ages 17-18 were added from Formulae and Tables on 12 Dec 2026 (the SOA copy starts at 19).
    assert am92.starting_age == 17
    assert am92.last_age == 120
    assert am92.number_of_ages == 104


def test_closed_table_is_left_as_published(am92):
    assert am92.is_closed  # AM92 ends with q_120 = 1, so no age is added
    assert am92.last_age == 120


def test_open_table_is_kept_as_published(sa8590_light):
    # Decision (12 Dec 2026): open tables are not closed silently; close_table() does it.
    raw = np.loadtxt(DATA / "sa8590_light_ultimate.csv", delimiter=",", skiprows=1)
    assert not sa8590_light.is_closed
    assert sa8590_light.last_age == raw[-1, 0]
    np.testing.assert_array_equal(sa8590_light.qx_table, raw[:, 1])


def test_unsorted_input_is_sorted_and_each_q_keeps_its_age():
    t = LifeTable(qx_table=[1.0, 0.1, 0.2], ages=[42, 40, 41], name="shuffled")
    np.testing.assert_array_equal(t.ages, [40, 41, 42])
    np.testing.assert_array_equal(t.qx_table, [0.1, 0.2, 1.0])


def test_whole_number_float_ages_are_accepted_and_stored_as_int():
    t = LifeTable(qx_table=[0.1, 0.2], ages=[40.0, 41.0], name="floats")
    assert np.issubdtype(t.ages.dtype, np.integer)


def test_q_of_0_and_1_are_allowed():
    t = toy([0.0, 0.5, 1.0])
    assert t.is_closed


def test_callers_arrays_are_not_changed_or_locked():
    ages = np.array([41, 40])
    q = np.array([0.2, 0.1])
    LifeTable(qx_table=q, ages=ages, name="caller")
    np.testing.assert_array_equal(ages, [41, 40])  # not sorted in place
    q[0] = 0.9                                     # still writable for the caller
    assert q[0] == 0.9


# ---------------------------------------------------------------------------
# LifeTable: rejections (one test per `raise`)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param(dict(qx_table=[0.1], ages=[40], name=""), id="empty name"),
        pytest.param(dict(qx_table=[0.1], ages=[40], name="   "), id="blank name"),
        pytest.param(dict(qx_table=[0.1], ages=[40], name=None), id="name not a string"),
        pytest.param(dict(qx_table=[0.1], ages=None, name="t"), id="ages missing"),
        pytest.param(dict(qx_table=None, ages=[40], name="t"), id="q missing"),
        pytest.param(dict(qx_table=[[0.1, 0.2]], ages=[[40, 41]], name="t"), id="2-D arrays"),
        pytest.param(dict(qx_table=[], ages=[], name="t"), id="no ages"),
        pytest.param(dict(qx_table=[0.1, 0.2], ages=[40], name="t"), id="sizes differ"),
        pytest.param(dict(qx_table=[0.1, 0.2], ages=[40, 40.5], name="t"), id="fractional age"),
        pytest.param(dict(qx_table=[0.1, 0.2], ages=["40", "41"], name="t"), id="ages as text"),
        pytest.param(dict(qx_table=[0.1, 0.2], ages=[40, 42], name="t"), id="gap in ages"),
        pytest.param(dict(qx_table=[0.1, 0.2, 0.3], ages=[40, 41, 41], name="t"), id="repeated age"),
        pytest.param(dict(qx_table=[0.1, np.nan], ages=[40, 41], name="t"), id="q is NaN"),
        pytest.param(dict(qx_table=[0.1, -0.01], ages=[40, 41], name="t"), id="q below 0"),
        pytest.param(dict(qx_table=[0.1, 1.01], ages=[40, 41], name="t"), id="q above 1"),
        pytest.param(dict(qx_table=[0.1, 1.0, 0.5], ages=[40, 41, 42], name="t"), id="q = 1 before the last age"),
        pytest.param(dict(qx_table=[1.0, 0.1, 1.0], ages=[42, 40, 41], name="t"), id="q = 1 before the last age, unsorted"),
    ],
)
def test_invalid_tables_are_rejected(kwargs):
    with pytest.raises(ValueError):
        LifeTable(**kwargs)


def test_gap_error_message_names_the_jump():
    with pytest.raises(ValueError, match="40 followed by 42"):
        LifeTable(qx_table=[0.1, 0.2], ages=[40, 42], name="t")


def test_fields_cannot_be_reassigned():
    t = toy([0.1, 1.0])
    with pytest.raises(FrozenInstanceError):
        t.qx_table = np.array([0.5, 1.0])


def test_arrays_cannot_be_changed_in_place():
    t = toy([0.1, 1.0])
    with pytest.raises(ValueError):
        t.qx_table[0] = 0.5
    with pytest.raises(ValueError):
        t.ages[0] = 30


# ---------------------------------------------------------------------------
# LifeTable.qx
# ---------------------------------------------------------------------------

def test_qx_single_age_matches_the_csv_row(am92):
    raw = np.loadtxt(DATA / "am92_ultimate.csv", delimiter=",", skiprows=1)
    row = raw[raw[:, 0] == 40][0]
    assert am92.qx(40) == row[1]


def test_qx_array_keeps_shape_and_order(am92):
    ages = np.array([[60, 40], [19, 120]])
    out = am92.qx(ages)
    assert out.shape == (2, 2)
    assert out[0, 0] == am92.qx(60) and out[1, 1] == 1.0


def test_qx_accepts_whole_number_floats(am92):
    assert am92.qx(40.0) == am92.qx(40)


@pytest.mark.parametrize("bad_age", [16, 121, [40, 200]], ids=["below", "above", "one bad in array"])
def test_qx_rejects_ages_outside_the_table(am92, bad_age):
    with pytest.raises(ValueError):
        am92.qx(bad_age)


def test_qx_rejects_fractional_age(am92):
    with pytest.raises(ValueError):
        am92.qx(40.25)


# ---------------------------------------------------------------------------
# kpx(table, x, n)
# ---------------------------------------------------------------------------

@needs("kpx")
def test_kpx_shape_and_first_column(am92):
    x = np.array([20, 40, 60])
    out = tables.kpx(am92, x, 10)
    assert out.shape == (3, 11)
    np.testing.assert_array_equal(out[:, 0], 1.0)


@needs("kpx")
def test_kpx_one_year_is_one_minus_q(am92):
    x = np.arange(19, 100)
    np.testing.assert_allclose(tables.kpx(am92, x, 1)[:, 1], 1 - am92.qx(x))


@needs("kpx")
def test_kpx_is_a_probability_and_never_increases(am92):
    out = tables.kpx(am92, np.arange(19, 90), 30)
    assert np.all((out >= 0) & (out <= 1))
    assert np.all(np.diff(out, axis=1) <= 0)


@needs("kpx")
def test_kpx_all_ages_at_once_equals_one_age_at_a_time(am92):
    x = np.array([25, 37, 52, 68])
    n = 20
    together = tables.kpx(am92, x, n)
    for row, age in enumerate(x):  # a loop is fine in a test, never in the engine
        p, expected = 1.0, [1.0]
        for k in range(n):
            p *= 1 - am92.qx(age + k)
            expected.append(p)
        np.testing.assert_allclose(together[row], expected, rtol=1e-12)


@needs("kpx")
def test_kpx_with_zero_mortality_is_all_ones():
    t = toy([0.0] * 30 + [1.0])
    np.testing.assert_array_equal(tables.kpx(t, np.array([40, 45]), 10), 1.0)


@needs("kpx")
def test_kpx_past_the_end_of_a_closed_table_is_zero():
    # Design choice (yours to confirm): survival past a closed table's last age is 0.
    t = toy([0.1, 0.2, 1.0])  # ages 40, 41, 42
    out = tables.kpx(t, np.array([41]), 5)
    np.testing.assert_allclose(out[0, :3], [1.0, 0.8, 0.0])
    np.testing.assert_array_equal(out[0, 3:], 0.0)


@needs("kpx")
def test_kpx_open_table_works_up_to_its_last_age_plus_one(sa8590_light):
    # Decision (12 Dec 2026): same rule as hqu. Open tables can be used while
    # x + k stays at or below last age + 1.
    last = sa8590_light.last_age
    out = tables.kpx(sa8590_light, np.array([40, last - 4]), 5)
    assert out.shape == (2, 6)
    assert out[1, 5] == pytest.approx(np.prod(1 - sa8590_light.qx(np.arange(last - 4, last + 1))))


@needs("kpx")
def test_kpx_open_table_refuses_past_its_end(sa8590_light):
    with pytest.raises(ValueError, match="close_table"):
        tables.kpx(sa8590_light, np.array([40, sa8590_light.last_age - 3]), 5)


@needs("kpx")
def test_kpx_works_on_a_closed_open_table(sa8590_light, am92):
    closed, _ = tables.close_table(sa8590_light, am92)
    x = np.arange(sa8590_light.starting_age, sa8590_light.last_age + 1)
    np.testing.assert_allclose(tables.kpx(closed, x, 1)[:, 1], 1 - sa8590_light.qx(x))


# ---------------------------------------------------------------------------
# close_table(table, reference, fit_years)
# ---------------------------------------------------------------------------

def test_truncated_am92_closed_on_am92_gives_am92_back(am92):
    cut = LifeTable(qx_table=am92.qx_table[am92.ages <= 100],
                    ages=am92.ages[am92.ages <= 100], name="AM92 to 100")
    closed, fit = tables.close_table(cut, am92)
    assert fit.alpha == pytest.approx(0, abs=1e-9)
    assert fit.beta == pytest.approx(1, abs=1e-9)
    np.testing.assert_array_equal(closed.ages, am92.ages)
    np.testing.assert_allclose(closed.qx_table, am92.qx_table, rtol=1e-9)


def test_close_table_recovers_known_alpha_and_beta(am92):
    # Build a table that follows the model exactly, then check the fit finds it.
    ages = np.arange(60, 101)
    lq = np.log(am92.qx(ages) / (1 - am92.qx(ages)))
    q = 1 / (1 + np.exp(-(-0.3 + 0.9 * lq)))
    _, fit = tables.close_table(LifeTable(q, ages, "synthetic"), am92)
    assert fit.alpha == pytest.approx(-0.3, abs=1e-9)
    assert fit.beta == pytest.approx(0.9, abs=1e-9)


def test_close_table_keeps_data_and_closes_sa8590(sa8590_light, am92):
    closed, fit = tables.close_table(sa8590_light, am92)
    assert closed.is_closed
    assert closed.last_age == am92.last_age
    assert fit.last_data_age == sa8590_light.last_age
    data = closed.ages <= sa8590_light.last_age
    np.testing.assert_array_equal(closed.qx_table[data], sa8590_light.qx_table)
    # From the last data age on, q never falls
    tail = closed.ages >= sa8590_light.last_age
    assert np.all(np.diff(closed.qx_table[tail]) >= 0)


def test_close_table_passes_through_the_last_data_point(sa8590_light, am92):
    closed, fit = tables.close_table(sa8590_light, am92)
    last = sa8590_light.last_age
    lq_ref = np.log(am92.qx(last) / (1 - am92.qx(last)))
    on_curve = 1 / (1 + np.exp(-(fit.alpha + fit.beta * lq_ref)))
    assert on_curve == pytest.approx(sa8590_light.qx(last), rel=1e-12)


def test_close_table_does_not_drop_after_a_bend_at_the_end(am92):
    # Last 3 ages jump to 1.5x AM92: an unanchored least-squares line would sit
    # below them and make q fall at the first extrapolated age.
    ages = np.arange(60, 101)
    q = am92.qx(ages) * np.where(ages >= 98, 1.5, 1.0)
    bent = LifeTable(qx_table=q, ages=ages, name="bent")
    closed, fit = tables.close_table(bent, am92)
    tail = closed.ages >= 100
    assert np.all(np.diff(closed.qx_table[tail]) >= 0)
    assert fit.alpha != pytest.approx(fit.alpha_fitted)  # the anchor moved the line


def test_closed_table_is_returned_unchanged(am92):
    closed, fit = tables.close_table(am92, am92)
    assert closed is am92 and fit is None


@pytest.mark.parametrize(
    "make_reference, why",
    [
        (lambda am92, sa: sa, "open reference"),
        (lambda am92, sa: LifeTable(am92.qx_table[am92.ages <= 104].copy(),
                                    am92.ages[am92.ages <= 104], "short"), "reference too short"),
    ],
    ids=["open reference", "reference ends too early"],
)
def test_close_table_rejects_bad_reference(am92, sa8590_light, make_reference, why):
    with pytest.raises(ValueError):
        tables.close_table(sa8590_light, make_reference(am92, sa8590_light))


def test_close_table_needs_three_usable_ages(am92):
    t = LifeTable(qx_table=[0.0, 0.0, 0.5], ages=[98, 99, 100], name="tiny")
    with pytest.raises(ValueError, match="at least 3"):
        tables.close_table(t, am92)


# ---------------------------------------------------------------------------
# hqu(table, u, h, method): h_q_u, split at each birthday crossed
# ---------------------------------------------------------------------------

METHODS = ["udd", "cfm"]
Q = np.array([0.0, 0.0005, 0.01, 0.2, 0.8, 1.0])


@pytest.fixture
def qtab():
    """Toy table with the Q values above at ages 40 to 45 (closed: q_45 = 1)."""
    return toy(Q)


def within_year(q, t, h, method):
    """The textbook one-year formulas, for checking hqu piece by piece."""
    return h * q / (1 - t * q) if method == "udd" else 1 - (1 - q) ** h


# --- Within one year of age ---

@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_whole_year_from_start_is_q(qtab, method):
    np.testing.assert_allclose(tables.hqu(qtab, qtab.ages + 0.0, 1.0, method), Q, atol=1e-15)


@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_zero_step_is_zero(qtab, method):
    np.testing.assert_allclose(tables.hqu(qtab, qtab.ages[:-1] + 0.3, 0.0, method), 0.0, atol=1e-15)


@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_four_quarters_multiply_back_to_annual_p(qtab, method):
    # Survive four quarters in a row; t moves on by 1/4 each time.
    survive = np.ones_like(Q)
    for t in [0.0, 0.25, 0.5, 0.75]:
        survive *= 1 - tables.hqu(qtab, qtab.ages + t, 0.25, method)
    np.testing.assert_allclose(survive, 1 - Q, atol=1e-12)


@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_is_a_probability_and_keeps_shape(method):
    t = toy(np.linspace(0, 1, 12))  # ages 40 to 51
    out = tables.hqu(t, t.ages.reshape(3, 4) + 0.5, 0.25, method)
    assert out.shape == (3, 4)
    assert np.all((out >= 0) & (out <= 1))


@needs("hqu")
def test_hqu_known_values():
    t = toy([0.2, 1.0])  # q_40 = 0.2
    # UDD: h q / (1 - t q) = 0.25 * 0.2 / (1 - 0.5 * 0.2)
    assert tables.hqu(t, 40.5, 0.25, "udd") == pytest.approx(0.05 / 0.9)
    # CFM: 1 - (1 - q)^h = 1 - 0.8^0.25
    assert tables.hqu(t, 40.5, 0.25, "cfm") == pytest.approx(1 - 0.8 ** 0.25)


@needs("hqu")
def test_hqu_one_number_in_gives_a_float(qtab):
    assert isinstance(tables.hqu(qtab, 41.5, 0.25, "udd"), float)


@needs("hqu")
def test_constant_force_does_not_depend_on_t(qtab):
    a = tables.hqu(qtab, qtab.ages[:-1] + 0.0, 0.25, "cfm")
    b = tables.hqu(qtab, qtab.ages[:-1] + 0.6, 0.25, "cfm")
    np.testing.assert_allclose(a, b)


@needs("hqu")
def test_udd_dies_faster_later_in_the_year():
    # Under UDD the force of mortality rises through the year of age.
    t = toy([0.1, 0.5, 1.0])
    early = tables.hqu(t, np.array([40.0, 41.0]), 0.25, "udd")
    late = tables.hqu(t, np.array([40.75, 41.75]), 0.25, "udd")
    assert np.all(late > early)


@needs("hqu")
def test_hqu_method_is_case_insensitive(qtab):
    assert tables.hqu(qtab, 41.5, 0.25, "UDD") == tables.hqu(qtab, 41.5, 0.25, "udd")


@needs("hqu")
def test_hqu_h_can_be_an_array_per_life(qtab):
    out = tables.hqu(qtab, np.array([41.0, 42.5]), np.array([1.0, 0.5]), "udd")
    np.testing.assert_allclose(out, [Q[1], 0.5 * Q[2] / (1 - 0.5 * Q[2])])


# --- Crossing birthdays (decision, 12 Dec 2026: any h >= 0, split at each birthday) ---

@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_crossing_one_birthday_is_the_two_pieces_multiplied(qtab, method):
    # From 41.75 for half a year: a quarter at age 41, then a quarter at age 42.
    p_first = 1 - within_year(Q[1], 0.75, 0.25, method)
    p_second = 1 - within_year(Q[2], 0.0, 0.25, method)
    assert tables.hqu(qtab, 41.75, 0.5, method) == pytest.approx(1 - p_first * p_second)


@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_over_several_years_is_the_pieces_multiplied(qtab, method):
    # From 40.5 for 2.75 years: half of 40, all of 41 and 42, then a quarter of 43.
    p = ((1 - within_year(Q[0], 0.5, 0.5, method)) * (1 - Q[1]) * (1 - Q[2])
         * (1 - within_year(Q[3], 0.0, 0.25, method)))
    assert tables.hqu(qtab, 40.5, 2.75, method) == pytest.approx(1 - p)


@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_whole_years_from_a_birthday_match_kpx(am92, method):
    x = np.arange(19, 100)
    for k in [1, 5, 20]:
        np.testing.assert_allclose(
            tables.hqu(am92, x.astype(float), float(k), method),
            1 - tables.kpx(am92, x, k)[:, k], rtol=1e-12, atol=1e-15,
        )


@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_survival_splits_at_any_point(am92, method):
    # Surviving 40.3 -> 47.1 equals surviving 40.3 -> 43.8, then 43.8 -> 47.1.
    whole = 1 - tables.hqu(am92, 40.3, 6.8, method)
    split = (1 - tables.hqu(am92, 40.3, 3.5, method)) * (1 - tables.hqu(am92, 43.8, 3.3, method))
    assert whole == pytest.approx(split, rel=1e-12)


@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_past_the_end_of_a_closed_table_is_certain_death(qtab, method):
    assert tables.hqu(qtab, 43.5, 5.0, method) == 1.0


@needs("hqu")
def test_hqu_cfm_partway_through_the_last_year_is_certain_death(qtab):
    # Decision (12 Dec 2026): q = 1 at the last age is an infinite force under CFM.
    assert tables.hqu(qtab, 45.25, 0.1, "cfm") == 1.0
    assert tables.hqu(qtab, 45.25, 0.0, "cfm") == 1.0


@needs("hqu")
def test_hqu_udd_in_the_last_year_dies_by_the_end_of_it(qtab):
    # Under UDD, l falls in a straight line to 0 at age 46.
    assert tables.hqu(qtab, 45.25, 0.25, "udd") == pytest.approx(0.25 / 0.75)
    assert tables.hqu(qtab, 45.25, 0.75, "udd") == 1.0


@needs("hqu")
@pytest.mark.parametrize("method", METHODS)
def test_hqu_open_table_works_up_to_its_last_age_plus_one(sa8590_light, method):
    last = sa8590_light.last_age
    q_last = sa8590_light.qx(last)
    assert tables.hqu(sa8590_light, float(last), 1.0, method) == pytest.approx(q_last)
    tables.hqu(sa8590_light, 40.25, 10.0, method)  # well inside: fine


@needs("hqu")
def test_hqu_open_table_refuses_past_its_end(sa8590_light):
    with pytest.raises(ValueError, match="close_table"):
        # From last age + 0.5 for a year ends at last age + 1.5, past the data
        tables.hqu(sa8590_light, sa8590_light.last_age + 0.5, 1.0, "udd")


@needs("hqu")
@pytest.mark.parametrize(
    "u, h, method",
    [
        (41.0, 0.25, "balducci"),
        (41.0, 0.25, None),
        (41.0, -0.1, "udd"),
        (41.0, np.nan, "udd"),
        (41.0, np.inf, "udd"),
        (np.array([41.0, 42.5]), np.array([0.5, -1.0]), "cfm"),  # second life's h is bad
        (39.5, 0.25, "udd"),              # below the table
        (46.0, 0.25, "udd"),              # past the last age's year
        (np.nan, 0.25, "udd"),
    ],
    ids=["unknown method", "method not text", "h below 0", "h is NaN", "h is infinite",
         "one life's h below 0", "age below table", "age above table", "age is NaN"],
)
def test_hqu_rejects_bad_input(qtab, u, h, method):
    with pytest.raises(ValueError):
        tables.hqu(qtab, u, h, method)


# ---------------------------------------------------------------------------
# e_complete(table, method)
# ---------------------------------------------------------------------------

@needs("e_complete")
def test_e_complete_one_value_per_age(am92):
    assert tables.e_complete(am92, "cfm").shape == (am92.number_of_ages,)


@needs("e_complete")
def test_flat_force_gives_one_over_mu():
    mu = 0.05
    q = np.full(400, 1 - np.exp(-mu))
    q[-1] = 1.0  # close the table; survival to age 399 is about e^-20
    e = tables.e_complete(toy(q, start=0), "cfm")
    assert e[0] == pytest.approx(1 / mu, rel=1e-6)


@needs("e_complete")
def test_zero_mortality_year_counts_as_a_full_year():
    # q = 0 makes q/mu a 0/0; the right answer is a full year lived.
    t = toy([0.0, 0.0, 1.0])
    e = tables.e_complete(t, "cfm")
    assert np.all(np.isfinite(e))
    assert e[0] == pytest.approx(e[1] + 1.0)


@needs("e_complete")
@needs("kpx")
def test_e_complete_is_close_to_curtate_plus_a_half(am92):
    # Under UDD, e̊_x = e_x + 1/2 exactly. Under constant force the time lived in a
    # year of death is q/mu = 1 - q/2 - q^2/12 - ..., a little under UDD's 1 - q/2,
    # so e̊_x sits just below e_x + 1/2 (about 0.01 at 40, 0.04 at the oldest ages).
    x = np.arange(19, 101)
    n = am92.last_age - 19 + 1
    curtate = tables.kpx(am92, x, n)[:, 1:].sum(axis=1)
    e = tables.e_complete(am92, "cfm")[x - am92.starting_age]
    assert np.all(e <= curtate + 0.5)
    np.testing.assert_allclose(e, curtate + 0.5, atol=0.05)


@needs("e_complete")
def test_e_complete_falls_with_age_on_am92(am92):
    e = tables.e_complete(am92, "cfm")
    assert np.all(np.diff(e) < 0)


@needs("e_complete")
@needs("kpx")
def test_e_complete_udd_is_exactly_curtate_plus_a_half(am92):
    x = np.arange(am92.starting_age, am92.last_age + 1)
    curtate = tables.kpx(am92, x, am92.last_age - am92.starting_age + 1)[:, 1:].sum(axis=1)
    np.testing.assert_allclose(tables.e_complete(am92, "udd"), curtate + 0.5, rtol=1e-12)


@needs("e_complete")
@pytest.mark.parametrize("method", ["udd", "cfm"])
def test_e_complete_last_age(method):
    # Last age has q = 1: UDD lives half the year on average, CFM none of it.
    e = tables.e_complete(toy([0.1, 0.2, 1.0]), method)
    assert e[-1] == {"udd": 0.5, "cfm": 0.0}[method]


@needs("e_complete")
def test_e_complete_small_example_by_hand():
    # Ages 40-42, q = 0.1, 0.2, 1.0, UDD:
    # e̊_42 = 0.5; e̊_41 = 0.9 + 0.8 * 0.5 = 1.3; e̊_40 = 0.95 + 0.9 * 1.3 = 2.12
    e = tables.e_complete(toy([0.1, 0.2, 1.0]), "udd")
    np.testing.assert_allclose(e, [2.12, 1.3, 0.5])


@needs("e_complete")
def test_e_complete_matches_wpp_published_e0():
    # WPP publishes e_x alongside q_x; our UDD value should land very close
    # (they treat 100+ as one open group, so allow a small gap).
    raw = np.loadtxt(DATA / "wpp2024_za_male.csv", delimiter=",", skiprows=1)
    wpp = LifeTable(qx_table=raw[:, 1], ages=raw[:, 0], name="WPP ZA male")
    assert tables.e_complete(wpp, "udd")[0] == pytest.approx(raw[0, 4], abs=0.05)


@needs("e_complete")
def test_e_complete_refuses_an_open_table(sa8590_light):
    with pytest.raises(ValueError, match="close_table"):
        tables.e_complete(sa8590_light, "udd")


@needs("e_complete")
def test_e_complete_rejects_unknown_method(am92):
    with pytest.raises(ValueError):
        tables.e_complete(am92, "balducci")


# ---------------------------------------------------------------------------
# AM92 oracle tests against Formulae and Tables
# ---------------------------------------------------------------------------
# Test scaffolding is Claude-written; the NUMBERS are Devon's, typed from his
# printed F&T (AM92 ultimate pages). They must never come from this code or AI.
# Fill in each None exactly as printed. A test skips while its numbers are None.

# l_x column, AM92 ultimate
FT_AM92_L = {
    20: 9982.2006,
    40: 9856.2863,
    60: 9287.2164,
    80: 5266.4604,
    100: 95.8476,
}

# e_x column (CURTATE expectation of life, whole years only), AM92 ultimate
FT_AM92_E_CURTATE = {
    40: 39.064,
    60: 20.670,
    80: 7.261,
}
FT_E_DECIMALS = 3      # how many decimal places F&T prints for e_x

def _ft(values, *ages):
    missing = [a for a in ages if values.get(a) is None]
    if missing:
        pytest.skip(f"F&T value(s) for age(s) {missing} not typed in yet")
    return [values[a] for a in ages]


@pytest.mark.parametrize("x, y", [(20, 40), (40, 60), (60, 80), (80, 100), (40, 80)])
def test_ft_kpx_matches_l_ratio(am92, x, y):
    l_x, l_y = _ft(FT_AM92_L, x, y)
    # l_x is printed to about 8 significant figures, so the ratio is good to ~1e-7
    assert tables.kpx(am92, x, y - x)[-1] == pytest.approx(l_y / l_x, rel=1e-6)


@pytest.mark.parametrize("y", sorted(FT_AM92_L))
def test_ft_l_from_radix_at_17(am92, y):
    # F&T's radix is l_17 = 10,000. q_17 and q_18 were typed from F&T (the SOA copy
    # starts at 19), so this checks those two values as well as kpx.
    (l_y,) = _ft(FT_AM92_L, y)
    assert 10_000 * tables.kpx(am92, 17, y - 17)[-1] == pytest.approx(l_y, abs=5e-4)


@pytest.mark.parametrize("x", sorted(FT_AM92_E_CURTATE))
def test_ft_curtate_e_from_kpx(am92, x):
    # e_x = sum over k >= 1 of kpx: checks kpx against the book, independently of e_complete
    (printed,) = _ft(FT_AM92_E_CURTATE, x)
    e = tables.kpx(am92, x, am92.last_age + 1 - x)[1:].sum()
    assert e == pytest.approx(printed, abs=0.5 * 10 ** -FT_E_DECIMALS)


@pytest.mark.parametrize("x", sorted(FT_AM92_E_CURTATE))
def test_ft_e_complete_udd_is_curtate_plus_half(am92, x):
    # Under UDD, e̊_x = e_x + 1/2 exactly, so e_complete can be checked against the book too
    (printed,) = _ft(FT_AM92_E_CURTATE, x)
    e = tables.e_complete(am92, "udd")[x - am92.starting_age]
    assert e - 0.5 == pytest.approx(printed, abs=0.5 * 10 ** -FT_E_DECIMALS)
