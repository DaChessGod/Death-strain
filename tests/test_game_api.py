"""Browser game API (web/py/game_api.py): new game, step, save and replay give the same game."""
import pytest
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}


def test_save_replays_exactly():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    game_api.step(json.dumps({"marketing_budget": 200_000}))
    a = json.loads(game_api.summary())
    save = game_api.save()
    game_api.new_game(json.dumps({**CFG, "seed": 9}))
    b = json.loads(game_api.load_save(save))
    assert a == b


def test_unknown_decision_field_rejected():
    game_api.new_game(json.dumps(CFG))
    try:
        game_api.step('{"nonsense": 1}')
    except ValueError as e:
        assert "unsupported" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_full_decisions_apply_and_show_in_setup_view():
    game_api.new_game(json.dumps(CFG))
    v = json.loads(game_api.setup_view())
    assert v["first_set_up"]
    a = {**v["products"]["level_term"]["assumptions"], "margin": 0.3}
    game_api.step(json.dumps({
        "products": {"level_term": {"assumptions": a}}, "marketing_budget": 300_000, "hire": {"underwriter": 1},
        "reinsure": [{"kind": "quota_share", "share": 0.3, "commission": 0.2, "limit": None}],
        "uw_menu": {"simplified": 0.0}}))
    v2 = json.loads(game_api.setup_view())
    assert not v2["first_set_up"] and v2["marketing_budget"] == 300_000
    assert v2["treaties"][0]["kind"] == "quota_share" and v2["hires_arriving"]["underwriter"] == 1
    assert v2["products"]["level_term"]["rates_term20"]["male"][0] > v["products"]["level_term"]["rates_term20"]["male"][0]


def test_market_profit_test_and_log():
    game_api.new_game(json.dumps(CFG))
    mv = json.loads(game_api.market_view())
    assert mv["rate_ages"] == [25, 35, 45, 55] and mv["segments"]
    pt = json.loads(game_api.profit_test("level_term", 0, 40, 20, 500_000, 2))
    assert pt["metrics"]["npv"] == pt["metrics"]["npv"] and pt["stresses"] and pt["capital"]
    game_api.step("{}")
    game_api.step("{}")
    rows = json.loads(game_api.log())
    assert [r["n"] for r in rows] == [1, 2] and rows[0]["premiums"] > 0  # starter plan sells


def test_impact_preview_changes_nothing_and_reacts_to_price():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    game_api.step("{}")
    before = game_api.summary()
    base = json.loads(game_api.impact_preview("{}"))
    assert base["refused"] is None and base["cover"]["before"] == base["cover"]["after"]
    assert base["profit_point"]["before"]["premium"] == base["profit_point"]["after"]["premium"]
    a = json.loads(game_api.setup_view())["products"]["level_term"]["assumptions"]
    dear = json.loads(game_api.impact_preview(json.dumps({"products": {"level_term": {"assumptions": {**a, "margin": a["margin"] + 0.2}}}})))
    assert dear["rates"]["after"][0] > dear["rates"]["before"][0]
    assert dear["share"]["after"] < dear["share"]["before"]  # dearer rates, smaller share of sales
    loan = json.loads(game_api.impact_preview(json.dumps({"hire": {"underwriter": 2}})))
    assert loan["one_offs"] > 0 and loan["cover"]["after"]["free_assets"] < loan["cover"]["before"]["free_assets"]
    bad = json.loads(game_api.impact_preview(json.dumps({"fire": {"underwriter": 999}})))
    assert bad["refused"]
    assert game_api.summary() == before


def test_new_business_value_matches_policies_sold():
    game_api.new_game(json.dumps(CFG))
    assert json.loads(game_api.new_business())["n"] == 0
    for _ in range(3):
        game_api.step("{}")
    nb = json.loads(game_api.new_business())
    rows = json.loads(game_api.log())
    assert nb["n"] == rows[-1]["new_business"] > 0
    assert abs(nb["annual_premium"]) > 0 and nb["totals"]["premiums"] > 0


