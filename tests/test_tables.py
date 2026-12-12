"""Tests for engine/deathstrain/tables.py.

Claude-written draft (12 Dec 2026), reviewed by Devon. Logged in docs/AUTHORSHIP.md.
These are the validation, property and identity tests. The AM92 oracle tests
against Formulae and Tables are Devon's, at the bottom of this file.

Tests for kpx, frac_q and e_complete are skipped until those functions exist.
They assume the signatures proposed in the engine thread:
    kpx(table, x, n)                -> array of shape (len(x), n + 1)
    frac_q(q, u, h, method)         -> method is "udd" or "constant_force"
    e_complete(table)               -> array of e̊_x, one per age in the table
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
    assert am92.starting_age == 19
    assert am92.last_age == 120
    assert am92.number_of_ages == 102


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


@pytest.mark.parametrize("bad_age", [18, 121, [40, 200]], ids=["below", "above", "one bad in array"])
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
def test_kpx_refuses_an_open_table(sa8590_light):
    with pytest.raises(ValueError, match="close_table"):
        tables.kpx(sa8590_light, np.array([40]), 10)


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
# frac_q(q, u, h, method)
# ---------------------------------------------------------------------------

METHODS = ["udd", "constant_force"]
Q = np.array([0.0, 0.0005, 0.01, 0.2, 0.8, 1.0])


@needs("frac_q")
@pytest.mark.parametrize("method", METHODS)
def test_frac_q_whole_year_from_start_is_q(method):
    np.testing.assert_allclose(tables.frac_q(Q, 0.0, 1.0, method), Q, atol=1e-15)


@needs("frac_q")
@pytest.mark.parametrize("method", METHODS)
def test_frac_q_zero_step_is_zero(method):
    np.testing.assert_allclose(tables.frac_q(Q[:-1], 0.3, 0.0, method), 0.0, atol=1e-15)


@needs("frac_q")
@pytest.mark.parametrize("method", METHODS)
def test_four_quarters_multiply_back_to_annual_p(method):
    # Survive four quarters in a row; u moves on by 1/4 each time.
    survive = np.ones_like(Q)
    for u in [0.0, 0.25, 0.5, 0.75]:
        survive *= 1 - tables.frac_q(Q, u, 0.25, method)
    np.testing.assert_allclose(survive, 1 - Q, atol=1e-12)


@needs("frac_q")
@pytest.mark.parametrize("method", METHODS)
def test_frac_q_is_a_probability_and_keeps_shape(method):
    q = np.linspace(0, 1, 12).reshape(3, 4)
    out = tables.frac_q(q, 0.5, 0.25, method)
    assert out.shape == (3, 4)
    assert np.all((out >= 0) & (out <= 1))


@needs("frac_q")
def test_constant_force_does_not_depend_on_u():
    a = tables.frac_q(Q, 0.0, 0.25, "constant_force")
    b = tables.frac_q(Q, 0.6, 0.25, "constant_force")
    np.testing.assert_allclose(a, b)


@needs("frac_q")
def test_udd_dies_faster_later_in_the_year():
    # Under UDD the force of mortality rises through the year of age.
    q = np.array([0.1, 0.5])
    early = tables.frac_q(q, 0.0, 0.25, "udd")
    late = tables.frac_q(q, 0.75, 0.25, "udd")
    assert np.all(late > early)


@needs("frac_q")
def test_frac_q_rejects_unknown_method():
    with pytest.raises(ValueError):
        tables.frac_q(Q, 0.0, 0.25, "balducci")


# ---------------------------------------------------------------------------
# e_complete(table)
# ---------------------------------------------------------------------------

@needs("e_complete")
def test_e_complete_one_value_per_age(am92):
    assert tables.e_complete(am92).shape == (am92.number_of_ages,)


@needs("e_complete")
def test_flat_force_gives_one_over_mu():
    mu = 0.05
    q = np.full(400, 1 - np.exp(-mu))
    q[-1] = 1.0  # close the table; survival to age 399 is about e^-20
    e = tables.e_complete(toy(q, start=0))
    assert e[0] == pytest.approx(1 / mu, rel=1e-6)


@needs("e_complete")
def test_zero_mortality_year_counts_as_a_full_year():
    # q = 0 makes q/mu a 0/0; the right answer is a full year lived.
    t = toy([0.0, 0.0, 1.0])
    e = tables.e_complete(t)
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
    e = tables.e_complete(am92)[x - am92.starting_age]
    assert np.all(e <= curtate + 0.5)
    np.testing.assert_allclose(e, curtate + 0.5, atol=0.05)


@needs("e_complete")
def test_e_complete_falls_with_age_on_am92(am92):
    e = tables.e_complete(am92)
    assert np.all(np.diff(e) < 0)


# ---------------------------------------------------------------------------
# AM92 oracle tests against Formulae and Tables: Devon's to write
# ---------------------------------------------------------------------------
# Numbers here must come from your printed F&T (or your own R), never from
# this code or from AI. See the engine thread for what to add.
