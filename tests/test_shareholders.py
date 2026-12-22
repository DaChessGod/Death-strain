"""Embedded value, share price, dividends, share issues and the board (shareholders.py).

Claude-assisted (13 Dec 2026), "Build share price and market cap" thread. Hand values are worked in the comments.
"""

import copy
from dataclasses import replace

import numpy as np
import pytest

from deathstrain.bots import Bot, BotSpec, default_rivals, new_market_game
from deathstrain.game_state import Decisions, Report, ShareReport, Shareholding, YearEnd
from deathstrain.shareholders import (
    apply_shareholder_levers, board_fires, embedded_value, justified_p_ev, lapse_loaded_rate, maintenance_cost,
    max_dividend, outstanding_years,
    runoff_annuity, solvency_factor, update_price, year_returns,
)
from deathstrain.sim import new_game, step
from deathstrain.state import GameConfig
from deathstrain.valuation import build_basis_tables, reserves
from loaders.world import load_world_inputs

INPUTS = load_world_inputs()


def test_runoff_annuity_by_hand():
    # n = 2 at 12%: v + (1/2) v^2 = 0.892857 + 0.398597
    assert runoff_annuity(2, 0.12) == pytest.approx(1 / 1.12 + 0.5 / 1.12 ** 2)
    assert runoff_annuity(1, 0.12) == pytest.approx(1 / 1.12)
    assert runoff_annuity(0, 0.12) == 0.0


def test_embedded_value_by_hand():
    # NW 50m, V_held 10m, V_BE -4m, SCR 2m, n = 2, i = 8.5%, RDR 12%, tax 27%
    r = embedded_value(50e6, 10e6, -4e6, 2e6, 2, 0.085)
    a = 1 / 1.12 + 0.5 / 1.12 ** 2
    assert r.vif_before_costs == pytest.approx(0.73 * 14e6)
    assert r.cost_of_reserves == pytest.approx(0.73 * (0.12 - 0.085) * 10e6 * a)
    assert r.cost_of_capital == pytest.approx((0.12 - 0.085 * 0.73) * 2e6 * a)
    assert r.ev == pytest.approx(50e6 + 0.73 * 14e6 - r.cost_of_reserves - r.cost_of_capital)
    assert r.ev == pytest.approx(r.net_worth + r.vif)


def test_justified_p_ev_and_the_payout_teaching_point():
    # RoEV 15%, payout 50%: g = min(7.5%, 6%) = 6%, Gordon 9% / 6% = 1.5, a quarter believed: 1 + 0.125
    assert justified_p_ev(0.15, 0.5) == pytest.approx((1.125, 0.06))
    # RoEV 10% < CoE: paying everything out (g = 0) is 10/12, keeping it all (g = 6%) 4/6
    assert justified_p_ev(0.10, 1.0)[0] == pytest.approx(1 + 0.25 * (0.10 / 0.12 - 1))
    assert justified_p_ev(0.10, 0.0)[0] == pytest.approx(1 + 0.25 * (0.04 / 0.06 - 1))
    # RoEV 20% > CoE: keeping profit is worth more than paying it out
    assert justified_p_ev(0.20, 0.0)[0] > justified_p_ev(0.20, 1.0)[0]
    # the Gordon multiple is clipped to -1..3 and the target to 0.7..1.4
    assert justified_p_ev(-0.3, 0.0)[0] == 0.7 and justified_p_ev(0.9, 0.0)[0] == 1.4
    assert justified_p_ev(float("nan"), 0.0) == (1.0, 0.0)


def test_lapse_loaded_rate_matches_an_explicit_lapse_decrement():
    assert lapse_loaded_rate(0.12, 0.08) == pytest.approx(0.217391, abs=1e-6)
    # one 10-year policy, quarterly steps, nothing paid on a lapse: value it step by step with the lapse written out
    w, G, S, dt = 0.08, 900.0, 250_000.0, 0.25
    basis = load_world_inputs().bases["SA85-90 light"]
    tabs = build_basis_tables(basis, 1.0, lapse_loaded_rate(0.12, w), dt)
    v, stay, q = 1.12 ** -dt, (1 - w) ** dt, tabs.q_step[1, 40 - 18]
    hand = 0.0
    for k in reversed(range(40)):  # premium at the start, then lapses, then a death benefit at the end of the step
        hand = -G * dt + v * stay * (q[k] * S + (1 - q[k]) * hand)
    got = reserves(tabs, "gross", False, sex=[1], entry_age=[40], term_steps=[40], elapsed=[0], sum_insured=[S],
                   premium=[G], claim_expense=0.0, renewal_expense=0.0, commission_renewal=0.0)
    assert got[0] == pytest.approx(hand, abs=1e-9)


