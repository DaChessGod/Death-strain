"""operations.py: staff, offices, the expense ledger, actuarial projects, underwriting (growth.md §3-§6).

Claude-assisted (13 Dec 2026): written in the "Build operations: staff, offices and costs" thread to
Devon's answers (economies of scale for everyone, random lost sales, wages that escalate a little,
medical fees on every application assessed, projects wait in the queue). Logged in docs/AUTHORSHIP.md.

Pure functions on an Insurer's Operations; sim.step calls them and market.new_business calls
`underwrite`. All amounts are game-scale rand. Per-step amounts use dt (a year is 1.0).
Not here yet: buying offices, mortgage, subordinated loan, standby facility (next PR), the research
contents (industry statistics need market_overview).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from deathstrain.game_state import (
    Decisions, Insurer, OFFICE_SIZES, ROLES, UNDERWRITING_LEVELS,
)
from deathstrain.state import assumption

ACTUARY_ROLES = ("actuary_valuation", "actuary_pricing", "actuary_product")
PRICING_KINDS = ("reprice", "pricing_basis", "model_upgrade")
UW_UNITS = {"full": 1.0, "simplified": 0.25, "none": 0.0}  # underwriter time per application


@dataclass(frozen=True)
class OpsAssumptions:
    salary_underwriter: float = assumption(550_000.0, "A-OPS-SALUW", "Underwriter cost to company (rand a year)")
    salary_operations: float = assumption(320_000.0, "A-OPS-SALOPS", "Operations clerk cost to company (rand a year)")
    salary_actuary: float = assumption(1_400_000.0, "A-OPS-SALACT", "Actuary cost to company (rand a year)")
    uw_capacity: float = assumption(1_200.0, "A-OPS-UWCAP", "Fully underwritten applications one underwriter assesses a year (300 a quarter)")
    ops_capacity: float = assumption(1_500.0, "A-OPS-OPSCAP", "In-force policies one operations clerk looks after")
    outsource_fee: float = assumption(400.0, "A-OPS-OUTSRC", "Outsourcing cost per policy above capacity (rand a year, R100 a quarter)")
    medical_full: float = assumption(600.0, "A-OPS-MEDFULL", "Medical evidence per fully underwritten application (rand)")
    medical_simplified: float = assumption(100.0, "A-OPS-MEDSIMP", "Evidence per simplified application (rand)")
    decline_threshold: float = assumption(3.0, "A-OPS-DECLINE", "Decline when the visible-trait mortality multiplier is above this")
    recruit_share: float = assumption(0.15, "A-OPS-RECRUIT", "Recruitment fee as a share of annual salary")
    severance_months: float = assumption(1.0, "A-OPS-SEVER", "Severance in months of salary")
    head_office: float = assumption(1_500_000.0, "A-OPS-HEADOFF", "Head office cost (rand a year); it takes head_office_desks desks")
    head_office_desks: int = assumption(2, "A-OPS-HODESKS", "Desks used by head office")
    # size: (desks, moving cost, rent per desk per month)
    offices: tuple = assumption(
        (("small", 6, 0.0, 3_000.0), ("medium", 15, 600_000.0, 2_800.0),
         ("large", 40, 1_500_000.0, 2_500.0), ("head_office", 100, 4_000_000.0, 2_200.0)),
        "A-OPS-OFFICES", "Office sizes: (name, desks, moving cost, rent per desk per month)")
    broker_fee: float = assumption(500_000.0, "A-OPS-BROKERFEE", "One-off broker agreement signing fee")
    marketing_m0: float = assumption(250_000.0, "A-OPS-M0", "Marketing scale M0 (rand a quarter): reach is 1 - exp(-M/M0)")
    inflation: float = assumption(0.045, "A-OPS-INFL", "Yearly escalation of salaries, rent, head office and outsourcing")
    scale_max: float = assumption(0.30, "A-OPS-SCALEMAX", "Best capacity gain per head from book size (economy of scale)")
    scale_book_lo: float = assumption(500.0, "A-OPS-SCALELO", "In-force policies at which the scale gain starts")
    scale_book_hi: float = assumption(10_000.0, "A-OPS-SCALEHI", "In-force policies at which the scale gain is at its maximum")
    ops_renewal_share: float = assumption(0.95, "A-OPS-ALLOC", "Share of operations cost that is renewal (rest is claims)")
    fee_industry_stats: float = assumption(150_000.0, "A-OPS-FEESTAT", "Industry statistics (rand a year)")
    fee_mortality_study: float = assumption(300_000.0, "A-OPS-FEEMORT", "Industry mortality study (rand)")
    fee_lapse_study: float = assumption(150_000.0, "A-OPS-FEELAPSE", "Industry lapse study (rand)")
    fee_expense_survey: float = assumption(100_000.0, "A-OPS-FEEEXP", "Industry expense survey (rand)")

    def office(self, size: str) -> tuple[int, float, float]:
        for name, desks, move, rent in self.offices:
            if name == size:
                return desks, move, rent
        raise ValueError(f"unknown office size {size!r}")

    def salary(self, role: str) -> float:
        return {"underwriter": self.salary_underwriter, "operations": self.salary_operations}.get(role, self.salary_actuary)

    def research_fee(self, report: str, lapse_survey_fee: float) -> float:
        return {"industry_stats": self.fee_industry_stats, "mortality_study": self.fee_mortality_study,
                "lapse_study": self.fee_lapse_study, "expense_survey": self.fee_expense_survey,
                "lapse_survey": lapse_survey_fee}[report]


def cost_index(k: int, dt: float, oa: OpsAssumptions) -> float:
    """Escalation of wages and rent at the start of step k."""
    return (1.0 + oa.inflation) ** (k * dt)


def scale_factor(book: float, oa: OpsAssumptions) -> float:
    """Capacity per head, 1 for a small book up to 1 + scale_max for a big one (log scale)."""
    if book <= oa.scale_book_lo:
        return 1.0
    share = np.log(book / oa.scale_book_lo) / np.log(oa.scale_book_hi / oa.scale_book_lo)
    return 1.0 + oa.scale_max * float(min(1.0, share))


def starting_staff() -> dict[str, int]:
    return {"underwriter": 1, "operations": 1, "actuary_valuation": 1, "actuary_pricing": 0, "actuary_product": 0}


def desks(ops, oa: OpsAssumptions) -> int:
    return oa.office(ops.office_size)[0]


def headcount(ops, oa: OpsAssumptions, include_arriving: bool = True) -> int:
    n = oa.head_office_desks + sum(ops.staff.values())
    return n + (sum(ops.hires_arriving.values()) if include_arriving else 0)


def broker_open(ins: Insurer, k: int) -> bool:
    ag = ins.operations.broker_agreement_step
    return bool(ins.channels_on["broker"]) and 0 <= ag <= k


def marketing_factor(ins: Insurer, dt: float, oa: OpsAssumptions) -> float:
    """1 - exp(-M/M0) with M and M0 both per quarter (so dt does not change the reach)."""
    return float(1.0 - np.exp(-ins.marketing_budget / (oa.marketing_m0 * dt * 4.0)))


# ---------------------------------------------------------------------------
# start of step: arrivals
# ---------------------------------------------------------------------------


def start_of_step(ins: Insurer) -> None:
    ops = ins.operations
    for r in ROLES:
        ops.staff[r] += ops.hires_arriving[r]
        ops.hires_arriving[r] = 0
    if ops.office_move_to is not None:
        ops.office_size, ops.office_move_to = ops.office_move_to, None


# ---------------------------------------------------------------------------
# staff, office, channels (the player's levers); returns one-off costs paid this step
# ---------------------------------------------------------------------------


def apply_levers(ins: Insurer, d: Decisions, k: int, dt: float, oa: OpsAssumptions) -> float:
    """Fire (immediate, severance), hire (arrive next step, recruitment fee), underwriting levels,
    office move, broker agreement. Returns the one-off cost. Raises ValueError for an impossible lever."""
    ops, idx, one_offs = ins.operations, cost_index(k, dt, oa), 0.0
    # check everything first, so a refused lever changes nothing
    for role, n in d.fire.items():
        if n > ops.staff[role]:
            raise ValueError(f"{ins.name}: cannot let go {n} {role}; only {ops.staff[role]} on the staff")
    left = ops.staff["actuary_valuation"] - d.fire.get("actuary_valuation", 0) + ops.hires_arriving["actuary_valuation"]
    if left < 1:
        raise ValueError(f"{ins.name}: a licensed insurer needs a valuation actuary (head of the actuarial function)")
    fired = sum(d.fire.values())
    if d.move_office_to is not None:
        if ops.office_move_to is not None:
            raise ValueError(f"{ins.name}: an office move is already under way")
        if d.move_office_to == ops.office_size:
            raise ValueError(f"{ins.name}: already in the {ops.office_size} office")
        if headcount(ops, oa) - fired + sum(d.hire.values()) > oa.office(d.move_office_to)[0]:
            raise ValueError(f"{ins.name}: the {d.move_office_to} office has only {oa.office(d.move_office_to)[0]} desks")
    if d.hire and headcount(ops, oa) - fired + sum(d.hire.values()) > desks(ops, oa):
        raise ValueError(f"{ins.name}: {headcount(ops, oa) - fired + sum(d.hire.values())} people need desks "
                         f"but the {ops.office_size} office has {desks(ops, oa)}")
    for role, n in d.fire.items():
        ops.staff[role] -= n
        one_offs += n * oa.salary(role) * idx * oa.severance_months / 12.0
    if d.move_office_to is not None:
        ops.office_move_to = d.move_office_to
        one_offs += oa.office(d.move_office_to)[1]
    for role, n in d.hire.items():
        one_offs += n * oa.salary(role) * oa.recruit_share
        ops.hires_arriving[role] += n
    for ch, level in d.underwriting.items():
        ops.underwriting[ch] = level
    if d.sign_broker and ops.broker_agreement_step < 0:
        ops.broker_agreement_step = k + 1
        one_offs += oa.broker_fee
    return one_offs


# ---------------------------------------------------------------------------
# actuarial projects
# ---------------------------------------------------------------------------


def queue_project(ins: Insurer, kind: str, payload: dict, k: int) -> None:
    ins.operations.project_queue.append(kind)
    ins.operations.queue_payloads.append({"queued": k, **payload})


def run_projects(ins: Insurer, k: int, spy: int, apply) -> tuple[list[str], list[tuple[str, int]]]:
    """Give each actuary one project this step, first come first served. Valuation actuaries are
    generalists except in Q4, when the year-end valuation takes them. `apply(payload)` carries out a
    finished project. Returns (finished kinds, waiting (kind, steps waited))."""
    ops = ins.operations
    year_end = (k + 1) % spy == 0
    free = {"valuation": 0 if year_end else ops.staff["actuary_valuation"],
            "pricing": ops.staff["actuary_pricing"], "product": ops.staff["actuary_product"]}
    teams_for = {"reserving_basis": ("valuation",), "launch": ("product", "valuation")}
    done, keep_kinds, keep_payloads = [], [], []
    for kind, payload in zip(ops.project_queue, ops.queue_payloads):
        team = next((t for t in teams_for.get(kind, ("pricing", "valuation")) if free[t] > 0), None)
        if team is None:
            keep_kinds.append(kind)
            keep_payloads.append(payload)
            continue
        free[team] -= 1
        done.append(kind)
        if payload.get("final", True):
            apply(payload)
    ops.project_queue, ops.queue_payloads = keep_kinds, keep_payloads
    return done, [(kd, k - p["queued"]) for kd, p in zip(keep_kinds, keep_payloads)]


# ---------------------------------------------------------------------------
# underwriting
# ---------------------------------------------------------------------------


def visible_multiplier(people, t: float, model, level: str) -> np.ndarray | None:
    """Mortality multiplier of each person as an underwriter at this level sees it (frailty is never
    visible). Full sees every trait; simplified sees smoker status and declared conditions only."""
    from deathstrain.mortality import taper, trait_multiplier
    from deathstrain.population import CONDITION_ORDER, trait_age_band
    from deathstrain.state import CONDITION_FLAGS
    if level == "none":
        return None
    ma = model.ma
    if level == "full":
        return trait_multiplier(people, t, ma, model.norm)
    age = people.age(t)
    shrink = taper(age, ma)
    smoker_r = np.asarray(ma.smoker_ratio, dtype=float)[trait_age_band(age)]
    out = np.where(people.smoker, 1 + ma.smoker_gap * (smoker_r - 1), 1.0)
    for name, mult in zip(CONDITION_ORDER, ma.conditions):
        has = (people.conditions & np.uint8(CONDITION_FLAGS[name])) != 0
        out = out * np.where(has, 1 + shrink * (mult - 1), 1.0)
    return out


def underwrite(ins: Insurer, people, t: float, model, who: np.ndarray, chan_names: np.ndarray,
               order_u: np.ndarray, capacity_scale: float, dt: float, oa: OpsAssumptions) -> dict:
    """Decide which of an insurer's applicants (indices `who` into people, channel name per applicant)
    get a policy. Underwriter time runs out in a random order (`order_u`, one uniform per applicant):
    applicants past capacity are lost sales; the rest are assessed (and paid for) and declined when their
    visible multiplier is above the threshold. Returns masks and money."""
    n = who.size
    level_of = np.asarray([ins.operations.underwriting[c] for c in chan_names]) if n else np.asarray([])
    units = np.asarray([UW_UNITS[lv] for lv in level_of]) if n else np.zeros(0)
    capacity = ins.operations.staff["underwriter"] * oa.uw_capacity * dt * capacity_scale
    order = np.argsort(order_u, kind="stable")
    used = np.cumsum(units[order])
    assessed_ok = np.zeros(n, bool)
    assessed_ok[order] = used <= capacity + 1e-9
    lost = ~assessed_ok
    accept = assessed_ok.copy()
    declined = np.zeros(n, bool)
    medical = 0.0
    for lv, fee in (("full", oa.medical_full), ("simplified", oa.medical_simplified)):
        m = assessed_ok & (level_of == lv)
        if m.any():
            medical += fee * int(m.sum())
            mult = visible_multiplier(people, t, model, lv)[who[m]]
            bad = np.zeros(n, bool)
            bad[np.flatnonzero(m)[mult > oa.decline_threshold]] = True
            declined |= bad
            accept &= ~bad
    return {"accept": accept, "lost": int(lost.sum()), "declined": int(declined.sum()), "medical": medical,
            "units_used": float(units[assessed_ok].sum()), "capacity": capacity}


# ---------------------------------------------------------------------------
# the ledger (growth.md §6)
# ---------------------------------------------------------------------------


def step_ledger(ins: Insurer, k: int, dt: float, oa: OpsAssumptions, *, medical: float, in_force: int, scale: float,
                commission_initial: float, commission_renewal: float, research: float, one_offs: float) -> dict[str, float]:
    ops, idx = ins.operations, cost_index(k, dt, oa)
    s = ops.staff
    _, _, rent_pd = oa.office(ops.office_size)
    ops_cap = s["operations"] * oa.ops_capacity * scale
    overflow = max(0.0, in_force - ops_cap)
    return {
        "salaries_underwriter": s["underwriter"] * oa.salary_underwriter * idx * dt,
        "salaries_operations": s["operations"] * oa.salary_operations * idx * dt,
        "salaries_actuary": sum(s[r] for r in ACTUARY_ROLES) * oa.salary_actuary * idx * dt,
        "medical_evidence": medical,
        "outsourcing": overflow * oa.outsource_fee * idx * dt,
        "rent": desks(ops, oa) * rent_pd * 12.0 * idx * dt,
        "head_office": oa.head_office * idx * dt,
        "marketing": ins.marketing_budget,
        "commission_initial": commission_initial,
        "commission_renewal": commission_renewal,
        "research": research,
        "one_offs": one_offs,
    }


def allocate(ledger: dict[str, float], ops, oa: OpsAssumptions) -> dict[str, float]:
    """Fixed allocation keys (growth.md §6.2): initial, renewal, claim, overhead, one-off."""
    total_desks = max(desks(ops, oa), 1)
    uw_rent = ledger["rent"] * ops.staff["underwriter"] / total_desks
    ops_rent = ledger["rent"] * ops.staff["operations"] / total_desks
    rest_rent = ledger["rent"] - uw_rent - ops_rent
    operations_cost = ledger["salaries_operations"] + ledger["outsourcing"] + ops_rent
    return {
        "initial": ledger["salaries_underwriter"] + ledger["medical_evidence"] + ledger["marketing"] + uw_rent,
        "renewal": oa.ops_renewal_share * operations_cost,
        "claim": (1 - oa.ops_renewal_share) * operations_cost,
        "overhead": ledger["salaries_actuary"] + ledger["head_office"] + ledger["research"] + rest_rent,
        "one_off": ledger["one_offs"],
    }


def unit_costs(rows: list[dict[str, float]]) -> dict[str, float]:
    """I-hat, e-hat (per policy-year), f-hat and overhead per policy-year over the last rows (up to 4 steps)."""
    nan = float("nan")
    s = lambda key: sum(r.get(key, 0.0) for r in rows)  # noqa: E731
    new, years, claims = s("new_policies"), s("policy_years"), s("claims")
    return {
        "I_hat": s("initial") / new if new > 0 else nan,
        "e_hat": s("renewal") / years if years > 0 else nan,
        "f_hat": s("claim") / claims if claims > 0 else nan,
        "overhead_per_policy_year": s("overhead") / years if years > 0 else nan,
    }
