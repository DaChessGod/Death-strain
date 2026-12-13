"""Export precomputed market runs to JSON for the phone viewer (web/phone/).

Claude-written (13 Dec 2026), refreshed for the full market (bots, price-sensitive sales, selective lapses).
Engine code is not touched; this only calls new_market_game / Market.play.
Usage: python scripts/export_scenarios.py [n_lives] [out.json]
"""

import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "engine"), str(Path(__file__).resolve().parents[1])]

import numpy as np  # noqa: E402

from deathstrain.bots import make_pricer, new_market_game  # noqa: E402
from deathstrain.game_state import PRICE_AGES, BasisChoice, Decisions, ProductDecision  # noqa: E402
from deathstrain.market import market_premium  # noqa: E402
from deathstrain.state import GameConfig  # noqa: E402
from loaders.world import load_world_inputs  # noqa: E402

REF = (0, 35 - int(PRICE_AGES[0]), 2)  # male, entry age 35, 20-year term

# id, label, blurb, seed, table, m, margin, age tilt ((lo, hi, factor), ...), follow the A/E each year end, starting capital (None = default)
SCENARIOS = [
    ("starter1", "Starter prices (seed 1)", "The default price list against 12 rivals.", 1, "SA85-90 light", 1.0, 0.15, (), False, None),
    ("starter2", "Starter prices (seed 2)", "Same prices, different luck.", 2, "SA85-90 light", 1.0, 0.15, (), False, None),
    ("undercut", "Undercut the market", "Margin 0 and m 0.9: cheapest in town, so sales jump. Watch A/E and cover.", 1, "SA85-90 light", 0.9, 0.0, (), False, None),
    ("dear", "Overpriced", "40% margin: few sales, fat margins on what you do sell.", 1, "SA85-90 light", 1.0, 0.40, (), False, None),
    ("antiselect", "Cheap for the old", "30% off at ages 50-65 attracts the unhealthy. Watch A/E climb.", 1, "SA85-90 light", 1.0, 0.15, ((50, 66, 0.7),), False, None),
    ("ruin", "Ruin case", "Thin capital (R25m), margin 0 and m 0.8, never repriced. Underpriced until the capital is gone.", 1, "SA85-90 light", 0.8, 0.0, (), False, 25e6),
    ("smart", "Reprice from A/E", "Starts cheap (m 0.9), then each year end moves m to the engine's suggestion.", 1, "SA85-90 light", 0.9, 0.05, (), True, None),
]


def decide(pricer, table, m, margin, tilt):
    rates = pricer(BasisChoice(table, m), margin).copy()
    for lo, hi, f in tilt:
        rates[:, (PRICE_AGES >= lo) & (PRICE_AGES < hi), :] *= f
    return rates


def run(n, sid, label, blurb, seed, table, m, margin, tilt, follow, capital, inputs):
    mk = new_market_game(GameConfig(n_lives=n), seed, inputs)
    st = mk.state
    if capital is not None:
        st.insurers["You"].assets = capital
    pricer = make_pricer(st)
    d = Decisions(products={"level_term": ProductDecision(price_list=decide(pricer, table, m, margin, tilt))},
                  pricing_basis=BasisChoice(table, m), reserving_basis=BasisChoice(table, m))
    rows, first, last = [], True, None
    while not st.game_over:
        human = None
        if first:
            human = {"You": d}
        elif follow and last is not None and last.year_end is not None:
            m = last.year_end.suggested_m
            human = {"You": Decisions(products={"level_term": ProductDecision(price_list=decide(pricer, table, m, margin, tilt))},
                                      pricing_basis=BasisChoice(table, m))}
        first = False
        reps = mk.play(human)
        r = last = reps["You"]
        ye = r.year_end
        mp = market_premium(r.rival_premiums)
        total = sum(float(x.in_force_end.sum()) for x in reps.values()) or 1.0
        own_px = float(st.insurers["You"].products["level_term"].price_list[REF])
        row = {
            "q": st.step - st.start_step,
            "inforce": float(r.in_force_end.sum()), "new": float(r.new_business.sum()),
            "deaths": float(r.deaths.sum()), "lapses": float(r.lapses.sum()), "expiries": float(r.expiries.sum()),
            "exp_deaths": float(r.expected_deaths.sum()),
            "premiums": r.premiums, "claims": r.claims_paid, "commission": r.commission,
            "expenses": r.expenses + r.overhead, "invest": r.investment_income,
            "reins_net": r.reinsurance_recoveries + r.reinsurance_commission - r.reinsurance_premium,
            "ads": r.ads, "eds": r.eds,
            "reserves": r.reserves_end, "assets": r.assets, "scr": r.scr,
            "cover": None if r.cover_ratio == float("inf") else r.cover_ratio,
            "status": r.status, "share": r.market_share, "m": st.insurers["You"].pricing_basis.multiplier,
            "px": [own_px, float(mp["mean"][REF]) if mp else None, float(mp["median"][REF]) if mp else None],
            "mkt": [[nme, float(x.in_force_end.sum()) / total] for nme, x in reps.items()],
        }
        if ye is not None:
            row["year"] = {
                "ae_cum": ye.ae_count_cum, "ae_lo": ye.ae_count_interval[0], "ae_hi": ye.ae_count_interval[1],
                "cred": ye.credibility, "suggested_m": ye.suggested_m, "mort_profit": ye.mortality_profit,
                "tax": ye.tax_paid,
            }
        rows.append(row)
    return {"label": label, "blurb": blurb, "seed": seed, "table": table, "m": m, "margin": margin, "n_lives": n,
            "n_rivals": len(rows[0]["mkt"]) - 1, "quarters": rows}


def clean(o):
    if isinstance(o, (float, np.floating)):
        o = float(o)
        return None if o != o or o in (float("inf"), float("-inf")) else round(o, 4)
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300_000
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("web/phone/data.json")
    inputs = load_world_inputs()
    data = {s[0]: run(n, *s, inputs) for s in SCENARIOS}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(clean(data), separators=(",", ":")))
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KB)")
