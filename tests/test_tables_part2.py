"""Tests for tables.py part 2: select tables, A¹, ä, ²A, net premium, multiplier,
uploads, ä⁽⁴⁾ and ratio borrowing.

Claude-written draft (13 Dec 2026), to be reviewed by Devon; logged in docs/AUTHORSHIP.md.
Oracle numbers (from Formulae and Tables) live in FT_* dicts below. The two entered so far
are the ones recorded in data/README.md and the handoff; Devon should check them against
his printed F&T and add A and ä at more ages (a test skips while its value is None).
"""

import numpy as np
import pytest

from deathstrain import tables as T
from deathstrain.tables import LifeTable, SelectTable
from loaders.mortality import load_select_table, load_ultimate_table

I4 = 0.04


@pytest.fixture(scope="module")
def am92_sel():
    return load_select_table("am92", "AM92 select")


@pytest.fixture(scope="module")
def am92():
    return load_ultimate_table("am92", "AM92")


@pytest.fixture(scope="module")
def af92():
    return load_ultimate_table("af92", "AF92")


@pytest.fixture(scope="module")
def sa_light():
    return load_select_table("sa8590_light", "SA85-90 light")


def toy_select():
    """Entry ages 40-42, select period 2, ultimate 40-45 closed."""
    ult = LifeTable(np.array([.01, .02, .03, .04, .05, 1.0]), np.arange(40, 46), "ult")
    sel = np.array([[.005, .015], [.010, .025], [.020, .035]])
    return SelectTable(sel, np.array([40, 41, 42]), ult, "toy select")


# ---------------------------------------------------------------------------
# F&T oracle values (AM92, 4%). Devon to confirm against the printed book.
# ---------------------------------------------------------------------------
FT_ADUE_SELECT_WHOLE = {40: 20.009}      # ä_[40] (data/README.md note 1)
FT_ADUE_ULT_WHOLE = {40: 20.005}         # ä_40 ultimate (handoff 3.1)
FT_A_SELECT_WHOLE = {}                   # A_[x]: fill from F&T, e.g. {40: ...}


def _ft(values, x):
    if values.get(x) is None:
        pytest.skip(f"F&T value for age {x} not typed in yet")
    return values[x]


def test_ft_adue_select_whole_life(am92_sel):
    x = 40
    assert T.annuity_due(am92_sel, x, 200, I4) == pytest.approx(_ft(FT_ADUE_SELECT_WHOLE, x), abs=5e-4)


def test_ft_adue_ultimate_whole_life(am92):
    x = 40
    assert T.annuity_due(am92, x, 200, I4) == pytest.approx(_ft(FT_ADUE_ULT_WHOLE, x), abs=5e-4)


@pytest.mark.parametrize("x", sorted(FT_A_SELECT_WHOLE) or [40])
def test_ft_assurance_select_whole_life(am92_sel, x):
    assert T.assurance(am92_sel, x, 200, I4) == pytest.approx(_ft(FT_A_SELECT_WHOLE, x), abs=5e-5)


# ---------------------------------------------------------------------------
# SelectTable and q_path
# ---------------------------------------------------------------------------

def test_q_path_uses_select_then_ultimate():
    s = toy_select()
    # entry age 41: q_[41], q_[41]+1, then ultimate q_43, q_44
    assert T.q_path(s, 41, 4).tolist() == [.010, .025, .04, .05]


def test_q_path_all_ages_at_once_matches_one_at_a_time(am92_sel):
    ages = np.arange(20, 70)
    both = T.q_path(am92_sel, ages, 15)
    one = np.array([T.q_path(am92_sel, int(x), 15) for x in ages])
    assert np.array_equal(both, one)


def test_q_path_short_term_inside_select_period():
    assert T.q_path(toy_select(), 40, 1).tolist() == [.005]


def test_q_path_closed_table_is_certain_death_past_the_end():
    # entry 42: ultimate runs 45 (q=1), then beyond the table
    assert T.q_path(toy_select(), 42, 6).tolist()[-3:] == [1.0, 1.0, 1.0]


def test_q_path_open_table_refuses_past_its_end(sa_light):
    with pytest.raises(ValueError, match="open"):
        T.q_path(sa_light, 80, 30)