def test_new_business_npv_needs_level_1():
    game_api.new_game(json.dumps(CFG))
    for _ in range(3):
        game_api.step("{}")
    assert "npv" not in json.loads(game_api.new_business())
    game_api.G["market"].state.insurers["You"].products["level_term"].model_level = 1
    nb = json.loads(game_api.new_business())
    assert "npv" in nb and nb["margin"] is not None


def test_heatmap_comes_from_the_industry_statistics_edition_which_ages_until_bought_again():
    game_api.new_game(json.dumps(CFG))
    first = json.loads(game_api.market_view())
    assert first["stats"]["available"] and first["stats"]["age_years"] == 0 and first["stats"]["fee"] > 0  # free first edition
    for _ in range(3):
        game_api.step("{}")
    old = json.loads(game_api.market_view())
    assert old["stats"]["age_years"] == 0.75 and old["segments"] == first["segments"]  # the map did not move
    assert sum(r["in_force"] for r in old["rivals"].values()) > sum(r["in_force"] for r in first["rivals"].values())  # rivals are live
    game_api.step(json.dumps({"buy_research": ["industry_stats"]}))  # bought in Q4: the valuation team is busy, so it waits a quarter
    game_api.step("{}")
    fresh = json.loads(game_api.market_view())
    assert fresh["stats"]["age_years"] <= 0.25 and fresh["segments"] != first["segments"]  # a new edition is a new picture


def test_rate_view_and_the_rate_outlook_report():
    """The rate picture is free; the outlook (forecast fan) appears the quarter after it is bought."""
    import pytest
    game_api.new_game(json.dumps(CFG))
    v = json.loads(game_api.rate_view())
    assert v["asset_yield"] == pytest.approx(v["short_rate"] + v["asset_spread"]) and v["outlook"] is None
    assert "rate_outlook" in json.loads(game_api.setup_view())["choices"]["research"]
    game_api.step(json.dumps({"buy_research": ["rate_outlook"]}))
    game_api.step("{}")
    v = json.loads(game_api.rate_view())
    fc = v["outlook"]
    assert fc is not None and len(fc["mean"]) == 20 and all(lo <= m <= hi for lo, m, hi in zip(fc["p10"], fc["mean"], fc["p90"]))
    assert v["history"] and json.loads(game_api.log())[-1]["asset_yield"] > 0


def test_rating_decision_flows_through_the_game():
    game_api.new_game(json.dumps(CFG))
    game_api.step(json.dumps({"marketing_budget": 1_000_000, "rating": {"direct": True, "broker": False}, "uw_menu": {"full": 0.0}}))
    v = json.loads(game_api.setup_view())
    assert v["rating"] == {"broker": False, "direct": True} and v["ops_info"]["rate_cap"] > 1
    game_api.step("{}")
    assert json.loads(game_api.last_report())["rated"] >= 0


def test_table_stats_lists_every_table_with_rates_per_1000():
    game_api.new_game(json.dumps(CFG))
    t = json.loads(game_api.table_stats())
    assert set(t["tables"]) == set(json.loads(game_api.setup_view())["bases"])
    heavy, light = t["tables"]["SA85-90 heavy"]["male"]["45"][0], t["tables"]["SA85-90 light"]["male"]["45"][0]
    assert heavy > light > 0


def test_interest_sensitivity_lower_i_gives_higher_premium_and_reserve():
    game_api.new_game(json.dumps(CFG))
    v = json.loads(game_api.setup_view())
    a, pb, rb = v["products"]["level_term"]["assumptions"], v["pricing_basis"], v["reserving_basis"]
    s = json.loads(game_api.interest_sensitivity(json.dumps(a), json.dumps(pb), json.dumps(rb)))
    assert s["steps"] == [-0.01, 0.0, 0.01]
    assert s["premium"][0] > s["premium"][1] > s["premium"][2] > 0
    assert s["reserve"][0] > s["reserve"][1] > s["reserve"][2]


