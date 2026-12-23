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

from types import SimpleNamespace

import numpy as np

from deathstrain.game_state import (
    AGE_BANDS, BUILDING_RECOGNISED, Decisions, Insurer, OFFICE_SIZES, ROLES, STUDY_TEAMS, TEAMS, UNDERWRITING_LEVELS,
)
from deathstrain import programmes
from deathstrain.state import assumption

ACTUARY_ROLES = ("actuary_valuation", "actuary_pricing", "actuary_product")
GRAD_ROLES = ("grad_valuation", "grad_pricing", "grad_product", "grad_underwriter", "grad_operations")


def qualified_role(grad: str) -> str:
    """The role a graduate or trainee becomes: grad_pricing -> actuary_pricing, grad_underwriter -> underwriter."""
    key = grad.split("_", 1)[1]
    return f"actuary_{key}" if key in TEAMS else key


def experience_boost(ops, oa: OpsAssumptions, role: str) -> float:
    """Output multiplier from the role's average time in the job (Devon, 13 Dec: workers improve with experience)."""
    n = ops.staff[role]
    years = ops.tenure[role] / n if n > 0 else 0.0
    return 1.0 + oa.exp_gain * (1.0 - float(np.exp(-years / oa.exp_tau)))


def accrue_experience(ins: Insurer, dt: float) -> None:
    """Everyone on the staff gains dt years in the job."""
    ops = ins.operations
    for r in ROLES:
        ops.tenure[r] += ops.staff[r] * dt


def annual_pay_round(ins: Insurer, k: int, spy: int, index_now: float, index_before: float, oa: OpsAssumptions) -> None:
    """At the start of each year after the first the company gives its pay rise (Devon, 13 Dec). Market wages follow the
    simulated price level, so pay as a multiple of the market moves by (1 + rise) / market growth: a rise under inflation
    lowers pay against the market, which raises the chance people leave. Pay stays within 0.5 to 2 times the market."""
    if k < spy or k % spy != 0:
        return
    ops = ins.operations
    market = index_now / index_before - 1.0
    factor = (1.0 + ops.raise_rate) / (1.0 + market)
    for r in ROLES:
        ops.pay[r] = float(min(2.0, max(0.5, ops.pay[r] * factor)))
    ops.last_raise = {"step": k, "raise": float(ops.raise_rate), "market": float(market)}


def _leave(ops, role: str, n: int) -> None:
    """n people of this role go (fired, poached): the role keeps the average of those who stay."""
    if n and ops.staff[role] > 0:
        ops.tenure[role] = max(0.0, ops.tenure[role] * (1.0 - n / ops.staff[role]))


def effective_staff(ops, oa, role: str) -> float:
    """Capacity-equivalent head-count of underwriters or operations clerks: qualified staff plus trainees (up to the supervision
    limit, less their time in training)."""
    g = ops.staff[f"grad_{role}"]
    q = ops.staff[role]
    gr = oa.grad_output * min(g, oa.ratio(ops.office_size) * q) * oa.study(ops.study[role])[1] * experience_boost(ops, oa, f"grad_{role}") if q >= 1 else 0.0
    return q * experience_boost(ops, oa, role) + gr
PRICING_KINDS = ("reprice", "pricing_basis", "model_upgrade")
UW_UNITS = {"full": 1.0, "simplified": 0.25, "none": 0.0}  # underwriter time per application
UW_CODE = {"full": 0, "simplified": 1, "none": 2}  # as stored in Policies.uw
UW_LEVEL = tuple(UW_CODE)


