"""The launch pipeline (stage 2B): every gate refuses with its reason, the fee is charged once in two halves and the
product is not for sale early."""

import dataclasses
import json
import sys
from pathlib import Path

import pytest

from deathstrain import launches
from deathstrain.bots import default_rivals, new_market_game
from deathstrain.game_state import Decisions
from deathstrain.state import GameConfig

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = json.dumps({"seed": 3, "n_lives": 20_000, "n_incumbents": 1, "n_startups": 1, "warmup_years": 1})


def play(decisions: dict | None = None):
    game_api.step(json.dumps(decisions or {}))
    st = game_api.G["market"].state
    return st, st.insurers["You"]


def qualified(code: str = "decreasing_term", quarters: int = 4):
    """A player with the trading history, the actuaries and the money for one launch."""
    game_api.new_game(CFG)
    st, ins = play()
    for _ in range(quarters):
        st, ins = play()
    for role in launches.rule(code).staff:
        ins.operations.staff[role] = max(ins.operations.staff[role], 1)
    ins.assets += 100e6
    return st, ins


def one_offs(st) -> float:
    return st.history[-1].reports["You"].ledger["one_offs"]


@pytest.mark.parametrize("code", ["decreasing_term", "funeral", "endowment"])
def test_every_gate_refuses_with_its_reason_and_charges_nothing(code):
    st, ins = qualified(code, quarters=8)
    rule = launches.rule(code)
    k = st.step
    assert launches.why_not(st, ins, code, k) == ""
    assert "quarters of trading" in launches.why_not(st, ins, code, ins.opened_step + rule.quarters_trading - 1)
    for role in rule.staff:
        ins.operations.staff[role], had = 0, ins.operations.staff[role]
        assert launches.ROLE_NAMES[role].lower() in launches.why_not(st, ins, code, k)
        ins.operations.staff[role] = had
    ins.scr, ins.reserves, ins.assets = 10e6, 0.0, 10e6 * rule.cover
    assert "cover ratio" in launches.why_not(st, ins, code, k)
    ins.assets = 1.0
    with pytest.raises(ValueError, match="cannot launch"):
        launches.validate(st, ins, (code,), (), (), k, ("level_term", code))
    assert not ins.launches and not ins.operations.project_queue
    ins.assets, ins.status = 100e6, "supervision"
    assert "supervision" in launches.why_not(st, ins, code, k)


def test_the_fee_is_paid_in_two_halves_and_the_product_is_not_for_sale_early():
    st, ins = qualified("funeral")
    rule = launches.rule("funeral")
    base = one_offs(play()[0])
    start = st.step
    half = launches.half_fee(st, "funeral", start)
    st, ins = play({"launches": ["funeral"]})
    paid = [one_offs(st) - base]
    assert "funeral" not in ins.products
    if ins.launches["funeral"]["stage"] == "design":  # one actuary-quarter left: only half is paid so far
        assert paid[0] == pytest.approx(half, rel=0.01)
    with pytest.raises(ValueError, match="one product launch at a time"):
        play({"launches": ["decreasing_term"]})
    st, ins = game_api.G["market"].state, game_api.G["market"].state.insurers["You"]
    while ins.launches["funeral"]["stage"] == "design":
        st, ins = play()
        paid.append(one_offs(st) - base)
    assert sum(paid) == pytest.approx(2 * half, rel=0.03)  # charged once, in two halves
    filed = st.step - 1
    assert ins.launches["funeral"]["stage"] == "approval" and ins.launches["funeral"]["ready_step"] == filed + rule.approval
    assert ins.launches["funeral"]["paid"] == pytest.approx(rule.fee * game_api._rates.price_index(st, start), rel=0.05)
    while ins.launches["funeral"]["stage"] == "approval":
        with pytest.raises(ValueError, match="not approved"):
            play({"start_sales": ["funeral"]})
        st, ins = play()
    assert st.step == filed + rule.approval + 1
    assert ins.products["funeral"].status == "ready"
    st, ins = play()  # ready but not put on sale: nothing sells
    pi = list(ins.products).index("funeral")
    assert not ((st.policies.insurer == ins.id) & (st.policies.product == pi)).any()
    k = st.step
    st, ins = play({"start_sales": ["funeral"]})
    assert ins.products["funeral"].status == "live" and ins.products["funeral"].on_sale_step == k and not ins.launches
    assert ((st.policies.insurer == ins.id) & (st.policies.product == pi)).any()


