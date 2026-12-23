"""Tests for bots.py and the market premium (week 4).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import copy
import dataclasses

import numpy as np
import pytest

from deathstrain.bots import HABITS, STYLE_ORDER, Bot, BotSpec, default_rivals, make_pricer, new_market_game, vary_startups
from deathstrain.overview import market_overview
from deathstrain.game_state import BasisChoice, Decisions, Report, YearEnd, ShareReport
from deathstrain.market import market_premium
from deathstrain.sim import new_game
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

INPUTS = load_world_inputs()


@pytest.fixture(scope="module")
def pricer():
    return make_pricer(new_game(GameConfig(n_lives=5_000, horizon_years=1), 1, INPUTS))


def year_end_report(m, step=3, **kw):
    return Report(step=step, insurer=0, year_end=YearEnd(suggested_m=m), **kw)


def test_naive_bot_opens_once_and_keeps_its_basis(pricer):
    bot = Bot(BotSpec("N", "naive", margin=0.10))
    d0 = bot.decide(None, pricer)
    assert d0.pricing_basis == BasisChoice("SA85-90 light", 1.0)
    assert d0.products["level_term"].price_list.shape == (2, 48, 3)
    assert bot.decide(Report(step=0, insurer=0), pricer) == Decisions()
    d = bot.decide(year_end_report(1.4), pricer)  # the yearly review refreshes prices, but a bad A/E does not move the basis
    assert d.pricing_basis.multiplier == 1.0 and bot.m == 1.0 and "level_term" in d.products


def test_credibility_bot_reprices_to_the_suggested_multiplier_only_past_its_band(pricer):
    bot = Bot(BotSpec("C", "credibility", margin=0.10, reprice_band=0.03))
    p0 = bot.decide(None, pricer).products["level_term"].price_list
    assert bot.decide(year_end_report(1.02), pricer).pricing_basis.multiplier == 1.0  # inside the band
    d = bot.decide(year_end_report(1.30), pricer)
    assert d.pricing_basis.multiplier == 1.30 and bot.m == 1.30
    assert (d.products["level_term"].price_list > p0).all()


def test_bot_margin_and_age_tilt_move_prices(pricer):
    plain = Bot(BotSpec("P", margin=0.10)).decide(None, pricer).products["level_term"].price_list
    fat = Bot(BotSpec("F", margin=0.20)).decide(None, pricer).products["level_term"].price_list
    tilt = Bot(BotSpec("T", margin=0.10, age_tilt=((18, 40, 0.8),))).decide(None, pricer).products["level_term"].price_list
    assert (fat > plain).all()
    assert tilt[:, 0, :] == pytest.approx(plain[:, 0, :] * 0.8) and (tilt[:, 40:, :] == plain[:, 40:, :]).all()


def test_decisions_depend_only_on_the_bots_own_report_not_on_how_many_rivals(pricer):
    """A bot's decisions are the same whether it is the only rival or one of ten, given the same own Report."""
    base = year_end_report(1.25)
    rivals = {f"R{i}": {"level_term": np.full((2, 48, 3), 1.0 + i)} for i in range(10)}
    crowded = dataclasses.replace(base, rival_premiums=rivals)
    a, b = Bot(BotSpec("C", "credibility")), Bot(BotSpec("C", "credibility"))
    a.decide(None, pricer), b.decide(None, pricer)
    da, db = a.decide(base, pricer), b.decide(crowded, pricer)
    assert da.pricing_basis == db.pricing_basis and (da.products["level_term"].price_list == db.products["level_term"].price_list).all()
    assert Bot.decide.__code__.co_varnames[:3] == ("self", "report", "pricer")  # no State in the signature


def test_ruined_bot_does_nothing(pricer):
    bot = Bot(BotSpec("C", "credibility"))
    bot.decide(None, pricer)
    assert bot.decide(Report(step=5, insurer=0, status="ruined"), pricer) == Decisions()


def test_market_premium_is_the_hand_average_and_says_no_market_when_empty():
    a, b, c = (np.full((2, 48, 3), v) for v in (10.0, 20.0, 60.0))
    mp = market_premium({"A": {"level_term": a}, "B": {"level_term": b}, "C": {"level_term": c}})
    assert mp["mean"][0, 5, 1] == pytest.approx(30.0) and mp["median"][0, 5, 1] == 20.0 and mp["n_rivals"] == 3
    b2 = b.copy(); b2[0, 5, 1] = np.nan  # one rival does not price this cell
    mp = market_premium({"A": {"level_term": a}, "B": {"level_term": b2}, "C": {"level_term": c}})
    assert mp["mean"][0, 5, 1] == pytest.approx(35.0) and mp["mean"][1, 5, 1] == pytest.approx(30.0)
    assert market_premium({}) is None and market_premium({"A": {}}) is None


