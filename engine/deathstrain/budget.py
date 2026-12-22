"""budget.py: the yearly budget the board judges (stage 5, part 5B).

Claude-written (22 Dec 2026), "Add yearly budgets the board judges" thread, to design/specs/stage-5.md. The numbers
are the planner's and are listed there for Devon to review.

At the start of each year the player gives the shareholders a plan: policies sold, premiums, marketing, other running
costs, profit, and (on its own line) one-off spending. It is filled in from the forecast; the game asks nothing of a
player who leaves it alone. One reforecast is allowed in the third quarter. At the year end the board compares the
result with the plan, with claims luck taken out, and its confidence (0 to 100) moves. Confidence changes the share
issue discount, the price multiple and what may be spent off plan; under 20 two year ends running, the player is
replaced.

Figures are plain dicts, so the plan and the forecast it was judged against travel in the decision log and a reload
cannot change them. Only the player is judged: an insurer that was never given a plan has none.
"""
from __future__ import annotations

import math

PLAN_LINES = ("sales", "premiums", "marketing", "running", "profit", "one_off")
FIGURES = (*PLAN_LINES, "investment")
NAMES = {"sales": "Policies sold", "premiums": "Premiums", "marketing": "Marketing", "running": "Other running costs",
         "profit": "Profit", "one_off": "Planned one-off spending"}
COST_LINES = ("marketing", "running")
# the ledger lines behind "other running costs": the same ones as the forecast's staff, office and other
RUNNING_LEDGER = ("salaries_underwriter", "salaries_operations", "salaries_actuary", "rent", "building_upkeep",
                  "medical_evidence", "outsourcing", "interest", "head_office", "research", "retention", "programmes",
                  "product_upkeep")

START_CONFIDENCE = 60.0
TOLERANCE_FLOOR, TOLERANCE_SHARE = 3e6, 0.10  # T: how far from plan the profit may be, the larger of the two
ON_PLAN = 1.0 / 3.0  # a gap within this many T is "delivered"
DELIVERED, BEAT, MISS_PER_T, MISS_MOST = 6.0, 8.0, 20.0, 20.0
COST_ALLOWED, COST_STEP, COST_POINTS, COST_MOST = 0.10, 0.10, 5.0, 15.0
COST_IGNORE = 200_000.0  # rand: an overrun smaller than this is not worth a board's time
TOO_EASY_POINTS, SUPERVISION_POINTS, REFORECAST_POINTS = 8.0, 20.0, 3.0
STOP_ADJUSTING_AFTER = 3  # years running of claims well above expected (more than the "delivered" band): the pricing, not luck
HIGH, LOW, FINAL = 75.0, 40.0, 20.0
OFF_PLAN_ONE_OFF = 3e6  # what a board that has lost patience lets you spend beyond the plan


def figures(total: dict) -> dict:
    """The budget's figures from a forecast total (forecast.total)."""
    out = total["money_out"]
    return {"sales": total["sales"], "premiums": total["money_in"]["premiums"], "marketing": out["marketing"],
            "running": out["staff"] + out["office"] + out["other"], "profit": total["profit"], "one_off": out["one_off"],
            "investment": total["money_in"]["investment"]}


def profit_of(r) -> float:
    """Operating profit of one quarter before tax: cash result less the change in reserves."""
    return (r.premiums + r.investment_income - r.claims_paid - r.commission + r.commission_refund - r.expenses - r.overhead
            - r.reinsurance_premium + r.reinsurance_recoveries + r.reinsurance_commission - (r.reserves_end - r.reserves_start))


def actuals(reports: list) -> dict:
    """The same figures from the quarters already played, and the claims luck in them (actual less expected death
    claims, net of reinsurance)."""
    led = lambda name: sum(r.ledger.get(name, 0.0) for r in reports)  # noqa: E731
    return {"sales": float(sum(sum(r.new_business) for r in reports)), "premiums": sum(r.premiums for r in reports),
            "marketing": led("marketing"), "running": sum(led(x) for x in RUNNING_LEDGER),
            "profit": sum(profit_of(r) for r in reports), "one_off": led("one_offs"),
            "investment": sum(r.investment_income for r in reports),
            "claims_luck": sum(r.net_death_claims - r.expected_net_claims for r in reports)}


def add(done: dict, ahead: dict) -> dict:
    """The quarters played plus those still forecast, with the luck taken out of the profit of the played ones."""
    out = {x: done.get(x, 0.0) + ahead[x] for x in FIGURES}
    out["profit"] += done.get("claims_luck", 0.0)
    return out


def make(forecast: dict, edits: dict | None = None, reforecast: bool = False) -> dict:
    """The entry for Decisions.budget: the forecast's figures, with the player's own numbers where they gave them."""
    plan = {x: float(forecast[x]) for x in PLAN_LINES}
    for x, v in (edits or {}).items():
        if x not in PLAN_LINES or v is None:
            continue
        v = float(v)
        if not math.isfinite(v) or (v < 0 and x != "profit"):
            raise ValueError(f"budget: {NAMES[x].lower()} must be a number" + ("" if x == "profit" else ", not negative"))
        plan[x] = v
    out = {"plan": plan, "forecast": {x: float(forecast[x]) for x in FIGURES}}
    if reforecast:
        out["reforecast"] = True
    return out


