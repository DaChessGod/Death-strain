"""forecast.py and game_api.forecast: the expected next quarters (stage 3, part 3A). Claude-written."""
import copy
import dataclasses
import json
import pickle
import statistics
import sys
from pathlib import Path

import pytest

from deathstrain import forecast as fc
from deathstrain import rates
from deathstrain.game_state import Decisions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 60_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}
SET_UP = {"marketing_budget": 300_000, "sign_broker": True, "channels_on": {"broker": True, "direct": True}, "move_office_to": "large"}


def new(cfg=CFG, played=0):
    game_api.new_game(json.dumps(cfg))
    for i in range(played):
        game_api.step(json.dumps(SET_UP if i == 0 else {}))
    return game_api.G["market"].state


def ask(draft=None, quarters=4):
    return json.loads(game_api.forecast(json.dumps(draft or {}), quarters))


def snapshot(state):
    """The whole game as bytes, without the caches of tables the engine fills as it goes."""
    world = copy.copy(state.world)
    world.table_cache = {}
    return pickle.dumps(dataclasses.replace(state, world=world))


def test_forecast_repeats_and_changes_nothing():
    state = new(played=5)
    before = snapshot(state)
    a = ask({"marketing_budget": 600_000})
    game_api._baseline.clear()
    assert ask({"marketing_budget": 600_000}) == a
    json.loads(game_api.forecast_split(json.dumps({"marketing_budget": 600_000})))
    assert snapshot(state) == before


def test_forecasting_does_not_change_the_next_quarter():
    new(played=3)
    plain = json.loads(game_api.step("{}"))["report"]
    new(played=3)
    ask({"hire": {"underwriter": 1}})
    assert json.loads(game_api.step("{}"))["report"] == plain


def test_a_premium_review_in_a_draft_leaves_premiums_alone():
    new(played=1)
    game_api.step(json.dumps({"reviewable": {"level_term": True}}))
    for _ in range(12):
        game_api.step("{}")
    state = game_api.G["market"].state
    premiums = state.policies.premium.copy()
    draft = {"review": {"level_term": 0.05}}
    assert ask(draft)["refused"] is None
    json.loads(game_api.impact_preview(json.dumps(draft)))
    assert (state.policies.premium == premiums).all()


def test_the_future_of_rates_and_inflation_is_not_read(monkeypatch):
    state = new({**CFG, "seed": 5}, played=4)
    draft = {"marketing_budget": 500_000, "hire": {"underwriter": 1}}
    a = ask(draft)
    game_api._baseline.clear()
    k = state.step
    for name in ("path", "inflation_path", "price_index_path"):
        real = getattr(rates, name)

        def moved(*args, _real=real):
            out = _real(*args).copy()
            out[k + 1:] = out[k + 1:] * 3 + 0.2
            return out

        monkeypatch.setattr(rates, name, moved)
    assert ask(draft) == a


def test_empty_draft_gives_the_same_before_and_after():
    new(played=2)
    out = ask()
    assert out["before"] == out["after"] and out["why"] == [] and out["refused"] is None
    assert len(out["before"]["rows"]) == 4 and out["before"]["year"]["sales"] > 0
    assert ask(quarters=1)["before"]["rows"] == out["before"]["rows"][:1]


def test_set_up_forecast_uses_the_starter_plan():
    new()
    out = ask(quarters=4)
    assert out["before"]["year"]["money_out"]["marketing"] == pytest.approx(4_000_000)
    assert out["before"]["year"]["sales_broker"] > 0


def test_extra_marketing_with_one_underwriter_reports_lost_applications():
    new({**CFG, "n_lives": 200_000}, played=3)
    out = ask({"marketing_budget": 8_000_000})
    assert out["after"]["year"]["lost_sales"] > 0
    assert any(w["key"] == "lost_sales" for w in out["why"])
    assert any(w["key"] == "marketing" and w["change"] < 0 for w in out["why"])


def test_a_refused_draft_gives_the_reason_and_the_before_figures():
    new(played=2)
    out = ask({"borrow_mortgage": 1_000_000})
    assert out["refused"] and out["after"] is None and out["before"]["year"]["money_in"]["premiums"] > 0


def test_each_change_is_listed_on_its_own():
    new(played=3)
    items = json.loads(game_api.forecast_split(json.dumps({"marketing_budget": 900_000, "hire": {"underwriter": 1}})))["items"]
    assert {i["text"].split()[0] for i in items} == {"Marketing", "Hire"}
    assert all(i["profit"] < 0 for i in items if i["text"].startswith("Hire"))


def test_reinsurance_goes_through():
    new(played=1)
    out = ask({"reinsure": [{"kind": "quota_share", "share": 0.3}]})
    assert out["refused"] is None
    assert out["after"]["year"]["money_out"]["reinsurance"] > 0 and out["after"]["year"]["money_in"]["reinsurance"] > 0