def test_default_market_is_4_incumbents_and_8_startups_all_distinct():
    r = default_rivals()
    assert sum(x.entry == "incumbent" for x in r) == 4 and sum(x.entry == "startup" for x in r) == 8
    assert len({x.name for x in r}) == 12 and len({(x.kind, x.margin, x.multiplier, x.broker, x.direct, x.age_tilt) for x in r}) == 12
    bigger = default_rivals(6, 14)
    assert len(bigger) == 20 and len({x.name for x in bigger}) == 20


@pytest.fixture(scope="module")
def played():
    m = new_market_game(GameConfig(n_lives=40_000, horizon_years=3), 7, INPUTS, ("You",), warmup_years=2)
    at_start = copy.deepcopy(m.state.policies)
    start_reports = m.play()
    while not m.state.game_over:
        m.play()
    return m, at_start, start_reports


def test_incumbents_have_books_when_the_player_arrives(played):
    m, at_start, _ = played
    s = m.state
    assert s.start_step == 8 and s.step == s.config.n_steps == 20
    inc = {r.spec.name for r in m.bots.values() if r.spec.entry == "incumbent"}
    ids = {s.insurers[n].id for n in inc}
    held = np.isin(at_start.insurer[at_start.in_force], list(ids))
    assert len(inc) == 4 and held.sum() > 100 and held.all()  # only incumbents held policies at the start
    assert (at_start.insurer[at_start.in_force] != s.insurers["You"].id).all()


def test_game_with_twelve_bots_and_a_player_runs_and_is_consistent(played):
    m, _, reports = played
    s = m.state
    assert len(s.insurers) == 13 and len(reports) == 13
    s.check()
    assert sum(1 for i in s.insurers.values() if i.status != "ruined") >= 1


def test_each_report_carries_rivals_published_lists_but_not_its_own(played):
    m, _, reports = played
    rep = reports["You"]
    assert "You" not in rep.rival_premiums and len(rep.rival_premiums) == 12
    assert market_premium(rep.rival_premiums)["n_rivals"] == 12
    assert "Karoo Life" not in reports["Karoo Life"].rival_premiums


def test_ruined_insurers_drop_out_of_the_market_premium():
    m = new_market_game(GameConfig(n_lives=10_000, horizon_years=1), 2, INPUTS, ("You",), warmup_years=1)
    m.state.insurers["Baobab Life"].status = "ruined"
    rep = m.play()["You"]
    assert "Baobab Life" not in rep.rival_premiums and market_premium(rep.rival_premiums)["n_rivals"] == 11


def test_reviewable_bot_opens_reviewable_and_raises_premiums_only_after_a_loss(pricer):
    bot = Bot(BotSpec("R", "naive", "incumbent", reviewable=True))
    assert bot.decide(None, pricer).reviewable == {"level_term": True}
    loss = Report(step=3, insurer=1, year_end=YearEnd(suggested_m=1.0, profit_after_tax=-1e6))
    assert bot.decide(loss, pricer).review == {"level_term": 0.10}
    profit = Report(step=7, insurer=1, year_end=YearEnd(suggested_m=1.0, profit_after_tax=1e6))
    assert bot.decide(profit, pricer).review == {}
    plain = Bot(BotSpec("P", "naive", "incumbent"))
    assert plain.decide(None, pricer).reviewable == {} and plain.decide(loss, pricer).review == {}


# --- stage 5A: rivals with habits, that can fail ------------------------------------------------------------------

def _quarter(step, sold=0.0, profit=None, cover=3.0, status="active", cap=60e6, lost=0):
    ye = None if profit is None else YearEnd(suggested_m=1.0, profit_after_tax=profit)
    return Report(step=step, insurer=0, new_business=np.array([sold, 0.0]), year_end=ye, cover_ratio=cover, status=status,
                  lost_sales=lost, shares=ShareReport(market_cap=cap))


def _year(bot, pricer, sold, profit=1e6, **kw):
    """Four quarters selling `sold` in all; returns the decisions after the year-end report."""
    n = len(bot.history)
    for i in range(3):
        bot.decide(_quarter(n + i, sold / 4, **kw), pricer)
    return bot.decide(_quarter(n + 3, sold / 4, profit=profit, **kw), pricer)


def _opened(pricer, **spec):
    bot = Bot(BotSpec("X", **spec))
    bot.decide(None, pricer)
    return bot


