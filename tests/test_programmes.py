"""Operations projects and the reinsurance survey (programmes.py, research stage 8). Claude-assisted (14 Dec 2026). Logged in docs/AUTHORSHIP.md."""

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain import programmes as P
from deathstrain.game_state import Decisions
from deathstrain.sim import apply_decisions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}


class _Ins:
    def __init__(self, live=()):
        self.operations = type("O", (), {"programmes": {n: 0 for n in live}})()


def test_automated_uw_frees_underwriter_time_and_only_when_live():
    units = np.array([1.0, 0.25, 0.0])
    lv = np.array(["full", "simplified", "none"], dtype=object)
    assert np.array_equal(P.uw_units(units, lv, _Ins()), units)
    out = P.uw_units(units, lv, _Ins(["automated_uw"]))
    assert out[0] == pytest.approx(1 - P.PA.uw_cut) and out[1] == 0.0


def test_running_costs_are_yearly_amounts_for_live_programmes_only():
    assert P.running_cost(_Ins(), 0.25, 1.0) == 0.0
    assert P.running_cost(_Ins(["automated_uw", "claims_management"]), 0.25, 1.0) == pytest.approx((P.PA.uw_run + P.PA.claims_run) * 0.25)


def test_a_campaign_closes_part_of_the_awareness_gap():
    assert P.brand_jump(0.2, P.PA.campaign_b0) == pytest.approx(0.2 + 0.8 * (1 - math.exp(-1)))
    assert P.brand_jump(0.2, 0.0) == 0.2


def test_programme_is_built_then_runs_and_costs_every_quarter_and_gates_hold():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    st = game_api.G["market"].state
    ins = st.insurers["You"]
    with pytest.raises(ValueError, match="own mortality investigation first"):
        apply_decisions(st, ins, Decisions(projects=("treaty_renegotiation",)), st.step)
    with pytest.raises(ValueError, match="between"):
        apply_decisions(st, ins, Decisions(brand_campaign=10.0), st.step)
    game_api.step(json.dumps({"projects": ["digital_platform", "claims_management"], "brand_campaign": 1_000_000}))
    for _ in range(6):
        game_api.step("{}")
    assert {"digital_platform", "claims_management"} <= set(ins.operations.programmes)
    rep = game_api.G["market"].last_reports["You"]
    assert rep.ledger["programmes"] == pytest.approx((P.PA.digital_run + P.PA.claims_run) * st.config.dt, rel=0.3)
    with pytest.raises(ValueError, match="already running"):
        apply_decisions(st, ins, Decisions(projects=("digital_platform",)), st.step)
    v = json.loads(game_api.setup_view())
    assert {x["key"]: x["live"] for x in v["programmes"]["items"]}["digital_platform"]


def test_reinsurance_survey_and_renegotiation_produce_cards():
    game_api.new_game(json.dumps(CFG))
    game_api.step(json.dumps({"buy_research": ["reinsurance_survey"]}))
    for _ in range(3):
        game_api.step("{}")
    ins = game_api.G["market"].state.insurers["You"]
    assert "reinsurance_survey" in ins.research_findings
    card = ins.research_findings["reinsurance_survey"]["card"]
    assert card["found"]["cols"][0] == "Treaty" and len(card["found"]["cols"]) == 5


def test_renegotiation_reprices_a_running_treaty_from_todays_book():
    from deathstrain import rates
    from deathstrain.sim import quote_book
    game_api.new_game(json.dumps(CFG))
    for _ in range(5):
        game_api.step("{}")
    st = game_api.G["market"].state
    bot = next(i for i in st.insurers.values() if i.kind != "human" and any(t.reinsurer for t in i.treaties))
    res = P.renegotiate(st, bot, st.step, quote_book, rates.prime(st, st.step))
    assert res["finding"]["found"]["rows"] and all(t.reinsurer for t in bot.treaties)
