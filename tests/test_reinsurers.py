"""Tests for reinsurers.py, findings.py and the reinsurance changes in sim.py, market.py and bots.py (research stage 1).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import dataclasses
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from deathstrain.game_state import Decisions, Insurer, Treaty
from deathstrain.reinsurance import apply_treaties
from deathstrain.reinsurers import RA, Book, best_quote, kept_fraction, life_scr, net_scr, quote, quotes, retained_amount, retention_limit, view_of

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CODES = ("level_term",)


def book(n=1000, S=500_000.0, prem=2_500.0, q=0.003):
    return Book(np.full(n, S), np.full(n, prem), np.full(n, q), np.zeros(n, int), CODES)


def ins(z=0.0, ae=float("nan")):
    i = Insurer(0, "T")
    i.credibility = z
    if np.isfinite(ae):
        i.exp_cum.expected_amt = np.array([100.0, 0.0])
        i.exp_cum.actual_amt = np.array([100.0 * ae, 0.0])
    return i


QS = Treaty("quota_share", share=0.3)


# ---- quotes ---------------------------------------------------------------

def test_quote_prices_a_commission_that_leaves_the_reinsurer_its_margin():
    t = quote(QS, "Highveld Re", book(), ins(), 0.1, 4)
    lr = 0.003 * 500_000 / 2_500  # claims ratio on the cedant's basis
    assert t.commission == pytest.approx(1 - lr * (1 + 0.13) - RA.expense_load)
    assert t.reinsurer == "Highveld Re" and t.rate == 0


def test_a_cautious_reinsurer_pays_less_commission_and_a_challenger_more():
    c = {t.reinsurer: t.commission for t in quotes(QS, book(), ins(), 0.1, 4)}
    assert c["Karoo Re"] > c["Highveld Re"] > c["Cape Mutual Re"] or c["Karoo Re"] == c["Cape Mutual Re"] == RA.comm_cap


def test_credible_experience_moves_the_reinsurers_view_toward_your_ae():
    assert view_of("Highveld Re", ins(0.0)) == pytest.approx(1.0)
    assert view_of("Highveld Re", ins(1.0, 1.4)) == pytest.approx(1.4)
    assert view_of("Highveld Re", ins(0.5, 1.4)) == pytest.approx(1.2)
    heavy = quote(QS, "Highveld Re", book(), ins(1.0, 1.4), 0.1, 4)
    light = quote(QS, "Highveld Re", book(), ins(0.0), 0.1, 4)
    assert heavy.commission < light.commission


def test_xol_rate_is_expected_layer_loss_plus_margin_and_never_below_the_minimum():
    b = book(S=5_000_000.0, prem=25_000.0, q=0.004)
    t = quote(Treaty("xol_per_risk", retention=2_000_000, limit=4_000_000), "Highveld Re", b, ins(), 0.1, 4)
    assert t.rate == pytest.approx(0.004 * 3_000_000 * 1.13 / 25_000)
    small = quote(Treaty("xol_per_risk", retention=2_000_000, limit=4_000_000), "Highveld Re", book(), ins(), 0.1, 4)  # nothing above R2m
    assert small.rate == RA.xol_min_rate


def test_aggregate_xol_rate_rises_as_retention_falls():
    b = book(n=10_000)
    lo = quote(Treaty("aggregate_xol", retention=1.0e7, limit=1.0e7), "Highveld Re", b, ins(), 0.1, 4).rate
    hi = quote(Treaty("aggregate_xol", retention=2.0e7, limit=1.0e7), "Highveld Re", b, ins(), 0.1, 4).rate
    assert lo >= hi >= RA.xol_min_rate


def test_empty_book_still_gets_a_quote_and_best_is_the_highest_commission():
    e = Book(*(np.zeros(0),) * 3, np.zeros(0, int), CODES)
    qs = quotes(QS, e, ins(), 0.1, 4)
    assert all(0 <= t.commission <= RA.comm_cap for t in qs)
    assert best_quote(QS, e, ins(), 0.1, 4).commission == max(t.commission for t in qs)
    x = best_quote(Treaty("xol_per_risk", retention=1e6, limit=1e6), e, ins(), 0.1, 4)
    assert x.rate > 5 * RA.xol_min_rate  # priced on the usual mix of sums insured, not given away


def test_financing_quota_share_carries_allowance_interest_and_a_long_term():
    t = quote(Treaty("financing_quota_share", share=0.3), "Highveld Re", book(), ins(), 0.1, 4)
    assert t.financing == RA.fin_advance and t.interest == pytest.approx(0.1 + RA.fin_spread) and t.term_steps >= RA.fin_term


# ---- SCR net of reinsurance ----------------------------------------------

def arrays(n=2000, S=1_000_000.0):
    rng = np.random.default_rng(1)
    Sv = np.full(n, S) * rng.choice([1.0, 2.0, 5.0], n)
    return dict(q_next=np.full(n, 0.003), S=Sv, dsar=Sv * 0.9, product=np.zeros(n, int), codes=CODES)


def scr(treaties, **kw):
    a = arrays()
    return net_scr(treaties, 0, a["q_next"], a["S"], a["dsar"], a["product"], CODES, 4, **kw)


def test_no_treaty_means_net_equals_gross():
    r = scr([])
    assert r["net"] == r["gross"] == r["scr"] and r["counterparty"] == 0


def test_a_quota_share_scales_the_scr_by_the_share_kept_plus_a_counterparty_charge():
    r = scr([dataclasses.replace(QS, reinsurer="Highveld Re")])
    assert r["net"] == pytest.approx(0.7 * r["gross"])
    assert r["counterparty"] > 0 and r["scr"] < r["gross"]


def test_surplus_caps_what_is_kept_at_the_line():
    a = arrays()
    r = net_scr([Treaty("surplus", retention=1_000_000)], 0, a["q_next"], a["S"], a["dsar"], a["product"], CODES, 4)
    capped = life_scr(a["q_next"], a["dsar"] * np.minimum(1.0, 1_000_000 / a["S"]), 4)
    assert r["net"] == pytest.approx(capped)


def test_per_risk_xol_takes_the_layer_off_the_big_lives_only():
    a = arrays()
    r = net_scr([Treaty("xol_per_risk", retention=2_000_000, limit=4_000_000)], 0, a["q_next"], a["S"], a["dsar"], a["product"], CODES, 4)
    dn = np.maximum(a["dsar"] - np.minimum(np.maximum(a["S"] - 2_000_000, 0), 4_000_000), 0)
    assert r["net"] == pytest.approx(life_scr(a["q_next"], dn, 4)) and r["net"] < r["gross"]


def test_aggregate_xol_gives_credit_and_a_treaty_not_yet_started_gives_none():
    t = Treaty("aggregate_xol", retention=70_000_000, limit=50_000_000, start_step=0)
    assert scr([t])["net"] < scr([])["gross"]
    a = arrays()
    later = net_scr([dataclasses.replace(t, start_step=10)], 0, a["q_next"], a["S"], a["dsar"], a["product"], CODES, 4)
    assert later["net"] == later["gross"]


def test_a_weaker_reinsurer_costs_more_counterparty_capital():
    safe = scr([dataclasses.replace(QS, reinsurer="Cape Mutual Re")])["counterparty"]
    weak = scr([dataclasses.replace(QS, reinsurer="Karoo Re")])["counterparty"]
    assert weak > safe


# ---- retention limit ------------------------------------------------------

def test_retained_amount_after_each_treaty_kind():
    S, p = np.array([1e6, 5e6]), np.zeros(2, int)
    assert retained_amount([], 0, S, p, CODES).tolist() == [1e6, 5e6]
    assert retained_amount([QS], 0, S, p, CODES).tolist() == pytest.approx([7e5, 3.5e6])
    assert retained_amount([Treaty("surplus", retention=2e6)], 0, S, p, CODES).tolist() == pytest.approx([1e6, 2e6])
    assert retained_amount([Treaty("xol_per_risk", retention=2e6, limit=4e6)], 0, S, p, CODES).tolist() == pytest.approx([1e6, 2e6])
    assert kept_fraction([dataclasses.replace(QS, start_step=5)], 0, S, p, CODES).tolist() == [1.0, 1.0]  # not started


def test_retention_limit_is_the_floor_until_own_funds_are_large():
    i = Insurer(0, "T", assets=50e6)
    assert retention_limit(i) == RA.retention_floor
    i.assets = 500e6
    assert retention_limit(i) == pytest.approx(RA.retention_share * 500e6)


# ---- financing quota share ------------------------------------------------

def run_fin(steps, **kw):
    tr = Treaty("financing_quota_share", share=0.5, commission=0.1, financing=0.8, interest=0.0, start_step=0, term_steps=steps, **kw)
    n = 100
    acct, outs = {}, []
    for k in range(steps):
        died = np.zeros(n, bool)
        first = np.full(n, k == 0)  # all policies new in step 0
        outs.append(apply_treaties([tr], {}, k, sum_insured=np.full(n, 1e5), step_premium=np.full(n, 100.0), product=np.zeros(n, int), died=died,
                                   product_codes=CODES, first_year=first, acct=acct, dt=0.25))
    return outs, acct


def test_financing_pays_an_allowance_then_recoups_it_from_ceded_profit():
    outs, acct = run_fin(6)
    ceded = 0.5 * 100 * 100.0
    assert outs[0].commission == pytest.approx(0.1 * ceded + 0.8 * ceded - min(0.8 * ceded, 0.9 * ceded))  # allowance paid, profit retained
    assert sum(o.commission for o in outs) == pytest.approx(0.1 * ceded * 6, abs=1e-6)  # all of it repaid by the end
    assert acct.get(0, 0.0) == pytest.approx(0.0)


def test_financing_balance_left_at_the_end_is_repaid_in_cash():
    outs, acct = run_fin(1)  # one step only: the profit cannot repay it, so the last step settles in cash
    assert acct[0] == pytest.approx(0.0) and outs[0].commission == pytest.approx(0.1 * 5_000)


# ---- in the game ----------------------------------------------------------

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}


def play(treaty=None, steps=10):
    """The player (starter plan, then the given treaty from step 1) in a market game; returns the market, applicants turned away
    for want of reinsurance, and the player's policies above the retention floor."""
    game_api.new_game(json.dumps({**CFG, "n_lives": 40_000}))
    over = 0
    for k in range(steps):
        raw = {"reinsure": [treaty]} if treaty is not None and k == 1 else {}
        game_api.step(json.dumps(raw))
        over += game_api.G["market"].last_reports["You"].over_retention
    m = game_api.G["market"]
    pol = m.state.policies
    mine = pol.insurer == m.state.insurers["You"].id
    return m, over, int((pol.sum_insured[mine] > RA.retention_floor).sum())


