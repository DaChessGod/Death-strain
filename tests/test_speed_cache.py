"""The per-step memo of the trait multiplier must not change any result (Claude-written, 13 Dec 2026)."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web" / "py"))
import game_api  # noqa: E402
from deathstrain import mortality  # noqa: E402


def _run(prebuilt: bool, cache_off: bool):
    cfg = json.dumps({"n_lives": 20_000, "seed": 7})
    orig = mortality.clear_trait_cache
    if cache_off:  # a memo that is emptied on every use is the old, uncached behaviour
        mortality._TRAIT_CACHE = _Null()
    try:
        if prebuilt:
            game_api.prebuild(cfg)
        out = [game_api.new_game(cfg)] + [game_api.step("{}") for _ in range(3)]
    finally:
        mortality._TRAIT_CACHE = {}
        mortality.clear_trait_cache = orig
    return out


class _Null(dict):
    def get(self, *a, **k):
        return None

    def __setitem__(self, *a):
        pass


def test_memo_and_prebuild_do_not_change_results():
    plain = _run(False, True)
    assert _run(False, False) == plain
    assert _run(True, False) == plain


def test_prebuilt_world_is_used_once():
    cfg = json.dumps({"n_lives": 10_000, "seed": 2})
    game_api.prebuild(cfg)
    assert game_api._pre.get("key")
    game_api.new_game(cfg)
    assert not game_api._pre
