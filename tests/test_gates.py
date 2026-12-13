"""Gates that keep research a decision all game (docs/research-projects.md section 9): analyst time, fees that scale with the book,
data gates on own studies. Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain.game_state import Decisions
from deathstrain.operations import OpsAssumptions
from deathstrain.sim import apply_decisions
from deathstrain.studies import SA, mortality_gate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}
OA = OpsAssumptions()


def test_fees_are_a_base_plus_a_share_of_the_yearly_premium_and_the_reinsurer_data_stays_free():
    base = OA.research_fee("industry_stats", 0.0)
    assert OA.research_fee("industry_stats", 0.0, 50e6) == pytest.approx(base + OA.fee_scale * 50e6)
    assert OA.research_fee("lapse_survey", 400_000.0, 10e6) == pytest.approx(400_000.0 + OA.fee_scale * 10e6)
    assert OA.research_fee("mortality_data_reinsurer", 0.0, 50e6) == 0.0


def test_a_report_bought_in_q4_waits_for_the_valuation_team_then_opens():
    game_api.new_game(json.dumps(CFG))
    for _ in range(3):
        game_api.step("{}")  # steps 0-2 played; the next is Q4 (valuation team on the year end)
    game_api.step(json.dumps({"buy_research": ["rate_outlook"]}))
    assert "rate_outlook" not in game_api.G["market"].state.insurers["You"].research_findings
    v = json.loads(game_api.setup_view())
    assert v["reports_waiting"] == ["rate_outlook"] and v["queue_names"] == ["rate_outlook"]
    st = game_api.G["market"].state
    with pytest.raises(ValueError, match="already waiting"):
        apply_decisions(st, st.insurers["You"], Decisions(buy_research=("rate_outlook",)), st.step)
    game_api.step("{}")
    assert "rate_outlook" in st.insurers["You"].research_findings


def test_one_actuary_digests_about_one_report_a_quarter():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    game_api.step(json.dumps({"buy_research": ["rate_outlook", "expense_survey", "industry_stats"]}))
    got = set(game_api.G["market"].state.insurers["You"].research_findings)
    assert len(got & {"rate_outlook", "expense_survey", "industry_stats"}) < 3


def test_own_mortality_study_needs_expected_deaths_and_a_refit_needs_more_data():
    game_api.new_game(json.dumps(CFG))
    for _ in range(2):
        game_api.step("{}")
    st = game_api.G["market"].state
    ins = st.insurers["You"]
    assert not mortality_gate(ins)["ok"] and "needs 50 expected deaths" in mortality_gate(ins)["why"]
    with pytest.raises(ValueError, match="expected deaths"):
        apply_decisions(st, ins, Decisions(projects=("own_mortality_study",)), st.step)
    ins.exp_cum.expected_n = np.array([40.0, 40.0])
    assert mortality_gate(ins)["ok"]
    ins.research_findings["own_mortality_study"] = {"card": {}, "summary": {"expected": 80.0}}
    g = mortality_gate(ins)
    assert not g["ok"] and g["need"] == pytest.approx(80.0 * (1 + SA.refit_growth)) and "refit" in g["why"]
    ins.exp_cum.expected_n = np.array([60.0, 60.0])
    assert mortality_gate(ins)["ok"]


def test_the_page_shows_what_each_gate_needs():
    game_api.new_game(json.dumps(CFG))
    v = json.loads(game_api.setup_view())
    assert v["gates"]["own_mortality_study"]["need"] == SA.min_deaths and not v["gates"]["own_mortality_study"]["ok"]
    assert v["adv_info"]["fees"]["industry_stats"] >= v["adv_info"]["base_fees"]["industry_stats"] and v["adv_info"]["fee_scale"] == OA.fee_scale
