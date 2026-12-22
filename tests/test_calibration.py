"""Tests for the balance calibration: funeral lapses, upkeep of extra products and start-up characters.

Claude-written (23 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain import operations
from deathstrain.lapses import LapseAssumptions, base_rates

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402


def test_a_funeral_policy_lapses_at_the_funeral_rate_whatever_the_channel():
    la = LapseAssumptions()
    w = base_rates(la, np.array([0, 1, 0]), np.array([0, 1, 2]), np.array([True, True, False]))
    assert w == pytest.approx([la.w_funeral[0], la.w_funeral[1], la.w_broker[2]])


def _with_products(n: int):
    line = type("Line", (), {"status": "live"})
    ready = type("Line", (), {"status": "ready"})
    return type("Ins", (), {"products": {**{i: line for i in range(n)}, "waiting": ready}})


def test_every_product_on_sale_beyond_the_first_costs_upkeep():
    assert [operations.extra_products(_with_products(n)) for n in (0, 1, 3)] == [0, 0, 2]
    assert 2 * operations.OpsAssumptions().product_upkeep == 1_600_000.0


def test_a_book_of_new_funeral_policies_closes_the_quarter():
    game_api.new_game(json.dumps({"seed": 2, "n_lives": 40_000, "horizon_years": 5}))
    for i in range(3):
        game_api.step(json.dumps({"first_product": "funeral", "marketing_budget": 1_000_000, "sign_broker": True,
                                  "channels_on": {"broker": True, "direct": True}} if i == 0 else {}))
    assert np.isfinite(game_api.G["log"][-1]["market_cap"])
