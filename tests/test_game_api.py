"""Browser game API (web/py/game_api.py): new game, step, save and replay give the same game."""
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