def test_q_path_rejects_bad_input(am92_sel):
    for bad_age in (16, 90, 40.5):
        with pytest.raises(ValueError):
            T.q_path(am92_sel, bad_age, 5)
    for bad_n in (0, -1, 2.5, True):
        with pytest.raises(ValueError):
            T.q_path(am92_sel, 40, bad_n)


@pytest.mark.parametrize("make", [
    lambda u: dict(select_q=np.array([[.1, .2]]), entry_ages=np.array([40, 41]), ultimate=u, name="x"),
    lambda u: dict(select_q=np.array([[.1], [.2]]), entry_ages=np.array([40, 42]), ultimate=u, name="x"),
    lambda u: dict(select_q=np.array([[.1], [1.5]]), entry_ages=np.array([40, 41]), ultimate=u, name="x"),
    lambda u: dict(select_q=np.array([[.1], [np.nan]]), entry_ages=np.array([40, 41]), ultimate=u, name="x"),
    lambda u: dict(select_q=np.array([[.1]]), entry_ages=np.array([30]), ultimate=u, name="x"),
    lambda u: dict(select_q=np.array([[.1]]), entry_ages=np.array([40]), ultimate=u, name=" "),
    lambda u: dict(select_q=np.array([[.1]]), entry_ages=np.array([40]), ultimate=None, name="x"),
])
def test_select_table_rejects_bad_input(make):
    u = LifeTable(np.array([.1, 1.0]), np.array([40, 41]), "u")
    with pytest.raises(ValueError):
        SelectTable(**make(u))


# ---------------------------------------------------------------------------
# A¹, ä, ²A
# ---------------------------------------------------------------------------

def brute(basis_q, i):
    """Definitions with plain loops: (A1, adue, A2) from one life's q path."""
    v, kp, A, a, A2 = 1 / (1 + i), 1.0, 0.0, 0.0, 0.0
    for k, q in enumerate(basis_q):
        a += v ** k * kp
        A += v ** (k + 1) * kp * q
        A2 += v ** (2 * (k + 1)) * kp * q
        kp *= 1 - q
    return A, a, A2


def test_a_and_adue_match_the_definitions_by_loop(am92_sel):
    for x in (25, 40, 63):
        q = T.q_path(am92_sel, x, 20)
        A, a, A2 = brute(q, I4)
        assert T.assurance(am92_sel, x, 20, I4) == pytest.approx(A, rel=1e-12)
        assert T.annuity_due(am92_sel, x, 20, I4) == pytest.approx(a, rel=1e-12)
        assert T.assurance_squared(am92_sel, x, 20, I4) == pytest.approx(A2, rel=1e-12)


def test_all_entry_ages_at_once_equals_one_at_a_time(am92_sel):
    ages = np.arange(20, 65)
    for f in (T.assurance, T.annuity_due, T.assurance_squared):
        both = f(am92_sel, ages, 10, I4)
        assert both.shape == ages.shape
        assert np.allclose(both, [f(am92_sel, int(x), 10, I4) for x in ages], rtol=1e-13)


def test_single_age_gives_a_float(am92_sel):
    assert np.ndim(T.assurance(am92_sel, 40, 10, I4)) == 0


@pytest.mark.parametrize("n", [1, 5, 25, 60])
def test_term_identity_A_plus_pure_endowment_is_one_minus_d_adue(am92_sel, n):
    # A¹(x:n) + v^n np_x = 1 - d ä(x:n)   (endowment assurance identity)
    x, d = 35, I4 / (1 + I4)
    npx = np.prod(1 - T.q_path(am92_sel, x, n))
    lhs = T.assurance(am92_sel, x, n, I4) + (1 + I4) ** -n * npx
    assert lhs == pytest.approx(1 - d * T.annuity_due(am92_sel, x, n, I4), rel=1e-12)


def test_n_equals_one():
    s = toy_select()
    v = 1 / 1.04
    assert T.annuity_due(s, 40, 1, .04) == 1.0
    assert T.assurance(s, 40, 1, .04) == pytest.approx(v * .005)


def test_zero_multiplier_means_no_deaths(am92_sel):
    assert T.assurance(am92_sel, 40, 20, I4, mult=0) == 0.0
    # n-year annuity-certain
    v = 1 / (1 + I4)
    assert T.annuity_due(am92_sel, 40, 20, I4, mult=0) == pytest.approx((1 - v ** 20) / (1 - v))