def test_big_applicants_are_refused_without_a_treaty_and_accepted_with_one():
    _, over, big = play()
    assert over > 0 and big == 0
    m, over2, big2 = play({"kind": "xol_per_risk", "retention": 2_000_000, "limit": 4_000_000})
    assert big2 > 0 and over2 < over
    t = m.state.insurers["You"].treaties[0]
    assert t.reinsurer in ("Cape Mutual Re", "Highveld Re", "Karoo Re") and t.rate >= RA.xol_min_rate  # the engine wrote the rate


def test_a_named_reinsurer_writes_the_terms_and_the_scr_is_reported_gross_and_net():
    m, _, _ = play({"kind": "quota_share", "share": 0.5, "reinsurer": "Highveld Re", "commission": 0.99}, steps=7)
    t = m.state.insurers["You"].treaties[0]
    assert t.reinsurer == "Highveld Re" and t.commission < 0.99 and t.commission <= RA.comm_cap
    r = m.last_reports["You"]
    assert r.reinsurance_premium > 0 and r.scr_gross >= 0 and r.counterparty >= 0


def test_bots_buy_treaties_by_rule_and_renew_them():
    m, _, _ = play(steps=12)
    kinds = {}
    for name, ins_ in m.state.insurers.items():
        if name != "You" and ins_.treaties:
            kinds.setdefault(ins_.treaties[0].kind, 0)
            kinds[ins_.treaties[0].kind] += 1
    assert set(kinds) == {"xol_per_risk", "quota_share"}
    assert any(len(i.treaties) > 1 for n, i in m.state.insurers.items() if n != "You")  # renewed after RA.term steps


