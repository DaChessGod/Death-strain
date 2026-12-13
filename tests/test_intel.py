"""Tests for broker commission in the market and the stage 5 reports (intel.py).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from deathstrain.intel import broker_survey, competitor_intel, price_sensitivity
from deathstrain.market import MarketAssumptions, commission_factor
from deathstrain.policies import CHANNELS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 60_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 2}


def test_commission_factor_is_one_at_the_market_average_and_rises_with_commission_within_limits():
    ma = MarketAssumptions()
    assert commission_factor(ma, 0.5, 0.5) == pytest.approx(1.0)
    assert commission_factor(ma, 0.55, 0.5) == pytest.approx(1.1 ** ma.beta_commission)
    assert commission_factor(ma, 5.0, 0.5) == ma.comm_clip
    assert commission_factor(ma, 0.01, 0.5) == pytest.approx(1 / ma.comm_clip)


def _broker_policies(bump):
    game_api.new_game(json.dumps(CFG))
    mk = game_api.G["market"]
    st = mk.state
    bot = next(i for i in st.insurers.values() if i.name == "Karoo Life")
    if bump:
        for ln in bot.products.values():
            ln.assumptions = replace(ln.assumptions, commission_initial=0.7)
    start = len(st.policies)
    for _ in range(4):
        mk.play({"You": __import__("deathstrain.game_state", fromlist=["Decisions"]).Decisions()})
    pol = st.policies
    ix = np.arange(len(pol)) >= start
    return int(((pol.insurer == bot.id) & ix & (pol.channel == CHANNELS["broker"])).sum())


def test_paying_brokers_more_wins_more_broker_business():
    assert _broker_policies(True) > _broker_policies(False)


@pytest.fixture(scope="module")
def game():
    game_api.new_game(json.dumps(CFG))
    mk = game_api.G["market"]
    from deathstrain.game_state import Decisions
    for _ in range(4):
        mk.play({"You": Decisions()})
    return mk.state


def test_broker_survey_ranks_by_commission_and_gives_a_range(game):
    ins = game.insurers["You"]
    r = broker_survey(game, ins, game.step)
    lo, hi = r["range"]
    assert lo < r["beta"] < hi
    rows = r["finding"]["found"]["rows"]
    assert rows and [float(x[1].strip("%")) for x in rows] == sorted([float(x[1].strip("%")) for x in rows], reverse=True)
    assert "10%" in r["finding"]["means"] and r["finding"]["stale_after"] == 4


def test_broker_survey_offers_to_match_the_market_when_you_pay_less(game):
    ins = game.insurers["You"]
    for ln in ins.products.values():
        ln.assumptions = replace(ln.assumptions, commission_initial=0.2)
    use = broker_survey(game, ins, game.step)["finding"]["use"]
    assert use and use["decision"] == "pricing" and use["prefill"]["commission_initial"] > 0.2


def test_competitor_intel_lists_every_rival_and_finds_the_thinnest_band(game):
    r = competitor_intel(game, game.insurers["You"], game.step)
    rows = r["finding"]["found"]["rows"]
    assert len(rows) == len(game.insurers) - 1 and 0 <= r["gap_band"] < 4
    assert "Underwriting menu" in r["finding"]["found"]["cols"]
    bot = next(i for i in game.insurers.values() if i.name == "Karoo Life")
    bot.factor_pricing = {"loadings": {"smoker": {"1": 1.6}}, "norm": 1.0, "step": game.step}
    rows = competitor_intel(game, game.insurers["You"], game.step)["finding"]["found"]["rows"]
    assert any("smoker" in row[-1] for row in rows)
    bot.factor_pricing = None


def test_price_sensitivity_is_negative_and_narrows_with_more_sales(game):
    bot = next(i for i in game.insurers.values() if i.name == "Karoo Life")
    r = price_sensitivity(game, bot, game.step)
    est = [e for e in r["elasticity"] if e is not None]
    assert est and all(e < 0 for e in est)
    rel = []
    for row in r["finding"]["found"]["rows"]:
        if " to " in row[4]:
            lo, hi = (float(x) for x in row[4].replace("−", "-").split(" to "))
            rel.append((int(row[1].replace(",", "")), (hi - lo) / abs(float(row[3]))))
    assert len(rel) >= 2
    rel.sort()
    assert rel[-1][1] < rel[0][1]  # more sales, a narrower range relative to the estimate


def test_player_can_buy_the_reports_and_they_open_after_digestion():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    game_api.step(json.dumps({"buy_research": ["broker_survey"]}))
    for _ in range(4):
        game_api.step("{}")
    ins = game_api.G["market"].state.insurers["You"]
    assert "broker_survey" in ins.research_findings
    v = json.loads(game_api.setup_view())
    assert any(f["key"] == "broker_survey" for f in v["findings"]) and "price_sensitivity" in v["adv_info"]["fees"]