@dataclass(frozen=True)
class OpsAssumptions:
    salary_underwriter: float = assumption(550_000.0, "A-OPS-SALUW", "Underwriter cost to company (rand a year)")
    salary_operations: float = assumption(320_000.0, "A-OPS-SALOPS", "Operations clerk cost to company (rand a year)")
    salary_actuary: float = assumption(1_400_000.0, "A-OPS-SALACT", "Actuary cost to company (rand a year)")
    salary_graduate: float = assumption(450_000.0, "A-OPS-SALGRAD", "Graduate actuary cost to company at the market rate (rand a year)")
    salary_trainee: tuple = assumption((("grad_underwriter", 250_000.0), ("grad_operations", 150_000.0)), "A-OPS-SALTRAIN", "Trainee underwriter and clerk cost to company at the market rate (rand a year)")
    grad_output: float = assumption(0.4, "A-OPS-GRADOUT", "Projects a quarter one graduate adds, as a share of a qualified actuary's one")
    # study level: (study cost a graduate a year, share of time left for work, chance of qualifying in a year)
    study_levels: tuple = assumption((("off", 0.0, 1.0, 0.0), ("standard", 60_000.0, 0.9, 0.25), ("full", 120_000.0, 0.8, 0.30)),
                                     "A-OPS-STUDY", "Exam support: (level, cost a graduate a year, share of time at work, yearly chance of qualifying)")
    quit_base: tuple = assumption((("underwriter", 0.12), ("operations", 0.15), ("actuary", 0.12), ("grad", 0.20), ("grad_study", 0.10)),
                                  "A-OPS-QUIT", "Yearly chance a person leaves at market pay (graduates: without and with exam support)")
    pay_sensitivity: float = assumption(6.0, "A-OPS-PAYSENS", "Leaving chance is multiplied by exp(-this x (pay / market - 1)), never below 1% a year")
    uw_price_sens: float = assumption(4.0, "A-UW-PRICESENS", "Applicants' taste for a cheaper premium when choosing an underwriting level: utility is -this x ln(1 + adjustment)")
    uw_hassle: tuple = assumption((("full", 0.30), ("simplified", 0.08), ("none", 0.0)), "A-UW-HASSLE", "Effort and delay an applicant feels at each underwriting level (utility cost)")
    uw_check: tuple = assumption((("full", 1.0), ("simplified", 0.4), ("none", 0.0)), "A-UW-CHECK", "How much of their hidden risk an underwriting level would reveal")
    uw_risk_weight: float = assumption(1.5, "A-UW-RISKW", "Applicants avoid being checked in proportion to their own hidden risk: utility adds this x ln risk x (1 - check)")
    exp_gain: float = assumption(0.40, "A-OPS-EXPGAIN", "Most extra output experience can give a worker (0.4 = +40%)")
    exp_tau: float = assumption(3.0, "A-OPS-EXPTAU", "Years of average time in the job to earn 63% of that gain: output = 1 + gain x (1 - exp(-years / tau))")
    uw_capacity: float = assumption(1_200.0, "A-OPS-UWCAP", "Fully underwritten applications one underwriter assesses a year (300 a quarter)")
    ops_capacity: float = assumption(1_500.0, "A-OPS-OPSCAP", "In-force policies one operations clerk looks after")
    outsource_fee: float = assumption(400.0, "A-OPS-OUTSRC", "Outsourcing cost per policy above capacity (rand a year, R100 a quarter)")
    medical_full: float = assumption(600.0, "A-OPS-MEDFULL", "Medical evidence per fully underwritten application (rand)")
    medical_simplified: float = assumption(100.0, "A-OPS-MEDSIMP", "Evidence per simplified application (rand)")
    decline_threshold: float = assumption(3.0, "A-OPS-DECLINE", "Decline when the visible-trait mortality multiplier is above this")
    rate_threshold: float = assumption(1.25, "A-OPS-RATETHRESH", "With rating on, applicants whose visible multiplier is above this are accepted at a higher premium")
    rate_share: float = assumption(0.65, "A-OPS-RATESHARE", "Share of the premium that pays for mortality: the loading is this share of the extra mortality")
    review_guarantee_years: int = assumption(3, "A-OPS-REVGUAR", "Years a reviewable premium is guaranteed from the start of a policy")
    review_max: float = assumption(0.5, "A-OPS-REVMAX", "Largest single premium increase on reviewable policies (a fraction); at most one review a year per product")
    rate_cap: float = assumption(3.0, "A-OPS-RATECAP", "Largest premium multiple a rated applicant is charged")
    rate_decline: float = assumption(5.0, "A-OPS-RATEDECLINE", "With rating on, decline only above this visible multiplier")
    recruit_share: float = assumption(0.15, "A-OPS-RECRUIT", "Recruitment fee as a share of annual salary")
    severance_months: float = assumption(1.0, "A-OPS-SEVER", "Severance in months of salary")
    head_office: float = assumption(1_500_000.0, "A-OPS-HEADOFF", "Head office cost (rand a year); it takes head_office_desks desks")
    head_office_desks: int = assumption(2, "A-OPS-HODESKS", "Desks used by head office")
    # size: (leaders a team may have, juniors per leader, moving cost, rent per desk per month)
    offices: tuple = assumption(
        (("small", 2, 3, 0.0, 800.0), ("medium", 4, 4, 600_000.0, 900.0),
         ("large", 7, 5, 1_500_000.0, 800.0), ("head_office", 12, 6, 4_000_000.0, 700.0)),
        "A-OPS-OFFICES", "Office sizes (Devon, 13 Dec): (name, qualified leaders a team may have, juniors per leader, moving cost, rent per desk per month); a desk for every person the office allows, plus head office")
    broker_fee: float = assumption(500_000.0, "A-OPS-BROKERFEE", "One-off broker agreement signing fee")
    marketing_m0: float = assumption(1_250_000.0, "A-OPS-M0", "Marketing scale M0 (rand a quarter): reach is 1 - exp(-adstock/(M0 x crowding))")
    adstock_keep: float = assumption(0.6, "A-OPS-ADKEEP", "Share of last quarter's advertising people still remember")
    trust_start: float = assumption(0.5, "A-OPS-TRUST0", "Share of shoppers who will consider a brand-new insurer (both channels)")
    trust_years: float = assumption(2.5, "A-OPS-TRUSTYEARS", "Years of trading that close 63% of the trust gap")
    incumbent_years: float = assumption(5.0, "A-OPS-INCYEARS", "Years the established insurers have already traded when the game starts")
    crowd_norm: float = assumption(1_000_000.0, "A-OPS-CROWD", "Rivals' average adstock (rand a quarter) that counts as normal advertising")
    crowd_min: float = assumption(0.5, "A-OPS-CROWDMIN", "Floor on rivals' advertising relative to normal (the factor on M0 is its square root)")
    crowd_max: float = assumption(2.0, "A-OPS-CROWDMAX", "Cap on rivals' advertising relative to normal (the factor on M0 is its square root)")
    brand_b0: float = assumption(1_000_000.0, "A-BRAND-B0", "Brand-building scale (rand a quarter): effort is 1 - exp(-B/B0)")
    brand_build: float = assumption(0.5, "A-BRAND-BUILD", "Awareness gained a year at full effort, as a share of the gap to 1")
    brand_decay: float = assumption(0.3, "A-BRAND-DECAY", "Share of awareness that fades each year without spending")
    brand_lift_direct: float = assumption(0.5, "A-BRAND-LIFTD", "Direct reach is multiplied by 1 + this x awareness")
    brand_lift_broker: float = assumption(0.25, "A-BRAND-LIFTB", "Broker reach is multiplied by 1 + this x awareness")
    inflation: float = assumption(0.045, "A-OPS-INFL", "Yearly escalation of salaries, rent, head office and outsourcing")
    scale_max: float = assumption(0.30, "A-OPS-SCALEMAX", "Best capacity gain per head from book size (economy of scale)")
    scale_book_lo: float = assumption(500.0, "A-OPS-SCALELO", "In-force policies at which the scale gain starts")
    scale_book_hi: float = assumption(10_000.0, "A-OPS-SCALEHI", "In-force policies at which the scale gain is at its maximum")
    ops_renewal_share: float = assumption(0.95, "A-OPS-ALLOC", "Share of operations cost that is renewal (rest is claims)")
    purchase_prices: tuple = assumption((("medium", 12_000_000.0), ("large", 25_000_000.0), ("head_office", 50_000_000.0)),
                                        "A-OPS-PRICES", "Purchase price of each office size that can be bought")
    maintenance: float = assumption(0.015, "A-OPS-MAINT", "Upkeep of an owned building (share of value a year)")
    property_growth: float = assumption(0.05, "A-OPS-PROPG", "Yearly growth of the building's value")
    sell_cost: float = assumption(0.05, "A-OPS-SELLCOST", "Selling costs (share of value)")
    prime: float = assumption(0.1075, "A-OPS-PRIME", "Prime rate (repo 7.25% + 3.5%), fixed in the demo")
    mortgage_ltv: float = assumption(0.70, "A-OPS-LTV", "Mortgage as a share of the building's value")
    mortgage_margin: float = assumption(0.015, "A-OPS-MORTMARGIN", "Mortgage rate over prime")
    mortgage_years: int = assumption(10, "A-OPS-MORTYEARS", "Mortgage term (equal principal each step)")
    sub_cap: float = assumption(0.50, "A-OPS-SUBCAP", "Largest subordinated loan as a share of SCR")
    sub_years: int = assumption(5, "A-OPS-SUBYEARS", "Subordinated loan term (repaid in one go)")
    sub_spreads: tuple = assumption((0.03, 0.05, 0.07), "A-OPS-SUBSPREAD", "Spread over prime when cover ratio is >=2, 1.5 to 2, below 1.5")
    covenant_cover: float = assumption(1.2, "A-OPS-COVENANT", "Cover ratio below which the sub loan spread rises")
    covenant_surcharge: float = assumption(0.03, "A-OPS-COVSURCH", "Extra spread while the covenant is breached")
    standby_fee: float = assumption(0.005, "A-OPS-STANDBYFEE", "Commitment fee on the standby limit (a year)")
    standby_min_cover: float = assumption(1.5, "A-OPS-STANDBYCOVER", "Cover ratio needed to arrange a standby facility")
    fee_industry_stats: float = assumption(150_000.0, "A-OPS-FEESTAT", "Industry statistics (rand a year)")
    fee_mortality_study: float = assumption(300_000.0, "A-OPS-FEEMORT", "Industry mortality study (rand): the pooled data of every other insurer, two years old")
    fee_mortality_reinsurer: float = assumption(0.0, "A-OPS-FEEMREINS", "Reinsurer's pooled mortality data (rand): free to an insurer that holds a treaty, as reinsurers support their cedants")
    fee_mortality_rival: float = assumption(400_000.0, "A-OPS-FEEMRIVAL", "A rival's anonymised book through a consultant (rand)")
    product_upkeep: float = assumption(800_000.0, "A-OPS-PRODKEEP", "Systems, compliance and product review for every product on sale beyond the first, rand a year")
    retention_cost: float = assumption(400_000.0, "A-OPS-RETCOST", "Retention programme: running cost, rand a year (a persistency team, win-back calls, service)")
    retention_cut: float = assumption(0.15, "A-OPS-RETCUT", "Retention programme: cut in lapse rates in policy years 1 and 2")
    retention_eta: float = assumption(0.5, "A-OPS-RETETA", "Retention programme: share of the healthy-lives-leave-first effect it removes (it keeps the healthy, who are the ones who would otherwise go)")
    fee_scale: float = assumption(0.004, "A-OPS-FEESCALE", "Research fees scale with your book: consultants price by scope, so a fee is its base fee plus this share of your annual premium in force")
    fee_lapse_study: float = assumption(150_000.0, "A-OPS-FEELAPSE", "Industry lapse study (rand)")
    fee_expense_survey: float = assumption(100_000.0, "A-OPS-FEEEXP", "Industry expense survey (rand)")
    fee_broker_survey: float = assumption(100_000.0, "A-OPS-FEEBROKER", "Broker survey (rand)")
    fee_competitor_intel: float = assumption(120_000.0, "A-OPS-FEECOMP", "Competitor intelligence (rand)")
    fee_price_sensitivity: float = assumption(200_000.0, "A-OPS-FEEPRICE", "Price-sensitivity study (rand)")
    fee_economic_scenarios: float = assumption(150_000.0, "A-OPS-FEESCEN", "Economic scenario report (rand): five named shocks run through your own book")
    fee_reinsurance_survey: float = assumption(50_000.0, "A-OPS-FEERESURV", "Reinsurance market survey (rand): what each reinsurer would quote for each treaty type, beside the fair price")
    fee_rate_outlook: float = assumption(150_000.0, "A-OPS-FEERATE", "Interest-rate outlook report (rand): the rate model's own forecast fan")

    def office(self, size: str) -> tuple[int, float, float]:
        """(desks, moving cost, rent per desk per month): a desk for every leader and junior the office allows in the
        five teams, plus head office."""
        for name, leaders, ratio, move, rent in self.offices:
            if name == size:
                return self.head_office_desks + len(STUDY_TEAMS) * leaders * (1 + ratio), move, rent
        raise ValueError(f"unknown office size {size!r}")

    def limits(self, size: str) -> tuple[int, int]:
        """(leaders a team may have, juniors a team may have) in this office size."""
        for name, leaders, ratio, _m, _r in self.offices:
            if name == size:
                return leaders, leaders * ratio
        raise ValueError(f"unknown office size {size!r}")

    def ratio(self, size: str) -> int:
        """Juniors one leader can supervise usefully in this office size."""
        return self.limits(size)[1] // self.limits(size)[0]

    def purchase_price(self, size: str) -> float:
        for name, price in self.purchase_prices:
            if name == size:
                return price
        raise ValueError(f"the {size} office cannot be bought")

    def sub_spread(self, cover_ratio: float) -> float:
        return self.sub_spreads[0] if cover_ratio >= 2 else self.sub_spreads[1] if cover_ratio >= 1.5 else self.sub_spreads[2]

    def salary(self, role: str, pay: float = 1.0) -> float:
        """Cost to company a year at the market rate (times `pay`, the player's pay multiple)."""
        base = {"underwriter": self.salary_underwriter, "operations": self.salary_operations}.get(
            role, dict(self.salary_trainee).get(role, self.salary_graduate) if role in GRAD_ROLES else self.salary_actuary)
        return base * pay

    def study(self, level: str) -> tuple[float, float, float]:
        for name, cost, work, chance in self.study_levels:
            if name == level:
                return cost, work, chance
        raise ValueError(f"unknown study level {level!r}")

    def quit_chance(self, role: str, pay: float, study: str) -> float:
        """Yearly chance of a person in this role leaving, at the player's pay multiple of the market rate."""
        key = "grad_study" if role in GRAD_ROLES and study != "off" else "grad" if role in GRAD_ROLES else "actuary" if role in ACTUARY_ROLES else role
        base = dict(self.quit_base)[key]
        return float(min(0.6, max(0.01, base * np.exp(-self.pay_sensitivity * (pay - 1.0)))))

    def research_fee(self, report: str, lapse_survey_fee: float, annual_premium: float = 0.0) -> float:
        """Base fee plus fee_scale x annual premium in force (free: the reinsurer's data, which comes with a treaty)."""
        if report == "mortality_data_reinsurer":
            return self.fee_mortality_reinsurer
        return self._base_fee(report, lapse_survey_fee) + self.fee_scale * max(annual_premium, 0.0)

    def _base_fee(self, report: str, lapse_survey_fee: float) -> float:
        return {"industry_stats": self.fee_industry_stats, "mortality_study": self.fee_mortality_study,
                "mortality_data_reinsurer": self.fee_mortality_reinsurer, "mortality_data_rival": self.fee_mortality_rival,
                "lapse_study": self.fee_lapse_study, "expense_survey": self.fee_expense_survey,
                "lapse_survey": lapse_survey_fee, "rate_outlook": self.fee_rate_outlook,
                "broker_survey": self.fee_broker_survey, "competitor_intel": self.fee_competitor_intel, "price_sensitivity": self.fee_price_sensitivity, "economic_scenarios": self.fee_economic_scenarios, "reinsurance_survey": self.fee_reinsurance_survey}[report]