def set_plan(ins, entry: dict, year: int, quarter: int, spy: int) -> None:
    """Record the plan for `year` (quarter counts from 0). Raises ValueError when it is not the time for one."""
    plan, forecast = entry["plan"], entry["forecast"]
    if not all(math.isfinite(float(plan[x])) for x in PLAN_LINES) or not all(math.isfinite(float(forecast[x])) for x in FIGURES):
        raise ValueError("budget: every figure must be a number")
    b = ins.budget
    if quarter == 0:
        b["reforecast_used"] = False
    elif entry.get("reforecast") and quarter == spy // 2 and b.get("year") == year and not b.get("reforecast_used"):
        b["reforecast_used"] = True
        _move(ins, -REFORECAST_POINTS)
        b["last_reason"] = f"You reforecast mid-year, which cost {REFORECAST_POINTS:.0f} points."
    else:
        raise ValueError("the budget is set in the first quarter of a year, with one reforecast in the third")
    b.update(year=year, plan={x: float(plan[x]) for x in PLAN_LINES}, forecast={x: float(forecast[x]) for x in FIGURES})


def _move(ins, points: float) -> None:
    sh = ins.shareholding
    sh.confidence = min(100.0, max(0.0, sh.confidence + points))


def level(confidence: float) -> str:
    return "high" if confidence >= HIGH else "normal" if confidence >= LOW else "low" if confidence >= FINAL else "final"


def price_multiple_factor(confidence: float) -> float:
    return {"high": 1.05, "normal": 1.0}.get(level(confidence), 0.95)


def issue_discount_change(confidence: float) -> float:
    return {"high": -0.02, "normal": 0.0}.get(level(confidence), 0.05)


def check_one_off(ins, year: int, spent: float) -> None:
    """Refuse off-plan one-off spending when the board has lost patience. `spent` is the year's total so far."""
    b = ins.budget
    if b.get("year") != year or ins.shareholding.confidence >= LOW:
        return
    over = spent - b["plan"]["one_off"]
    if over > OFF_PLAN_ONE_OFF:
        raise ValueError(f"the board will not approve R{over / 1e6:,.1f}m of one-off spending that is not in your budget "
                         f"(its limit is R{OFF_PLAN_ONE_OFF / 1e6:,.0f}m while its confidence in you is under {LOW:.0f})")


def _rand(x: float) -> str:
    return f"R{abs(x) / 1e6:,.1f}m" if abs(x) >= 1e6 else f"R{abs(x) / 1e3:,.0f}k"


def judge(ins, year: int, reports: list, supervised: bool) -> dict | None:
    """The year end: compare the year with its plan and move the board's confidence. None without a plan."""
    b = ins.budget
    if b.get("year") != year:
        return None
    plan, made, got = b["plan"], b["forecast"], actuals(reports)
    luck = got["claims_luck"]
    T = max(TOLERANCE_FLOOR, TOLERANCE_SHARE * got["premiums"])
    b["claims_streak"] = b.get("claims_streak", 0) + 1 if luck > ON_PLAN * T else 0
    adjusted_for_luck = b["claims_streak"] < STOP_ADJUSTING_AFTER
    judged = got["profit"] + (luck if adjusted_for_luck else 0.0)
    gap = (judged - plan["profit"]) / T
    reasons: list[tuple[float, str]] = []

    if gap > ON_PLAN:
        reasons.append((BEAT, f"Profit was {_rand(judged - plan['profit'])} above your plan."))
    elif gap >= -ON_PLAN:
        reasons.append((DELIVERED, "You delivered your plan."))
    else:
        reasons.append((-min(MISS_MOST, MISS_PER_T * -gap), f"Profit was {_rand(plan['profit'] - judged)} below your plan."))

    cost = 0.0
    for x in COST_LINES:
        over = got[x] - plan[x]
        if over <= max(COST_IGNORE, COST_ALLOWED * plan[x]):
            continue
        steps = math.ceil((over / plan[x] - COST_ALLOWED) / COST_STEP - 1e-9) if plan[x] > 0 else math.inf
        points = min(COST_MOST - cost, COST_POINTS * max(1.0, min(steps, COST_MOST / COST_POINTS)))
        if points > 0:
            cost += points
            reasons.append((-points, f"{NAMES[x]} ran {_rand(over)} over budget."))

    if plan["profit"] < made["profit"] - T:
        reasons.append((-TOO_EASY_POINTS, "The board thinks your plan was too easy: it was well below the forecast."))
    if supervised:
        reasons.append((-SUPERVISION_POINTS, "The regulator has the company under supervision."))

    before = ins.shareholding.confidence
    _move(ins, sum(p for p, _ in reasons))
    after = ins.shareholding.confidence
    replaced = after < FINAL and b.get("warned_year") == year - 1
    if after < FINAL:
        b["warned_year"] = year
    entry = {
        "year": year, "gap": gap, "tolerance": T, "points": after - before, "confidence": after,
        "reasons": [{"points": p, "text": t} for p, t in reasons], "plan": dict(plan), "forecast": dict(made),
        "actual": got, "judged_profit": judged, "luck_taken_out": luck if adjusted_for_luck else 0.0,
        # where the profit gap came from, as effects on profit; they add up to actual profit less planned profit
        "split": _split(plan, made, got), "warning": after < FINAL and not replaced, "replaced": replaced,
    }
    b.setdefault("history", []).append(entry)
    b["last_reason"] = max(reasons, key=lambda r: abs(r[0]))[1]
    return entry


def _split(plan: dict, made: dict, got: dict) -> dict:
    costs = sum(plan[x] - got[x] for x in COST_LINES) + plan["one_off"] - got["one_off"]
    claims = -got["claims_luck"]
    investment = got["investment"] - made["investment"]
    return {"sales": got["profit"] - plan["profit"] - costs - claims - investment, "costs": costs,
            "claims_luck": claims, "investment": investment}
