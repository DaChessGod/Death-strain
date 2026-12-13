"""Export a few precomputed single-insurer runs to JSON for the phone viewer (web/phone/).

Claude-written (13 Dec 2026). Engine code is not touched; this only calls new_game/step.
Usage: python scripts/export_scenarios.py [n_lives] [out.json]
"""

import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "engine"), str(Path(__file__).resolve().parents[1])]

import dataclasses  # noqa: E402

from deathstrain.game_state import BasisChoice, Decisions, ProductDecision  # noqa: E402
from deathstrain.sim import basis_tables, new_game, starter_price_list, step  # noqa: E402
from deathstrain.state import GameConfig  # noqa: E402
from loaders.world import load_world_inputs  # noqa: E402

# (id, label, seed, pricing table, multiplier m, margin)
SCENARIOS = [
    ("starter1", "Starter prices, seed 1", 1, "SA85-90 light", 1.0, 0.15),
    ("starter2", "Starter prices, seed 2", 2, "SA85-90 light", 1.0, 0.15),
    ("starter3", "Starter prices, seed 3", 3, "SA85-90 light", 1.0, 0.15),
    ("cheap", "Cheap: no margin, m = 0.8", 1, "SA85-90 light", 0.8, 0.0),
    ("dear", "Dear: 40% margin", 1, "SA85-90 light", 1.0, 0.40),
    ("heavy", "Heavy table (SA85-90 heavy)", 1, "SA85-90 heavy", 1.0, 0.15),
    ("combined", "Combined table, m = 1.1", 1, "SA85-90 combined", 1.1, 0.15),
]

CH = ["direct", "agent", "broker"]  # label only; the engine's CHANNELS decides the count


def run(n, label, seed, table, m, margin, inputs):
    state = new_game(GameConfig(n_lives=n), seed, inputs)
    ins = state.insurers["You"]
    pa = dataclasses.replace(ins.products["level_term"].assumptions, margin=margin)
    basis = BasisChoice(table, m)
    pl = starter_price_list(state.world, basis, pa, state.config.dt)
    d = Decisions(pricing_basis=basis, products={"level_term": ProductDecision(price_list=pl, assumptions=pa)})
    rows, first = [], True
    while not state.game_over:
        _, reps = step(state, {"You": d} if first else None)
        first = False
        r = reps["You"]
        ye = r.year_end
        q = state.step
        row = {
            "q": q,
            "inforce": float(r.in_force_end.sum()), "new": float(r.new_business.sum()),
            "deaths": float(r.deaths.sum()), "lapses": float(r.lapses.sum()), "expiries": float(r.expiries.sum()),
            "exp_deaths": float(r.expected_deaths.sum()),
            "premiums": r.premiums, "claims": r.claims_paid, "commission": r.commission,
            "expenses": r.expenses + r.overhead, "invest": r.investment_income,
            "reins_net": r.reinsurance_recoveries + r.reinsurance_commission - r.reinsurance_premium,
            "ads": r.ads, "eds": r.eds,
            "reserves": r.reserves_end, "assets": r.assets, "scr": r.scr,
            "cover": None if r.cover_ratio == float("inf") else r.cover_ratio,
            "ae": None if r.ae_count != r.ae_count else r.ae_count,
            "status": r.status,
        }
        if ye is not None:
            row["year"] = {
                "ae_cum": ye.ae_count_cum, "ae_lo": ye.ae_count_interval[0], "ae_hi": ye.ae_count_interval[1],
                "cred": ye.credibility, "suggested_m": ye.suggested_m, "mort_profit": ye.mortality_profit,
                "tax": ye.tax_paid, "roc": ye.return_on_capital,
            }
        rows.append(row)
    return {"label": label, "seed": seed, "table": table, "m": m, "margin": margin, "n_lives": n, "quarters": rows}


def clean(o):
    if isinstance(o, float):
        return None if o != o or o in (float("inf"), float("-inf")) else round(o, 4)
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    return o


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200_000
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("web/phone/data.json")
    inputs = load_world_inputs()
    data = {sid: run(n, lab, seed, t, m, mg, inputs) for sid, lab, seed, t, m, mg in SCENARIOS}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(clean(data), separators=(",", ":")))
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KB)")