def cost_index(k: int, dt: float, oa: OpsAssumptions, index: float | None = None) -> float:
    """Escalation of wages and rent at the start of step k: the simulated price level when given (rates.price_index),
    else the fixed yearly rate A-OPS-INFL (used by unit tests and previews without a game seed)."""
    return float(index) if index is not None else (1.0 + oa.inflation) ** (k * dt)


def scale_factor(book: float, oa: OpsAssumptions) -> float:
    """Capacity per head, 1 for a small book up to 1 + scale_max for a big one (log scale)."""
    if book <= oa.scale_book_lo:
        return 1.0
    share = np.log(book / oa.scale_book_lo) / np.log(oa.scale_book_hi / oa.scale_book_lo)
    return 1.0 + oa.scale_max * float(min(1.0, share))


def starting_staff() -> dict[str, int]:
    return {**{r: 0 for r in ROLES}, "underwriter": 1, "operations": 1, "actuary_valuation": 1}


def desks(ops, oa: OpsAssumptions) -> int:
    return oa.office(ops.office_size)[0]


def headcount(ops, oa: OpsAssumptions, include_arriving: bool = True) -> int:
    n = oa.head_office_desks + sum(ops.staff.values())
    return n + (sum(ops.hires_arriving.values()) if include_arriving else 0)


