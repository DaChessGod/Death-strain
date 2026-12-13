"""Tests for engine/deathstrain/game_state.py (state.py part 2).

Claude-assisted draft (13 Dec 2026), to be reviewed by Devon. Logged in docs/AUTHORSHIP.md.
Structural tests only: no actuarial oracle values.
"""

import numpy as np
import pytest

from deathstrain.game_state import (
    BasisChoice, Decisions, DebugReport, Experience, Insurer, Operations, PricingAssumptions,
    ProductDecision, ProductLine, ProfitCriterion, Report, State, YearEnd, YearRecord,
    empty_price_list, PRICE_AGES, PRICE_TERMS, ROLES,
)
from deathstrain.policies import Policies
from deathstrain.state import GameConfig, People


def make_state(**kw) -> State:
    people = People.empty(10)
    ins = Insurer(id=0, name="You", assets=30e6, scr=2e6)
    return State(config=GameConfig(n_lives=10), seed=1, people=people, policies=Policies.empty(),
                 insurers={"You": ins}, **kw)


def test_price_list_shape_matches_ages_and_terms():
    assert empty_price_list().shape == (2, PRICE_AGES.size, len(PRICE_TERMS))
    assert PRICE_AGES[0] == 18 and PRICE_AGES[-1] == 65


def test_fresh_state_checks_out_and_time_helpers():
    s = make_state()
    s.check()
    assert s.year == 0 and s.t == 0 and not s.is_year_end_step
    s.step = 3
    assert s.year == 0 and s.is_year_end_step  # quarterly: step 3 ends year 0
    s.step = 4
    assert s.year == 1 and s.t == 1.0


def test_copy_is_independent():
    s = make_state()
    c = s.copy()
    c.insurers["You"].assets = 1.0
    c.insurers["You"].operations.staff["actuary_valuation"] = 5
    assert s.insurers["You"].assets == 30e6
    assert s.insurers["You"].operations.staff["actuary_valuation"] == 0


def test_free_assets_formula_with_building_and_loans():
    ins = Insurer(id=0, name="A", assets=100.0, reserves=40.0, scr=20.0)
    assert ins.free_assets == 40.0  # 100 - 40 - 20
    assert ins.cover_ratio == 3.0
    ops = ins.operations
    ops.office_owned, ops.building_value, ops.mortgage = True, 30.0, 10.0
    ops.sub_loan = 16.0  # half of SCR = 10 counts as capital, 6 is deducted
    assert ins.free_assets == pytest.approx(100 - 15 - 40 - 10 - 6 - 20)
    assert Insurer(id=1, name="B").cover_ratio == float("inf")


def test_experience_add_and_ae():
    a = Experience(actual_n=np.array([1.0, 2.0]), expected_n=np.array([2.0, 2.0]),
                   actual_amt=np.array([10.0, 20.0]), expected_amt=np.array([20.0, 20.0]))
    b = Experience()
    assert np.isnan(b.ae_count())
    b.add(a); b.add(a)
    assert b.ae_count() == 0.75 and b.ae_amount() == 0.75
    b.check()


@pytest.mark.parametrize("bad", [
    lambda: BasisChoice("x", multiplier=-1),
    lambda: BasisChoice("", 1.0),
    lambda: BasisChoice("x", 1.0, 0.5),
    lambda: PricingAssumptions(commission_initial=1.5),
    lambda: ProfitCriterion(kind="vibes"),
    lambda: ProfitCriterion(rdr=0),
    lambda: Decisions(hire={"ceo": 1}),
    lambda: Decisions(fire={"underwriter": -1}),
    lambda: Decisions(uw_menu={"sometimes": 0.0}),
    lambda: Decisions(move_office_to="castle"),
    lambda: Decisions(marketing_split={"a": 0.5, "b": 0.4}),
    lambda: Decisions(buy_research=("tea_leaves",)),
    lambda: Decisions(projects=("nap",)),
    lambda: ProductDecision(price_list=np.zeros((2, 3, 3))),
])
def test_bad_values_refused(bad):
    with pytest.raises(ValueError):
        bad()


def test_decisions_default_is_no_change_and_frozen():
    d = Decisions()
    assert d.products == {} and d.launches == () and d.marketing_budget is None
    with pytest.raises(Exception):
        d.buy_office = True


def test_product_line_checks():
    p = ProductLine("level_term")
    p.check()
    p.status, p.launch_countdown = "launching", 0
    with pytest.raises(ValueError):
        p.check()
    p.launch_countdown = 2
    p.check()
    p.model_level = 3
    with pytest.raises(ValueError):
        p.check()


def test_marketing_shares_must_sum_to_one():
    s = make_state()
    ins = s.insurers["You"]
    ins.products = {"a": ProductLine("a", marketing_share=0.6), "b": ProductLine("b", marketing_share=0.3)}
    with pytest.raises(ValueError):
        s.check()
    ins.products["b"].marketing_share = 0.4
    s.check()


