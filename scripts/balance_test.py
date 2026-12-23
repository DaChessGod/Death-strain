"""Balance test: play fixed strategies over many random games and compare the results with the targets.

    python scripts/balance_test.py                      # 10 seeds, 10 years, 500,000 lives (about 10 minutes on 4 cores)
    python scripts/balance_test.py --seeds 3 --quarters 12 --lives 100000     # a quick look
    python scripts/balance_test.py --strategies expert,steady --json out.json

Run it after every change to a model. It plays through web/py/game_api.py, the same calls the browser makes.
The strategies are scripted, so they show direction: real players will find tricks these do not.

  starter   never touches a setting after the recommended start
  steady    10% margin, hires to match demand, never reprices
  expert    prices on real expenses, reprices yearly from its own deaths, buys excess-of-loss reinsurance
            above R2m and renews it, moves marketing with its cover ratio, and launches only an endowment,
            once its cover ratio is at least 2.4
  expert_term  the expert with no launch
  beginner  opens with a careless margin, marketing and multiplier, never reprices or reinsures, hires only
            every second quarter and launches two products as soon as it is allowed
  reckless  steady, plus every launch as early as it is allowed
  random    changes price, marketing and staff at random
  endow     steady, plus an endowment launched as early as it is allowed
  funeral   steady, plus funeral cover launched as early as it is allowed
  dec_term  steady, plus decreasing term launched as early as it is allowed
  funeral_first  opens with funeral cover instead of level term and hires to match demand

Claude-assisted (22 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "engine"), str(ROOT), str(ROOT / "web" / "py")]

import game_api as api  # noqa: E402
from deathstrain import launches  # noqa: E402
from deathstrain.factors import CoxAssumptions  # noqa: E402
from deathstrain import rates  # noqa: E402

PLAYER = api.PLAYER
COX_DEATHS = CoxAssumptions().min_deaths
OFFICES = ("small", "medium", "large", "head_office")
ASSUMPTIONS = dict(initial_expense=3000.0, renewal_expense=700.0, claim_expense=500.0,
                   commission_initial=0.5, commission_renewal=0.05, margin=0.10)


def hires(market) -> dict:
    """Underwriters and operations staff to keep up with last quarter's demand; a bigger office when the teams are full."""
    ins = market.state.insurers[PLAYER]
    r = market.last_reports.get(PLAYER)
    if r is None or r.insurer != ins.id:
        return {}
    oa, ops = market.state.world.ops, ins.operations
    apps = float(sum(r.new_business)) + r.lost_sales + r.declined
    in_force = float(sum(r.in_force_end))
    need = {"underwriter": math.ceil(1.1 * apps / 300 / 1.15), "operations": math.ceil(1.1 * (in_force + apps) / 1500 / 1.15)}
    lead = oa.limits(ops.office_size)[0]
    hire, move = {}, None
    for role, n in need.items():
        have = ops.staff[role] + ops.hires_arriving[role]
        if n <= have:
            continue
        got = min(n - have, lead - have)
        if got > 0:
            hire[role] = got
        if got < n - have and ops.office_move_to is None and OFFICES.index(ops.office_size) < 3:
            move = OFFICES[OFFICES.index(ops.office_size) + 1]
    out = {}
    if hire:
        out["hire"] = hire
    elif move:
        out["move_office_to"] = move
    return out


def pursue(d: dict, market, wanted: tuple) -> None:
    """Launch the next wanted product as soon as its rules allow (hiring the actuaries it needs), and sell it once approved."""
    st = market.state
    ins = st.insurers[PLAYER]
    ready = [c for c, line in ins.products.items() if line.status == "ready"]
    if ready:
        d["start_sales"] = ready
    busy = launches.under_way(ins)
    if busy and ins.launches[busy]["stage"] == "design":  # an actuary who left is replaced, or the design waits for ever
        gone = {r: 1 for r in launches.rule(busy).staff if ins.operations.staff[r] < 1 and not ins.operations.hires_arriving[r]}
        if gone:
            d["hire"] = {**d.get("hire", {}), **gone}
            d.pop("move_office_to", None)
    code = next((c for c in wanted if c not in ins.products and c not in ins.launches), None)
    if code is None or busy:
        return
    missing = [q for q in launches.requirements(st, ins, code, st.step) if not q["ok"]]
    if not missing:
        d["launches"] = [code]
    elif all(q["key"] in launches.ROLE_NAMES for q in missing):
        need = {q["key"]: 1 for q in missing if not ins.operations.hires_arriving[q["key"]]}
        if need:
            d["hire"] = {**d.get("hire", {}), **need}
            d.pop("move_office_to", None)