def test_design_stops_without_the_actuary_and_cancelling_saves_the_second_half():
    st, ins = qualified("endowment", quarters=8)
    st, ins = play({"launches": ["endowment"]})
    left = ins.operations.project_queue.count("launch")
    ins.operations.staff["actuary_product"], had = 0, ins.operations.staff["actuary_product"]
    ins.operations.founders["actuary_product"] = 0
    st, ins = play()
    assert ins.operations.project_queue.count("launch") == left
    ins.operations.staff["actuary_product"] = had
    st, ins = play({"cancel_launch": ["endowment"]})
    assert not ins.launches and "launch" not in ins.operations.project_queue and "endowment" not in ins.products


def test_an_actuary_resigning_as_the_quarter_starts_stops_the_design_instead_of_refusing_the_quarter():
    st, ins = qualified("decreasing_term")
    ins.operations.staff["actuary_product"] = 0
    ins.operations.staff_events = {"left": {"actuary_product": 1}, "qualified": {}}
    launches.validate(st, ins, ("decreasing_term",), (), (), st.step, ("level_term", "decreasing_term"))
    assert "product actuary" in launches.why_not(st, ins, "decreasing_term", st.step)


def test_the_first_product_can_be_funeral_cover_and_nothing_is_launched_at_set_up():
    game_api.new_game(CFG)
    with pytest.raises(ValueError, match="at set-up"):
        play({"launches": ["funeral"]})
    view = json.loads(game_api.setup_view("funeral"))
    assert list(view["products"]) == ["funeral"] and "level_term" in [p["code"] for p in view["launchable"]]
    plan = {"first_product": "funeral", "marketing_budget": 1_000_000, "sign_broker": True,
            "channels_on": {"broker": True, "direct": True}, "products": {"funeral": {"price_scale": 1.1}}}
    assert json.loads(game_api.impact_preview(json.dumps(plan)))["refused"] is None
    st, ins = play(plan)
    assert list(ins.products) == ["funeral"] and ins.products["funeral"].status == "live"
    for _ in range(4):
        st, ins = play()
    assert (st.policies.insurer == ins.id).any()
    with pytest.raises(ValueError, match="set-up quarter"):
        play({"first_product": "level_term"})
    saved = game_api.save()
    before = game_api.summary()
    assert game_api.load_save(saved) == before


def test_trust_in_a_new_product_builds_over_a_year():
    assert launches.product_trust(10, 10) == pytest.approx(0.7)
    assert launches.product_trust(10, 14) == 1.0 and launches.product_trust(-1000, 0) == 1.0


def test_a_start_up_rival_launches_funeral_cover_when_it_qualifies():
    m = new_market_game(GameConfig(n_lives=20_000, horizon_years=8), 3, game_api.inputs(game_api.DEFAULT_MARKET_ACTIVITY), (),
                        default_rivals(1, 4), warmup_years=1)
    bot = m.bots["Marula Cover"]
    bot.spec = dataclasses.replace(bot.spec, launch=("funeral",))  # what a start-up wants is drawn from the seed
    st = m.state
    marula = st.insurers["Marula Cover"]
    assert list(marula.products) == ["level_term"]
    marula.assets += 100e6  # capital to spare: in so small a market a start-up does not otherwise keep the cover of 2 a launch needs
    for _ in range(12):  # rivals launch from about year 4
        m.play()
    assert "funeral" not in marula.products and not marula.launches
    for _ in range(12):
        m.play()
    marula = st.insurers["Marula Cover"]
    assert marula.products["funeral"].status == "live", marula.launches


def test_a_rival_whose_launch_no_longer_passes_the_rules_does_not_block_the_quarter():
    m = new_market_game(GameConfig(n_lives=20_000, horizon_years=8), 3, game_api.inputs(game_api.DEFAULT_MARKET_ACTIVITY), (),
                        default_rivals(1, 4), warmup_years=1)
    name = "Marula Cover"  # just opened: far too young to launch anything
    m.bots[name].decide = lambda *a, **k: Decisions(launches=("endowment",))
    m.play()
    assert "endowment" not in m.state.insurers[name].launches
