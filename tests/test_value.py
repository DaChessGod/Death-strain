"""Embedded value (value.py): the book adds value when priced with a margin, destroys it when underpriced."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402
from deathstrain.value import company_values, embedded_value  # noqa: E402

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}


def _play(margin):
    game_api.new_game(json.dumps(CFG))
    game_api.step(json.dumps({"marketing_budget": 1_000_000, "sign_broker": True, "channels_on": {"broker": True, "direct": True},
                              "products": {"level_term": {"assumptions": {**json.loads(game_api.setup_view())["products"]["level_term"]["assumptions"], "margin": margin}}}}))
    for _ in range(3):
        game_api.step("{}")
    return game_api.G["market"].state


def test_margin_adds_value_and_values_are_finite():
    st = _play(0.15)
    e = embedded_value(st, "You")
    assert e["pvfp"] > 0 and abs(e["ev"] - (e["free_assets"] + e["pvfp"])) < 1e-6
    vals = company_values(st)
    assert set(vals) == set(st.insurers) and all(v == v for v in vals.values())


def test_underpriced_book_is_worth_less():
    hi, lo = embedded_value(_play(0.15), "You"), embedded_value(_play(-0.3), "You")
    assert lo["pvfp"] < hi["pvfp"]