def steady(launch: tuple = ()):
    def play(i, market):
        if i:
            return hires(market)
        d = {"products": {"level_term": {"assumptions": ASSUMPTIONS}}, "marketing_budget": 1_000_000, "sign_broker": True,
             "channels_on": {"broker": True, "direct": True}, "move_office_to": "large"}
        return d

    if not launch:
        return play

    def with_launches(i, market):
        d = play(i, market)
        if i:
            pursue(d, market, launch)
        return d
    return with_launches


def expert(launch: tuple = ("endowment",)):
    memory = {"m": 1.0, "marketing": 300_000.0}
    cover = {"kind": "xol_per_risk", "retention": 2e6, "limit": 5e6}

    def play(i, market):
        ins = market.state.insurers[PLAYER]
        ix = rates.price_index(market.state)
        real = ix / memory.setdefault("ix", ix)
        assumptions = dict(initial_expense=3000.0 * real, renewal_expense=700.0 * real, claim_expense=500.0 * real,
                           commission_initial=0.5, commission_renewal=0.05, margin=0.10)
        basis = lambda m: dict(table="SA85-90 light", multiplier=round(m, 3), interest=0.0805)  # noqa: E731
        if i == 0:
            return {"products": {"level_term": {"assumptions": assumptions}}, "pricing_basis": basis(memory["m"]),
                    "reserving_basis": basis(memory["m"]), "marketing_budget": memory["marketing"], "sign_broker": True,
                    "channels_on": {"broker": True, "direct": True}, "move_office_to": "large", "reinsure": [cover]}
        d = hires(market)
        if i % 8 == 7:  # the last quarter of a two-year treaty: renew it
            d["reinsure"] = [cover]
        if i % 4 == 0 and i >= 8:
            if abs(ins.suggested_m / memory["m"] - 1) > 0.03:
                memory["m"] = ins.suggested_m
            d["pricing_basis"] = basis(memory["m"])
            d["products"] = {c: {"assumptions": assumptions} for c, line in ins.products.items()
                             if line.status == "live" and c in ("level_term", "decreasing_term")}
            if ins.cover_ratio > 2.8:  # spare capital buys growth
                memory["marketing"] = min(memory["marketing"] * 1.35, 1_500_000.0)
            elif ins.cover_ratio < 1.7:
                memory["marketing"] *= 0.8
            d["marketing_budget"] = memory["marketing"] * real
        if ins.cover_ratio >= 2.4 or ins.launches or any(line.status == "ready" for line in ins.products.values()):
            pursue(d, market, launch)
        return d
    return play


def beginner(seed: int):
    rng = random.Random(seed + 500)
    margin, marketing = rng.choice([0.02, 0.05, 0.2, 0.25]), rng.choice([500_000, 1_500_000, 2_500_000])
    launch = tuple(rng.sample(["funeral", "decreasing_term", "endowment"], 2))
    multiplier = rng.choice([0.85, 1.0, 1.15])

    def play(i, market):
        if i == 0:
            basis = dict(table="SA85-90 light", multiplier=multiplier, interest=0.0805)
            return {"products": {"level_term": {"assumptions": dict(ASSUMPTIONS, margin=margin)}}, "pricing_basis": basis,
                    "reserving_basis": basis, "marketing_budget": marketing, "sign_broker": True,
                    "channels_on": {"broker": True, "direct": True}, "move_office_to": "large"}
        d = hires(market)
        if i % 2:
            d.pop("hire", None)
        if i > 4:
            pursue(d, market, launch)
        return d
    return play


def funeral_first():
    base = steady()

    def play(i, market):
        if i:
            return base(i, market)
        return {"first_product": "funeral", "marketing_budget": 1_000_000, "sign_broker": True,
                "channels_on": {"broker": True, "direct": True}}
    return play