def broker_open(ins: Insurer, k: int) -> bool:
    ag = ins.operations.broker_agreement_step
    return bool(ins.channels_on["broker"]) and 0 <= ag <= k


def next_awareness(ins: Insurer, dt: float, oa: OpsAssumptions) -> float:
    """Brand awareness a = a e^(-decay dt) + (1 - a)(1 - e^(-build effort dt)): spend builds it slowly towards 1, it fades without spending.
    effort = 1 - exp(-B/B0), B the quarterly brand budget (Devon, 13 Dec: brand awareness as a stock, a long-run marketing lever)."""
    effort = 1.0 - np.exp(-ins.brand_budget / (oa.brand_b0 * dt * 4.0))
    a = ins.awareness * np.exp(-oa.brand_decay * dt)
    return float(a + (1.0 - a) * (1.0 - np.exp(-oa.brand_build * effort * dt)))


def next_adstock(ins: Insurer, k: int, dt: float, oa: OpsAssumptions, index: float) -> float:
    """Advertising people still remember (rand a quarter, in the game's first-day money): last quarter's memory
    fades and this quarter's budget adds to it. A constant budget gives adstock = budget / price index."""
    keep = oa.adstock_keep ** (dt * 4.0)
    return keep * ins.adstock + (1.0 - keep) * ins.marketing_budget / (index * dt * 4.0)


def trust(ins: Insurer, k: int, dt: float, oa: OpsAssumptions) -> float:
    """Share of shoppers willing to consider a company this young, on both channels. It grows with years of
    trading, and brand awareness shortens the wait."""
    years = max(0, k - ins.opened_step) * dt
    return 1.0 - (1.0 - oa.trust_start) * float(np.exp(-years / oa.trust_years)) * (1.0 - ins.awareness)


def crowding(ins: Insurer, open_ins: list, oa: OpsAssumptions) -> float:
    """How much harder it is to be noticed when rivals advertise a lot: the factor on the marketing scale."""
    others = [i.adstock for i in open_ins if i.id != ins.id and i.channels_on["direct"]]
    level = (np.mean(others) if others else 0.0) / oa.crowd_norm
    return float(np.sqrt(np.clip(level, oa.crowd_min, oa.crowd_max)))


def marketing_factor(ins: Insurer, dt: float, oa: OpsAssumptions, crowd: float = 1.0) -> float:
    """Direct reach factor 1 - exp(-adstock / (M0 x crowding)) of an even aim."""
    return float(1.0 - np.exp(-ins.adstock / (oa.marketing_m0 * crowd)))


def marketing_factor_by_age(ins: Insurer, ages: np.ndarray, dt: float, oa: OpsAssumptions, crowd: float = 1.0) -> np.ndarray:
    """Direct reach factor of each person: the adstock is spread over the age bands by the aim shares, so band b
    gets A x 5 x share_b (an even aim gives every band exactly marketing_factor). Aiming at one band lifts its
    reach and starves the others: the factor is concave in spend, so the gain is smaller than the loss only when
    reach is not yet saturated."""
    band = np.searchsorted([hi for _, hi in AGE_BANDS], ages, side="right").clip(0, len(AGE_BANDS) - 1)
    spend = ins.adstock * len(AGE_BANDS) * np.asarray(ins.marketing_age)[band]
    return 1.0 - np.exp(-spend / (oa.marketing_m0 * crowd))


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