def test_maintenance_cost_by_hand():
    rows = [dict(renewal=3e5, claim=1e5, overhead=2e6, research=4e5, interest=1e5, policy_years=500.0)] * 4
    # (1.2m + 0.4m + 0.5 x (8m - 1.6m - 0.4m)) / max(2 000, 8 000 x 1 year)
    assert maintenance_cost(rows, 0.25) == pytest.approx((1.6e6 + 3e6) / 8000)
    big = [dict(r, policy_years=5_000.0) for r in rows]
    assert maintenance_cost(big, 0.25) == pytest.approx((1.6e6 + 3e6) / 20_000)
    assert maintenance_cost([], 0.25) == 0.0


def test_solvency_factor():
    assert solvency_factor("active", float("inf")) == 1.0
    assert solvency_factor("active", 1.5) == 1.0
    assert solvency_factor("active", 1.25) == pytest.approx(0.9)
    assert solvency_factor("supervision", 0.9) == 0.5
    assert solvency_factor("ruined", 3.0) == 0.0


def test_year_returns_full_year_and_annualised_part_year():
    # a year of quarters: EV 100 -> 110 with 5 paid out and 2 raised: earnings 13, payout 5/13
    roev, business, payout = year_returns([100, 101, 103, 106, 110], [(0, 0), (5, 0), (0, 2), (0, 0)], 4)
    assert roev == pytest.approx(0.13) and payout == pytest.approx(5 / 13)
    assert business == pytest.approx(0.13)  # no spare capital: the business is the whole company
    # two quarters only: 100 -> 102, annualised (1.02)^2 - 1
    roev, _, _ = year_returns([100, 101, 102], [(0, 0), (0, 0)], 4)
    assert roev == pytest.approx(1.02 ** 2 - 1)
    assert np.isnan(year_returns([100], [], 4)[0])


def test_business_return_takes_out_what_spare_capital_earned():
    # EV 100 -> 110 over a year, 80 of it spare capital earning 6% after tax: 4.8 of the 10 is the spare
    # capital's; the business (EV 20) earned 5.2, so business RoEV = 5.2 / 20 = 26%
    roev, business, _ = year_returns([100, 0, 0, 0, 110], [(0, 0)] * 4, 4, [80, 0, 0, 0, 85], 0.06)
    assert roev == pytest.approx(0.10) and business == pytest.approx(5.2 / 20)
    # all spare capital: no business to value
    assert np.isnan(year_returns([100, 102], [(0, 0)], 4, [100, 102], 0.06)[1])


@pytest.fixture(scope="module")
def game():
    st = new_game(GameConfig(n_lives=20_000, horizon_years=3), 3, INPUTS, ("You", "Rival"))
    for _ in range(4):
        step(st)
    return st


def test_reports_carry_a_consistent_ev_and_price(game):
    r = game.history[-1].reports["You"]
    s = r.shares
    ins = game.insurers["You"]
    assert s.ev == pytest.approx(s.net_worth + s.vif)
    ops = ins.operations
    assert s.net_worth == pytest.approx(ins.assets - ins.reserves - ops.mortgage - ops.sub_loan)
    assert s.v_held == pytest.approx(ins.reserves)
    assert s.market_cap == pytest.approx(s.price * s.shares)
    assert s.shares == 10_000_000 and len(ins.shareholding.ev_history) == 5
    # the price moved halfway from last step's price to this step's fair price
    prev = game.history[-2].reports["You"].shares.price
    assert s.price == pytest.approx(prev + 0.5 * (s.fair_price - prev))
    # spare capital at face, the business at P/EV
    assert s.required_capital == pytest.approx(1.5 * ins.scr)
    assert s.spare_capital == pytest.approx(max(0.0, s.net_worth - 1.5 * ins.scr))
    assert s.business_ev == pytest.approx(s.ev - s.spare_capital)
    bv = s.business_ev * s.p_ev if s.business_ev > 0 else s.business_ev
    assert s.fair_price * s.shares == pytest.approx(max(0.0, s.spare_capital + bv) * s.solvency_factor)
    assert s.value_created == pytest.approx(s.market_cap - game.world.sim.start_capital)