# ---- findings and the API -------------------------------------------------


def test_quotes_come_as_a_findings_card_and_a_typed_rate_is_ignored():
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    f = json.loads(game_api.reinsurance_quotes(json.dumps({"kind": "quota_share", "share": 0.3})))
    assert [r[0] for r in f["found"]["rows"]] == ["Cape Mutual Re", "Highveld Re", "Karoo Re"]
    assert f["means"] and f["use"]["prefill"]["kind"] == "quota_share" and f["use"]["decision"] == "reinsurance"
    assert json.loads(game_api.reinsurance_quotes(json.dumps({"kind": ""}))) is None
    game_api.step(json.dumps({"reinsure": [{"kind": "quota_share", "share": 0.3, "commission": 0.9, "rate": 0.9, "reinsurer": "Karoo Re"}]}))
    t = json.loads(game_api.setup_view())["treaties"][0]
    assert t["reinsurer"] == "Karoo Re" and t["commission"] < 0.9
    v = json.loads(game_api.setup_view())
    assert v["reins"]["retention_limit"] >= RA.retention_floor and len(v["reins"]["panel"]) == 3


@pytest.mark.parametrize("kind", ["surplus", "xol_per_risk", "xol_per_event", "aggregate_xol", "aggregate_quota_share", "financing_quota_share"])
def test_every_treaty_kind_can_be_quoted_for_the_card(kind):
    game_api.new_game(json.dumps(CFG))
    game_api.step("{}")
    f = json.loads(game_api.reinsurance_quotes(json.dumps({"kind": kind})))
    assert len(f["found"]["rows"]) == 3


