"""Tests for bots.py and the market premium (week 4).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import copy
import dataclasses

import numpy as np
import pytest

from deathstrain.bots import Bot, BotSpec, default_rivals, make_pricer, new_market_game
from deathstrain.game_state import BasisChoice, Decisions, Report, YearEnd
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


def test_naive_bot_opens_once_and_never_reprices(pricer):
    bot = Bot(BotSpec("N", "naive", margin=0.10))
    d0 = bot.decide(None, pricer)
    assert d0.pricing_basis == BasisChoice("SA85-90 light", 1.0)
    assert d0.products["level_term"].price_list.shape == (2, 48, 3)
    assert bot.decide(Report(step=0, insurer=0), pricer) == Decisions()
    assert bot.decide(year_end_report(1.4), pricer) == Decisions()  # a bad A/E changes nothing


def test_credibility_bot_reprices_to_the_suggested_multiplier_only_past_its_band(pricer):
    bot = Bot(BotSpec("C", "credibility", margin=0.10, reprice_band=0.03))
    p0 = bot.decide(None, pricer).products["level_term"].price_list
    assert bot.decide(year_end_report(1.02), pricer) == Decisions()  # inside the band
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
