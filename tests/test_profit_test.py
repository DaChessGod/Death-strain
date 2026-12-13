"""Tests for products.py (schedules, equivalence premium), profit_test.py and capital.scr_per_policy.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import math

import numpy as np
import pytest

from deathstrain import tables as T
from deathstrain.capital import TAX_RATE, TRUSTEE_TAX_RATE, scr_per_policy, scr_proxy
from deathstrain.game_state import BasisChoice, PricingAssumptions, ProfitCriterion
from deathstrain.products import (DECREASING_TERM, ENDOWMENT, LEVEL_TERM, epv_factors, equivalence_premium,
                                  schedules)
from deathstrain.profit_test import (ModelPoint, ProfitAssumptions, ProfitSetup, discounted_payback, irr,
                                     level0_summary, margin_strip, metrics, net_premium_reserves, npv, project,
                                     run_profit_test, solve_premium, stress_assumptions)
from deathstrain.valuation import build_basis_tables, reserves
from loaders.mortality import load_select_table

I4 = 0.04


@pytest.fixture(scope="module")
def bases():
    return (load_select_table("am92", "AM92"), load_select_table("af92", "AF92"))


def setup(bases, **kw):
    pa = kw.pop("pa", PricingAssumptions(initial_expense=1500, renewal_expense=100, claim_expense=300,
                                         commission_initial=0.5, commission_renewal=0.05))
    crit = kw.pop("crit", ProfitCriterion("margin", 0.05, 0.12))
    return ProfitSetup(bases, bases, BasisChoice("AM92/AF92", 1.0, I4), BasisChoice("AM92/AF92", 1.0, I4), pa, crit, **kw)


# ----------------------------- schedules ----------------------------------


def test_schedules_level_decreasing_endowment():
    b, s, pi = schedules(LEVEL_TERM, 10)
    assert (b == 1).all() and (s == 0).all() and (pi == 1).all()
    b, s, pi = schedules(ENDOWMENT, 10)
    assert (b == 1).all() and s[-1] == 1 and s[:-1].sum() == 0
    b, _, _ = schedules(DECREASING_TERM, 20, 0.1075)
    assert b[0] == pytest.approx(1.0) and (np.diff(b) < 0).all() and b[-1] > 0
    # hand check: 2-year loan at 10%: balance start of year 2 = 1 - principal of year 1
    b2, _, _ = schedules(DECREASING_TERM, 2, 0.10)
    pay = 0.10 / (1 - 1.1 ** -2)
    assert b2[1] == pytest.approx(1 * 1.1 - pay)
    assert np.allclose(schedules(DECREASING_TERM, 5, 0.0)[0], [1, .8, .6, .4, .2])


def test_level_term_flat_schedule_equals_decreasing_at_n1():
    assert schedules(DECREASING_TERM, 1)[0][0] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        schedules(LEVEL_TERM, 0)


def test_equivalence_premium_matches_spec_formula_with_tables(bases):
    """G = (S A + I + e (a - 1) + f A) / (a (1 - lam) - c0 - cr (a - 1)) with A, a from tables.py."""
    x, n, S = 40, 20, 500_000.0
    q = T.q_path(bases[0], x, n)
    b, s, pi = schedules(LEVEL_TERM, n)
    I, e, f, c0, cr, lam = 1500.0, 100.0, 300.0, 0.5, 0.05, 0.03
    A, ad = T.assurance(bases[0], x, n, I4), T.annuity_due(bases[0], x, n, I4)
    G = (S * A + I + e * (ad - 1) + f * A) / (ad * (1 - lam) - c0 - cr * (ad - 1))
    got = equivalence_premium(S, q, I4, b, s, pi, initial_expense=I, renewal_expense=e, claim_expense=f,
                              commission_initial=c0, commission_renewal=cr, margin=lam)
    assert got == pytest.approx(G, rel=1e-12)
    ef = epv_factors(q, I4, b, s, pi)
    assert ef["benefits"] == pytest.approx(A) and ef["annuity"] == pytest.approx(ad)


def test_endowment_premium_exceeds_term(bases):
    x, n = 35, 20
    q = T.q_path(bases[0], x, n)
    g = {p.code: equivalence_premium(100_000, q, I4, *schedules(p, n)) for p in (LEVEL_TERM, ENDOWMENT)}
    assert g["endowment"] > g["level_term"]


# ----------------------------- reserves -----------------------------------


@pytest.mark.parametrize("product", [LEVEL_TERM, DECREASING_TERM, ENDOWMENT])
def test_reserves_start_and_end_at_zero_and_recursion(bases, product):
    n = 15
    q = T.q_path(bases[0], 45, n)
    b, s, pi = schedules(product, n)
    P, V = net_premium_reserves(b, s, pi, q, I4, floor=False)
    assert V[0] == 0 and V[-1] == pytest.approx(0, abs=1e-12)
    for t in range(1, n + 1):
        lhs = (V[t - 1] + P * pi[t - 1]) * (1 + I4)
        rhs = q[t - 1] * b[t - 1] + (1 - q[t - 1]) * (s[t - 1] + V[t])
        assert lhs == pytest.approx(rhs, rel=1e-12)


def test_net_premium_matches_tables_net_premium(bases):
    q = T.q_path(bases[0], 30, 20)
    P, _ = net_premium_reserves(*schedules(LEVEL_TERM, 20), q, I4)
    assert 250_000 * P == pytest.approx(T.net_premium(bases[0], 30, 20, I4, sum_assured=250_000), rel=1e-12)


def test_reserves_agree_with_valuation_py_at_dt_1(bases):
    tabs = build_basis_tables((bases[0], bases[0]), 1.0, I4, 1.0)
    n, x, S = 10, 33, 100_000.0
    q = T.q_path(bases[0], x, n)
    _, V = net_premium_reserves(*schedules(LEVEL_TERM, n), q, I4, floor=False)
    for k in range(n):
        ref = reserves(tabs, "net", False, sex=[0], entry_age=[x], term_steps=[n], elapsed=[k],
                       sum_insured=[S], premium=[0.0], claim_expense=0, renewal_expense=0, commission_renewal=0)
        assert S * V[k] == pytest.approx(ref[0], rel=1e-10, abs=1e-6)


# ----------------------------- the grid -----------------------------------


def toy(zeroise=False):
    q = np.array([0.10, 0.20, 0.30])
    a = ProfitAssumptions(q=q, q_res=q, i_res=0.05, i_earn=0.08, rdr=0.10, lapse=np.zeros(3),
                          surrender_penalty=0.0, initial_expense=100, renewal_expense=10, claim_expense=0,
                          commission_initial=0.5, commission_renewal=0.1, zeroise=zeroise, after_tax=False)
    return a, ModelPoint(LEVEL_TERM, 0, 40, 3, 1000.0, 400.0)


def test_hand_worked_toy_grid():
    """3-year term, S = 1000, G = 400, q = .1 .2 .3. Worked by hand below, independent of project()."""
    a, mp = toy()
    v = 1 / 1.05
    # reserves per unit S at i = 5%: A_2 = v q3, A_1 = v (q2 + p2 A_2), A_0 = v (q1 + p1 A_1)
    A2 = v * 0.3
    A1 = v * (0.2 + 0.8 * A2)
    A0 = v * (0.1 + 0.9 * A1)
    D2 = 1.0  # the premium due at time 2: pi_2 + v p_3 D_3 with D_3 = 0
    D1 = 1 + v * 0.8 * D2  # p_2 = 1 - .2
    D0 = 1 + v * 0.9 * D1  # p_1 = 1 - .1
    P = A0 / D0
    V1, V2 = 1000 * (A1 - P * D1), 1000 * (A2 - P * D2)
    g = project(mp, a)
    assert g.reserve[1] == pytest.approx(V1) and g.reserve[2] == pytest.approx(V2)
    assert g.net_premium == pytest.approx(1000 * P)
    # year 1: V0 = 0, premium 400, commission 200, expense 100
    base1 = 0 + 400 - 200 - 100
    pr1 = base1 * 1.08 - 0.1 * 1000 - 0.9 * V1
    base2 = V1 + 400 - 40 - 10
    pr2 = base2 * 1.08 - 0.2 * 1000 - 0.8 * V2
    base3 = V2 + 400 - 40 - 10
    pr3 = base3 * 1.08 - 0.3 * 1000 - 0
    assert g.profit == pytest.approx([pr1, pr2, pr3])
    assert g.in_force == pytest.approx([1, 0.9, 0.9 * 0.8])
    assert g.signature == pytest.approx(g.in_force * np.array([pr1, pr2, pr3]))
    assert npv(g.signature, 0.10) == pytest.approx(pr1 / 1.1 + 0.9 * pr2 / 1.1 ** 2 + 0.72 * pr3 / 1.1 ** 3)
    # undiscounted profit identity: reserves telescope away (V_0 = V_n = 0)
    s0 = level0_summary(g)
    assert s0.profit == pytest.approx(s0.premiums - s0.commission - s0.expenses + s0.interest - s0.claims)


@pytest.mark.parametrize("product", [LEVEL_TERM, DECREASING_TERM, ENDOWMENT])
@pytest.mark.parametrize("floor_case", [False, True])
def test_npv_zero_at_equivalence_premium(bases, product, floor_case):
    """products.md §4.4: same basis, i_A = r = i, no lapses, margin 0 -> NPV = 0 whatever the reserves."""
    x, n, S = 38, 20, 300_000.0
    pa = PricingAssumptions(initial_expense=1500, renewal_expense=100, claim_expense=300,
                            commission_initial=0.5, commission_renewal=0.05)
    su = setup(bases, pa=pa, i_earn=I4, crit=ProfitCriterion("margin", 0.0, I4), after_tax=False)
    a = su.assumptions(0, x, n)
    G = equivalence_premium(S, a.q, I4, *schedules(product, n), initial_expense=1500, renewal_expense=100,
                            claim_expense=300, commission_initial=0.5, commission_renewal=0.05)
    mp = ModelPoint(product, 0, x, n, S, G)
    assert npv(project(mp, a).signature, I4) == pytest.approx(0.0, abs=1e-6)
    # a different reserving basis moves profit between years but not the NPV at r = i_A
    a2 = ProfitAssumptions(**{**a.__dict__, "q_res": a.q_res * 0.5 if floor_case else a.q_res, "i_res": 0.03})
    assert npv(project(mp, a2).signature, I4) == pytest.approx(0.0, abs=1e-6)


def test_solve_premium_hits_each_target(bases):
    su = setup(bases, i_earn=0.085)
    n, x, S = 20, 40, 400_000.0
    a = su.assumptions(0, x, n)
    mp = ModelPoint(LEVEL_TERM, 0, x, n, S, 1.0)
    for kind, target, check in (
        ("margin", 0.05, lambda g, c: metrics(g, c.rdr).margin),
        ("npv", 2_000.0, lambda g, c: npv(g.signature, c.rdr)),
        ("irr", 0.15, lambda g, c: irr(g.signature)),
    ):
        crit = ProfitCriterion(kind, target, 0.12)
        G = solve_premium(mp, a, crit)
        assert G is not None and G > 0
        got = check(project(mp, a, G), crit)
        assert got == pytest.approx(target, abs=1e-7 if kind != "npv" else 1e-5)
    crit = ProfitCriterion("payback", 8, 0.12)
    G = solve_premium(mp, a, crit)
    assert discounted_payback(project(mp, a, G).signature, 0.12) == 8
    assert discounted_payback(project(mp, a, G * 0.995).signature, 0.12) in (None, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20)
    # a higher target needs a higher premium (monotone)
    g5 = solve_premium(mp, a, ProfitCriterion("margin", 0.05, 0.12))
    g10 = solve_premium(mp, a, ProfitCriterion("margin", 0.10, 0.12))
    assert g10 > g5


def test_irr_and_payback_none_cases():
    assert irr(np.array([5.0, 3.0, 1.0])) is None and irr(np.array([-5.0, -3.0])) is None
    assert irr(np.array([-100.0, 60.0, 60.0])) == pytest.approx(0.13066238629, abs=1e-8)
    assert discounted_payback(np.array([-100.0, 1.0]), 0.1) is None
    assert discounted_payback(np.array([10.0, 1.0]), 0.1) == 1
    assert discounted_payback(np.array([-100.0, 60.0, 60.0]), 0.0) == 3


def test_lapses_and_surrender_values(bases):
    su = setup(bases, i_earn=0.085, lapse=(0.15, 0.10, 0.08, 0.05))
    n, x, S = 20, 40, 100_000.0
    a = su.assumptions(0, x, n)
    assert a.lapse[0] == 0.15 and a.lapse[3] == 0.05 and a.lapse[10] == 0.05
    G = 4_000.0
    term = project(ModelPoint(LEVEL_TERM, 0, x, n, S, G), a)
    endo = project(ModelPoint(ENDOWMENT, 0, x, n, S, G), a)
    assert (term.surrenders == 0).all() and endo.surrenders.sum() > 0
    assert term.in_force[-1] < project(ModelPoint(LEVEL_TERM, 0, x, n, S, G), setup(bases).assumptions(0, x, n)).in_force[-1]
    full_penalty = ProfitAssumptions(**{**a.__dict__, "surrender_penalty": 1.0})
    assert (project(ModelPoint(ENDOWMENT, 0, x, n, S, G), full_penalty).surrenders == 0).all()


def test_decreasing_with_flat_schedule_equals_level_when_loan_rate_makes_b_flat():
    # n = 1: the loan balance is S for the whole (one) year, so the two products agree exactly
    a, _ = toy()
    a1 = ProfitAssumptions(**{**a.__dict__, "q": a.q[:1], "q_res": a.q_res[:1], "lapse": a.lapse[:1]})
    g_lt = project(ModelPoint(LEVEL_TERM, 0, 40, 1, 1000.0, 400.0), a1)
    g_dt = project(ModelPoint(DECREASING_TERM, 0, 40, 1, 1000.0, 400.0), a1)
    assert g_lt.profit == pytest.approx(g_dt.profit)


# ----------------------------- zeroisation --------------------------------


def test_zeroisation_removes_later_negative_profits_and_costs_value_at_r_above_i_A():
    # reserves growing at 5% while assets earn nothing make every later year a loss
    q = np.array([0.001, 0.002, 0.003, 0.004, 0.005])
    a = ProfitAssumptions(q=q, q_res=q * 30, i_res=0.05, i_earn=0.0, rdr=0.12, lapse=np.zeros(5),
                          surrender_penalty=0.0, initial_expense=0, renewal_expense=0, claim_expense=0,
                          commission_initial=0.0, commission_renewal=0.0, after_tax=False)
    mp = ModelPoint(LEVEL_TERM, 0, 50, 5, 1000.0, 5.0)
    plain = project(mp, a)
    assert (plain.profit[1:] < 0).any()
    z = project(mp, ProfitAssumptions(**{**a.__dict__, "zeroise": True}))
    assert (z.profit[1:] >= -1e-9).all()
    assert z.profit[0] <= plain.profit[0]  # year 1 pays for the extra reserve
    assert npv(z.signature, 0.12) < npv(plain.signature, 0.12)
    assert npv(z.signature, 0.0) == pytest.approx(npv(plain.signature, 0.0), abs=1e-9)  # r = i_A = 0: no cost
    assert z.extra_reserve[0] == 0 and z.extra_reserve[-1] == 0


def test_zeroised_premium_is_found_by_bisection(bases):
    su = setup(bases, i_earn=0.085)
    n, x = 20, 40
    a = ProfitAssumptions(**{**su.assumptions(0, x, n).__dict__, "zeroise": True})
    mp = ModelPoint(LEVEL_TERM, 0, x, n, 400_000.0, 1.0)
    crit = ProfitCriterion("margin", 0.05, 0.12)
    G = solve_premium(mp, a, crit)
    assert metrics(project(mp, a, G), 0.12).margin == pytest.approx(0.05, abs=1e-6)
    assert G >= solve_premium(mp, ProfitAssumptions(**{**a.__dict__, "zeroise": False}), crit) - 1e-6


# ----------------------------- levels, stresses, strip, capital -----------


def test_levels_show_what_they_should(bases):
    su = setup(bases, i_earn=0.085)
    a = su.assumptions(0, 40, 20)
    mp = ModelPoint(LEVEL_TERM, 0, 40, 20, 400_000.0, 3_000.0)
    r0 = run_profit_test(mp, a, su.criterion, 0)
    assert r0.grid is None and r0.metrics is None and r0.g_star is None and r0.summary.claims_ratio > 0
    r1 = run_profit_test(mp, a, su.criterion, 1)
    assert r1.grid is not None and r1.g_star is not None and r1.stresses is None and r1.capital is None
    r2 = run_profit_test(mp, a, su.criterion, 2, n_policies=10_000)
    assert r2.stresses[0]["label"] == "Base" and r2.capital.return_on_capital == r2.capital.return_on_capital
    with pytest.raises(ValueError):
        run_profit_test(mp, a, su.criterion, 3)


def test_stresses_move_npv_the_right_way(bases):
    su = setup(bases, i_earn=0.085)
    a = su.assumptions(0, 40, 20)
    mp = ModelPoint(LEVEL_TERM, 0, 40, 20, 400_000.0, 3_500.0)
    r = run_profit_test(mp, a, su.criterion, 2)
    rows = {x["label"]: x for x in r.stresses}
    assert rows["Mortality +10%"]["npv"] < rows["Base"]["npv"] < rows["Mortality -10%"]["npv"]
    assert rows["Expenses +10%"]["npv"] < rows["Base"]["npv"]
    assert rows["Earned rate -1 point"]["npv"] < rows["Base"]["npv"]
    assert rows["Mortality +10%"]["g_star"] > rows["Base"]["g_star"]
    s0 = stress_assumptions(a)
    assert np.array_equal(s0.q, a.q) and s0.i_earn == a.i_earn


def test_margin_strip_shape_and_nan(bases):
    su = setup(bases, i_earn=0.085)
    ages = np.arange(30, 36)
    rates = np.full((2, 6), 9.0)
    rates[1, 2] = np.nan
    m = margin_strip(su, LEVEL_TERM, 20, 200_000.0, rates, ages)
    assert m.shape == (2, 6) and np.isnan(m[1, 2]) and not np.isnan(m[0]).any()
    assert (np.diff(m[0]) != 0).all()


def test_scr_per_policy_matches_scr_proxy_over_n():
    q, d, n = np.array([0.01, 0.02]), np.array([90_000.0, 80_000.0]), 400
    for k in range(2):
        assert scr_per_policy(q[k], d[k], n) == pytest.approx(scr_proxy(np.full(n, q[k]), np.full(n, d[k])) / n)
    assert scr_per_policy(q, d, 10_000)[0] < scr_per_policy(q, d, 100)[0]
    with pytest.raises(ValueError):
        scr_per_policy(q, d, 0)


# ----------------------------- tax -----------------------------------------


def test_tax_assessed_loss_and_rates():
    a, mp = toy()
    a = ProfitAssumptions(**{**a.__dict__, "after_tax": True})
    g = project(mp, a)
    pre = g.pretax_signature
    # hand: year 1 is a loss (carried), later profits are set off against it, then taxed at 27% (set-off capped at 80% of the year's profit)
    loss, expect = 0.0, []
    for x in pre:
        if x <= 0:
            expect.append(0.0)
            loss -= x
        else:
            used = min(loss, x, 0.8 * x)
            expect.append(TAX_RATE * (x - used))
            loss -= used
    assert pre[0] < 0 and g.tax == pytest.approx(expect)
    assert g.signature == pytest.approx(pre - g.tax)
    assert project(mp, ProfitAssumptions(**{**a.__dict__, "after_tax": False})).signature == pytest.approx(pre)
    assert (g.tax[1:] > 0).any()


def test_endowment_pays_trustee_tax_on_investment_return_only():
    a, _ = toy()
    a = ProfitAssumptions(**{**a.__dict__, "after_tax": True})
    g = project(ModelPoint(ENDOWMENT, 0, 40, 3, 1000.0, 400.0), a)
    assert g.tax == pytest.approx(TRUSTEE_TAX_RATE * g.in_force * g.interest)
    assert ENDOWMENT.tax_regime == "individual" and LEVEL_TERM.tax_regime == "risk"


def test_after_tax_npv_lower_and_g_star_higher(bases):
    n, x, S = 20, 40, 400_000.0
    mp = ModelPoint(LEVEL_TERM, 0, x, n, S, 1.0)
    crit = ProfitCriterion("margin", 0.05, 0.12)
    pre = setup(bases, i_earn=0.085, after_tax=False).assumptions(0, x, n)
    post = setup(bases, i_earn=0.085, after_tax=True).assumptions(0, x, n)
    g_pre, g_post = solve_premium(mp, pre, crit), solve_premium(mp, post, crit)
    assert g_post > g_pre
    assert metrics(project(mp, post, g_post), 0.12).margin == pytest.approx(0.05, abs=1e-6)
    sm = level0_summary(project(ModelPoint(LEVEL_TERM, 0, x, n, S, g_post), post))
    assert sm.profit_after_tax == pytest.approx(sm.profit - sm.tax) and sm.tax > 0