def test_the_quote_card_carries_the_numbers_the_page_compares_side_by_side():
    game_api.new_game(json.dumps(CFG))
    for _ in range(4):
        game_api.step("{}")
    f = json.loads(game_api.reinsurance_quotes(json.dumps({"kind": "quota_share", "share": 0.3})))
    assert f["best"] in [q["reinsurer"] for q in f["quotes"]] and f["proportional"]
    q = f["quotes"][0]
    for key in ("commission", "cession", "ceded_premium", "commission_back", "expected_recoveries", "net_cost", "need_before", "need_after",
                "scr_before", "scr_after", "cover_before", "cover_after", "capital_freed", "counterparty"):
        assert key in q
    assert q["cession"] == pytest.approx(0.3) and q["need_after"] < q["need_before"] * 1.0 + q["counterparty"]
    assert q["net_cost"] == pytest.approx(q["ceded_premium"] - q["commission_back"] - q["expected_recoveries"])
    more = json.loads(game_api.reinsurance_quotes(json.dumps({"kind": "quota_share", "share": 0.6})))["quotes"][0]
    assert more["ceded_premium"] > q["ceded_premium"] and more["need_after"] < q["need_after"]  # a bigger share changes the numbers
    x = json.loads(game_api.reinsurance_quotes(json.dumps({"kind": "xol_per_risk"})))
    assert not x["proportional"] and x["quotes"][0]["rate"] > 0