def test_a_rival_short_of_its_plan_pushes_in_its_own_style(pricer):
    hawk = _opened(pricer, style="hawk", margin=0.10)
    _year(hawk, pricer, 400)
    assert hawk.margin == pytest.approx(0.07)
    brand = _opened(pricer, style="brand", marketing_budget=2e6)
    assert _year(brand, pricer, 400).marketing_budget == pytest.approx(2.6e6)
    broker = _opened(pricer, style="broker", commission=0.55)
    d = _year(broker, pricer, 400)
    assert broker.commission == pytest.approx(0.63) and d.products["level_term"].assumptions.commission_initial == pytest.approx(0.63)
    steady = _opened(pricer, margin=0.10)
    _year(steady, pricer, 400)
    assert steady.margin == pytest.approx(0.085) and steady.plan == pytest.approx(432)


def test_low_cover_retrenches_and_a_good_year_harvests(pricer):
    low = _opened(pricer, margin=0.10, marketing_budget=1e6)
    _year(low, pricer, 2000, cover=1.2)
    assert (low.margin, low.marketing, low.commission) == pytest.approx((0.14, 6e5, 0.45)) and low.plan == pytest.approx(1600)
    good = _opened(pricer, margin=0.10)
    _year(good, pricer, 2000)
    assert good.margin == pytest.approx(0.115)


def test_owners_rescue_at_most_twice_and_not_a_company_worth_little(pricer):
    bot = _opened(pricer)
    bot.history = []
    short = dataclasses.replace(_quarter(0, cover=1.0, cap=60e6), scr=15e6, assets=20e6, reserves_end=5e6)
    assert [bot.decide(dataclasses.replace(short, step=i), pricer).issue_shares > 0 for i in range(3)] == [True, True, False]
    poor = _opened(pricer)
    assert poor.decide(dataclasses.replace(short, shares=ShareReport(market_cap=29e6)), pricer).issue_shares == 0  # under 60% of R50m


def test_four_weak_quarters_in_a_row_close_a_start_up_but_not_an_incumbent(pricer):
    bot = _opened(pricer)
    for i in range(3):
        assert not bot.decide(_quarter(i, status="supervision"), pricer).close
    bot.decide(_quarter(3), pricer)  # one good quarter starts the count again
    closes = [bot.decide(_quarter(4 + i, status="supervision"), pricer) for i in range(4)]
    assert [d.close for d in closes] == [False, False, False, True]
    assert closes[-1].channels_on == {"broker": False, "direct": False} and closes[-1].marketing_budget == 0
    assert bot.decide(_quarter(8, status="run_off"), pricer) == Decisions()
    old = _opened(pricer, entry="incumbent")
    assert not any(old.decide(_quarter(i, status="supervision"), pricer).close for i in range(8))


def test_the_seed_sets_how_start_ups_differ():
    a, b, c = (vary_startups(default_rivals(), s) for s in (3, 3, 4))
    assert a == b and a != c
    for base, got in zip(default_rivals(), a):
        if base.entry == "incumbent":
            assert got == base
        else:
            habits = HABITS[got.style]
            assert got.name == base.name and got.age_tilt == base.age_tilt
            for field, key in (("margin", "margin"), ("marketing_budget", "marketing"), ("commission", "commission"), ("first_plan", "plan")):
                assert habits[key][0] <= getattr(got, field) <= habits[key][1]


def test_every_start_up_gets_every_style_over_enough_games():
    seen = {}
    for seed in range(40):
        for r in vary_startups(default_rivals(), seed):
            if r.entry == "startup":
                seen.setdefault(r.name, set()).add(r.style)
    assert all(styles == set(STYLE_ORDER) for styles in seen.values())


def test_a_closed_rival_sells_nothing_still_pays_claims_and_is_left_out_of_published_prices():
    m = new_market_game(GameConfig(n_lives=40_000, horizon_years=4), 7, INPUTS, ("You",), warmup_years=1)
    for _ in range(4):
        m.play()
    name = "Protea Life"  # an incumbent: a book big enough to have deaths in six quarters
    m.play({name: Decisions(close=True, channels_on={"broker": False, "direct": False}, marketing_budget=0.0)})
    m.bots[name].closed = True
    ins = m.state.insurers[name]
    assert ins.status == "run_off" and (m.state.policies.in_force & (m.state.policies.insurer == ins.id)).any()
    claims = 0.0
    for _ in range(6):
        r = m.play()
        assert sum(r[name].new_business) == 0 and r[name].status == "run_off" and name not in r["You"].rival_premiums
        claims += r[name].claims_paid
    assert claims > 0
    assert market_overview(m.state, "You")["rivals"][name]["products"] == []
