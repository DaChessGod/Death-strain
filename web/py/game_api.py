"""Browser game API: the only module the Web Worker calls (Claude-written, 13 Dec 2026).

Holds one running game in module state. Every public function takes and returns JSON text, so the
worker only moves strings. Engine code is not touched; this calls new_market_game / Market.play.

A save game is {config, seed, history}: the decisions the player gave at each step. `load_save`
replays them, so a save is tiny and exact (the engine is deterministic given the seed).
"""

import dataclasses
import json
import math

import numpy as np

from deathstrain.bots import default_rivals, new_market_game
from deathstrain.game_state import BasisChoice, Decisions
from deathstrain.overview import market_overview
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs

PLAYER = "You"
_inputs = None
G = {"market": None, "cfg": None, "history": []}


def jsonable(o):
    """Turn engine objects (dataclasses, numpy, inf/nan) into plain JSON values."""
    if isinstance(o, float):
        return None if not math.isfinite(o) else o
    if isinstance(o, (np.floating,)):
        return jsonable(float(o))
    if isinstance(o, (np.integer, np.bool_)):
        return o.item()
    if isinstance(o, np.ndarray):
        return jsonable(o.tolist())
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return {f.name: jsonable(getattr(o, f.name)) for f in dataclasses.fields(o)}
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    return o


def _dumps(o) -> str:
    return json.dumps(jsonable(o), separators=(",", ":"))


def inputs():
    global _inputs
    if _inputs is None:
        _inputs = load_world_inputs()
    return _inputs


def options() -> str:
    """What the Start screen can offer: bases, rival list, limits."""
    rivals = default_rivals(4, 8)
    return _dumps({
        "bases": list(inputs().bases),
        "rivals": [{"name": r.name, "kind": r.kind, "entry": r.entry, "margin": r.margin} for r in rivals],
        "n_lives": {"default": 500_000, "min": 10_000, "max": 1_000_000},
        "horizon_years": {"default": 20, "min": 20, "max": 40},
        "dt": [1.0, 0.25],
    })


def _build(cfg: dict):
    config = GameConfig(n_lives=int(cfg.get("n_lives", 500_000)), dt=float(cfg.get("dt", 0.25)),
                        horizon_years=int(cfg.get("horizon_years", 20)))
    rivals = default_rivals(int(cfg.get("n_incumbents", 4)), int(cfg.get("n_startups", 8)))
    return new_market_game(config, int(cfg.get("seed", 1)), inputs(), (PLAYER,), rivals,
                           warmup_years=int(cfg.get("warmup_years", 3)))


def new_game(cfg_json: str) -> str:
    cfg = json.loads(cfg_json)
    G["market"], G["cfg"], G["history"] = _build(cfg), cfg, []
    return summary()


def decisions_from(d: dict) -> Decisions:
    """Player decisions from JSON. Only the fields the screens use so far; unknown names are an error."""
    d = dict(d)
    kw = {}
    simple = ("marketing_budget", "marketing_split", "channels_on", "hire", "fire", "underwriting",
              "move_office_to", "buy_office", "sell_office", "borrow_mortgage", "borrow_sub_loan",
              "standby_limit", "sign_broker", "note")
    for k in simple:
        if k in d:
            kw[k] = d.pop(k)
    for k in ("launches", "consumer_research", "buy_research", "projects"):
        if k in d:
            kw[k] = tuple(d.pop(k))
    for k in ("pricing_basis", "reserving_basis"):
        if k in d:
            kw[k] = BasisChoice(**d.pop(k))
    if d:
        raise ValueError(f"unsupported decision fields: {sorted(d)}")
    return Decisions(**kw)


def step(decisions_json: str = "{}") -> str:
    m = G["market"]
    if m is None:
        raise RuntimeError("no game running")
    raw = json.loads(decisions_json or "{}")
    dec = decisions_from(raw)
    G["history"].append(raw)
    reports = m.play({PLAYER: dec})
    return _dumps({"summary": json.loads(summary()), "report": reports[PLAYER]})


def summary() -> str:
    m = G["market"]
    s = m.state
    ins = s.insurers[PLAYER]
    r = m.last_reports.get(PLAYER)
    spy = s.config.steps_per_year
    played = s.step - s.start_step
    return _dumps({
        "step": s.step, "played_steps": played, "steps_per_year": spy,
        "total_steps": s.config.n_steps - s.start_step,
        "year": played // spy + 1, "quarter": played % spy + 1,
        "game_over": s.game_over, "status": ins.status,
        "cash": getattr(r, "assets", None), "free_assets": getattr(r, "free_assets_end", None),
        "cover_ratio": getattr(r, "cover_ratio", None), "market_share": getattr(r, "market_share", None),
        "seed": s.seed, "n_insurers": len(s.insurers),
    })


def market_view(top: int = 5) -> str:
    return _dumps(market_overview(G["market"].state, PLAYER, None, int(top)))


def save() -> str:
    return json.dumps({"version": 1, "config": G["cfg"], "history": G["history"]})


def load_save(save_json: str) -> str:
    """Rebuild a game by replaying the saved decisions. Returns the summary."""
    sv = json.loads(save_json)
    if sv.get("version") != 1:
        raise ValueError("unknown save version")
    G["market"], G["cfg"], G["history"] = _build(sv["config"]), sv["config"], []
    for raw in sv["history"]:
        G["history"].append(raw)
        G["market"].play({PLAYER: decisions_from(raw)})
    return summary()
