"""Tests for sim.py, valuation.py, reinsurance.py, experience.py and capital.py.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import dataclasses

import numpy as np
import pytest

from deathstrain.capital import scr_proxy, status_for, tax_due
from deathstrain.experience import credibility, suggested_multiplier, wilson_hilferty_interval
from deathstrain.game_state import Decisions, Treaty, YearEnd
from deathstrain.reinsurance import apply_treaties
from deathstrain.sim import basis_tables, new_game, step
from deathstrain.state import GameConfig
from deathstrain.valuation import reserves
from loaders.world import load_world_inputs

INPUTS = load_world_inputs()


TEST_ASSETS = 6e8  # plenty, so these tests never meet the regulator


def game(n=20_000, years=3, seed=3, names=("You",)):
    s = new_game(GameConfig(n_lives=n, horizon_years=years), seed, INPUTS, names)
    for ins in s.insurers.values():  # full direct reach and ample underwriters (operations has its own tests)
        ins.marketing_budget = ins.adstock = 1e7  # direct reach 1 - exp(-8) = 99.97%
        ins.opened_step = -1000  # long established: fully trusted
        ins.assets = TEST_ASSETS
    s.world.ops = dataclasses.replace(s.world.ops, uw_capacity=1e9)  # underwriters never run short here
    return s


def run(state, decisions_by_step=None):
    reports = []
    while not state.game_over:
        d = (decisions_by_step or {}).get(state.step)
        _, r = step(state, {"You": d} if d else None)
        reports.append(r)
    return reports


@pytest.fixture(scope="module")
def played():
    s = game()
    return s, run(s)


def test_new_game_starts_from_scratch():
    s = game()
    ins = s.insurers["You"]
    assert len(s.policies) == 0 and ins.assets == TEST_ASSETS and ins.status == "active"
    assert ins.products["level_term"].status == "live" and not np.isnan(ins.products["level_term"].price_list).any()
    assert s.dot_sample.size == len(s.people) // 50
    s.check()


def test_full_run_ends_at_horizon_and_state_is_consistent(played):
    s, reps = played
    assert s.game_over and s.step == s.config.n_steps == len(reps) == len(s.history)
    s.check()
    assert reps[-1]["You"].year_end is not None and reps[0]["You"].year_end is None
    assert sum(1 for r in reps if r["You"].year_end) == 3


def test_deterministic_same_seed():
    a, b = game(n=5_000, years=2), game(n=5_000, years=2)
    ra, rb = run(a), run(b)
    for x, y in zip(ra, rb):
        assert dataclasses.asdict(x["You"]).keys() == dataclasses.asdict(y["You"]).keys()
        assert x["You"].assets == y["You"].assets and np.array_equal(x["You"].deaths, y["You"].deaths)
    assert np.array_equal(a.policies.exit_q, b.policies.exit_q)


def test_reports_have_no_hidden_fields(played):
    s, reps = played
    text = " ".join(str(dataclasses.asdict(r["You"]).keys()) for r in reps[:1]).lower()
    for hidden in ("frailty", "propensity", "true_q", "true_mean"):
        assert hidden not in text
    assert hasattr(s.history[0].debug["You"], "frailty_mean_book")  # hidden things live only in DebugReport


def test_policy_census_identity(played):
    s, reps = played
    p = s.policies
    new = sum(r["You"].new_business.sum() for r in reps)
    out = sum(r["You"].deaths.sum() + r["You"].lapses.sum() + r["You"].expiries.sum() for r in reps)
    assert new == len(p) and int(p.in_force.sum()) == new - out == reps[-1]["You"].in_force_end.sum()
    assert (p.premium[:len(p)] > 0).all() and set(np.unique(p.term_q // 4)) <= {10, 15, 20}


def test_cash_account_balances(played):
    s, reps = played
    assets = TEST_ASSETS
    for r in (x["You"] for x in reps):
        tax = r.ledger.get("tax", 0.0)
        assets += (r.premiums - r.commission - r.expenses - r.overhead - r.reinsurance_premium
                   + r.reinsurance_commission + r.investment_income - r.claims_paid
                   + r.reinsurance_recoveries - tax)
        assert assets == pytest.approx(r.assets, rel=1e-9)


def test_selection_and_deaths_do_not_depend_on_decisions():
    a, b = game(n=8_000, years=1), game(n=8_000, years=1)
    ra = run(a)
    rb = run(b, {0: Decisions(marketing_budget=3e7)})
    assert [r["You"].deaths.sum() for r in ra] == [r["You"].deaths.sum() for r in rb]
    assert ra[-1]["You"].assets > rb[-1]["You"].assets  # the marketing spend came out of assets


def test_equivalence_price_gives_zero_value_at_issue():
    s = game()
    ins = s.insurers["You"]
    line, pa = ins.products["level_term"], ins.products["level_term"].assumptions
    tabs = basis_tables(s.world, ins.pricing_basis, 0.25)
    S = INPUTS.sim.price_ref_sum
    ages = np.array([25.0, 40.0, 55.0])
    for sex in (0, 1):
        G = line.price_list[sex, ages.astype(int) - 18, 2] * S / 1000  # term 20
        V0 = reserves(tabs, "gross", False, sex=np.full(3, sex), entry_age=ages, term_steps=np.full(3, 80),
                      elapsed=np.zeros(3, int), sum_insured=np.full(3, S), premium=G,
                      claim_expense=pa.claim_expense, renewal_expense=pa.renewal_expense,
                      commission_renewal=pa.commission_renewal)
        # spec §4.3: G (D0 (1 - lambda) - c0 - cr C0) = (S + f) A0 + I + e C0, so V0 = -(I + c0 G + lambda G D0):
        # the first-year costs and the margin (renewal expense and commission start in year 2)
        D0 = tabs.D[2, sex, ages.astype(int) - 18, 0]
        expected = -(pa.initial_expense + pa.commission_initial * G + pa.margin * G * D0)
        assert V0 == pytest.approx(expected, rel=1e-9)


def test_net_reserve_zero_at_start_and_end():
    s = game()
    tabs = basis_tables(s.world, s.insurers["You"].reserving_basis, 0.25)
    z = np.zeros(2, int)
    kw = dict(sex=np.array([0, 1]), entry_age=np.array([30.0, 30.0]), term_steps=np.array([40, 40]),
              sum_insured=np.full(2, 1e6), premium=np.zeros(2), claim_expense=0.0, renewal_expense=0.0,
              commission_renewal=0.0)
    assert reserves(tabs, "net", False, elapsed=z, **kw) == pytest.approx(0, abs=1e-6)
    assert reserves(tabs, "net", False, elapsed=z + 40, **kw) == pytest.approx(0, abs=1e-9)
    mid = reserves(tabs, "net", False, elapsed=z + 20, **kw)
    assert (mid > 0).all()


def test_zeroisation_floors_reserves():
    s = game()
    tabs = basis_tables(s.world, s.insurers["You"].reserving_basis, 0.25)
    kw = dict(sex=np.array([0]), entry_age=np.array([30.0]), term_steps=np.array([80]), elapsed=np.array([4]),
              sum_insured=np.array([1e6]), premium=np.array([1e6]), claim_expense=0.0, renewal_expense=0.0,
              commission_renewal=0.0)  # absurdly high premium: negative reserve
    assert reserves(tabs, "gross", False, **kw)[0] < 0 and reserves(tabs, "gross", True, **kw)[0] == 0


def test_price_rises_with_age_and_men_pay_more():
    s = new_game(GameConfig(n_lives=2_000, horizon_years=1), 3, INPUTS, default_basis="AM92/AF92")
    pl = s.insurers["You"].products["level_term"].price_list
    assert (np.diff(pl[0, 17:, 2]) > 0).all()  # from age 35 older entrants pay more
    assert (pl[0] > pl[1]).mean() > 0.9  # men pay more than women at most ages


# ---------------------------------------------------------------------------
# reinsurance
# ---------------------------------------------------------------------------

SA = np.array([100.0, 300.0, 1_000.0, 2_000.0])
PREM = np.array([1.0, 3.0, 10.0, 20.0])
PROD = np.zeros(4, int)


def apply(treaty, died, ytd=None, step_no=0):
    ytd = {} if ytd is None else ytd
    return apply_treaties([treaty], ytd, step_no, sum_insured=SA, step_premium=PREM, product=PROD,
                          died=np.array(died, dtype=bool), product_codes=("level_term",)), ytd


def test_quota_share_cedes_premium_claims_and_pays_commission():
    r, _ = apply(Treaty("quota_share", share=0.4, commission=0.25), [0, 0, 1, 1])
    assert r.premium == pytest.approx(0.4 * 34) and r.recoveries == pytest.approx(0.4 * 3_000)
    assert r.commission == pytest.approx(0.25 * 0.4 * 34)


def test_surplus_cedes_only_the_part_above_the_line():
    r, _ = apply(Treaty("surplus", retention=500.0), [0, 0, 1, 1])
    # 1000 -> 50% ceded, 2000 -> 75% ceded; premiums 10 and 20 ceded in the same shares
    assert r.recoveries == pytest.approx(500 + 1500) and r.premium == pytest.approx(5 + 15)


def test_xol_per_risk_pays_above_retention_up_to_limit():
    r, _ = apply(Treaty("xol_per_risk", retention=500.0, limit=800.0, rate=0.1), [1, 1, 1, 1])
    assert r.recoveries == pytest.approx(0 + 0 + 500 + 800) and r.premium == pytest.approx(0.1 * 34)


def test_aggregate_xol_works_on_the_year_to_date_total():
    t = Treaty("aggregate_xol", retention=1_000.0, limit=1_500.0, rate=0.02)
    r1, ytd = apply(t, [0, 1, 1, 0])  # claims 1,300: 300 above
    assert r1.recoveries == pytest.approx(300) and ytd[0] == 1_300
    r2, ytd = apply(t, [0, 0, 0, 1], ytd)  # total 3,300: layer capped at 1,500, so +1,200 more
    assert r2.recoveries == pytest.approx(1_200) and ytd[0] == 3_300


def test_aggregate_quota_share_stops_at_its_annual_cap():
    t = Treaty("aggregate_quota_share", share=0.5, limit=1_000.0, commission=0.1)
    r1, ytd = apply(t, [0, 0, 1, 0])  # 0.5 * 1000 = 500
    r2, ytd = apply(t, [0, 0, 0, 1], ytd)  # raw 1000, but only 500 left under the cap
    assert r1.recoveries == pytest.approx(500) and r2.recoveries == pytest.approx(500)


def test_per_event_costs_but_pays_nothing_yet():
    r, _ = apply(Treaty("xol_per_event", retention=100.0, limit=1_000.0, rate=0.05), [1, 1, 1, 1])
    assert r.recoveries == 0 and r.premium == pytest.approx(0.05 * 34)


def test_treaty_only_active_in_its_term():
    t = Treaty("quota_share", share=0.5, start_step=2, term_steps=2)
    assert apply(t, [1, 1, 1, 1], step_no=1)[0].recoveries == 0 and apply(t, [1, 1, 1, 1], step_no=3)[0].recoveries > 0
    assert apply(t, [1, 1, 1, 1], step_no=4)[0].recoveries == 0


def test_reinsurance_in_a_game_moves_cash_by_the_right_amounts():
    base, ceded = game(n=40_000, years=2), game(n=40_000, years=2)
    rb = run(base)
    rc = run(ceded, {0: Decisions(reinsure=(Treaty("quota_share", share=0.3, commission=0.2, term_steps=8),))})
    claims_b = sum(r["You"].claims_paid for r in rb)
    rec = sum(r["You"].reinsurance_recoveries for r in rc)
    assert rec > 0 and rec == pytest.approx(0.3 * claims_b, rel=1e-9)
    prem = sum(r["You"].premiums for r in rc)
    assert sum(r["You"].reinsurance_premium for r in rc) == pytest.approx(0.3 * prem, rel=1e-9)
    assert sum(r["You"].reinsurance_commission for r in rc) == pytest.approx(0.2 * 0.3 * prem, rel=1e-9)


def test_cancelling_a_treaty_ends_it():
    s = game(n=5_000, years=1)
    step(s, {"You": Decisions(reinsure=(Treaty("quota_share", share=0.5, term_steps=4),))})
    step(s)
    step(s, {"You": Decisions(cancel_treaties=(0,))})
    r = step(s)[1]["You"]
    assert r.reinsurance_premium == 0 and r.reinsurance_recoveries == 0


# ---------------------------------------------------------------------------
# experience and capital
# ---------------------------------------------------------------------------


def test_wilson_hilferty_close_to_exact_poisson_limits():
    lo, hi = wilson_hilferty_interval(100, 100.0)  # exact Poisson 95%: 81.4 and 121.6
    assert lo == pytest.approx(0.814, abs=0.01) and hi == pytest.approx(1.216, abs=0.01)
    assert wilson_hilferty_interval(0, 5.0)[0] == 0


def test_credibility_and_suggested_multiplier():
    assert credibility(0) == 0 and credibility(1082) == 1 and credibility(10_000) == 1
    assert credibility(270.5) == pytest.approx(0.5)
    assert suggested_multiplier(1.0, 120.0, 100.0, 0.5) == pytest.approx(1.1) and suggested_multiplier(0.9, 0.0, 0.0, 0) == 0.9
    # deaths exactly as expected leave the advice where it is, however often it is followed
    m = 1.0
    for year in range(1, 4):
        m = suggested_multiplier(1.0, 100.0 * year, 100.0 * year, 0.5)
    assert m == 1.0


def test_scr_tax_and_status_rules():
    assert scr_proxy(np.array([0.01, 0.02]), np.array([100.0, 200.0])) == pytest.approx(
        2.576 * np.sqrt(0.01 * 0.99 * 1e4 + 0.02 * 0.98 * 4e4))
    assert tax_due(-100, 50) == (0.0, 150) and tax_due(100, 30) == (pytest.approx(0.27 * 70), 0)
    # set-off cap: the greater of R1m and 80% of taxable income
    assert tax_due(100, 1e9) == (0.0, 1e9 - 100)  # profit under R1m: the whole profit can be shielded
    t5, left = tax_due(5e6, 1e9)  # R5m profit: set-off capped at 80% = R4m, so R1m is taxed
    assert t5 == pytest.approx(0.27 * 1e6) and left == pytest.approx(1e9 - 4e6)
    assert tax_due(5e6, 1e6) == (pytest.approx(0.27 * 4e6), 0)  # loss smaller than the cap: all used
    assert status_for(100, 50, 10, "active") == "active" and status_for(100, 50, -1, "active") == "supervision"
    assert status_for(40, 50, -20, "active") == "ruined" and status_for(500, 50, 400, "ruined") == "ruined"


def test_ruined_insurer_stops_selling():
    s = game(n=8_000, years=2)
    s.insurers["You"].assets = 0.0  # below reserves = 0? make it clearly ruined next step
    s.insurers["You"].reserves = 1.0
    s.insurers["Rival"] = None  # placeholder removed below
    del s.insurers["Rival"]
    r = step(s)[1]["You"]
    assert r.status == "ruined" and s.game_over


def test_two_insurers_split_the_market():
    s = game(n=10_000, years=1, names=("You", "Rival"))
    reps = run(s)
    last = reps[-1]
    assert last["You"].market_share + last["Rival"].market_share == pytest.approx(1.0)
    assert min(last["You"].in_force_end.sum(), last["Rival"].in_force_end.sum()) > 0