def staff_turnover(ins: Insurer, rng, dt: float, oa: OpsAssumptions) -> dict:
    """People leave for better pay and graduates pass exams (Devon, 13 Dec: all staff can be poached; pay is chosen
    against the market rate). Returns {"left": {role: n}, "qualified": {team: n}} for the report."""
    ops = ins.operations
    left, qualified = {}, {}
    for r in ROLES:
        n = ops.staff[r] - ops.founders[r]  # founders never leave
        team = r.split("_", 1)[1] if r in ACTUARY_ROLES or r in GRAD_ROLES else None  # also the study key for trainees
        p = oa.quit_chance(r, ops.pay[r], ops.study.get(team, "off"))
        gone = int(rng.binomial(n, 1.0 - (1.0 - p) ** dt)) if n else 0
        if gone:
            _leave(ops, r, gone)
            ops.staff[r] -= gone
            left[r] = gone
    for g in GRAD_ROLES:
        team = g.split("_", 1)[1]
        chance = oa.study(ops.study[team])[2]
        n = ops.staff[g]
        passed = int(rng.binomial(n, 1.0 - (1.0 - chance) ** dt)) if n and chance > 0 else 0
        if passed:
            avg = ops.tenure[g] / ops.staff[g]
            _leave(ops, g, passed)
            ops.tenure[qualified_role(g)] += avg * passed  # they keep their experience
            ops.staff[g] -= passed
            ops.staff[qualified_role(g)] += passed
            qualified[team] = passed
    return {"left": left, "qualified": qualified}


def team_of(role: str) -> str:
    """The team a role belongs to: actuary_pricing and grad_pricing -> pricing; underwriter and grad_underwriter -> underwriter."""
    return role.split("_", 1)[1] if role.startswith(("actuary_", "grad_")) else role


def _check_limits(ins, oa: OpsAssumptions, d, size: str) -> None:
    """Each team may have at most the office's leaders and juniors (Devon, 13 Dec): counting staff, hires on the way and
    this quarter's hires and dismissals."""
    ops = ins.operations
    max_lead, max_jr = oa.limits(size)
    for team in STUDY_TEAMS:
        lead_role = f"actuary_{team}" if team in TEAMS else team
        jr_role = f"grad_{team}"
        lead = ops.staff[lead_role] + ops.hires_arriving[lead_role] + d.hire.get(lead_role, 0) - d.fire.get(lead_role, 0)
        jr = ops.staff[jr_role] + ops.hires_arriving[jr_role] + d.hire.get(jr_role, 0) - d.fire.get(jr_role, 0)
        if lead > max_lead or jr > max_jr:
            raise ValueError(f"{ins.name}: the {size} office allows {max_lead} leaders and {max_jr} juniors in the {team} team "
                             f"(this would be {lead} and {jr})")


def team_capacity(ops, oa: OpsAssumptions, team: str) -> float:
    """Projects a quarter a team can finish: one per qualified actuary, plus graduates (up to the supervision limit,
    less the time they spend on study). A team with no qualified actuary finishes nothing."""
    q = ops.staff[f"actuary_{team}"]
    if q < 1:
        return 0.0
    g = min(ops.staff[f"grad_{team}"], oa.ratio(ops.office_size) * q)
    return q * experience_boost(ops, oa, f"actuary_{team}") + oa.grad_output * g * oa.study(ops.study[team])[1] * experience_boost(ops, oa, f"grad_{team}")

# ---------------------------------------------------------------------------
# staff, office, channels (the player's levers); returns one-off costs paid this step
# ---------------------------------------------------------------------------


def apply_levers(ins: Insurer, d: Decisions, k: int, dt: float, oa: OpsAssumptions, index: float | None = None) -> float:
    """Fire (immediate, severance), hire (arrive next step, recruitment fee), underwriting levels,
    office move, broker agreement. Returns the one-off cost. Raises ValueError for an impossible lever."""
    ops, idx, one_offs = ins.operations, cost_index(k, dt, oa, index), 0.0
    # check everything first, so a refused lever changes nothing
    for role, n in d.fire.items():
        if n > ops.staff[role]:
            raise ValueError(f"{ins.name}: cannot let go {n} {role}; only {ops.staff[role]} on the staff")
    left = ops.staff["actuary_valuation"] - d.fire.get("actuary_valuation", 0) + ops.hires_arriving["actuary_valuation"]
    if d.fire.get("actuary_valuation", 0) and left < 1:
        raise ValueError(f"{ins.name}: a licensed insurer needs a valuation actuary (head of the actuarial function)")
    fired = sum(d.fire.values())
    if d.move_office_to is not None:
        if ops.office_move_to is not None:
            raise ValueError(f"{ins.name}: an office move is already under way")
        if d.move_office_to == ops.office_size:
            raise ValueError(f"{ins.name}: already in the {ops.office_size} office")
        _check_limits(ins, oa, d, d.move_office_to)
    if d.hire:
        _check_limits(ins, oa, d, ops.office_size)
    for role, v in d.pay.items():
        ops.pay[role] = float(v)
    if d.raise_rate is not None:
        ops.raise_rate = float(d.raise_rate)
    for team, level in d.study.items():
        ops.study[team] = level
    for role, n in d.fire.items():
        _leave(ops, role, n)
        ops.staff[role] -= n
        ops.founders[role] = min(ops.founders[role], ops.staff[role])  # letting a founder go gives up their protection
        one_offs += n * oa.salary(role, ops.pay[role]) * idx * oa.severance_months / 12.0
    if d.move_office_to is not None:
        ops.office_move_to = d.move_office_to
        one_offs += oa.office(d.move_office_to)[1]
    for role, n in d.hire.items():
        one_offs += n * oa.salary(role, ops.pay[role]) * oa.recruit_share
        ops.hires_arriving[role] += n
    if d.uw_menu:
        ops.uw_menu = dict(d.uw_menu)
    for ch, on in d.rating.items():
        ops.rating[ch] = bool(on)
    if d.sign_broker and ops.broker_agreement_step < 0:
        ops.broker_agreement_step = k + 1
        one_offs += oa.broker_fee
    return one_offs