def test_multiplier_caps_q_at_one_and_raises_A(am92_sel):
    assert T.apply_multiplier(0.6, 2) == 1.0
    assert T.apply_multiplier(np.array([.1, .6]), 2).tolist() == [.2, 1.0]
    assert (T.assurance(am92_sel, 40, 20, I4, mult=1.5) > T.assurance(am92_sel, 40, 20, I4)
            > T.assurance(am92_sel, 40, 20, I4, mult=0.5))
    with pytest.raises(ValueError):
        T.apply_multiplier(.1, -0.1)
    with pytest.raises(ValueError):
        T.apply_multiplier(.1, np.nan)


def test_zero_interest():
    s = toy_select()
    q = T.q_path(s, 40, 4)
    assert T.annuity_due(s, 40, 4, 0.0) == pytest.approx(1 + (1 - q[0]) + np.prod(1 - q[:2]) + np.prod(1 - q[:3]))
    assert T.assurance(s, 40, 6, 0.0) == pytest.approx(1.0)  # certain to die by the end of the table


def test_second_moment_is_the_same_function_at_squared_rate(am92_sel):
    j = (1 + I4) ** 2 - 1
    assert T.assurance_squared(am92_sel, 40, 20, I4) == T.assurance(am92_sel, 40, 20, j)


def test_variance_of_benefit_is_positive_and_below_A_times_one(am92_sel):
    A, A2 = T.assurance(am92_sel, 40, 20, I4), T.assurance_squared(am92_sel, 40, 20, I4)
    assert 0 < A2 < A and A2 - A ** 2 > 0


def test_bad_interest_rejected(am92_sel):
    for bad in (-1.0, -2, np.nan, np.inf, True, None):
        with pytest.raises(ValueError):
            T.annuity_due(am92_sel, 40, 5, bad)


def test_select_effect_lowers_A_against_ultimate(am92_sel, am92):
    assert T.assurance(am92_sel, 40, 20, I4) < T.assurance(am92, 40, 20, I4)


# ---------------------------------------------------------------------------
# Net premium
# ---------------------------------------------------------------------------

def test_net_premium_satisfies_equivalence_principle(am92_sel):
    S = 500_000
    P = T.net_premium(am92_sel, 40, 20, I4, S)
    assert P * T.annuity_due(am92_sel, 40, 20, I4) == pytest.approx(S * T.assurance(am92_sel, 40, 20, I4))


def test_net_premium_vectorised_and_increasing_with_age(am92_sel):
    P = T.net_premium(am92_sel, np.arange(25, 60), 10, I4)
    assert P.shape == (35,) and np.all(np.diff(P) > 0)


def test_net_premium_limited_pay(am92_sel):
    P = T.net_premium(am92_sel, 40, 20, I4, 1.0, pay_term=10)
    assert P * T.annuity_due(am92_sel, 40, 10, I4) == pytest.approx(T.assurance(am92_sel, 40, 20, I4))
    assert P > T.net_premium(am92_sel, 40, 20, I4, 1.0)
    with pytest.raises(ValueError):
        T.net_premium(am92_sel, 40, 10, I4, pay_term=11)


def test_net_premium_monthly_instalments_cost_a_little_more_per_year(am92_sel):
    P1 = T.net_premium(am92_sel, 40, 20, I4)
    P4 = T.net_premium(am92_sel, 40, 20, I4, frequency=4)
    P12 = T.net_premium(am92_sel, 40, 20, I4, frequency=12)
    assert P1 < P4 < P12 < P1 * 1.02


def test_net_premium_rejects_negative_sum_assured(am92_sel):
    with pytest.raises(ValueError):
        T.net_premium(am92_sel, 40, 20, I4, -1)


# ---------------------------------------------------------------------------
# ä^(4)
# ---------------------------------------------------------------------------

def test_mthly_with_frequency_one_is_the_annual_annuity(am92_sel):
    for method in ("udd", "cfm", "woolhouse"):
        assert T.annuity_due_mthly(am92_sel, 40, 20, I4, frequency=1, method=method) == pytest.approx(
            T.annuity_due(am92_sel, 40, 20, I4), rel=1e-13)


