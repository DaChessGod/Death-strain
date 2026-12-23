"""Tests for cox.py and factors.py: the Cox fit recovers known hazard ratios, and pricing by factor (research stage 4).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from deathstrain.cox import cox_fit
from deathstrain.factors import CA, bot_loadings, cox_gate, cox_study, loading_factor, neutral_norm, shrink
from deathstrain.game_state import Decisions
from deathstrain.sim import apply_decisions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402

CFG = {"n_lives": 150_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 3}


def simulate(beta, n=60_000, a0=2e-4, g=0.09, seed=1, p=(0.2, 0.5, 0.1)):
    """Gompertz baseline h0(a) = a0 exp(g a), entries spread over ages 25 to 60 (left truncation), random censoring."""
    rng = np.random.default_rng(seed)
    x = np.column_stack([rng.random(n) < q for q in p]).astype(float)
    entry = rng.uniform(25, 60, n)
    rate = np.exp(x @ np.asarray(beta))
    t = np.log(np.exp(g * entry) - g * np.log(rng.random(n)) / (a0 * rate)) / g  # inverts H(t) - H(entry) = -ln U
    cens = entry + rng.uniform(1, 15, n)
    return entry, np.minimum(t, cens), t <= cens, x


def test_cox_recovers_known_hazard_ratios():
    beta = np.array([0.5, -0.3, 0.8])
    entry, exit_, event, x = simulate(beta)
    fit = cox_fit(entry, exit_, event, x)
    assert fit.converged and fit.n_events > 5000
    assert np.all(np.abs(fit.beta - beta) < 3.5 * fit.se)  # every true value inside about a 99.9% range
    assert np.all(fit.se < 0.05)
    lo, hi = fit.hr_range()
    assert np.all((lo < np.exp(beta) * 1.05) & (hi > np.exp(beta) * 0.95))


def test_cox_with_no_effect_finds_none_and_p_values_are_large():
    entry, exit_, event, x = simulate(np.zeros(3), seed=7)
    fit = cox_fit(entry, exit_, event, x)
    assert np.all(np.abs(fit.beta) < 3.5 * fit.se)
    assert fit.loglik >= fit.loglik0
    assert np.all((fit.p_value >= 0) & (fit.p_value <= 1))


def test_left_truncation_matters():
    """Watching people only from their entry age is what makes the fit right. Here the trait is commoner among late entrants, so treating
    everyone as at risk from age 18 (no truncation) gives a clearly wrong ratio."""
    rng = np.random.default_rng(11)
    n, beta, g, a0 = 80_000, 0.7, 0.09, 2e-4
    entry = rng.uniform(25, 60, n)
    x = (rng.random(n) < np.where(entry > 45, 0.6, 0.05)).astype(float)[:, None]
    t = np.log(np.exp(g * entry) - g * np.log(rng.random(n)) / (a0 * np.exp(beta * x[:, 0]))) / g
    cens = entry + rng.uniform(1, 15, n)
    exit_, event = np.minimum(t, cens), t <= cens
    right = cox_fit(entry, exit_, event, x).beta[0]
    wrong = cox_fit(np.full_like(entry, 18.0), exit_, event, x).beta[0]
    assert abs(right - beta) < 0.06 and abs(wrong - beta) > 0.2


def test_cox_matches_a_brute_force_partial_likelihood_on_a_small_case():
    rng = np.random.default_rng(2)
    n = 60
    x = (rng.random((n, 1)) < 0.4).astype(float)
    entry = rng.uniform(30, 40, n)
    exit_ = entry + rng.uniform(1, 10, n)
    event = rng.random(n) < 0.6
    b = np.array([0.3])

    def brute(beta):
        ll = 0.0
        for i in np.flatnonzero(event):
            risk = (entry <= exit_[i]) & (exit_ >= exit_[i])
            ll += x[i] @ beta - np.log(np.exp(x[risk] @ beta).sum())
        return ll

    fit = cox_fit(entry, exit_, event, x)
    assert fit.loglik == pytest.approx(brute(fit.beta), abs=1e-8)
    assert brute(fit.beta) >= brute(fit.beta + 0.05) and brute(fit.beta) >= brute(fit.beta - 0.05)
    assert brute(b) <= brute(fit.beta) + 1e-9


def test_shrinkage_pulls_a_noisy_estimate_towards_one():
    z = shrink(np.array([0.5, 0.5]), np.array([0.05, 0.5]))
    assert z[0] > 0.9 and z[1] < 0.4


def test_loading_factor_multiplies_declared_levels_and_conditions_only_with_a_medical():
    people = SimpleNamespace(smoker=np.array([True, False, True]), bmi_band=np.array([2, 2, 5]), income_band=np.array([3, 3, 3]),
                             occupation_class=np.array([1, 1, 1]), conditions=np.array([0, 1, 1], dtype=np.uint8))
    who = np.array([0, 1, 2])
    f = loading_factor(people, who, {"smoker": {"1": 1.5}, "bmi": {"5": 1.2}})
    assert f == pytest.approx([1.5, 1.0, 1.8])
    cond = {"conditions": {"diabetes": 1.4}}
    assert loading_factor(people, who, cond, None) == pytest.approx([1, 1, 1])
    assert loading_factor(people, who, cond, np.array([True, True, False])) == pytest.approx([1, 1.4, 1])


@pytest.fixture(scope="module")
def game():
    game_api.new_game(json.dumps(CFG))
    return game_api.G["market"].state


def test_cox_study_on_a_real_book_finds_smoking_and_conditions(game):
    bot = next(i for i in game.insurers.values() if i.kind != "human" and i.name != "You")
    res = cox_study(game, bot, ["smoker", "bmi", "conditions"])
    assert res["deaths"] > 30 and res["terms"]
    smoker = next(t for t in res["terms"] if t["factor"] == "smoker")
    assert smoker["hr"] > 1.0  # smokers die faster in the engine's true mortality
    assert res["finding"]["use"]["prefill"]["loadings"]["smoker"]["1"] >= 1.0
    assert all(0 < t["z"] <= 1 for t in res["terms"])


def test_gate_needs_the_mortality_study_then_deaths_then_growth(game):
    ins = game.insurers[game_api.PLAYER]
    ins.research_findings.pop("own_mortality_study", None)
    ins.research_findings.pop("cox_model", None)
    assert "mortality investigation" in cox_gate(game, ins)["why"]
    ins.research_findings["own_mortality_study"] = {"card": {"key": "own_mortality_study", "as_at": 0}, "summary": {}}
    g = cox_gate(game, ins)
    assert not g["ok"] and "deaths" in g["why"]
    bot = next(i for i in game.insurers.values() if i.name == "Karoo Life")
    bot.research_findings["own_mortality_study"] = {"summary": {}}
    ok = cox_gate(game, bot, ["smoker"])
    assert ok["ok"] == (ok["have"] >= ok["need"])
    bot.research_findings["cox_model"] = {"summary": {"deaths": ok["have"]}}
    assert not cox_gate(game, bot, ["smoker"])["ok"] and "refit" in cox_gate(game, bot, ["smoker"])["why"]


def test_decisions_queue_the_projects_and_pricing_by_factor_needs_a_model(game):
    ins = game.insurers[game_api.PLAYER]
    with pytest.raises(ValueError, match="Cox model first"):
        apply_decisions(game, ins, Decisions(factor_loadings={"smoker": {"1": 1.5}}), game.step)
    with pytest.raises(ValueError):
        Decisions(factor_loadings={"smoker": {"1": 9.0}})
    with pytest.raises(ValueError, match="Cox factor"):
        Decisions(cox_factors=("height",))


def test_the_market_prices_smokers_higher_and_neutral_norm_keeps_the_average(game):
    bot = next(i for i in game.insurers.values() if i.name == "Karoo Life")
    loads = {"smoker": {"1": 1.5}}
    norm = neutral_norm(game, bot, loads)
    assert 1.0 < norm < 1.5  # some of the book smokes: the average loading sits between 1 and 1.5
    pol = game.policies
    rows = np.flatnonzero((pol.insurer == bot.id) & pol.in_force)
    f = loading_factor(game.people, pol.person[rows], loads) / norm
    assert f.mean() == pytest.approx(1.0)


def test_bots_adopt_loadings_only_when_the_data_gate_is_met(game):
    bot = next(i for i in game.insurers.values() if i.name == "Karoo Life")
    bot.research_findings.pop("cox_model", None)
    game.step, old = game.config.steps_per_year * (game.step // game.config.steps_per_year), game.step  # a year start
    try:
        have = float(((game.policies.insurer == bot.id) & (game.policies.exit_reason == 1)).sum())
        got = bot_loadings(game, bot)
        assert (got is not None) == (have >= max(CA.min_deaths, CA.deaths_per_term * 14))
    finally:
        game.step = old


def test_the_factor_pricing_project_queues_per_live_product_and_lands_neutral(game):
    from deathstrain.operations import run_projects
    from deathstrain.sim import _finish_project
    ins = game.insurers[game_api.PLAYER]
    ins.research_findings["cox_model"] = {"card": {"key": "cox_model", "as_at": 0}, "summary": {"deaths": 200.0}}
    ins.operations.project_queue.clear(); ins.operations.queue_payloads.clear()
    apply_decisions(game, ins, Decisions(factor_loadings={"smoker": {"1": 1.5}}), game.step)
    assert ins.operations.project_queue.count("factor_pricing") == sum(1 for ln in ins.products.values() if ln.status == "live") or ins.operations.project_queue == ["factor_pricing"]
    for payload in ins.operations.queue_payloads:
        if payload.get("final", True):
            _finish_project(game, ins, payload)
    assert ins.factor_pricing["loadings"] == {"smoker": {"1": 1.5}} and ins.factor_pricing["norm"] == 1.0  # no policies yet: nothing to be neutral about
    apply_decisions(game, ins, Decisions(factor_loadings={}), game.step)
    for payload in ins.operations.queue_payloads[-1:]:
        _finish_project(game, ins, payload)
    assert ins.factor_pricing is None


def test_a_loaded_insurer_charges_smokers_more_in_a_played_quarter():
    from deathstrain.game_state import Decisions as D
    game_api.new_game(json.dumps({**CFG, "n_lives": 60_000, "warmup_years": 1}))
    mk = game_api.G["market"]
    st = mk.state
    bot = next(i for i in st.insurers.values() if i.name == "Karoo Life")
    bot.factor_pricing = {"loadings": {"smoker": {"1": 1.8}}, "norm": 1.0, "step": st.step}
    before = len(st.policies)
    mk.play({game_api.PLAYER: D()})
    pol = st.policies
    new = np.flatnonzero((pol.insurer == bot.id) & (np.arange(len(pol)) >= before))
    line = bot.products["level_term"]
    new = new[pol.product[new] == list(bot.products).index("level_term")]
    cell = (st.people.sex[pol.person[new]].astype(int), pol.entry_age[new].astype(int) - 18, (pol.term_q[new].astype(int) // 4 - 10) // 5)
    rate = pol.premium[new] / pol.sum_insured[new] * 1000.0 / line.price_list[cell]  # against the card, so age does not muddy it
    smoke = st.people.smoker[pol.person[new]]
    assert new.size > 40 and smoke.sum() > 3
    assert rate[smoke].mean() > rate[~smoke].mean() * 1.2