# ---------------------------------------------------------------------------
# buildings and loans (growth.md §4.2, §4.7)
# ---------------------------------------------------------------------------


def apply_finance(ins: Insurer, d: Decisions, k: int, spy: int, oa: OpsAssumptions) -> float:
    """Sell or buy an office, borrow (mortgage, subordinated loan), arrange a standby facility.
    Returns the one-off cost (selling costs). Raises ValueError for a refused lever."""
    ops, one_offs = ins.operations, 0.0
    if d.sell_office:
        if not ops.office_owned:
            raise ValueError(f"{ins.name}: no building to sell")
        one_offs += oa.sell_cost * ops.building_value
        ins.assets -= ops.mortgage  # the mortgage is repaid from the sale
        ops.mortgage, ops.mortgage_steps_left, ops.building_value, ops.office_owned = 0.0, 0, 0.0, False
    if d.buy_office:
        target = d.move_office_to or ops.office_size
        if target == "small" or ops.office_owned:
            raise ValueError(f"{ins.name}: {'already owns a building' if ops.office_owned else 'the small office cannot be bought'}")
        price = oa.purchase_price(target)
        if ins.free_assets - (1 - BUILDING_RECOGNISED) * price < 0:
            raise ValueError(f"{ins.name}: buying the {target} office (R{price:,.0f}) would leave free assets below zero")
        ops.office_owned, ops.building_value = True, price  # cash swapped for property: assets unchanged
    if d.borrow_mortgage > 0:
        room = oa.mortgage_ltv * ops.building_value - ops.mortgage
        if not ops.office_owned or d.borrow_mortgage > room + 1e-6:
            raise ValueError(f"{ins.name}: a mortgage needs a building and is at most {oa.mortgage_ltv:.0%} of its value (room R{max(room, 0):,.0f})")
        ops.mortgage += d.borrow_mortgage
        ops.mortgage_steps_left = oa.mortgage_years * spy
        ins.assets += d.borrow_mortgage
    if d.borrow_sub_loan > 0:
        room = oa.sub_cap * ins.scr - ops.sub_loan
        if ins.status != "active":
            raise ValueError(f"{ins.name}: no subordinated loan while under supervision")
        if d.borrow_sub_loan > room + 1e-6:
            raise ValueError(f"{ins.name}: a subordinated loan is at most {oa.sub_cap:.0%} of SCR (room R{max(room, 0):,.0f})")
        spread = oa.sub_spread(ins.cover_ratio)
        total = ops.sub_loan + d.borrow_sub_loan
        ops.sub_loan_spread = (ops.sub_loan * ops.sub_loan_spread + d.borrow_sub_loan * spread) / total
        ops.sub_loan = total
        ops.sub_loan_steps_left = oa.sub_years * spy
        ins.assets += d.borrow_sub_loan
    if d.standby_limit is not None:
        if d.standby_limit > 0 and (ins.status != "active" or ins.cover_ratio < oa.standby_min_cover):
            raise ValueError(f"{ins.name}: a standby facility needs a healthy cover ratio (at least {oa.standby_min_cover})")
        ops.standby_limit = d.standby_limit
    return one_offs


def interest_this_step(ins: Insurer, dt: float, oa: OpsAssumptions, prime: float | None = None) -> float:
    """Interest on the mortgage and sub loan plus the standby commitment fee (ledger line "interest")."""
    ops = ins.operations
    prime = oa.prime if prime is None else prime  # the live prime rate (rates.py) when the simulation passes it
    sub_rate = prime + ops.sub_loan_spread + (oa.covenant_surcharge if 0 < ins.cover_ratio < oa.covenant_cover else 0.0)
    return dt * (ops.mortgage * (prime + oa.mortgage_margin) + ops.sub_loan * sub_rate + ops.standby_limit * oa.standby_fee)


def settle_finance(ins: Insurer, spy: int, dt: float, oa: OpsAssumptions) -> dict[str, float]:
    """End of step: mortgage instalment, sub loan maturity, property growth, standby auto-draw."""
    ops, out = ins.operations, {"mortgage_repaid": 0.0, "sub_repaid": 0.0, "revaluation": 0.0, "standby_drawn": 0.0}
    if ops.mortgage > 0:
        r = ops.mortgage / max(ops.mortgage_steps_left, 1)
        ins.assets -= r
        ops.mortgage -= r
        ops.mortgage_steps_left = max(ops.mortgage_steps_left - 1, 0)
        out["mortgage_repaid"] = r
        if ops.mortgage_steps_left == 0:
            ops.mortgage = 0.0
    if ops.sub_loan > 0:
        ops.sub_loan_steps_left -= 1
        if ops.sub_loan_steps_left <= 0:
            ins.assets -= ops.sub_loan
            out["sub_repaid"], ops.sub_loan, ops.sub_loan_spread = ops.sub_loan, 0.0, 0.0
    if ops.office_owned:
        grown = ops.building_value * (1 + oa.property_growth) ** dt
        out["revaluation"] = grown - ops.building_value
        ins.assets += out["revaluation"]
        ops.building_value = grown
    if ins.free_assets < 0 and ops.standby_limit > 0:  # the facility draws itself as subordinated debt
        draw = min(ops.standby_limit, -ins.free_assets)
        spread = oa.sub_spreads[2]
        total = ops.sub_loan + draw
        ops.sub_loan_spread = (ops.sub_loan * ops.sub_loan_spread + draw * spread) / total
        ops.sub_loan, ops.sub_loan_steps_left = total, oa.sub_years * spy
        ops.standby_limit -= draw
        ins.assets += draw
        out["standby_drawn"] = draw
    return out


# ---------------------------------------------------------------------------
# actuarial projects
# ---------------------------------------------------------------------------


def queue_project(ins: Insurer, kind: str, payload: dict, k: int) -> None:
    ins.operations.project_queue.append(kind)
    ins.operations.queue_payloads.append({"queued": k, **payload})


