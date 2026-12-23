"""Stage 0 (22 Dec 2026): the balance test runs, and the two faults it found stay fixed."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "web" / "py"), str(ROOT / "scripts")]
import balance_test  # noqa: E402
import game_api  # noqa: E402

from deathstrain import factors  # noqa: E402
from deathstrain.game_state import LOADING_MAX, LOADING_MIN  # noqa: E402

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}


@pytest.mark.parametrize("name", list(balance_test.STRATEGIES))
def test_every_strategy_plays_without_a_refused_quarter_and_its_save_reloads(name):
    g = balance_test.play_game((name, 1, 6, 20_000, True))
    assert g["refused"] == [] and g["reload_ok"]
    assert "Refused quarters" in balance_test.report([g], 6)


def test_extreme_cox_fits_are_held_to_the_loading_range(monkeypatch):
    """A rival adopting a loading outside 0.5 to 3.0 refused the whole quarter."""
    game_api.new_game(json.dumps(CFG))
    for _ in range(8):
        game_api.step("{}")
    state = game_api.G["market"].state
    ins = max(state.insurers.values(), key=lambda i: int(((state.policies.insurer == i.id) & (state.policies.exit_reason == 1)).sum()))
    real = factors.cox_fit

    def wild(*args, **kwargs):
        fit = real(*args, **kwargs)
        fit.beta = np.where(np.arange(fit.beta.size) % 2 == 0, 8.0, -8.0)
        fit.se = np.full(fit.beta.size, 0.01)
        return fit

    monkeypatch.setattr(factors, "cox_fit", wild)
    res = factors.cox_study(state, ins, factors.BOT_FACTORS)
    values = [x for table in res["loadings"].values() for x in table.values()]
    assert values and min(values) >= LOADING_MIN and max(values) <= LOADING_MAX


def test_a_refused_quarter_leaves_no_trace():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    before = game_api.summary()
    with pytest.raises(ValueError):
        game_api.step(json.dumps({"cox_factors": ["smoker"]}))  # no mortality study yet: the engine refuses mid-step
    assert game_api.summary() == before
    for _ in range(4):
        game_api.step("{}")
    after = game_api.summary()
    assert json.loads(game_api.load_save(game_api.save())) == json.loads(after)


def test_no_pay_round_in_the_first_quarter_of_the_player():
    game_api.new_game(json.dumps(CFG))  # a one-year warm-up: the world's clock is at a year start on day one
    for _ in range(4):
        game_api.step("{}")
        assert set(game_api.G["market"].state.insurers["You"].operations.pay.values()) == {1.0}
    game_api.step("{}")  # the first quarter of the second year
    assert game_api.G["market"].state.insurers["You"].operations.last_raise is not None