def test_niche_price_and_marketing_aim():
    """Age-band price factors scale only those ages, and an aim shifts direct reach to its band."""
    import numpy as np
    game_api.new_game(json.dumps(CFG))
    base = json.loads(game_api.setup_view())
    assert len(base["age_bands"]) == 4 and base["marketing_age"] == [0.25] * 4 and len(base["products"]["level_term"]["band_rates"]) == 4
    d = game_api.decisions_from({"products": {"level_term": {"price_age_scale": [0.9, 1, 1, 1.1]}}, "marketing_age": [0.1, 0.1, 0.1, 0.7]})
    pl = d.products["level_term"].price_list
    plain = game_api.decisions_from({"products": {"level_term": {"price_scale": 1.0}}}).products["level_term"].price_list
    ages = np.arange(18, 66)
    assert np.allclose(pl[:, ages < 30], plain[:, ages < 30] * 0.9) and np.allclose(pl[:, (ages >= 30) & (ages < 50)], plain[:, (ages >= 30) & (ages < 50)])
    assert np.allclose(pl[:, ages >= 50], plain[:, ages >= 50] * 1.1)
    with pytest.raises(ValueError):
        game_api.decisions_from({"products": {"level_term": {"price_age_scale": [1, 1, 1]}}})
    game_api.step(json.dumps({"marketing_age": [0.1, 0.1, 0.1, 0.7], "marketing_budget": 300000}))
    assert json.loads(game_api.setup_view())["marketing_age"] == [0.1, 0.1, 0.1, 0.7]


def _run(quarters, decisions=None, **cfg):
    game_api.new_game(json.dumps({"n_lives": 20_000, "seed": 1, **cfg}))
    for i in range(quarters):
        game_api.step(json.dumps((decisions or {}).get(i, {})))
    return json.loads(game_api.log())


def test_ranking_switches_table_once_at_quarter_13():
    rows = _run(14)
    assert [r["table"] for r in rows] == ["startup"] * 12 + ["full"] * 2
    assert [r["n"] for r in rows if r["switch_soon"]] == [11, 12]
    assert [r["n"] for r in rows if r["switched"]] == [13]
    for r in rows:
        assert r["rank"] == r[f"rank_{r['table']}"] and r["n_ranked"] == r[f"n_{r['table']}"]
        assert 1 <= r["rank_startup"] <= r["n_startup"] <= r["n_full"]
        assert r["score"] == pytest.approx(r["value_created"] + 50e6)  # the player's own opening capital


def test_no_sales_means_no_rank():
    rows = _run(1, {0: {"marketing_budget": 0, "sign_broker": False, "note": "open nothing"}})
    assert not rows[0]["sold"] and rows[0]["rank"] is None and rows[0]["rank_full"] is None and not rows[0]["overtook"]


def test_full_mode_is_one_constant(monkeypatch):
    monkeypatch.setattr(game_api, "RANK_MODE", "full")
    r = _run(1)[0]
    assert r["table"] == "full" and not r["switch_soon"] and not r["switched"]


def test_an_old_save_is_refused_with_a_plain_message():
    with pytest.raises(ValueError, match="older version of the game"):
        game_api.load_save(json.dumps({"version": 1, "config": {}, "history": []}))


def test_setup_view_shows_team_workload_and_finished_projects():
    game_api.new_game(json.dumps({"seed": 1, "n_lives": 20_000}))
    assert json.loads(game_api.setup_view())["work"]["played"] is False
    game_api.step("{}")
    game_api.step(json.dumps({"projects": ["model_upgrade"], "buy_research": ["expense_survey"]}))
    w = json.loads(game_api.setup_view())["work"]
    assert w["played"] and w["teams"]["used"] == {"valuation": 1, "pricing": 0, "product": 0} and "underwriters" in w["use"]
    assert [x["kind"] for x in w["done"][0]["items"]] == ["model_upgrade"]
    assert [(x["kind"], x["name"], x["ahead"]) for x in w["queue"]] == [("report", "expense_survey", 0)]