# which teams can take each kind of project, first choice first (anything not listed: "default")
TEAMS_FOR = {"default": ("pricing", "valuation"), "reserving_basis": ("valuation",), "own_mortality_study": ("valuation",), "own_lapse_study": ("pricing",), "cox_model": ("pricing", "valuation"), "factor_pricing": ("pricing",), "alm_study": ("valuation",), "automated_uw": ("product", "pricing", "valuation"), "claims_management": ("product", "pricing", "valuation"), "digital_platform": ("product", "pricing", "valuation"), "brand_campaign": ("product", "pricing", "valuation"), "treaty_renegotiation": ("pricing", "valuation"), "launch": ("product", "valuation")}


def project_name(payload: dict) -> str:
    """What a queued project is about, where the kind alone does not say: the report, or the product(s)."""
    return payload.get("report") or payload.get("code") or ", ".join(payload.get("products") or ())


def _assign(ops, k: int, spy: int, oa: OpsAssumptions) -> tuple[list[str | None], dict[str, int], dict[str, float]]:
    """Share this step's actuary time over the queue, first come first served, without changing anything. Returns the team
    that takes each queued project (None: it waits), the whole projects each team can do, and the part-projects carried."""
    year_end = (k + 1) % spy == 0
    slots, carry = {}, {}
    for team in TEAMS:
        if team == "valuation" and year_end:
            slots[team], carry[team] = 0, ops.team_carry[team]  # the year-end valuation takes the team's quarter
            continue
        total = ops.team_carry[team] + team_capacity(ops, oa, team)
        slots[team] = int(total + 1e-9)
        carry[team] = total - slots[team] if ops.staff[f"actuary_{team}"] >= 1 else 0.0
    free, taken = dict(slots), []
    for kind, payload in zip(ops.project_queue, ops.queue_payloads):
        missing = any(ops.staff[r] < 1 for r in payload.get("needs", ()))  # launch design stops without the people it needs
        team = None if missing else next((t for t in TEAMS_FOR.get(kind, TEAMS_FOR["default"]) if free[t] > 0), None)
        if team is not None:
            free[team] -= 1
        taken.append(team)
    return taken, slots, carry


def run_projects(ins: Insurer, k: int, spy: int, apply, oa: OpsAssumptions, work: dict | None = None) -> tuple[list[str], list[tuple[str, int]]]:
    """Give each actuary one project this step, first come first served. Valuation actuaries are
    generalists except in Q4, when the year-end valuation takes them. `apply(payload)` carries out a
    finished project. Returns (finished kinds, waiting (kind, steps waited)). `work`, if given, is
    filled with who did what (for the Staffing page)."""
    ops = ins.operations
    taken, slots, ops.team_carry = _assign(ops, k, spy, oa)
    if work is not None:
        work.update(slots=slots, used={t: taken.count(t) for t in TEAMS}, year_end=(k + 1) % spy == 0,
                    done=[{"kind": kind, "name": project_name(p), "team": t, "final": bool(p.get("final", True))}
                          for kind, p, t in zip(ops.project_queue, ops.queue_payloads, taken) if t is not None])
    done, keep_kinds, keep_payloads = [], [], []
    for kind, payload, team in zip(ops.project_queue, ops.queue_payloads, taken):
        if team is None:
            keep_kinds.append(kind)
            keep_payloads.append(payload)
            continue
        done.append(kind)
        if payload.get("final", True):
            apply(payload)
    ops.project_queue, ops.queue_payloads = keep_kinds, keep_payloads
    return done, [(kd, k - p["queued"]) for kd, p in zip(keep_kinds, keep_payloads)]


def forecast_projects(ops, k: int, spy: int, oa: OpsAssumptions, horizon: int = 12) -> list[tuple[int | None, str | None]]:
    """When each queued project should be worked on, if nobody leaves or qualifies and people already hired arrive:
    (quarters from now, 0 = the next one run, team), in queue order; (None, None) beyond the horizon."""
    staff = {r: ops.staff[r] + ops.hires_arriving.get(r, 0) for r in ops.staff}
    sim = SimpleNamespace(staff=staff, study=ops.study, tenure=ops.tenure, office_size=ops.office_size,
                          team_carry=dict(ops.team_carry), project_queue=list(ops.project_queue),
                          queue_payloads=list(ops.queue_payloads))
    left = list(range(len(ops.project_queue)))
    out: list[tuple[int | None, str | None]] = [(None, None)] * len(left)
    for ahead in range(horizon):
        if not left:
            break
        taken, _, sim.team_carry = _assign(sim, k + ahead, spy, oa)
        for i, t in zip(left, taken):
            if t is not None:
                out[i] = (ahead, t)
        left = [i for i, t in zip(left, taken) if t is None]
        sim.project_queue = [ops.project_queue[i] for i in left]
        sim.queue_payloads = [ops.queue_payloads[i] for i in left]
    return out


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


def choose_levels(menu: dict[str, float], risk: np.ndarray, u: np.ndarray, oa: OpsAssumptions) -> np.ndarray:
    """Each applicant picks an underwriting level from the insurer's menu (level -> premium adjustment). Utility of a level =
    -price_sens x ln(1 + adjustment) - hassle + risk_weight x ln risk x (1 - check): a healthy applicant (ln risk < 0) gains from
    being checked and takes a discount; a risky one avoids checks. One uniform per applicant draws the choice from the logit shares."""
    levels = [lv for lv in UW_LEVEL if lv in menu]
    n = risk.size
    if len(levels) == 1 or n == 0:
        return np.full(n, levels[0], dtype=object)
    hassle, check = dict(oa.uw_hassle), dict(oa.uw_check)
    v = np.stack([-oa.uw_price_sens * np.log1p(menu[lv]) - hassle[lv] + oa.uw_risk_weight * risk * (1.0 - check[lv]) for lv in levels], axis=1)
    e = np.exp(v - v.max(axis=1, keepdims=True))
    cum = np.cumsum(e / e.sum(axis=1, keepdims=True), axis=1)
    pick = np.minimum((u[:, None] > cum).sum(axis=1), len(levels) - 1)
    return np.asarray(levels, dtype=object)[pick]