def test_close_to_what_then_happens():
    """Steady play over a few small games: next-quarter sales, premiums and costs from year 2 on."""
    errors = {"sales": [], "premiums": [], "costs": []}
    inside = n = 0
    for seed in (3, 4):
        new({**CFG, "seed": seed, "n_lives": 200_000}, played=4)
        for _ in range(12):
            row = ask(quarters=1)["before"]["rows"][0]
            r = json.loads(game_api.step("{}"))["report"]
            sold, costs = sum(r["new_business"]), r["expenses"] + r["overhead"]
            errors["sales"].append(abs(row["sales"] - sold) / sold)
            errors["premiums"].append(abs(row["money_in"]["premiums"] - r["premiums"]) / r["premiums"])
            expected = sum(row["money_out"][x] for x in ("staff", "marketing", "office", "other", "one_off"))
            errors["costs"].append(abs(expected - costs) / costs)
            profit = game_api.G["log"][-1]["profit"]
            inside += row["profit_low"] <= profit <= row["profit_high"]
            n += 1
    assert statistics.median(errors["sales"]) <= 0.10
    assert statistics.median(errors["premiums"]) <= 0.05
    assert statistics.median(errors["costs"]) <= 0.05
    assert inside / n >= 0.6


def test_a_launch_fee_is_a_one_off_cost_and_the_second_half_follows():
    new(played=1)
    for _ in range(4):
        game_api.step("{}")
    out = ask({"hire": {"actuary_product": 1}})
    assert out["refused"] is None
    game_api.step(json.dumps({"hire": {"actuary_product": 1}}))
    out = ask({"launches": ["funeral"]})
    assert out["refused"] is None, out["refused"]
    before, after = out["before"]["year"]["money_out"]["one_off"], out["after"]["year"]["money_out"]["one_off"]
    fee = 3_000_000 * rates.price_index(game_api.G["market"].state)
    assert after - before == pytest.approx(fee, rel=0.05)  # both halves: the design takes two quarters
    assert any(w["key"] == "one_off" and "launch" in w["text"] for w in out["why"])


def test_opening_with_funeral_cover():
    new()
    out = ask({"first_product": "funeral"})
    assert out["refused"] is None and out["after"]["year"]["sales"] > 0
    assert out["after"]["year"]["money_in"]["premiums"] != out["before"]["year"]["money_in"]["premiums"]
    items = json.loads(game_api.forecast_split(json.dumps({"first_product": "funeral"})))["items"]
    assert [i["text"] for i in items] == ["Open with funeral"]


def test_rows_carry_what_the_help_beside_the_controls_needs():
    new(played=3)
    out = ask()["before"]
    year = out["year"]
    assert 0 < year["commission_initial"] <= year["money_out"]["commission"]
    assert year["head_office"] == pytest.approx(sum(r["head_office"] for r in out["rows"])) and year["head_office"] > 0
    # policies on the books over the year, in policy-years: between the smallest and largest quarter-end book
    books = [r["in_force"] for r in out["rows"]]
    assert 0.8 * min(books) <= year["policy_years"] <= 1.2 * max(books)


def test_a_rival_closed_to_new_business_no_longer_competes():
    state = new(played=2)
    with_rival = ask()["before"]["year"]["sales"]
    for name, ins in state.insurers.items():
        if name != game_api.PLAYER:
            ins.status = "run_off"
    game_api._baseline.clear()
    out = ask()
    assert out["before"]["year"]["sales"] > with_rival
    assert json.loads(game_api.impact_preview("{}"))["share"]["after"] == pytest.approx(1.0)


def test_changing_one_thing_at_set_up_keeps_the_rest_of_the_starter_plan():
    new()
    plan = ask()["before"]["year"]
    one = ask({"hire": {"operations": 1}})["after"]["year"]
    assert one["sales_broker"] > 0 and one["money_out"]["marketing"] == plan["money_out"]["marketing"]
    items = json.loads(game_api.forecast_split(json.dumps({"hire": {"operations": 1}})))["items"]
    assert [i["text"].split()[0] for i in items] == ["Hire"]
    # a part of the plan is dropped only when the draft says so
    none = ask({"sign_broker": False, "marketing_budget": 0, "move_office_to": None})
    assert none["refused"] is None and none["after"]["year"]["sales_broker"] == 0
    assert none["after"]["year"]["money_out"]["marketing"] == 0

    game_api.step(json.dumps({"hire": {"operations": 1}}))
    ins = game_api.G["market"].state.insurers[game_api.PLAYER]
    assert ins.operations.broker_agreement_step >= 0 and ins.marketing_budget == 1_000_000
    assert ins.operations.office_move_to == "large" or ins.operations.office_size == "large"


def test_switching_the_broker_channel_off_at_set_up_signs_no_agreement():
    new()
    game_api.step(json.dumps({"channels_on": {"broker": False, "direct": True}}))
    assert game_api.G["market"].state.insurers[game_api.PLAYER].operations.broker_agreement_step < 0