@pytest.mark.parametrize("n", [1, 10, 30])
def test_woolhouse_is_a_minus_three_eighths_of_one_minus_vn_npx(am92_sel, n):
    # The checklist formula for m = 4
    x = 40
    npx = np.prod(1 - T.q_path(am92_sel, x, n))
    expect = T.annuity_due(am92_sel, x, n, I4) - 3 / 8 * (1 - (1 + I4) ** -n * npx)
    assert T.annuity_due_mthly(am92_sel, x, n, I4, frequency=4, method="woolhouse") == pytest.approx(expect, rel=1e-13)


@pytest.mark.parametrize("m", [2, 4, 12])
@pytest.mark.parametrize("n", [1, 10, 30])
def test_udd_equals_the_alpha_beta_formula(am92_sel, m, n):
    # Under UDD: ä^(m)(x:n) = α(m) ä(x:n) - β(m) (1 - v^n np_x), with
    # α = i d / (i^(m) d^(m)), β = (i - i^(m)) / (i^(m) d^(m)); i^(m) = m((1+i)^(1/m) - 1), d^(m) = i^(m)/(1 + i^(m)/m)
    x, i = 40, I4
    im = m * ((1 + i) ** (1 / m) - 1)
    dm = im / (1 + im / m)
    d = i / (1 + i)
    alpha, beta = i * d / (im * dm), (i - im) / (im * dm)
    npx = np.prod(1 - T.q_path(am92_sel, x, n))
    a = T.annuity_due(am92_sel, x, n, i)
    expect = alpha * a - beta * (1 - (1 + i) ** -n * npx)
    assert T.annuity_due_mthly(am92_sel, x, n, i, frequency=m, method="udd") == pytest.approx(expect, rel=1e-12)


def test_udd_cfm_and_woolhouse_agree_closely_and_sit_below_annual(am92_sel):
    a = T.annuity_due(am92_sel, 40, 20, I4)
    u, c, w = (T.annuity_due_mthly(am92_sel, 40, 20, I4, frequency=4, method=m) for m in ("udd", "cfm", "woolhouse"))
    assert u < a and c < a and w < a
    assert abs(u - c) < 1e-4 and abs(u - w) < 5e-3


def test_mthly_all_ages_at_once(am92_sel):
    ages = np.arange(25, 60)
    out = T.annuity_due_mthly(am92_sel, ages, 10, I4)
    assert out.shape == ages.shape
    assert np.allclose(out, [T.annuity_due_mthly(am92_sel, int(x), 10, I4) for x in ages])


def test_mthly_rejects_bad_arguments(am92_sel):
    with pytest.raises(ValueError):
        T.annuity_due_mthly(am92_sel, 40, 10, I4, frequency=0)
    with pytest.raises(ValueError):
        T.annuity_due_mthly(am92_sel, 40, 10, I4, method="balducci")


# ---------------------------------------------------------------------------
# Uploaded tables
# ---------------------------------------------------------------------------

def good_upload():
    """AM92 ultimate made 20% heavier (kept below 1 until its last age)."""
    t = load_ultimate_table("am92", "AM92")
    q = np.minimum(t.qx_table * 1.2, 0.99)
    q[-1] = 1.0
    return t.ages.copy(), q


def test_good_upload_is_accepted_and_prices_like_any_basis():
    ages, q = good_upload()
    res = T.upload_table(ages, q, "mine")
    assert res.table.is_closed and res.fit is None and res.join_age is None
    assert T.assurance(res.table, 40, 10, I4) > 0


@pytest.mark.parametrize("edit, match", [
    (lambda a, q: (a, np.where(a == 50, 1.2, q)), "between 0 and 1"),
    (lambda a, q: (a, np.where(a == 50, -0.1, q)), "between 0 and 1"),
    (lambda a, q: (a, np.where(a == 50, np.nan, q)), "finite"),
    (lambda a, q: (np.delete(a, 10), np.delete(q, 10)), "no gaps"),
    (lambda a, q: (np.append(a, 50), np.append(q, .1)), "no gaps"),
    (lambda a, q: (a[:1], q[:1]), "at least 2"),
    (lambda a, q: (a, q[:-1]), "ages but"),
    (lambda a, q: (a + 0.5, q), "whole"),
    (lambda a, q: (a, np.where(a == 60, 1.0, q)), "only allowed at the last age"),
    (lambda a, q: (a[a >= 30], q[a >= 30]), "needs ages 18"),
    (lambda a, q: (a[a <= 90], np.where(a[a <= 90] == 90, 1.0, q[a <= 90])), "needs ages 18"),
])
def test_upload_rejections(edit, match):
    ages, q = good_upload()
    with pytest.raises(ValueError, match=match):
        T.upload_table(*edit(ages, q), "mine")


