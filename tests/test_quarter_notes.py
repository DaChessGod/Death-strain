"""quarter_notes.py: what a report points out, and what finished projects changed (through the browser game API)."""
import json
import sys
from pathlib import Path

import pytest

from deathstrain import quarter_notes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}


def _report(n):
    st = game_api.G["market"].state
    return st.history[st.start_step + n - 1].reports[game_api.PLAYER]


def test_profit_drivers_add_up_to_the_change_in_profit():
    game_api.new_game(json.dumps(CFG))
    for _ in range(4):
        game_api.step("{}")
    r, p = _report(4), _report(3)
    total = sum(d for _, d in quarter_notes.profit_drivers(r, p))
    assert total == pytest.approx(game_api.profit_of(r) - game_api.profit_of(p), abs=0.01)


def test_quarter_report_says_what_got_worse_and_where_to_look():
    game_api.new_game(json.dumps(CFG))
    assert json.loads(game_api.quarter_report()) is None
    game_api.step("{}")
    game_api.step(json.dumps({"marketing_budget": 0}))
    game_api.step("{}")
    q = json.loads(game_api.quarter_report(3))
    assert q["n"] == 3 and "rival_premiums" not in q["report"]
    for item in q["worse"]:
        assert item["title"] and item["why"] and item["check"] and item["look"]
    assert json.loads(game_api.quarter_report(1))["n"] == 1
    with pytest.raises(ValueError):
        game_api.quarter_report(9)


def test_finished_project_shows_before_and_after_and_survives_a_reload():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    v = json.loads(game_api.setup_view())
    a = {**v["products"]["level_term"]["assumptions"], "margin": 0.35}
    game_api.step(json.dumps({"products": {"level_term": {"assumptions": a}}}))
    for _ in range(3):
        game_api.step("{}")
    done = json.loads(game_api.completions())
    item = next(i for d in done for i in d["items"] if i["kind"] == "reprice")
    rows = {r["what"]: r for r in item["rows"]}
    margin = rows["Level term profit margin"]
    assert margin["after"] == pytest.approx(0.35) and margin["before"] != margin["after"]
    assert any("rate per R1 000" in w for w in rows)
    save = game_api.save()
    game_api.load_save(save)
    assert json.loads(game_api.completions()) == done