def test_operations_checks():
    ops = Operations()
    ops.check()
    ops.staff["wizard"] = 1
    with pytest.raises(ValueError):
        ops.check()
    ops = Operations(mortgage=5.0, building_value=1.0)
    with pytest.raises(ValueError):
        ops.check()
    ops = Operations(ledger_history=[{"rent": 1.0}] * 5)
    with pytest.raises(ValueError):
        ops.check()
    ops = Operations(research_bought={"industry_stats": 4})
    ops.check()


def test_state_check_catches_inconsistencies():
    s = make_state()
    s.insurers["Other"] = Insurer(id=0, name="Other")
    with pytest.raises(ValueError, match="unique"):
        s.check()
    s.insurers["Other"].id = 1
    s.insurers["Mismatch"] = Insurer(id=2, name="Not it")
    with pytest.raises(ValueError, match="keyed"):
        s.check()
    del s.insurers["Mismatch"]
    s.check()
    s.policies.add(person=[0], insurer=[7], channel=[1], entry_q=[0], entry_age=[30.0], sex=[0],
                   term_q=[40], sum_insured=[1e5])
    with pytest.raises(ValueError, match="unknown insurer"):
        s.check()
    s.policies.insurer[:] = 1
    s.check()
    assert s.insurer_by_id(1).name == "Other"
    with pytest.raises(KeyError):
        s.insurer_by_id(9)


def test_report_defaults_and_year_end_optional():
    r = Report(step=3, insurer=0)
    assert r.year_end is None and r.in_force_end.shape == (2,) and np.isnan(r.ae_count)
    r.year_end = YearEnd()
    assert r.year_end.credibility == 0.0
    rec = YearRecord(step=3, reports={"You": r}, debug={"You": DebugReport(step=3, insurer=0)})
    s = make_state()
    s.step = 4
    s.history.append(rec)
    s.check()


def test_report_has_no_hidden_fields():
    """A Report must not carry hidden truth: frailty or true q live in DebugReport only."""
    names = set(Report.__dataclass_fields__) | set(YearEnd.__dataclass_fields__)
    assert not any("frailty" in n or "true" in n for n in names)


def test_roles_are_the_growth_md_roles():
    assert set(ROLES) == {"underwriter", "operations", "actuary_valuation", "actuary_pricing",
                          "actuary_product", "grad_valuation", "grad_pricing", "grad_product", "grad_underwriter", "grad_operations"}


# --- reinsurance, lapse survey, notes (added 13 Dec after Devon's answers) ---

from deathstrain.game_state import RESEARCH_REPORTS, TREATY_KINDS, Treaty


def test_every_treaty_kind_can_be_built():
    Treaty("quota_share", share=0.3, commission=0.2)
    Treaty("surplus", retention=1e6)
    Treaty("xol_per_risk", retention=1e6, limit=4e6, rate=0.02)
    Treaty("xol_per_event", retention=2e6, limit=1e7, rate=0.005)
    Treaty("aggregate_xol", retention=5e6, limit=2e7, rate=0.03)
    Treaty("aggregate_quota_share", share=0.5, limit=1e7)
    Treaty("financing_quota_share", share=0.3, commission=0.1, financing=0.8, interest=0.1)
    assert len(TREATY_KINDS) == 7


@pytest.mark.parametrize("bad", [
    lambda: Treaty("magic"),
    lambda: Treaty("quota_share", share=0),
    lambda: Treaty("quota_share", share=1.2),
    lambda: Treaty("surplus"),
    lambda: Treaty("xol_per_risk", retention=1e6),  # no finite limit
    lambda: Treaty("aggregate_quota_share", share=0.5),  # no cap
    lambda: Treaty("quota_share", share=0.5, term_steps=0),
])
def test_bad_treaties_refused(bad):
    with pytest.raises(ValueError):
        bad()


def test_treaty_activity_window_and_type():
    t = Treaty("quota_share", share=0.5, start_step=4, term_steps=4)
    assert not t.active_at(3) and t.active_at(4) and t.active_at(7) and not t.active_at(8)
    assert t.proportional and not Treaty("aggregate_xol", retention=1.0, limit=2.0).proportional


def test_decisions_carry_treaties_and_note():
    t = Treaty("quota_share", share=0.3)
    d = Decisions(reinsure=(t,), cancel_treaties=(0,), note="Cutting strain on the new endowment")
    assert d.reinsure[0] is t and d.note.startswith("Cutting")
    with pytest.raises(ValueError):
        Decisions(reinsure=("quota_share",))
    with pytest.raises(ValueError):
        Decisions(note="x" * 2001)


def test_lapse_survey_is_a_buyable_report_with_a_findings_slot():
    assert "lapse_survey" in RESEARCH_REPORTS
    Decisions(buy_research=("lapse_survey",))
    s = make_state()
    ins = s.insurers["You"]
    ins.research_findings["lapse_survey"] = {"price_rise": 0.4}
    ins.treaties.append(Treaty("quota_share", share=0.2))
    s.check()
    ins.research_findings["tea_leaves"] = 1
    with pytest.raises(ValueError):
        s.check()


def test_report_has_reinsurance_lines():
    r = Report(step=0, insurer=0)
    assert r.reinsurance_premium == r.reinsurance_recoveries == r.reinsurance_commission == 0.0