def test_upload_rejects_text():
    with pytest.raises(ValueError, match="numbers"):
        T.upload_table(["a", "b"], ["x", "y"], "mine")


def test_open_upload_needs_a_reference_and_is_closed_with_a_report(am92, sa_light):
    ages = np.arange(18, 91)
    q = am92.qx(ages) * 1.2
    with pytest.raises(ValueError, match="no reference"):
        T.upload_table(ages, q, "open")
    res = T.upload_table(ages, q, "open", reference=am92)
    assert res.table.is_closed and res.table.last_age == am92.last_age
    assert res.join_age == 91 and res.fit is not None
    assert any("extrapolated" in w for w in res.warnings)
    assert np.array_equal(res.table.qx(ages), q)  # published rates unchanged


def test_upload_warns_when_far_from_reference_and_when_q_falls(am92):
    ages, q = good_upload()
    q_big = np.minimum(q * 8, 0.99)
    q_big[-1] = 1.0
    res = T.upload_table(ages, q_big, "huge", reference=am92)
    assert any("far from the reference" in w for w in res.warnings)
    q2 = q.copy()
    q2[40] = q2[39] * 0.5
    res2 = T.upload_table(ages, q2, "bumpy")
    assert any("falls with age" in w for w in res2.warnings)
    assert T.upload_table(ages, q, "ok", reference=am92).warnings == ()


# ---------------------------------------------------------------------------
# Ratio borrowing
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("p", [0.0, 0.25, 0.5, 1.0])
def test_ratio_borrow_weighted_average_reproduces_the_original(p):
    rng = np.random.default_rng(1)
    q, r = rng.uniform(.001, .3, 50), rng.uniform(.3, 2, 50)
    q0, q1 = T.ratio_borrow(q, r, p)
    assert np.allclose(p * q1 + (1 - p) * q0, q)
    assert np.allclose(q1, r * q0)


def test_ratio_borrow_p_zero_leaves_category_zero_as_the_original():
    q0, q1 = T.ratio_borrow(np.array([.01, .02]), np.array([.5, .8]), 0.0)
    assert np.allclose(q0, [.01, .02]) and np.allclose(q1, [.005, .016])


def test_ratio_borrow_rejects_bad_input():
    for p in (-.1, 1.1, np.nan):
        with pytest.raises(ValueError):
            T.ratio_borrow(.01, .5, p)
    with pytest.raises(ValueError):
        T.ratio_borrow(.01, -.5, .2)


@pytest.mark.parametrize("p", [0.0, T.A_TAB_PFEM, 0.5])
def test_sa8590_sex_split_weighted_average_reproduces_sa8590_at_every_age(sa_light, am92, af92, p):
    male, female = T.ratio_borrow_table(sa_light, af92, am92, p)  # R = AF92 / AM92
    assert isinstance(male, SelectTable) and isinstance(female, SelectTable)
    # ultimate
    avg = p * female.ultimate.qx_table + (1 - p) * male.ultimate.qx_table
    assert np.allclose(avg, sa_light.ultimate.qx_table, rtol=1e-12, atol=0)
    # select cells (entry age x duration)
    avg_sel = p * female.select_q + (1 - p) * male.select_q
    assert np.allclose(avg_sel, sa_light.select_q, rtol=1e-12, atol=0)


def test_ratio_borrow_table_works_on_a_plain_table_and_prices(am92, af92, sa_light):
    male, female = T.ratio_borrow_table(sa_light.ultimate, af92, am92, 0.25, names=("m", "f"))
    assert (male.name, female.name) == ("m", "f")
    # women's mortality is lighter where AF92 < AM92, so A is lower at 40
    assert T.assurance(female, 40, 20, I4) < T.assurance(male, 40, 20, I4)


def test_ratio_borrow_table_holds_ratio_flat_outside_common_ages(sa_light, am92, af92):
    male, female = T.ratio_borrow_table(sa_light, af92, am92, 0.25)
    # SA85-90 starts at 15 but AM92/AF92 at 17: ages 15 and 16 use the age-17 ratio
    r17 = af92.qx(17) / am92.qx(17)
    assert female.ultimate.qx(15) / male.ultimate.qx(15) == pytest.approx(r17)
