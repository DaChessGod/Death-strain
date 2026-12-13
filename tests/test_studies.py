"""Tests for studies.py: the own mortality investigation and external mortality data (research stage 2).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from deathstrain.experience import credibility
from deathstrain.game_state import Decisions
from deathstrain.policies import EXIT_REASONS
from deathstrain.sim import apply_decisions
from deathstrain.studies import SA, Exposure, breakdown_rows, exposure, grade, mix, relevance

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 40_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}


def fake_policies():
    """Four policies from entry step 0: a death in step 2, a lapse exiting at step 3, one in force, one entering at step 5."""
    n = 4
    return SimpleNamespace(
        entry_q=np.array([0, 0, 0, 5]), exit_q=np.array([2, 3, -1, -1]),
        exit_reason=np.array([EXIT_REASONS["death"], EXIT_REASONS["lapse"], 0, 0]), sex=np.zeros(n, int), entry_age=np.full(n, 30.0),
        channel=np.zeros(n, int), uw=np.array([0, 1, 2, 0]), sum_insured=np.full(n, 1e6), insurer=np.zeros(n, int))


def q_table(q=0.01):
    return np.full((2, 48, 80), q)


def test_exposure_counts_steps_and_deaths_to_the_date():
    e = exposure(fake_policies(), np.ones(4, bool), q_table(), as_at=6, spy=4)
    assert e.n.tolist() == [3, 3, 6, 1]  # death in step 2 exposes steps 0-2; lapse exiting at 3 exposes 0-2; in force 0-5; new one step 5
    assert e.expected.tolist() == pytest.approx([0.03, 0.03, 0.06, 0.01]) and e.A == 1
    early = exposure(fake_policies(), np.ones(4, bool), q_table(), as_at=2, spy=4)  # before the death: it is still exposed, not dead
    assert early.A == 0 and early.n.tolist() == [2, 2, 2] and early.expected.sum() == pytest.approx(0.06)


def test_policy_year_split_adds_up_and_the_death_sits_in_year_one():
    e = exposure(fake_policies(), np.ones(4, bool), q_table(), as_at=10, spy=4)
    assert e.year_exp.sum() == pytest.approx(e.expected.sum()) and e.year_act[:, 0].sum() == 1 and e.year_act.sum() == 1
    rows = breakdown_rows(e)
    assert rows[0][0] == "All policies" and any(r[0] == "Policy year 1" for r in rows)


def test_thin_cells_are_not_read():
    rows = breakdown_rows(exposure(fake_policies(), np.ones(4, bool), q_table(), as_at=6, spy=4))
    assert rows[0][3] == "too few deaths"  # 0.13 expected deaths


def test_relevance_is_one_for_the_same_mix_and_falls_as_the_mix_differs():
    def book(uw, band, n=200):
        z = np.zeros(n)
        return Exposure(z, np.ones(n), z, np.full(n, band), z.astype(int), z.astype(int), np.full(n, uw), z, np.zeros((n, 4)), np.zeros((n, 4)))
    a, b, c = book(0, 0), book(0, 0), book(2, 3)
    assert relevance(a, b) == pytest.approx(1.0) and relevance(a, c) == pytest.approx(0.0)
    assert mix(a).sum() == pytest.approx(2.0)
    assert grade(0.9) == "High" and grade(0.75) == "Medium" and grade(0.5) == "Low"


# ---- in the game ------------------------------------------------------------

def run_to(steps, raw_at=None):
    game_api.new_game(json.dumps(CFG))
    raw_at = raw_at or {}
    for k in range(steps):
        game_api.step(json.dumps(raw_at.get(k, {})))
    return game_api.G["market"].state


def enough_deaths(n=200.0):
    """The game here is small: give the book the expected deaths the gate asks for."""
    game_api.G["market"].state.insurers["You"].exp_cum.expected_n = np.array([n / 2, n / 2])


def findings():
    return {f["key"]: f for f in json.loads(game_api.setup_view())["findings"]}


def test_industry_data_is_empty_until_the_market_is_two_years_old_then_pools_real_books():
    run_to(2, {1: {"buy_research": ["mortality_study"]}})
    f = findings()["ext_mortality_study"]
    assert "No data yet" in f["found"]["rows"][0][0]
    st = run_to(14, {12: {"buy_research": ["mortality_study"]}})
    f = findings()["ext_mortality_study"]
    assert f["found"]["cols"][0] == "Cut" and f["found"]["rows"][0][0] == "All policies"
    pool = st.insurers["You"].research_findings["mortality_study"]["data"]
    assert pool["expected"] > 0 and pool["grade"] in ("High", "Medium", "Low") and pool["range"][0] <= pool["ae"] <= pool["range"][1]


def test_reinsurer_data_needs_a_treaty_and_is_free_with_one():
    st = run_to(8)
    with pytest.raises(ValueError, match="treaty"):
        apply_decisions(st, st.insurers["You"], Decisions(buy_research=("mortality_data_reinsurer",)), st.step)
    game_api.step(json.dumps({"reinsure": [{"kind": "quota_share", "share": 0.2}]}))
    before = game_api.G["market"].state.insurers["You"].assets
    game_api.step(json.dumps({"buy_research": ["mortality_data_reinsurer"]}))
    assert "ext_mortality_data_reinsurer" in findings()
    assert json.loads(game_api.setup_view())["adv_info"]["fees"]["mortality_data_reinsurer"] == 0


def test_rival_block_costs_money_and_pools_one_rivals_book():
    run_to(8)
    game_api.step(json.dumps({"buy_research": ["mortality_data_rival"]}))
    f = findings()["ext_mortality_data_rival"]
    assert f["found"]["rows"][0][0] == "All policies" and f["stale_after"] == 8


def test_own_study_is_a_valuation_project_and_blends_with_pooled_data():
    st = run_to(12, {9: {"buy_research": ["mortality_data_rival"]}})
    enough_deaths()
    game_api.step(json.dumps({"projects": ["own_mortality_study"]}))
    for _ in range(4):
        if "own_mortality_study" in findings():
            break
        game_api.step("{}")
    assert "own_mortality_study" in findings()
    ins = game_api.G["market"].state.insurers["You"]
    s = ins.research_findings["own_mortality_study"]["summary"]
    z = s["z"]
    assert 0 <= z <= 1 and s["blended"] == pytest.approx(z * s["ae"] + (1 - z) * s["complement"]) if np.isfinite(s["ae"]) else True
    card = findings()["own_mortality_study"]
    assert card["use"]["decision"] == "pricing" and card["use"]["prefill"]["multiplier"] == pytest.approx(s["m_suggested"], abs=1e-3)
    assert any(r[0] == "Credibility Z" for r in card["found"]["rows"]) and any(r[0].startswith("Pooled:") for r in card["found"]["rows"])


def test_without_external_data_the_complement_is_the_pricing_basis():
    run_to(9)
    enough_deaths()
    game_api.step(json.dumps({"projects": ["own_mortality_study"]}))
    for _ in range(4):
        if "own_mortality_study" in findings():
            break
        game_api.step("{}")
    s = game_api.G["market"].state.insurers["You"].research_findings["own_mortality_study"]["summary"]
    assert s["complement"] == 1.0
    assert credibility(1082) == 1.0 and SA.min_expected > 0