def rando(seed: int):
    rng = random.Random(seed)

    def play(i, market):
        d = {}
        if i == 0 or rng.random() < 0.25:
            a = dict(ASSUMPTIONS, margin=rng.choice([0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4]))
            d["products"] = {"level_term": {"assumptions": a, "price_scale": rng.uniform(0.75, 1.3)}}
        if i == 0 or rng.random() < 0.3:
            d["marketing_budget"] = rng.choice([0, 2.5e5, 5e5, 1e6, 2e6, 3e6])
        if i == 0:
            d["sign_broker"] = rng.random() < 0.6
            d["channels_on"] = {"broker": d["sign_broker"], "direct": True}
            d["move_office_to"] = rng.choice(["medium", "large"])
        elif rng.random() < 0.3:
            d["hire"] = {rng.choice(["underwriter", "operations", "actuary_pricing"]): 1}
        if i and rng.random() < 0.15:
            d["buy_research"] = [rng.choice(["lapse_study", "expense_survey", "broker_survey", "rate_outlook"])]
        return d
    return play


def reckless():
    """Steady, plus every launch as early as the game allows, never watching capital."""
    base = steady()

    def play(i, market):
        d = base(i, market)
        if i:
            pursue(d, market, ("funeral", "decreasing_term", "endowment"))
        return d
    return play


STRATEGIES = {
    "reckless": lambda seed: reckless(),
    "starter": lambda seed: (lambda i, market: {}),
    "steady": lambda seed: steady(),
    "expert": lambda seed: expert(),
    "expert_term": lambda seed: expert(()),
    "beginner": beginner,
    "random": rando,
    "endow": lambda seed: steady(("endowment",)),
    "funeral": lambda seed: steady(("funeral",)),
    "dec_term": lambda seed: steady(("decreasing_term",)),
    "funeral_first": lambda seed: funeral_first(),
}


def startups(market) -> dict:
    """The start-up rivals: name -> their report for the quarter just played."""
    return {n: market.last_reports[n] for n, bot in market.bots.items() if bot.spec.entry == "startup" and n in market.last_reports}