def underwrite(ins: Insurer, people, t: float, model, who: np.ndarray, chan_names: np.ndarray,
               levels: np.ndarray, order_u: np.ndarray, capacity_scale: float, dt: float, oa: OpsAssumptions) -> dict:
    """Decide which of an insurer's applicants (indices `who` into people, channel name per applicant)
    get a policy. Underwriter time runs out in a random order (`order_u`, one uniform per applicant):
    applicants past capacity are lost sales; the rest are assessed (and paid for) and declined when their
    visible multiplier is above the threshold. Returns masks and money."""
    n = who.size
    level_of = np.asarray(levels, dtype=object) if n else np.asarray([])
    units = np.asarray([UW_UNITS[lv] for lv in level_of]) if n else np.zeros(0)
    units = programmes.uw_units(units, level_of, ins) if n else units
    capacity = effective_staff(ins.operations, oa, "underwriter") * oa.uw_capacity * dt * capacity_scale
    order = np.argsort(order_u, kind="stable")
    used = np.cumsum(units[order])
    assessed_ok = np.zeros(n, bool)
    assessed_ok[order] = used <= capacity + 1e-9
    lost = ~assessed_ok
    accept = assessed_ok.copy()
    declined = np.zeros(n, bool)
    loading = np.ones(n)  # premium multiple per applicant (rating, Devon 13 Dec: accept a risky applicant at a higher premium)
    rating_on = np.asarray([bool(ins.operations.rating.get(c, False)) for c in chan_names]) if n else np.zeros(0, bool)
    medical = 0.0
    for lv, fee in (("full", oa.medical_full), ("simplified", oa.medical_simplified)):
        m = assessed_ok & (level_of == lv)
        if m.any():
            medical += fee * int(m.sum())
            mult = visible_multiplier(people, t, model, lv)[who[m]]
            ix = np.flatnonzero(m)
            rated_here = rating_on[m]
            bad = np.zeros(n, bool)
            bad[ix[mult > np.where(rated_here, oa.rate_decline, oa.decline_threshold)]] = True
            sub = rated_here & (mult > oa.rate_threshold) & ~bad[ix]
            loading[ix[sub]] = np.minimum(oa.rate_cap, 1.0 + oa.rate_share * (mult[sub] - 1.0))
            declined |= bad
            accept &= ~bad
    return {"accept": accept, "lost": int(lost.sum()), "declined": int(declined.sum()), "medical": medical,
            "loading": loading, "rated": int(((loading > 1.0) & accept).sum()),
            "units_used": float(units[assessed_ok].sum()), "capacity": capacity}


# ---------------------------------------------------------------------------
# the ledger (growth.md §6)
# ---------------------------------------------------------------------------


def step_ledger(ins: Insurer, k: int, dt: float, oa: OpsAssumptions, *, medical: float, in_force: int, scale: float,
                commission_initial: float, commission_renewal: float, research: float, one_offs: float,
                interest: float = 0.0, index: float | None = None) -> dict[str, float]:
    ops, idx = ins.operations, cost_index(k, dt, oa, index)
    s = ops.staff
    _, _, rent_pd = oa.office(ops.office_size)
    ops_cap = effective_staff(ops, oa, "operations") * oa.ops_capacity * scale
    overflow = max(0.0, in_force - ops_cap)
    return {
        "salaries_underwriter": (s["underwriter"] * oa.salary("underwriter", ops.pay["underwriter"]) + s["grad_underwriter"] * (
            oa.salary("grad_underwriter", ops.pay["grad_underwriter"]) + oa.study(ops.study["underwriter"])[0])) * idx * dt,
        "salaries_operations": (s["operations"] * oa.salary("operations", ops.pay["operations"]) + s["grad_operations"] * (
            oa.salary("grad_operations", ops.pay["grad_operations"]) + oa.study(ops.study["operations"])[0])) * idx * dt,
        # actuarial teams: pay at the chosen multiple of the market rate, plus exam costs for graduates (study)
        "salaries_actuary": (sum(s[r] * oa.salary(r, ops.pay[r]) for r in (*ACTUARY_ROLES, *(f"grad_{t}" for t in TEAMS)))
                             + sum(s[f"grad_{t}"] * oa.study(ops.study[t])[0] for t in TEAMS)) * idx * dt,
        "medical_evidence": medical,
        "outsourcing": overflow * oa.outsource_fee * idx * dt,
        "rent": 0.0 if ops.office_owned else desks(ops, oa) * rent_pd * 12.0 * idx * dt,
        "building_upkeep": ops.building_value * oa.maintenance * dt if ops.office_owned else 0.0,
        "interest": interest,
        "head_office": oa.head_office * idx * dt,
        "marketing": ins.marketing_budget + ins.brand_budget,
        "commission_initial": commission_initial,
        "commission_renewal": commission_renewal,
        "research": research,
        "one_offs": one_offs,
        "retention": oa.retention_cost * dt * idx if ops.retention else 0.0,
        "programmes": programmes.running_cost(ins, dt, idx),
        "product_upkeep": oa.product_upkeep * extra_products(ins) * dt * idx,
    }


def extra_products(ins) -> int:
    """Products on sale beyond the first: each one costs upkeep."""
    return max(0, sum(line.status == "live" for line in ins.products.values()) - 1)


def allocate(ledger: dict[str, float], ops, oa: OpsAssumptions) -> dict[str, float]:
    """Fixed allocation keys (growth.md §6.2): initial, renewal, claim, overhead, one-off."""
    total_desks = max(desks(ops, oa), 1)
    uw_rent = ledger["rent"] * ops.staff["underwriter"] / total_desks
    ops_rent = ledger["rent"] * ops.staff["operations"] / total_desks
    rest_rent = ledger["rent"] - uw_rent - ops_rent
    operations_cost = ledger["salaries_operations"] + ledger["outsourcing"] + ops_rent
    return {
        "initial": ledger["salaries_underwriter"] + ledger["medical_evidence"] + ledger["marketing"] + uw_rent,
        "renewal": oa.ops_renewal_share * operations_cost + ledger.get("retention", 0.0),
        "claim": (1 - oa.ops_renewal_share) * operations_cost,
        "overhead": (ledger["salaries_actuary"] + ledger["head_office"] + ledger["research"] + ledger.get("programmes", 0.0) + ledger.get("product_upkeep", 0.0) + rest_rent
                     + ledger.get("building_upkeep", 0.0) + ledger.get("interest", 0.0)),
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
