"""launches.py: how a product gets from an idea to being sold (stage 2B, Claude-written, 22 Dec 2026).

The first product (level term or funeral cover) is chosen in the set-up quarter and sells at once. Every later one goes
through design (actuary time), filing (the second half of the fee), the regulator's approval and then waits for the
insurer to put it on sale. The state of a launch is `Insurer.launches[code] = {stage, started, ready_step, paid}`; a
product that is ready appears in `Insurer.products` with status "ready" so it can be priced, and sells once its status is
"live". sim.py calls in here; nothing here knows about the order of a step.

Fees are in first-day rand and are indexed to prices when they are charged. All the numbers are assumptions.
"""

from __future__ import annotations

import dataclasses

from deathstrain import rates
from deathstrain.game_state import Insurer, State
from deathstrain.operations import queue_project
from deathstrain.state import assumption

FIRST_PRODUCTS = ("level_term", "funeral")  # what a new insurer may open with
STAGES = ("design", "filing", "approval", "ready")
PRODUCT_NAMES = {"level_term": "Level term", "decreasing_term": "Decreasing term (bond cover)",
                 "endowment": "Endowment assurance", "funeral": "Funeral cover"}
ROLE_NAMES = {"actuary_product": "A product actuary", "actuary_valuation": "A valuation actuary"}


@dataclasses.dataclass(frozen=True)
class Rule:
    quarters_trading: int
    fee: float  # first-day rand, half at the start and half on filing
    design: int  # actuary-quarters of design work
    approval: int  # quarters the regulator takes after filing
    cover: float  # SCR cover needed after paying the half of the fee then due
    staff: tuple = ("actuary_product",)  # who must be on the staff for the whole design stage


@dataclasses.dataclass(frozen=True)
class LaunchAssumptions:
    decreasing_term: Rule = assumption(Rule(4, 1_500_000.0, 2, 1, 1.5), "A-LAUNCH-BOND",
                                       "Bond cover: quarters trading, fee, design actuary-quarters, approval quarters, cover, staff")
    funeral: Rule = assumption(Rule(4, 3_000_000.0, 2, 2, 1.5), "A-LAUNCH-FUNERAL", "Funeral cover: the same five")
    level_term: Rule = assumption(Rule(4, 3_000_000.0, 2, 2, 1.5), "A-LAUNCH-TERM", "Level term added later: the same five")
    endowment: Rule = assumption(Rule(8, 8_000_000.0, 4, 4, 2.0, ("actuary_product", "actuary_valuation")), "A-LAUNCH-ENDOW",
                                 "Endowment: the same five")
    new_trust: float = assumption(0.7, "A-LAUNCH-TRUST", "Trust in a newly launched product, as a share of trust in the company")
    trust_quarters: int = assumption(4, "A-LAUNCH-TRUSTQ", "Quarters until a new product is trusted as much as the company")


LA = LaunchAssumptions()


def rule(code: str) -> Rule:
    return getattr(LA, code)


def product_trust(on_sale_step: int, k: int) -> float:
    """The factor on the company's trust for one product: lower when it is new on sale."""
    return LA.new_trust + (1.0 - LA.new_trust) * min(1.0, max(0, k - on_sale_step) / LA.trust_quarters)


def half_fee(state: State, code: str, k: int, index: float | None = None) -> float:
    """Half the fee at quarter k's prices; the forecast passes the price level it expects as `index`."""
    return 0.5 * rule(code).fee * (rates.price_index(state, k) if index is None else index)


def under_way(ins: Insurer) -> str | None:
    """The product being designed, filed or approved (one at a time). A ready product no longer counts."""
    return next((c for c, x in ins.launches.items() if x["stage"] != "ready"), None)


def _cover_after(ins: Insurer, fee: float) -> float:
    return (ins.assets - ins.reserves - fee) / ins.scr if ins.scr > 0 else float("inf")


def requirements(state: State, ins: Insurer, code: str, k: int) -> list[dict]:
    """Everything a launch needs today, each as {label, need, have, ok} (the page colours them)."""
    r, ops = rule(code), ins.operations
    trading = max(0, k - ins.opened_step)
    fee = half_fee(state, code, k)
    cover = _cover_after(ins, fee)
    other = under_way(ins)
    money = ins.assets - ins.reserves
    out = [{"key": "trading", "label": "Quarters trading", "need": r.quarters_trading, "have": trading, "ok": trading >= r.quarters_trading},
           *({"key": role, "label": ROLE_NAMES[role], "need": 1, "have": ops.staff[role], "ok": ops.staff[role] >= 1} for role in r.staff),
           {"key": "fee", "label": "First half of the fee", "need": fee, "have": money, "ok": money >= fee},
           {"key": "cover", "label": "SCR cover after paying it", "need": r.cover, "have": None if cover == float("inf") else cover, "ok": cover >= r.cover},
           {"key": "status", "label": "Not under supervision", "need": "active", "have": ins.status, "ok": ins.status == "active"},
           {"key": "one", "label": "No other launch under way", "need": "none", "have": PRODUCT_NAMES[other] if other in PRODUCT_NAMES else other or "none", "ok": other is None}]
    return out