def test_dividend_keeps_the_balance_sheet_and_is_capped(game):
    st = copy.deepcopy(game)  # step 4 is the first step of year 2: dividends allowed
    ins = st.insurers["You"]
    cap = max_dividend(ins)
    assert cap == pytest.approx(min(ins.free_assets, ins.assets - ins.reserves - 1.5 * ins.scr))
    with pytest.raises(ValueError, match="largest dividend"):
        step(copy.deepcopy(st), {"You": Decisions(dividend=cap * 1.01)})
    assets0, nw0 = ins.assets, ins.assets - ins.reserves
    paid, raised, new = apply_shareholder_levers(ins, 10e6, 0.0, st.step, 4)
    # assets = liabilities + equity: the cash leaves the assets, reserves are untouched, equity falls by the same
    assert (paid, raised, new) == (10e6, 0.0, 0.0)
    assert ins.assets == pytest.approx(assets0 - 10e6)
    assert ins.assets - ins.reserves == pytest.approx(nw0 - 10e6)
    assert ins.shareholding.dividends_paid == 10e6 and ins.shareholding.flow_history[-1] == (10e6, 0.0)


def test_dividend_only_after_a_year_end(game):
    st = copy.deepcopy(game)
    step(st)  # now step 5, not the first of a year
    with pytest.raises(ValueError, match="first step of a year"):
        step(st, {"You": Decisions(dividend=1.0)})


def test_share_issue_dilution_by_hand(game):
    st = copy.deepcopy(game)
    ins = st.insurers["You"]
    ins.shareholding.price = 8.0
    assets0 = ins.assets
    # raise R9m at 90% of R8 = R7.20: 1.25m new shares; 3% costs, so R8.73m arrives
    _, raised, new = apply_shareholder_levers(ins, 0.0, 9e6, st.step, 4)
    assert new == pytest.approx(1_250_000) and raised == 9e6
    assert ins.shareholding.shares == pytest.approx(11_250_000)
    assert ins.assets == pytest.approx(assets0 + 8.73e6)
    # the old holders now own 10 / 11.25 = 88.9% of the company; at a lower price the same raise dilutes more
    ins2 = st.insurers["Rival"]
    ins2.shareholding.price = 4.0
    _, _, new2 = apply_shareholder_levers(ins2, 0.0, 9e6, st.step, 4)
    assert new2 == pytest.approx(2_500_000)


def test_issue_flows_through_a_step(game):
    st = copy.deepcopy(game)
    _, reps = step(st, {"You": Decisions(issue_shares=5e6)})
    s = reps["You"].shares
    assert s.raised == 5e6 and s.new_shares == pytest.approx(5e6 / (0.9 * game.insurers["You"].shareholding.price))
    assert s.capital_raised == 5e6 and s.shares == pytest.approx(10e6 + s.new_shares)
    assert s.value_created == pytest.approx(s.market_cap - 5e6 - game.world.sim.start_capital)


def test_board_fires_a_human_under_supervision_after_a_halving():
    from deathstrain.game_state import Insurer
    ins = Insurer(0, "You", "human", status="supervision")
    ins.shareholding = Shareholding(price=4.0, price_history=[10.0, 9.0, 6.0, 4.0])
    assert board_fires(ins)
    ins.shareholding.price_history[0] = 7.9  # high 9: 4 < 4.5 still fires
    assert board_fires(ins)
    ins.shareholding.price = 5.0
    assert not board_fires(ins)
    ins.shareholding.price, ins.status = 4.0, "active"
    assert not board_fires(ins)
    ins.status, ins.kind = "supervision", "naive_bot"
    assert not board_fires(ins)


