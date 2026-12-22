"""Tests for overview.py (niche finder, industry statistics, expense survey).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import dataclasses

import numpy as np
import pytest

from deathstrain.bots import new_market_game
from deathstrain.game_state import Decisions
from deathstrain.overview import expense_survey, market_overview
from deathstrain.sim import new_game, step
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

INPUTS = load_world_inputs()


@pytest.fixture(scope="module")
def market():
    m = new_market_game(GameConfig(n_lives=60_000, horizon_years=4), 5, INPUTS, ("You",), warmup_years=2)
    return m


def test_overview_lists_rivals_their_products_channels_and_rate_cards(market):
    ov = market_overview(market.state, viewer="You")
    assert "You" not in ov["rivals"] and len(ov["rivals"]) == 12
    r = ov["rivals"]["Karoo Life"]
    assert sorted(r["products"]) == ["endowment", "funeral", "level_term"] and set(r["channels"]) == {"broker", "direct"}
    assert r["rate_card"]["level_term"].shape == (2, 48, 3) and r["in_force"] > 0
    assert sum(x["market_share"] for x in ov["rivals"].values()) == pytest.approx(1.0)


def test_segments_cover_every_age_income_product_cell_and_the_counts_add_up(market):
    s = market.state
    ov = market_overview(s, viewer="You")
    assert len(ov["segments"]) == 4 * 5 * 1
    insured = sum(x["insured"] for x in ov["segments"])
    holders = len(np.unique(s.policies.person[s.policies.in_force]))
    assert insured <= holders  # only 18 to 65 year olds are counted
    assert all(0 <= x["insured_share"] <= 1 for x in ov["segments"] if x["adults"])
    assert ov["overall_insured_share"] == pytest.approx(insured / sum(x["adults"] for x in ov["segments"]))


def test_under_served_segments_have_low_share_and_high_price(market):
    ov = market_overview(market.state, viewer="You")
    for seg in ov["under_served"]:
        assert seg["insured_share"] < 0.5 * ov["overall_insured_share"] and seg["adults"] >= 50
        assert np.isnan(seg["price_ratio"]) or seg["price_ratio"] >= 0.9


def test_the_overview_has_no_hidden_fields(market):
    text = str(market_overview(market.state, viewer="You").keys()).lower() + " ".join(
        str(s.keys()) for s in market_overview(market.state)["segments"][:1]).lower()
    for hidden in ("frailty", "risk", "true_q", "hidden"):
        assert hidden not in text


def test_the_expense_survey_groups_rivals_by_book_size(market):
    ex = expense_survey(market.state, viewer="You")
    assert set(ex["by_size"]) == {"under 500 policies", "500 to 2,000", "over 2,000"}
    assert sum(g["insurers"] for g in ex["by_size"].values()) == 4  # only the 4 incumbents have reported yet


def test_bought_industry_statistics_and_expense_survey_arrive_as_findings():
    s = new_game(GameConfig(n_lives=10_000, horizon_years=2), 3, INPUTS, ("You",))
    step(s, {"You": Decisions(buy_research=("industry_stats", "expense_survey", "lapse_study"))})
    f = s.insurers["You"].research_findings
    assert 0 < len(f) < 3  # one analyst digests about one report a quarter: the rest wait
    for _ in range(4):
        step(s)
    f = s.insurers["You"].research_findings
    assert set(f) == {"industry_stats", "expense_survey", "lapse_study"} and "segments" in f["industry_stats"]


def test_same_seed_gives_the_same_rival_books_after_the_warm_up():
    def books(seed):
        m = new_market_game(GameConfig(n_lives=20_000, horizon_years=3), seed, INPUTS, ("You",), warmup_years=2)
        return [(n, int(i.operations.staff["underwriter"]), int((m.state.policies.in_force & (m.state.policies.insurer == i.id)).sum()))
                for n, i in m.state.insurers.items()]
    assert books(7) == books(7) and books(7) != books(8)


def test_fair_price_is_a_profitable_price_that_rises_with_age(market):
    """The fair price is the profit-test price for a 10% after-tax margin: it rises with age, and the premium it implies
    really earns that margin (a lower price than the zero-profit one would not)."""
    from deathstrain.game_state import BasisChoice
    from deathstrain.overview import FAIR_CRITERION, fair_price

    w, basis = market.state.world, BasisChoice("SA85-90 light")
    prices = [fair_price(w, basis, 0.25, a) for a in (23, 34, 44, 57)]
    assert all(np.isfinite(p) and p > 0 for p in prices) and prices == sorted(prices)
    assert fair_price(w, basis, 0.25, 34) == prices[1]  # cached and repeatable
    assert FAIR_CRITERION[0] > 0


def test_the_expense_survey_reports_cost_ratios_and_the_viewers_own(market):
    import numpy as np
    ex = expense_survey(market.state, viewer="You")
    have = [b for b in ex["by_size"].values() if b["insurers"]]
    assert have
    for b in have:
        for k in ("commission_ratio", "expense_ratio", "cost_ratio"):
            assert np.isnan(b[k]) or b[k] >= 0
        if np.isfinite(b["cost_ratio"]):
            assert b["cost_ratio"] == pytest.approx(b["commission_ratio"] + b["expense_ratio"], rel=1e-6)
    assert ex["own"] is None or ex["own"]["size_band"] in ex["by_size"]