def why_not(state: State, ins: Insurer, code: str, k: int, starting: bool = True) -> str:
    """The plain reason a launch cannot start now; empty when it can. `starting=False` is the check made while the
    quarter runs: an actuary who resigned as it began does not turn the whole quarter down (the design waits instead)."""
    for q in requirements(state, ins, code, k):
        key = q["key"]
        if q["ok"] or (key in ROLE_NAMES and ins.operations.staff_events.get("left", {}).get(key) and not starting):
            continue
        if key == "trading":
            return f"needs {q['need']} quarters of trading, you have {q['have']}"
        if key in ROLE_NAMES:
            return f"needs {q['label'].lower()} on the staff"
        if key == "fee":
            return f"the first half of the fee is R{q['need']:,.0f} and you do not have it"
        if key == "cover":
            return f"needs a cover ratio of at least {q['need']} after paying the fee, yours would be {q['have']:.2f}"
        if key == "status":
            return "your company is under supervision"
        return "one product launch at a time"
    return ""


def can_cancel(ins: Insurer, code: str) -> bool:
    return ins.launches.get(code, {}).get("stage") in ("design", "filing")


def validate(state: State, ins: Insurer, starts: tuple, cancels: tuple, sales: tuple, k: int, codes: tuple) -> None:
    """Refuse (ValueError) anything impossible before anything is changed or charged."""
    for code in cancels:
        if not can_cancel(ins, code):
            raise ValueError(f"{ins.name}: a launch can only be cancelled before it is filed")
    for code in sales:
        line = ins.products.get(code)
        if line is None or line.status != "ready":
            raise ValueError(f"{ins.name}: {code!r} is not approved and ready to sell")
    if len(starts) > 1:
        raise ValueError(f"{ins.name}: one product launch at a time")
    for code in starts:
        if code not in codes:
            raise ValueError(f"unknown product {code!r}; known: {codes}")
        if code in ins.products or (code in ins.launches and code not in cancels):
            raise ValueError(f"{ins.name} already has {code!r}")
        busy = under_way(ins)
        if busy is not None and busy not in cancels:
            raise ValueError(f"{ins.name}: one product launch at a time")
        why = why_not(state, ins, code, k, starting=False) if busy is None else ""
        if why:
            raise ValueError(f"{ins.name}: cannot launch {code.replace('_', ' ')}: {why}")


def start(state: State, ins: Insurer, code: str, k: int) -> float:
    """Begin the design work and charge the first half of the fee (returned, for the ledger)."""
    r, fee = rule(code), half_fee(state, code, k)
    ins.launches[code] = {"stage": "design", "started": k, "ready_step": None, "paid": fee}
    for i in range(r.design):
        queue_project(ins, "launch", {"what": "launch", "code": code, "needs": list(r.staff), "final": i == r.design - 1}, k)
    return fee


def cancel(ins: Insurer, code: str) -> None:
    """Drop a launch before filing: what was paid is lost, the second half of the fee is saved."""
    ops = ins.operations
    keep = [(kd, p) for kd, p in zip(ops.project_queue, ops.queue_payloads) if not (kd == "launch" and p.get("code") == code)]
    ops.project_queue, ops.queue_payloads = [kd for kd, _ in keep], [p for _, p in keep]
    del ins.launches[code]


def design_done(ins: Insurer, code: str) -> None:
    if code in ins.launches:
        ins.launches[code]["stage"] = "filing"


def file_waiting(state: State, ins: Insurer, k: int, index: float | None = None) -> float:
    """File every finished design that the insurer can afford: pay the second half and start the regulator's clock.
    A filing that cannot be paid for waits (see filing_hold). Returns the fees charged."""
    fees = 0.0
    for code, x in ins.launches.items():
        if x["stage"] != "filing" or filing_hold(state, ins, code, k, fees, index):
            continue
        fee = half_fee(state, code, k, index)
        x.update(stage="approval", ready_step=k + rule(code).approval, paid=x["paid"] + fee)
        fees += fee
    return fees


def filing_hold(state: State, ins: Insurer, code: str, k: int, already: float = 0.0, index: float | None = None) -> str:
    """Why a finished design has not been filed yet (empty when nothing stops it)."""
    r, fee = rule(code), half_fee(state, code, k, index) + already
    if ins.status != "active":
        return "Waiting to file: your company is under supervision."
    cover = _cover_after(ins, fee)
    if cover < r.cover or ins.assets - ins.reserves < fee:
        return (f"Waiting to file: paying the second half of the fee would leave a cover ratio of {cover:.2f}, "
                f"and filing needs {r.cover}.")
    return ""
