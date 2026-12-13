"""Tests for lapse_studies.py: lapse fit, gates and the retention programme (research stage 3).

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from deathstrain.lapse_studies import fit_lambda, lapse_gate
from deathstrain.lapses import best_market_rates, lapse_probabilities
from deathstrain.policies import EXIT_REASONS

CFG = {"n_lives": 20_000, "seed": 3, "horizon_years": 20, "n_incumbents": 2, "n_startups": 2, "warmup_years": 1}
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web" / "py"))
import game_api  # noqa: E402


def test_fit_lambda_recovers_a_known_price_effect():
    rng = np.random.default_rng(5)
    n = 200_000
    gap = rng.uniform(0, 0.5, n)
    base = np.full(n, 0.02)
    lapsed = (rng.random(n) < base * np.exp(1.5 * gap)).astype(float)
    lam, se = fit_lambda(gap, base, lapsed)
    assert abs(lam - 1.5) < 4 * se and se < 0.2


def test_fit_lambda_with_no_gap_variation_is_nan():
    lam, se = fit_lambda(np.zeros(100), np.full(100, 0.02), np.zeros(100))
    assert np.isnan(lam)


def _state(lapses, k=10, spy=4):
    n = 100
    exit_q = np.full(n, -1); reason = np.zeros(n, int)
    exit_q[:lapses] = k - 1; reason[:lapses] = EXIT_REASONS["lapse"]
    return SimpleNamespace(policies=SimpleNamespace(insurer=np.zeros(n, int), exit_reason=reason, exit_q=exit_q), step=k,
                           config=SimpleNamespace(steps_per_year=spy))


def test_lapse_gate_needs_lapses_and_a_bigger_book_for_a_refit():
    ins = SimpleNamespace(id=0, research_findings={})
    assert not lapse_gate(_state(5), ins)["ok"]
    assert lapse_gate(_state(40), ins)["ok"]
    ins.research_findings["own_lapse_study"] = {"summary": {"lapses": 40.0}}
    g = lapse_gate(_state(45), ins)
    assert not g["ok"] and "refit" in g["why"]
    assert lapse_gate(_state(60), ins)["ok"]


def test_retention_programme_lowers_lapse_chances():
    game_api.new_game(json.dumps(CFG))
    st = game_api.G["market"].state
    la, pol = st.world.lapse, st.policies
    best = best_market_rates(list(st.insurers.values()))
    args = dict(pol=pol, k=st.step, dt=st.config.dt, spy=st.config.steps_per_year, la=la, risk=np.zeros(int(pol.person.max()) + 1), best=best)
    base = lapse_probabilities(**args)
    keep = np.ones(len(base), bool)
    cut = lapse_probabilities(**args, retention=keep, ret_cut=0.15, ret_eta=0.5)
    assert cut.sum() < base.sum() or base.sum() == 0


def test_game_exposes_lapse_gate_retention_and_accepts_lapse_rates():
    game_api.new_game(json.dumps(CFG))
    d = game_api.decisions_from({"retention_programme": True, "projects": ["own_lapse_study"],
                                 "products": {"level_term": {"lapse_w": [0.2, 0.1, 0.08], "lapses_in_pricing": True}}})
    assert d.retention_programme is True and d.products["level_term"].lapse_w == (0.2, 0.1, 0.08)
    v = json.loads(game_api.setup_view())
    assert v["retention_programme"]["on"] is False and "own_lapse_study" in v["gates"]
    assert v["products"]["level_term"]["lapse_w"] == [0.1, 0.1, 0.1]
