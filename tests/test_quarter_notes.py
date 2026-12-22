"""quarter_notes.py: what a report points out, and what finished projects changed (through the browser game API)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain import quarter_notes
from deathstrain.game_state import Report
from deathstrain.quarter_notes import rival_news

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


def test_rival_news_reports_only_public_moves_closures_first_and_at_most_three():
    card = np.full((2, 48, 3), 10.0)
    def quarter(status="active", **cards):
        you = Report(step=1, insurer=0, rival_premiums=cards)
        return {"You": you, "A": Report(step=1, insurer=1), "B": Report(step=1, insurer=2, status=status),
                "C": Report(step=1, insurer=3), "D": Report(step=1, insurer=4)}
    before = quarter(A={"level_term": card}, B={"level_term": card}, C={"level_term": card}, D={"level_term": card})
    now = quarter("run_off", A={"level_term": card * 0.94}, C={"level_term": card, "funeral": card}, D={"level_term": card * 1.03})
    assert rival_news(now, before, "You", {"level_term": "Level term", "funeral": "Funeral cover"}) == [
        "B closed to new business.", "C started selling funeral cover.", "A cut its level term prices by about 6%."]
    assert rival_news(before, before, "You", {}) == []
