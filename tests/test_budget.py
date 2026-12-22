"""The yearly budget (budget.py, stage 5B) and its browser API."""
import json
import sys
from pathlib import Path

import pytest

from deathstrain import budget
from deathstrain.game_state import Insurer, Report

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}
PLAN = dict(sales=1000.0, premiums=20e6, marketing=4e6, running=8e6, profit=5e6, one_off=0.0, investment=1e6)


def year(profit=5e6, marketing=4e6, running=8e6, luck=0.0, premiums=20e6) -> list:
    """Four quarterly reports adding up to the year given."""
    ledger = {"marketing": marketing / 4, "salaries_operations": running / 4}
    r = Report(step=0, insurer=0, premiums=premiums / 4, ledger=ledger, net_death_claims=luck / 4)
    # profit_of = premiums - claims paid - ... so claims paid is what makes the year's profit come out
    r.claims_paid = premiums / 4 - profit / 4
    return [r] * 4


def judged(reports, plan=PLAN, forecast=PLAN, confidence=60.0, supervised=False, ins=None, y=1):
    ins = ins or Insurer(0, "You")
    ins.shareholding.confidence = confidence
    budget.set_plan(ins, {"plan": {x: plan[x] for x in budget.PLAN_LINES}, "forecast": forecast}, y, 0, 4)
    return budget.judge(ins, y, reports, supervised), ins


def test_delivering_the_plan_and_beating_it():
    on, _ = judged(year())
    assert on["points"] == 6 and on["reasons"][0]["text"] == "You delivered your plan."
    above, _ = judged(year(profit=9e6))
    assert above["points"] == 8


def test_a_miss_costs_in_proportion_and_is_capped():
    assert judged(year(profit=5e6 - 1.5e6))[0]["points"] == pytest.approx(-10)  # half of T = R3m
    assert judged(year(profit=-20e6))[0]["points"] == -20


def test_a_terrible_claims_year_with_everything_else_on_plan_does_not_lower_confidence():
    entry, _ = judged(year(profit=5e6 - 8e6, luck=8e6))
    assert entry["points"] > 0 and entry["split"]["claims_luck"] == -8e6
    assert sum(entry["split"].values()) == pytest.approx(entry["actual"]["profit"] - PLAN["profit"])


def test_luck_is_no_longer_taken_out_after_three_bad_years_running():
    ins = Insurer(0, "You")
    points = []
    for y in (1, 2, 3):
        entry, ins = judged(year(profit=5e6 - 8e6, luck=8e6), ins=ins, y=y)
        points.append(entry["points"])
    assert points[0] > 0 and points[1] > 0 and points[2] < 0


def test_a_small_excess_of_claims_does_not_count_towards_the_three_years():
    ins = Insurer(0, "You")
    for y, luck in ((1, 2e5), (2, 2e5), (3, 8e6)):
        entry, ins = judged(year(profit=5e6 - luck, luck=luck), ins=ins, y=y)
    assert entry["points"] > 0


def test_overspending_marketing_by_half_lowers_confidence():
    assert judged(year(marketing=6e6))[0]["points"] == 6 - 15
    assert judged(year(marketing=4.6e6))[0]["points"] == 6 - 5


def test_planning_far_below_the_forecast_lowers_confidence():
    low = {**PLAN, "profit": PLAN["profit"] - 6e6}
    entry, _ = judged(year(), plan=low)
    assert entry["points"] == 8 - 8
    assert any("too easy" in r["text"] for r in entry["reasons"])


def test_two_year_ends_under_20_replaces_the_player():
    first, ins = judged(year(profit=-20e6), confidence=30, supervised=True)
    assert first["warning"] and not first["replaced"]
    second, _ = judged(year(profit=-20e6), confidence=15, ins=ins, y=2)
    assert second["replaced"]


def test_reforecast_only_in_the_third_quarter_and_once():
    ins = Insurer(0, "You")
    entry = {"plan": {x: PLAN[x] for x in budget.PLAN_LINES}, "forecast": PLAN}
    budget.set_plan(ins, entry, 1, 0, 4)
    with pytest.raises(ValueError):
        budget.set_plan(ins, {**entry, "reforecast": True}, 1, 1, 4)
    budget.set_plan(ins, {**entry, "reforecast": True}, 1, 2, 4)
    assert ins.shareholding.confidence == 57
    with pytest.raises(ValueError):
        budget.set_plan(ins, {**entry, "reforecast": True}, 1, 2, 4)


def test_an_unhappy_board_refuses_unplanned_one_off_spending():
    ins = Insurer(0, "You")
    budget.set_plan(ins, {"plan": {**{x: PLAN[x] for x in budget.PLAN_LINES}, "one_off": 1e6}, "forecast": PLAN}, 1, 0, 4)
    budget.check_one_off(ins, 1, 9e6)  # a content board lets it pass
    ins.shareholding.confidence = 30
    budget.check_one_off(ins, 1, 4e6)
    with pytest.raises(ValueError, match="board"):
        budget.check_one_off(ins, 1, 4.1e6)


def view(draft="{}"):
    return json.loads(game_api.budget_view(draft))


def test_accepting_the_forecast_is_the_default_and_replays_exactly():
    game_api.new_game(json.dumps(CFG))
    before = view()
    assert before["proposed"] and before["can_set"] and before["confidence"] == 60
    game_api.step("{}")
    v = view()
    assert not v["proposed"] and v["plan"]["premiums"] == pytest.approx(before["plan"]["premiums"])
    for _ in range(3):
        game_api.step("{}")
    v = view()
    assert v["year"] == 2 and len(v["history"]) == 1 and v["proposed"]
    end = json.loads(game_api.summary())
    save = game_api.save()
    assert "forecast" in json.loads(save)["history"][0]["budget"]
    game_api.new_game(json.dumps({**CFG, "seed": 9}))
    assert json.loads(game_api.load_save(save)) == end
    assert view() == v


def test_own_figures_are_kept_and_reforecast_costs_confidence():
    game_api.new_game(json.dumps(CFG))
    game_api.step(json.dumps({"budget": {"plan": {"marketing": 123_000.0}}}))
    assert view()["plan"]["marketing"] == 123_000.0
    game_api.step("{}")
    assert view()["can_reforecast"]
    game_api.step(json.dumps({"budget": {"reforecast": True, "plan": {}}}))
    v = view()
    assert v["confidence"] == 57 and not v["can_reforecast"] and v["plan"]["marketing"] > 123_000.0


def test_money_bar_warns_when_a_draft_breaks_the_budget():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    out = json.loads(game_api.forecast(json.dumps({"marketing_budget": 4_000_000}), 4))
    assert any("over your marketing budget" in t for t in out["over_budget"])
    assert json.loads(game_api.forecast(json.dumps({"marketing_budget": 500_000}), 4))["over_budget"] == []


def test_forecast_and_view_change_nothing():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    save, s = game_api.save(), game_api.summary()
    view(json.dumps({"marketing_budget": 2_000_000}))
    assert (game_api.save(), game_api.summary()) == (save, s)