def play_game(job: tuple) -> dict:
    name, seed, quarters, lives, check_save = job
    started = time.time()
    api.new_game(json.dumps({"seed": seed, "n_lives": lives, "horizon_years": 20}))
    strategy = STRATEGIES[name](seed)
    refused = []
    closed = {}  # start-up name -> the year it closed to new business or failed
    for i in range(quarters):
        market = api.G["market"]
        if market.state.game_over or market.state.insurers[PLAYER].status == "ruined":
            break
        decisions = strategy(i, market)
        try:
            api.step(json.dumps(decisions))
        except ValueError as e:  # a refused quarter is a fault unless the strategy asked for something it may not have
            refused.append((i + 1, str(e)))
            api.step("{}")
        for n, r in startups(market).items():
            if r.status in ("ruined", "run_off"):
                closed.setdefault(n, i // 4 + 1)
    rows = list(api.G["log"])
    deaths = int(api.G["market"].state.insurers[PLAYER].exp_cum.actual_n.sum())
    mine = rows[-1]["market_cap"]
    startup_rank = 1 + sum((r.shares.market_cap or 0.0) > mine for r in startups(api.G["market"]).values())
    reload_ok = None
    if check_save:
        text = api.save()
        before = json.loads(api.summary())
        try:
            reload_ok = json.loads(api.load_save(text)) == before
        except ValueError:
            reload_ok = False
    status = rows[-1]["status"]
    ins = api.G["market"].state.insurers[PLAYER]
    board = [ins.shareholding.confidence, *(h["confidence"] for h in ins.budget.get("history", []))]
    return {"confidence": min(board), "replaced": any(h["replaced"] for h in ins.budget.get("history", [])),
            "points": [[h["year"], h["points"], round(h["gap"], 2), [r["text"] for r in h["reasons"]]] for h in ins.budget.get("history", [])],
            "strategy": name, "seed": seed, "rows": rows, "status": status, "refused": refused, "reload_ok": reload_ok,
            "closed": closed, "startup_rank": startup_rank, "deaths": deaths, "seconds": time.time() - started}


def value(game: dict, quarter: int) -> float:
    """Market cap at the end of a quarter (1-based); a company that closed before then counts as nothing."""
    rows = game["rows"]
    if len(rows) < quarter or rows[quarter - 1]["status"] == "ruined":
        return 0.0
    return rows[quarter - 1]["market_cap"]


def report(games: list[dict], quarters: int) -> str:
    by = {}
    for g in games:
        by.setdefault(g["strategy"], {})[g["seed"]] = g
    rm = lambda x: f"R{x / 1e6:,.0f}m"  # noqa: E731
    mean = lambda xs: sum(xs) / len(xs) if xs else 0.0  # noqa: E731
    out = [f"{'strategy':13} {'games':>5} {'closed':>6} {'mean value at end':>18} {'best rank':>9} {'first top 3':>11} {'biggest 1q rise':>15}"]
    for name, seeds in by.items():
        gs = list(seeds.values())
        closed = sum(g["status"] == "ruined" for g in gs)
        ranks = [min((r["rank_full"] for r in g["rows"] if r["rank_full"] is not None), default=99) for g in gs]  # 99: never sold
        top3 = [next((r["n"] for r in g["rows"] if r["rank_full"] is not None and r["rank_full"] <= 3), None) for g in gs]
        top3 = [t for t in top3 if t is not None]
        rises = [b["market_cap"] / a["market_cap"] for g in gs for a, b in zip(g["rows"], g["rows"][1:]) if a["market_cap"] > 1e6]
        out.append(f"{name:13} {len(gs):>5} {closed:>6} {rm(mean([value(g, quarters) for g in gs])):>18} {min(ranks):>9} "
                   f"{('q' + str(min(top3))) if top3 else 'never':>11} {max(rises, default=1.0):>14.2f}x")
    out.append("")

    def check(label: str, result: str, target: str) -> None:
        out.append(f"{label:48} {result:24} target: {target}")

    def over(name: str, base: str) -> tuple[float | None, int, int]:
        """`name`'s mean value over `base`'s on the seeds both played; the games it was ahead in; the games."""
        both = sorted(set(by[name]) & set(by[base]))
        below = mean([value(by[base][s], quarters) for s in both])
        ratio = mean([value(by[name][s], quarters) for s in both]) / below if below else None
        return ratio, sum(value(by[name][s], quarters) > value(by[base][s], quarters) for s in both), len(both)

    times = lambda r: f"{r:.1f}x" if r is not None else "the other is worth nothing"  # noqa: E731
    if "expert" in by and "steady" in by:
        ratio, ahead, n = over("expert", "steady")
        check("Expert ahead of steady at the end", f"{ahead} of {n} games", "8 of 10")
        check("Expert over steady, on average", times(ratio), "at least 1.4x")
        top = sum(g["startup_rank"] <= 2 and g["status"] == "active" for g in by["expert"].values())
        check("Expert in the top two start-ups", f"{top} of {len(by['expert'])} games", "8 of 10")
    if "expert_term" in by and "steady" in by:
        check("Expert without an endowment over steady", times(over("expert_term", "steady")[0]), "at least 1.1x")
    if "expert" in by and "beginner" in by:
        check("Expert over beginner", times(over("expert", "beginner")[0]), "at least 3x")
    if "beginner" in by:
        gs = by["beginner"].values()
        check("Beginner still trading", f"{sum(g['status'] == 'active' for g in gs)} of {len(gs)}", "at most half")
    if "random" in by:
        gs = by["random"].values()
        check("Random player still trading", f"{sum(g['status'] == 'active' for g in gs)} of {len(gs)}", "fewer than 1 in 5")
    if "starter" in by:
        gs = list(by["starter"].values())
        alive = [g for g in gs if g["status"] == "active"]  # an insurer under supervision has not survived
        check("Recommended start survives", f"{len(alive)} of {len(gs)}", "at least 9 in 10")
        check("Recommended start ends in the top five", f"{sum((g['rows'][-1]['rank_full'] or 99) <= 5 for g in alive)} of {len(gs)}", "none")
    if "reckless" in by and "steady" in by:
        both = sorted(set(by["reckless"]) & set(by["steady"]))
        base = mean([value(by["steady"][s], quarters) for s in both])
        got = mean([value(by["reckless"][s], quarters) for s in both])
        lost = sum(by["reckless"][s]["status"] != "active" for s in both)
        check("Reckless over steady", f"{got / base:.1f}x, {lost} of {len(both)} lost" if base else "steady is worth nothing",
              "under 1.0x, some lost")
    if "funeral_first" in by:
        gs = list(by["funeral_first"].values())
        check("Funeral first still trading", f"{sum(g['status'] == 'active' for g in gs)} of {len(gs)}", "at least 8 in 10")
    if games:
        check("Start-ups closed by the end, on average", f"{mean([len(g['closed']) for g in games]):.1f}", "1 to 3")
        by_seed = {}  # the same seed can differ between strategies, so count over games
        for g in games:
            for n in g["closed"]:
                by_seed[n] = by_seed.get(n, 0) + 1
        if by_seed:
            worst = max(by_seed, key=by_seed.get)
            check("Most often closed start-up", f"{worst}, {by_seed[worst] / len(games):.0%} of games", "at most 60%")
    for name, seeds in by.items():
        d = sorted(g["deaths"] for g in seeds.values())
        check(f"Deaths seen by {name} by the end", f"{d[0]} to {d[-1]}, {sum(x >= COX_DEATHS for x in d)} of {len(d)} reach it",
              f"factor pricing needs {COX_DEATHS:.0f}")
    early = [r["rank_full"] for g in games for r in g["rows"] if r["n"] < 16 and r.get("rank_full")]
    if early:
        check("Best full-market rank before year 4", str(min(early)), "no better than 5th")
    if "steady" in by:
        for launch in ("endow", "funeral", "dec_term"):
            if launch in by:
                both = sorted(set(by[launch]) & set(by["steady"]))
                base = mean([value(by["steady"][s], quarters) for s in both])
                got = mean([value(by[launch][s], quarters) for s in both])
                check(f"Gain from launching {launch} early", f"{got / base:.1f}x" if base else "steady is worth nothing",
                      "under 2x" if launch == "endow" else "under 1.5x")
    for name, seeds in by.items():
        gs = list(seeds.values())
        check(f"Board confidence in {name} stays 50 or above", f"{sum(g['confidence'] >= 50 for g in gs)} of {len(gs)}; "
              f"lowest {min(g['confidence'] for g in gs):.0f}, replaced {sum(g['replaced'] for g in gs)}",
              "at least 9 in 10" if name == "steady" else "-")
    out.append("")
    for g in games:
        out.append(f"    {g['strategy']:13} seed {g['seed']:>2} {rm(value(g, quarters)):>8} {g['status']:11} "
                   f"start-up rank {g['startup_rank']}  closed: {', '.join(f'{n} (y{y})' for n, y in g['closed'].items()) or 'none'}")
    refused = [(g["strategy"], g["seed"], q, why) for g in games for q, why in g["refused"]]
    check("Refused quarters", str(len(refused)), "0")
    for r in refused[:10]:
        out.append(f"    {r[0]} seed {r[1]} quarter {r[2]}: {r[3]}")
    checked = [g for g in games if g["reload_ok"] is not None]
    if checked:
        check("Saves that reload to the same game", f"{sum(g['reload_ok'] for g in checked)} of {len(checked)}", "all")
    return "\n".join(out)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seeds", type=int, default=10)
    p.add_argument("--quarters", type=int, default=40)
    p.add_argument("--lives", type=int, default=500_000)
    p.add_argument("--strategies", default=",".join(STRATEGIES))
    p.add_argument("--processes", type=int, default=None)
    p.add_argument("--no-save-check", action="store_true", help="skip replaying each game's save (it doubles the time)")
    p.add_argument("--json", help="write every game's quarterly rows to this file")
    a = p.parse_args()
    names = a.strategies.split(",")
    unknown = set(names) - set(STRATEGIES)
    if unknown:
        p.error(f"unknown strategies: {sorted(unknown)}; known: {sorted(STRATEGIES)}")
    # only the first seed of each strategy replays its save: the replay costs as much as the game
    jobs = [(n, s, a.quarters, a.lives, s == 1 and not a.no_save_check) for n in names for s in range(1, a.seeds + 1)]
    games = []
    with Pool(a.processes, maxtasksperchild=1) as pool:  # a fresh process a game: memory is not given back between games
        for g in pool.imap_unordered(play_game, jobs):
            games.append(g)
            print(f"{len(games)}/{len(jobs)} {g['strategy']} seed {g['seed']} {g['seconds']:.0f}s {g['status']}", file=sys.stderr, flush=True)
    games.sort(key=lambda g: (names.index(g["strategy"]), g["seed"]))
    print(report(games, a.quarters))
    if a.json:
        Path(a.json).write_text(json.dumps(games))


if __name__ == "__main__":
    main()