def test_fair_value_by_hand():
    from deathstrain.game_state import Insurer
    # NW 60m, SCR 10m: required 15m, spare 45m; EV 70m so business EV 25m; no history: P/EV 1
    ins = Insurer(0, "X", assets=60e6, scr=10e6)
    ins.shareholding = Shareholding(price=10.0)
    r = update_price(ins, ShareReport(net_worth=60e6, ev=70e6), 4, 100e6, 0.085)
    assert (r.spare_capital, r.business_ev, r.p_ev) == pytest.approx((45e6, 25e6, 1.0))
    assert r.fair_value == pytest.approx(70e6)
    assert r.price == pytest.approx(10 + 0.5 * (7.0 - 10))


def test_ruined_insurer_price_is_zero():
    from deathstrain.game_state import Insurer
    ins = Insurer(0, "X", status="ruined")
    r = update_price(ins, ShareReport(ev=50e6), 4, 100e6)
    assert r.price == 0.0 and r.market_cap == 0.0


def test_outstanding_years_is_weighted_by_sum_insured_and_rounded_up():
    # 40 quarters left on R1m, 8 quarters left on R3m: (10 + 3 x 2) / 4 = 4 years
    assert outstanding_years(np.array([40, 80]), np.array([0, 72]), np.array([1e6, 3e6]), 4) == 4
    assert outstanding_years(np.array([]), np.array([]), np.array([]), 4) == 0


def _bot_report(**kw):
    base = dict(step=3, insurer=0, assets=60e6, reserves_end=10e6, scr=5e6, free_assets_end=45e6,
                cover_ratio=10.0, status="active")
    base.update(kw)
    return Report(**base)


def test_bot_pays_40_percent_capped_by_cover_2():
    bot = Bot(BotSpec("B"))
    out = bot._capital(_bot_report(year_end=YearEnd(profit_after_tax=20e6)), False)
    assert out == {"dividend": pytest.approx(8e6)}
    # room by cover 2: 60 - 10 - 2 x 5 = 40m; with profit 200m the cap binds
    out = bot._capital(_bot_report(year_end=YearEnd(profit_after_tax=200e6)), False)
    assert out["dividend"] == pytest.approx(40e6)
    assert bot._capital(_bot_report(), False) == {}  # not a year end


def test_bot_issues_shares_to_cover_1_8_when_below_1_3():
    bot = Bot(BotSpec("B"))
    r = _bot_report(assets=16e6, reserves_end=10e6, scr=5e6, cover_ratio=1.2, free_assets_end=1e6, shares=ShareReport(market_cap=60e6))
    # needs 1.8 x 5 - 6 = 3m of cash after 3% costs
    assert bot._capital(r, False) == {"issue_shares": pytest.approx(3e6 / 0.97)}
    assert bot._capital(r, True) == {}


def test_game_over_when_the_board_has_fired_every_human(game):
    st = copy.deepcopy(game)
    st.insurers["You"].shareholding.fired = True
    step(st)
    assert st.game_over


def test_typed_expenses_do_not_change_the_best_estimate(game):
    selling = copy.deepcopy(game)  # spend on marketing so there is a book to value
    for _ in range(2):
        step(selling, {"You": Decisions(marketing_budget=1e6)})

    def v_best(renewal):
        st = copy.deepcopy(selling)
        line = st.insurers["You"].products["level_term"]
        line.assumptions = replace(line.assumptions, renewal_expense=renewal)
        return step(st)[1]["You"].shares.v_best

    assert v_best(0.0) == v_best(5_000.0) != 0.0


def test_p_ev_is_1_for_a_year_and_then_moves_slowly():
    st = new_game(GameConfig(n_lives=20_000, horizon_years=3), 3, INPUTS, ("You", "Rival"))
    seen = [step(st)[1]["You"].shares.p_ev for _ in range(10)]
    assert seen[:4] == [1.0] * 4
    assert all(abs(b - a) <= 0.1 + 1e-12 and 0.7 <= b <= 1.4 for a, b in zip(seen[3:], seen[4:]))


def test_established_insurers_open_with_their_extra_capital():
    market = new_market_game(GameConfig(n_lives=20_000, horizon_years=3), 3, INPUTS, ("You",))
    start = market.state.world.sim.start_capital
    for spec in default_rivals():
        if spec.entry == "incumbent":
            assert spec.capital >= 100e6
            # it is in the company: an incumbent's net worth is still of that size after its warm-up years
            ins = market.state.insurers[spec.name]
            assert ins.assets - ins.reserves > start + 0.5 * spec.capital
        else:
            assert spec.capital == 0.0
