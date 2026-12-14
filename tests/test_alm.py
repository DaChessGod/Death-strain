"""Economic scenarios and the asset-liability matching study (alm.py, research stage 7).
Claude-assisted (14 Dec 2026). Logged in docs/AUTHORSHIP.md."""

import json
import math
import sys
from pathlib import Path

import pytest

from deathstrain import alm
from deathstrain.game_state import Decisions
from deathstrain.sim import apply_decisions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}


class _Ins:
    def __init__(self, strategy="cash"):
        self.asset_strategy, self.res_duration, self.reserves, self.assets = strategy, 8.0, 10e6, 30e6
        self.annual_cost, self.scr = 2e6, 15e6


def test_duration_comes_from_revaluing_at_two_rates():
    v = lambda i: 100.0 * math.exp(-8.0 * i)  # a liability with duration 8
    assert alm.reserve_duration(v, 0.04) == pytest.approx(8.0, rel=0.01)
    assert alm.reserve_duration(lambda i: 0.0, 0.04) == 0.0


def test_matching_cuts_the_interest_scr_and_adds_to_mortality_scr_in_quadrature():
    cash, matched = _Ins("cash"), _Ins("matched")
    assert alm.interest_scr(matched) == pytest.approx(alm.interest_scr(cash) * (1 - alm.AA.hedge))
    assert alm.combine_scr(3.0, type("X", (), {"asset_strategy": "cash", "res_duration": 0.0, "reserves": 0.0})()) == pytest.approx(3.0)
    assert alm.combine_scr(30e6, cash) == pytest.approx(math.hypot(30e6, alm.interest_scr(cash)))


def test_a_rate_fall_hurts_cash_more_than_matched_and_inflation_hurts_costs():
    fall_c = alm.scenario_effect(_Ins("cash"), -0.03, 0.0, 2e6)
    fall_m = alm.scenario_effect(_Ins("matched"), -0.03, 0.0, 2e6)
    assert fall_c["total"] < fall_m["total"]
    assert fall_c["reserve"] > 0 and fall_c["assets"] == 0
    assert alm.scenario_effect(_Ins(), 0.0, 0.05, 2e6)["cost"] == pytest.approx(0.1e6)


def _play(n, **dec):
    for i in range(n):
        game_api.step(json.dumps(dec if i == 0 else {}))
    return game_api.G["market"].state


def test_scenarios_then_study_then_strategy_follow_the_gates():
    game_api.new_game(json.dumps(CFG))
    st = _play(1)
    ins = st.insurers["You"]
    with pytest.raises(ValueError, match="scenario report first"):
        apply_decisions(st, ins, Decisions(projects=("alm_study",)), st.step)
    with pytest.raises(ValueError, match="needs an asset-liability matching study"):
        apply_decisions(st, ins, Decisions(asset_strategy="matched"), st.step)
    game_api.step(json.dumps({"buy_research": ["economic_scenarios"]}))
    for _ in range(3):
        game_api.step("{}")
    assert "economic_scenarios" in ins.research_findings
    card = ins.research_findings["economic_scenarios"]["card"]
    assert len(card["found"]["rows"]) == len(alm.SCENARIOS) and card["use"]["prefill"]["project"] == "alm_study"
    game_api.step(json.dumps({"projects": ["alm_study"]}))
    for _ in range(3):
        game_api.step("{}")
    assert "alm_study" in ins.research_findings
    game_api.step(json.dumps({"asset_strategy": "matched"}))
    assert ins.asset_strategy == "matched"
    v = json.loads(game_api.setup_view())
    assert v["alm"]["strategy"] == "matched" and v["alm"]["have_study"]


def test_duration_is_measured_at_a_year_end_and_the_scr_stays_at_or_above_the_floor():
    game_api.new_game(json.dumps(CFG))
    st = _play(4)
    bot = max((i for i in st.insurers.values() if i.kind != "human"), key=lambda i: i.reserves)
    assert 1.0 < bot.res_duration <= alm.AA.max_duration
    assert all(i.scr >= st.world.sim.scr_floor for i in st.insurers.values())
    assert bot.annual_cost > 0
