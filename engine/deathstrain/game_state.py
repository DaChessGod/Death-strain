"""state.py part 2: Insurer, Decisions, Report, DebugReport, State.

Claude-assisted (13 Dec 2026): written to Devon's answers in the "Design and build the
game state" thread. Logged in docs/AUTHORSHIP.md.

This module only holds data and checks its shape. The rules that fill it in live later:
pricing and launches in products.py, staff/offices/loans in operations.py, thresholds
for supervision and ruin in capital.py, the turn order in sim.py.

It is a separate file from state.py because State holds a Policies table, and
policies.py already imports state.py (importing the other way would be circular).

Conventions (Devon, 13 Dec 2026): ages are age last birthday; money is float rand; time
is in steps (quarters when dt = 1/4); `step` changes the State in place and
`State.copy()` gives an independent copy for tests or undo.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from deathstrain.policies import CHANNELS, Policies
from deathstrain.state import GameConfig, People

LOADING_MIN, LOADING_MAX = 0.5, 3.0  # a premium loading by factor, as a multiple of the standard premium

if TYPE_CHECKING:  # world.py imports this module, so only the type is imported here
    from deathstrain.world import World

# ---------------------------------------------------------------------------
# Fixed vocabularies
# ---------------------------------------------------------------------------

INSURER_KINDS = ("human", "naive_bot", "credibility_bot", "start_up_bot", "incumbent_bot")
STATUSES = ("active", "supervision", "run_off", "ruined")  # run_off: closed to new business, still pays claims
PRODUCT_STATUSES = ("ready", "live")  # ready: approved and being priced, not yet on sale (launches.py)
MODEL_LEVELS = (0, 1, 2)  # products.md §5: none, profit test, advanced
PROFIT_CRITERIA = ("margin", "npv", "irr", "payback")
UNDERWRITING_LEVELS = ("full", "simplified", "none")
OFFICE_SIZES = ("small", "medium", "large", "head_office")
ROLES = ("underwriter", "operations", "actuary_valuation", "actuary_pricing", "actuary_product",
         "grad_valuation", "grad_pricing", "grad_product", "grad_underwriter", "grad_operations")  # graduates and trainees qualify over time (Devon, 13 Dec)
TEAMS = ("valuation", "pricing", "product")
STUDY_TEAMS = TEAMS + ("underwriter", "operations")  # whose graduates or trainees can be supported through study or training
STUDY_LEVELS = ("off", "standard", "full")
PROJECT_KINDS = ("valuation", "reserving_basis", "reprice", "pricing_basis", "launch", "model_upgrade", "own_mortality_study", "own_lapse_study", "cox_model", "factor_pricing", "alm_study", "automated_uw", "claims_management", "digital_platform", "brand_campaign", "treaty_renegotiation", "report")
RESEARCH_REPORTS = (
    "industry_stats", "mortality_study", "mortality_data_reinsurer", "mortality_data_rival", "lapse_study", "expense_survey", "rate_outlook",
    "broker_survey", "competitor_intel", "price_sensitivity",  # research stage 5 (intel.py)
    "economic_scenarios",  # stage 7 (alm.py)
    "reinsurance_survey",  # stage 8 (programmes.py)
    "lapse_survey",  # why people lapse (price rise, competitor, hardship); feeds lapse-supported pricing
)
# Reinsurance (Devon, 13 Dec): proportional, excess of loss, and aggregate versions.
#   quota_share      cede a fixed share of every policy's premium and claims
#   surplus          cede the part of each sum insured above a retention (a line), pro rata
#   xol_per_risk     recover the part of one life's claim above a retention, up to a limit
#   xol_per_event    recover above a retention when several lives die in one event (catastrophe)
#   aggregate_xol    recover when total claims in a year pass a retention (stop loss)
#   aggregate_quota_share  a quota share with an annual cap on what the reinsurer pays
#   financing_quota_share  a quota share whose reinsurer pays a first-year allowance up front (financing the
#                    new-business strain) and recoups it, with interest, from the ceded profit
TREATY_KINDS = (
    "quota_share", "surplus", "xol_per_risk", "xol_per_event", "aggregate_xol",
    "aggregate_quota_share", "financing_quota_share",
)
PROPORTIONAL_KINDS = ("quota_share", "surplus", "aggregate_quota_share", "financing_quota_share")
PRICE_AGES = np.arange(18, 66)  # entry age last birthday, 18..65
PRICE_TERMS = (10, 15, 20)
DEFAULT_LAPSE_W = (0.10, 0.10, 0.10)  # A-LAP-ASSUMED: the lapse rates by policy year 1, 2, 3+ a product line starts with in its profit test
LEDGER_LINES = (
    "salaries_underwriter", "salaries_operations", "salaries_actuary", "medical_evidence",
    "outsourcing", "rent", "building_upkeep", "head_office", "marketing", "commission_initial",
    "commission_renewal", "commission_refund", "research", "interest", "one_offs", "tax", "reinsurance_premium", "retention", "programmes", "product_upkeep",
)
# Allocation buckets and counts kept beside each step's ledger lines (growth.md §6.2)
ALLOCATION_KEYS = ("initial", "renewal", "claim", "overhead", "one_off")
COUNT_KEYS = ("new_policies", "policy_years", "claims")
N_CHANNELS = len(CHANNELS)


def _need(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


# ---------------------------------------------------------------------------
# Bases and pricing choices
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BasisChoice:
    """Table name (or the name of an uploaded table), multiplier m, interest i."""

    table: str
    multiplier: float = 1.0
    interest: float = 0.04

    def __post_init__(self) -> None:
        _need(isinstance(self.table, str) and bool(self.table.strip()), "basis table needs a name")
        _need(np.isfinite(self.multiplier) and self.multiplier >= 0, "multiplier must be >= 0")
        _need(np.isfinite(self.interest) and -0.05 < self.interest < 0.3,
              "interest must be between -5% and 30%")


@dataclass(frozen=True)
class PricingAssumptions:
    """Per product: what the player assumes when pricing (not what the ledger pays)."""

    initial_expense: float = 0.0  # I, rand per new policy
    renewal_expense: float = 0.0  # e, rand per policy per year
    claim_expense: float = 0.0  # f, rand per claim
    commission_initial: float = 0.0  # c0, share of first premium
    commission_renewal: float = 0.0  # cr, share of later premiums
    margin: float = 0.0  # lambda, loading in the equivalence premium
    interest: float | None = None  # pricing interest of endowments (None = SimAssumptions.end_interest)

    def __post_init__(self) -> None:
        for name in ("initial_expense", "renewal_expense", "claim_expense"):
            _need(getattr(self, name) >= 0, f"{name} must be >= 0")
        for name in ("commission_initial", "commission_renewal"):
            _need(0 <= getattr(self, name) <= 1, f"{name} must be between 0 and 1")
        _need(-0.5 < self.margin < 5, "margin must be between -0.5 and 5")


@dataclass(frozen=True)
class ProfitCriterion:
    """The player's rule for a good price (products.md §4.1). RDR = risk discount rate."""

    kind: str = "margin"
    target: float = 0.05  # margin share, NPV in rand, IRR share, or payback years
    rdr: float = 0.12

    def __post_init__(self) -> None:
        _need(self.kind in PROFIT_CRITERIA, f"criterion must be one of {PROFIT_CRITERIA}")
        _need(0 < self.rdr < 1, "risk discount rate must be between 0 and 1")


SAVINGS = ("endowment",)  # products with a savings element: a treaty that names no products leaves them out (not insurable risk)
AGE_BANDS = ((18, 30), (30, 40), (40, 50), (50, 66))  # entry-age bands (lo <= age < hi): the market heatmap's bands, for niche pricing and marketing aim
EVEN_AIM = (0.25,) * len(AGE_BANDS)


def empty_price_list() -> np.ndarray:
    """Rate per R1,000 of sum insured: [sex, entry age 18..65, term index]. NaN = not priced."""
    return np.full((2, PRICE_AGES.size, len(PRICE_TERMS)), np.nan)


@dataclass
class ProductLine:
    """One product as one insurer runs it."""

    code: str
    status: str = "live"
    on_sale_step: int = -1000  # step a launched product went on sale: trust in it builds from here (-1000 = long established)
    model_level: int = 0
    marketing_share: float = 0.0
    consumer_research_step: int = -1  # step bought, -1 = never (products.md §5.1)
    price_list: np.ndarray = field(default_factory=empty_price_list)
    assumptions: PricingAssumptions = field(default_factory=PricingAssumptions)
    criterion: ProfitCriterion = field(default_factory=ProfitCriterion)
    lapses_in_pricing: bool = False
    lapse_w: tuple = DEFAULT_LAPSE_W  # assumed lapse rate by policy year 1, 2, 3+ (used when lapses_in_pricing)
    reviewable: bool = False  # policies sold from now on may have their premium raised after the guarantee period
    escalate: bool = True  # level term sold from now on: cover (and premium) rise with inflation each anniversary
    last_review_step: int = -1000  # step of the last in-force premium increase

    def check(self) -> None:
        _need(self.status in PRODUCT_STATUSES, f"{self.code}: bad status {self.status!r}")
        _need(self.model_level in MODEL_LEVELS, f"{self.code}: bad model level")
        _need(0 <= self.marketing_share <= 1, f"{self.code}: marketing share must be in [0, 1]")
        _need(self.price_list.shape == empty_price_list().shape,
              f"{self.code}: price list must have shape {empty_price_list().shape}")
        _need(not (self.price_list < 0).any(), f"{self.code}: negative rate in price list")


# ---------------------------------------------------------------------------
# Reinsurance
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Treaty:
    """One reinsurance treaty. Which fields matter depends on `kind` (see TREATY_KINDS).

    share:       quota share and aggregate quota share, 0 < share <= 1 ceded
    retention:   surplus (line, rand), the XOLs and aggregate XOL (rand)
    limit:       most the reinsurer pays per claim/event (XOL) or per year (aggregate kinds)
    rate:        XOL and aggregate XOL: premium as a share of the insurer's subject premium
                 (proportional kinds pay the ceded share of premium instead, so rate is unused)
    commission:  reinsurance commission paid back on ceded premium (proportional kinds)
    products:    product codes covered; empty = all
    reinsurer:   a name from reinsurers.PANEL, or "best" for the cheapest quote. When set, the engine
                 quotes the rate, commission, financing and interest itself when the treaty is taken out
                 (the typed values are ignored); empty means the typed terms stand (engine tests only)
    financing:   financing quota share: first-year allowance, as a share of the ceded first-year premium
    interest:    financing quota share: yearly interest charged on the unrecouped allowance
    """

    kind: str
    share: float = 0.0
    retention: float = 0.0
    limit: float = float("inf")
    rate: float = 0.0
    commission: float = 0.0
    products: tuple[str, ...] = ()
    start_step: int = 0
    term_steps: int = 4
    reinsurer: str = ""
    financing: float = 0.0
    interest: float = 0.0

    def __post_init__(self) -> None:
        _need(self.kind in TREATY_KINDS, f"treaty kind must be one of {TREATY_KINDS}")
        _need(self.retention >= 0 and self.limit > 0, "retention >= 0 and limit > 0")
        _need(0 <= self.rate < 5 and 0 <= self.commission < 1, "bad rate or commission")
        _need(self.start_step >= 0 and self.term_steps >= 1, "bad treaty timing")
        _need(0 <= self.financing <= 2 and 0 <= self.interest < 1, "bad financing terms")
        if self.kind in ("quota_share", "aggregate_quota_share", "financing_quota_share"):
            _need(0 < self.share <= 1, "quota share needs 0 < share <= 1")
        if self.kind == "surplus":
            _need(self.retention > 0, "surplus needs a retention (the line)")
        if self.kind in ("xol_per_risk", "xol_per_event", "aggregate_xol"):
            _need(self.retention > 0 and np.isfinite(self.limit),
                  "an excess of loss treaty needs a retention and a finite limit")
        if self.kind == "aggregate_quota_share":
            _need(np.isfinite(self.limit), "aggregate quota share needs an annual cap (limit)")

    @property
    def proportional(self) -> bool:
        return self.kind in PROPORTIONAL_KINDS

    def active_at(self, step: int) -> bool:
        return self.start_step <= step < self.start_step + self.term_steps


# ---------------------------------------------------------------------------
# Experience, operations, insurer
# ---------------------------------------------------------------------------


@dataclass
class Experience:
    """Actual and expected deaths on the insurer's basis, by channel (broker, direct)."""

    actual_n: np.ndarray = field(default_factory=lambda: np.zeros(N_CHANNELS))
    expected_n: np.ndarray = field(default_factory=lambda: np.zeros(N_CHANNELS))
    actual_amt: np.ndarray = field(default_factory=lambda: np.zeros(N_CHANNELS))
    expected_amt: np.ndarray = field(default_factory=lambda: np.zeros(N_CHANNELS))

    def add(self, other: "Experience") -> None:
        self.actual_n = self.actual_n + other.actual_n
        self.expected_n = self.expected_n + other.expected_n
        self.actual_amt = self.actual_amt + other.actual_amt
        self.expected_amt = self.expected_amt + other.expected_amt

    def ae_count(self) -> float:
        e = float(self.expected_n.sum())
        return float(self.actual_n.sum()) / e if e > 0 else float("nan")

    def ae_amount(self) -> float:
        e = float(self.expected_amt.sum())
        return float(self.actual_amt.sum()) / e if e > 0 else float("nan")

    def check(self) -> None:
        for name in ("actual_n", "expected_n", "actual_amt", "expected_amt"):
            col = getattr(self, name)
            _need(col.shape == (N_CHANNELS,) and (col >= 0).all(), f"Experience.{name} bad")


@dataclass
class Operations:
    """Staff, office, loans, research, projects and the expense ledger (growth.md).

    Holds numbers only; operations.py will own the rules (capacities, costs, timing).
    """

    staff: dict[str, int] = field(default_factory=lambda: {r: 0 for r in ROLES})
    hires_arriving: dict[str, int] = field(default_factory=lambda: {r: 0 for r in ROLES})
    founders: dict[str, int] = field(default_factory=lambda: {r: 0 for r in ROLES})  # the people the company started with: they never leave (Devon, 13 Dec)
    tenure: dict[str, float] = field(default_factory=lambda: {r: 0.0 for r in ROLES})  # total person-years in the job, per role (experience)
    pay: dict[str, float] = field(default_factory=lambda: {r: 1.0 for r in ROLES})  # pay as a multiple of the market rate, per role
    raise_rate: float = 0.05  # yearly pay rise given at each year start (Devon, 13 Dec); the market follows inflation, so a lower rise lowers pay vs market
    last_raise: dict = field(default_factory=lambda: {"step": -1, "raise": 0.0, "market": 0.0})  # the latest pay round, for the player to read
    study: dict[str, str] = field(default_factory=lambda: {t: "standard" for t in STUDY_TEAMS})  # exam or training support for each team's graduates
    team_carry: dict[str, float] = field(default_factory=lambda: {t: 0.0 for t in TEAMS})  # part-projects carried to the next quarter
    staff_events: dict = field(default_factory=lambda: {"left": {}, "qualified": {}})  # who left and who qualified last step (for the player to read)
    uw_menu: dict[str, float] = field(default_factory=lambda: {"full": 0.0})  # underwriting levels offered -> premium adjustment (-0.08 = 8% cheaper); applicants choose (Devon, 13 Dec)
    rating: dict[str, bool] = field(default_factory=lambda: {"broker": False, "direct": False})  # accept risky applicants at a higher premium
    office_size: str = "small"
    office_owned: bool = False
    office_move_to: str | None = None  # size being moved to, arrives next step
    building_value: float = 0.0  # rand, only if owned
    mortgage: float = 0.0
    sub_loan: float = 0.0
    sub_loan_steps_left: int = 0
    sub_loan_spread: float = 0.0  # over prime, fixed when drawn (weighted if topped up)
    mortgage_steps_left: int = 0
    standby_limit: float = 0.0
    broker_agreement_step: int = -1  # step the channel opens, -1 = no agreement
    programmes: dict[str, int] = field(default_factory=dict)  # live operations programmes (programmes.py) -> step they went live; each carries a running cost
    retention: bool = False  # runs a retention programme (fewer early lapses, fewer healthy lives leaving)
    research_bought: dict[str, int] = field(default_factory=dict)  # report -> step bought
    digest_done: dict[str, int] = field(default_factory=dict)  # report -> step an analyst finished digesting it (its findings open then)
    project_queue: list[str] = field(default_factory=list)  # project kinds waiting
    queue_payloads: list[dict] = field(default_factory=list)  # what each queued project does, same order
    ledger_history: list[dict[str, float]] = field(default_factory=list)  # last 4 steps

    def check(self) -> None:
        _need(set(self.staff) == set(ROLES) and set(self.hires_arriving) == set(ROLES),
              "staff and hires_arriving need exactly the known roles")
        _need(all(v >= 0 for v in self.staff.values()), "negative headcount")
        _need(all(v >= 0 for v in self.hires_arriving.values()), "negative hires")
        _need(set(self.founders) == set(ROLES) and all(0 <= v <= self.staff[r] for r, v in self.founders.items()), "founders need each role and cannot exceed the staff")
        _need(set(self.tenure) == set(ROLES) and all(v >= 0 for v in self.tenure.values()), "tenure needs each role, >= 0")
        _need(set(self.pay) == set(ROLES) and all(0.5 <= v <= 2.0 for v in self.pay.values()), "pay is a multiple of the market rate, 0.5 to 2, for each role")
        _need(-0.1 <= self.raise_rate <= 0.3, "the yearly pay rise is between -10% and 30%")
        _need(set(self.study) == set(STUDY_TEAMS) and all(v in STUDY_LEVELS for v in self.study.values()), f"study level must be one of {STUDY_LEVELS}")
        _need(set(self.team_carry) == set(TEAMS), "team_carry needs each team")
        _need(len(self.uw_menu) >= 1 and set(self.uw_menu) <= set(UNDERWRITING_LEVELS), f"the underwriting menu offers at least one of {UNDERWRITING_LEVELS}")
        _need(all(-0.3 <= v <= 0.5 for v in self.uw_menu.values()), "an underwriting price adjustment is between -30% and +50%")
        _need(self.office_size in OFFICE_SIZES, f"office size must be one of {OFFICE_SIZES}")
        _need(self.office_move_to in (None, *OFFICE_SIZES), "bad office_move_to")
        for name in ("building_value", "mortgage", "sub_loan", "standby_limit"):
            _need(getattr(self, name) >= 0, f"{name} must be >= 0")
        _need(self.mortgage <= self.building_value, "mortgage cannot exceed the building's value")
        _need(set(self.research_bought) <= set(RESEARCH_REPORTS), "unknown research report")
        _need(set(self.project_queue) <= set(PROJECT_KINDS), "unknown project kind")
        _need(len(self.project_queue) == len(self.queue_payloads), "one payload per queued project")
        _need(len(self.ledger_history) <= 4, "ledger keeps the last 4 steps only")
        for row in self.ledger_history:
            _need(set(row) <= set(LEDGER_LINES) | set(ALLOCATION_KEYS) | set(COUNT_KEYS), "unknown ledger line")


# Share of an owned building that counts towards free assets (growth.md §4.2, A-OPS)
BUILDING_RECOGNISED = 0.5
SUB_LOAN_CAPITAL_SHARE = 0.5  # of SCR


START_SHARES = 10_000_000.0  # shareholders.py: starting capital at 10m shares (R5 a share at R50m)


@dataclass
class Shareholding:
    """Shares in issue and the share price (shareholders.py). Histories keep only what the price rule needs."""

    shares: float = START_SHARES
    price: float = 10.0
    ev_history: list[float] = field(default_factory=list)  # EV at the end of each step, last steps_per_year + 1
    spare_history: list[float] = field(default_factory=list)  # spare capital at the same times
    flow_history: list[tuple[float, float]] = field(default_factory=list)  # (dividends, gross capital raised) per step
    p_ev: float = 1.0  # the price/EV multiple investors pay now; moves slowly towards its target
    price_history: list[float] = field(default_factory=list)  # price at the end of each step, last 2 years + 1
    dividends_paid: float = 0.0  # total since the insurer opened
    capital_raised: float = 0.0  # total gross since the insurer opened
    fired: bool = False  # the board fired the player (game over for a human)
    confidence: float = 60.0  # the board's confidence in the player, 0..100 (budget.py)

    def check(self) -> None:
        _need(self.shares > 0 and self.price >= 0, "shares must be > 0 and the price >= 0")
        _need(self.dividends_paid >= 0 and self.capital_raised >= 0, "dividend and capital totals must be >= 0")


@dataclass
class Insurer:
    id: int
    name: str
    kind: str = "human"
    status: str = "active"
    decisions: "Decisions | None" = None  # last decisions applied
    pricing_basis: BasisChoice = field(default_factory=lambda: BasisChoice("SA85-90 light"))
    reserving_basis: BasisChoice = field(default_factory=lambda: BasisChoice("SA85-90 light"))
    products: dict[str, ProductLine] = field(default_factory=dict)
    assets: float = 0.0
    reserves: float = 0.0
    scr: float = 0.0
    assessed_loss: float = 0.0  # tax loss carried forward
    exp_last: Experience = field(default_factory=Experience)
    exp_cum: Experience = field(default_factory=Experience)
    credibility: float = 0.0  # Z
    suggested_m: float = 1.0
    opening_m: float = 0.0  # the pricing multiplier the company opened with (0 until its first quarter)
    unit_expected: dict = field(default_factory=dict)  # table -> all deaths expected so far on that table at multiplier 1
    channels_on: dict[str, bool] = field(default_factory=lambda: {"broker": False, "direct": True})
    marketing_budget: float = 0.0  # rand per step
    marketing_age: tuple = EVEN_AIM  # share of the direct marketing aimed at each age band (adds to 1; even = no aim)
    brand_budget: float = 0.0  # rand per step spent on brand building (operations.next_awareness)
    adstock: float = 0.0  # advertising still remembered, rand a quarter in first-day money (operations.next_adstock)
    opened_step: int = 0  # step the company started trading: trust grows from here
    awareness: float = 0.0  # brand awareness 0..1: builds slowly from brand spend, decays; lifts reach
    operations: Operations = field(default_factory=Operations)
    treaties: list[Treaty] = field(default_factory=list)
    treaty_ytd: dict[int, float] = field(default_factory=dict)  # year-to-date totals per treaty index
    asset_strategy: str = "cash"  # "cash" or "matched" (alm.py): matched assets hedge the reserve duration, give up some yield
    res_duration: float = 0.0  # duration of the reserves in years, measured at each year end (alm.reserve_duration)
    annual_cost: float = 0.0  # four times the last step's expenses and overhead (rand), for the economic scenarios
    trustee_income: float = 0.0  # investment return on endowment reserves this year, taxed at the trustee rate at the year end
    factor_pricing: dict | None = None  # {"loadings": {factor: {level: x}}, "norm": mean loading when adopted, "step": k}: premium loadings by declared trait
    treaty_acct: dict[int, float] = field(default_factory=dict)  # financing treaties: unrecouped allowance per treaty index
    scr_cache: dict = field(default_factory=dict)  # the player's book at the last SCR (arrays), for what-if reinsurance quotes
    launches: dict = field(default_factory=dict)  # code -> {stage, started, ready_step, paid}: products on their way to being sold (launches.py)
    scr_parts: dict = field(default_factory=dict)  # what makes up the SCR (sim.step: life, interest, expense, operational, minimum)
    # results of bought research, filled in by sim.py (e.g. {"lapse_survey": {...}})
    research_findings: dict[str, object] = field(default_factory=dict)
    shareholding: Shareholding = field(default_factory=Shareholding)
    budget: dict = field(default_factory=dict)  # the player's yearly plan and how the board judged the past ones (budget.py)

    @property
    def free_assets(self) -> float:
        """growth.md §4.7: assets - 50% of an owned building - V - mortgage
        - the part of the sub loan above half of SCR - SCR."""
        ops = self.operations
        building_haircut = (1 - BUILDING_RECOGNISED) * ops.building_value if ops.office_owned else 0.0
        sub_deducted = max(0.0, ops.sub_loan - SUB_LOAN_CAPITAL_SHARE * self.scr)
        return (self.assets - building_haircut - self.reserves - ops.mortgage
                - sub_deducted - self.scr)

    @property
    def cover_ratio(self) -> float:
        """(assets - V) / SCR; infinite when there is no SCR yet."""
        return (self.assets - self.reserves) / self.scr if self.scr > 0 else float("inf")

    def check(self) -> None:
        _need(self.kind in INSURER_KINDS, f"{self.name}: bad kind {self.kind!r}")
        _need(self.status in STATUSES, f"{self.name}: bad status {self.status!r}")
        _need(self.name.strip() != "", "insurer needs a name")
        _need(0 <= self.id < 255, "insurer id must fit in uint8")
        _need(self.reserves >= 0 and self.scr >= 0, f"{self.name}: reserves and SCR must be >= 0")
        _need(0 <= self.credibility <= 1, f"{self.name}: credibility Z must be in [0, 1]")
        _need(self.marketing_budget >= 0, f"{self.name}: negative marketing budget")
        _need(len(self.marketing_age) == len(AGE_BANDS) and min(self.marketing_age) >= 0 and abs(sum(self.marketing_age) - 1) < 1e-9,
              f"{self.name}: marketing aim needs one share per age band, adding to 1")
        _need(set(self.channels_on) == set(CHANNELS), "channels_on needs broker and direct")
        shares = sum(p.marketing_share for p in self.products.values())
        _need(not self.products or abs(shares - 1) < 1e-9 or shares == 0,
              f"{self.name}: marketing shares must sum to 1 (or all be 0), got {shares}")
        for p in self.products.values():
            p.check()
        self.exp_last.check()
        self.exp_cum.check()
        self.operations.check()
        _need(set(self.research_findings) <= set(RESEARCH_REPORTS) | {"own_mortality_study", "own_lapse_study", "cox_model", "alm_study", "treaty_renegotiation"}, "unknown research finding")
        self.shareholding.check()


# ---------------------------------------------------------------------------
# Decisions (one per insurer per step; validated further in products.py)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProductDecision:
    """Changes to one product. None means leave as it is."""

    price_list: np.ndarray | None = None
    assumptions: PricingAssumptions | None = None
    criterion: ProfitCriterion | None = None
    lapses_in_pricing: bool | None = None
    lapse_w: tuple | None = None

    def __post_init__(self) -> None:
        if self.price_list is not None:
            _need(self.price_list.shape == empty_price_list().shape, "price list has wrong shape")
        if self.lapse_w is not None:
            _need(len(self.lapse_w) == 3 and all(0 <= x <= 0.95 for x in self.lapse_w), "lapse assumption needs three rates between 0 and 95%")


@dataclass(frozen=True)
class Decisions:
    """Everything an insurer can change in one step. All fields default to 'no change'."""

    products: dict[str, ProductDecision] = field(default_factory=dict)
    first_product: str | None = None  # set-up quarter only: "level_term" or "funeral"
    launches: tuple[str, ...] = ()  # product codes to start launching
    cancel_launch: tuple[str, ...] = ()  # launches to drop before they are filed
    start_sales: tuple[str, ...] = ()  # approved products to put on sale
    pricing_basis: BasisChoice | None = None  # a Pricing project
    reserving_basis: BasisChoice | None = None  # a Valuation project
    channels_on: dict[str, bool] | None = None
    marketing_budget: float | None = None
    marketing_split: dict[str, float] | None = None  # product code -> share
    marketing_age: tuple | None = None  # share of direct marketing per age band (AGE_BANDS)
    brand_budget: float | None = None  # rand per step for brand building
    consumer_research: tuple[str, ...] = ()  # product codes to research
    # operations levers (growth.md §3)
    hire: dict[str, int] = field(default_factory=dict)
    fire: dict[str, int] = field(default_factory=dict)
    pay: dict[str, float] = field(default_factory=dict)  # role -> new pay as a multiple of the market rate
    raise_rate: float | None = None  # yearly pay rise given at each year start (None = no change)
    study: dict[str, str] = field(default_factory=dict)  # team -> exam support for its graduates
    uw_menu: dict[str, float] = field(default_factory=dict)  # the whole menu (level -> adjustment); empty = no change
    rating: dict[str, bool] = field(default_factory=dict)  # channel -> accept higher-risk applicants at a higher premium instead of declining
    reviewable: dict[str, bool] = field(default_factory=dict)  # product code -> sell new policies on reviewable terms (cheaper start is the player's price choice)
    escalate: dict[str, bool] = field(default_factory=dict)  # product code -> cover on new sales rises with inflation
    review: dict[str, float] = field(default_factory=dict)  # product code -> raise in-force reviewable premiums past their guarantee by this fraction (0 to 0.5)
    move_office_to: str | None = None
    buy_office: bool = False  # buy the office you are moving to (or the one you are in)
    sell_office: bool = False
    borrow_mortgage: float = 0.0
    borrow_sub_loan: float = 0.0
    standby_limit: float | None = None
    sign_broker: bool = False
    retention_programme: bool | None = None  # start or stop the retention programme
    brand_campaign: float = 0.0  # rand to spend on a one-off brand campaign (programmes.py)
    asset_strategy: str | None = None  # "cash" or "matched" (needs an asset-liability matching study)
    buy_research: tuple[str, ...] = ()
    projects: tuple[str, ...] = ()  # project kinds to queue
    cox_factors: tuple[str, ...] = ()  # factors to fit in a Cox model (queues a cox_model project)
    factor_loadings: dict | None = None  # {factor: {level: premium loading}} to price by (queues a factor_pricing project); {} removes them
    reinsure: tuple[Treaty, ...] = ()  # new treaties to take out
    cancel_treaties: tuple[int, ...] = ()  # indexes into Insurer.treaties to end now
    dividend: float = 0.0  # rand, paid now; only in the first step of a year (after the year-end results)
    issue_shares: float = 0.0  # rand to raise (gross), at the market price less the issue discount
    budget: dict | None = None  # {"plan", "forecast", "reforecast"}: the year's budget (budget.make)
    note: str = ""  # the player's own reasons; kept in history, never read by the engine
    close: bool = False  # close to new business for good (status run_off); rivals only, the web game does not offer it

    def __post_init__(self) -> None:
        _need(isinstance(self.note, str) and len(self.note) <= 2000, "note must be text up to 2,000 characters")
        _need(all(isinstance(t, Treaty) for t in self.reinsure), "reinsure takes Treaty objects")
        _need(all(r in ROLES for r in (*self.hire, *self.fire)), "unknown role")
        _need(all(v >= 0 for v in (*self.hire.values(), *self.fire.values())), "negative hire/fire")
        _need(all(r in ROLES and np.isfinite(v) and 0.5 <= v <= 2.0 for r, v in self.pay.items()), "pay is a multiple of the market rate, 0.5 to 2")
        _need(self.raise_rate is None or (np.isfinite(self.raise_rate) and -0.1 <= self.raise_rate <= 0.3), "the yearly pay rise is between -10% and 30%")
        _need(all(t in STUDY_TEAMS and v in STUDY_LEVELS for t, v in self.study.items()), f"study level must be one of {STUDY_LEVELS}")
        _need(set(self.uw_menu) <= set(UNDERWRITING_LEVELS) and all(np.isfinite(v) and -0.3 <= v <= 0.5 for v in self.uw_menu.values()),
              "the underwriting menu offers levels full, simplified or none with adjustments between -30% and +50%")
        _need(all(c in CHANNELS for c in self.rating), "bad rating setting")
        _need(all(np.isfinite(v) and 0.0 < v <= 0.5 for v in self.review.values()), "a premium review raises premiums by 0 to 50%")
        _need(self.move_office_to in (None, *OFFICE_SIZES), "unknown office size")
        _need(self.borrow_mortgage >= 0 and self.borrow_sub_loan >= 0, "negative borrowing")
        _need(np.isfinite(self.dividend) and self.dividend >= 0, "dividend must be >= 0")
        _need(np.isfinite(self.issue_shares) and self.issue_shares >= 0, "share issue must be >= 0")
        _need(set(self.buy_research) <= set(RESEARCH_REPORTS), "unknown research report")
        _need(set(self.projects) <= set(PROJECT_KINDS), "unknown project kind")
        _need(set(self.cox_factors) <= {"smoker", "bmi", "income", "occupation", "conditions"}, "unknown Cox factor")
        if self.factor_loadings:
            _need(all(isinstance(t, dict) and all(np.isfinite(v) and LOADING_MIN <= v <= LOADING_MAX for v in t.values()) for t in self.factor_loadings.values()),
                  "a loading is between 0.5 and 3.0 times the standard premium")
        if self.marketing_budget is not None:
            _need(self.marketing_budget >= 0, "marketing budget must be >= 0")
        if self.brand_budget is not None:
            _need(np.isfinite(self.brand_budget) and self.brand_budget >= 0, "brand budget must be >= 0")
        if self.marketing_age is not None:
            _need(len(self.marketing_age) == len(AGE_BANDS) and min(self.marketing_age) >= 0 and abs(sum(self.marketing_age) - 1) < 1e-9,
                  "marketing aim needs one share per age band, adding to 1")
        if self.marketing_split is not None:
            _need(all(v >= 0 for v in self.marketing_split.values())
                  and abs(sum(self.marketing_split.values()) - 1) < 1e-9,
                  "marketing split must be >= 0 and sum to 1")
        if self.channels_on is not None:
            _need(set(self.channels_on) == set(CHANNELS), "channels_on needs broker and direct")


# ---------------------------------------------------------------------------
# Report (observable only) and DebugReport (tests and research only)
# ---------------------------------------------------------------------------


def _by_channel() -> np.ndarray:
    return np.zeros(N_CHANNELS)


@dataclass
class YearEnd:
    """Only filled in the last step of a year (Q4 when dt = 1/4)."""

    eds: float = 0.0
    ads: float = 0.0
    mortality_profit: float = 0.0
    ae_count_cum: float = float("nan")
    ae_amount_cum: float = float("nan")
    ae_count_interval: tuple[float, float] = (float("nan"), float("nan"))
    ae_amount_interval: tuple[float, float] = (float("nan"), float("nan"))
    credibility: float = 0.0
    suggested_m: float = 1.0
    tax_paid: float = 0.0
    return_on_capital: float = float("nan")
    profit_after_tax: float = 0.0  # the year's profit after interest and tax (what a dividend is paid from)
    board: dict | None = None  # the board's verdict on the year's budget (budget.judge)


@dataclass
class NotableClaim:
    sum_insured: float
    age: int  # age last birthday
    sex: int
    channel: int
    duration_steps: int


@dataclass
class ShareReport:
    """Embedded value and share price at the end of a step (shareholders.py). Money in rand."""

    net_worth: float = 0.0  # assets - reserves - mortgage - sub loan
    v_held: float = 0.0  # reserves held (reserving basis)
    v_best: float = 0.0  # gross premium value on the market's best estimate, with lapses and real costs
    vif_before_costs: float = 0.0  # (1 - tax) (v_held - v_best)
    cost_of_reserves: float = 0.0
    cost_of_capital: float = 0.0  # holding the SCR
    vif: float = 0.0
    ev: float = 0.0
    runoff_years: int = 0
    runoff_annuity: float = 0.0
    required_capital: float = 0.0  # 1.5 x SCR
    spare_capital: float = 0.0  # max(0, net worth - required capital), valued at face
    business_ev: float = 0.0  # EV - spare capital, valued at P/EV
    roev: float = float("nan")  # return on EV over the last year
    business_roev: float = float("nan")  # return on business EV, spare capital's yield taken out
    payout: float = 0.0  # share of the year's EV earnings paid out
    growth: float = 0.0
    p_ev: float = 1.0  # price / EV multiple applied to the business EV
    solvency_factor: float = 1.0
    fair_value: float = 0.0
    fair_price: float = 0.0
    price: float = 0.0
    shares: float = 0.0
    market_cap: float = 0.0
    dividend: float = 0.0  # paid this step
    dividend_per_share: float = 0.0
    raised: float = 0.0  # gross raised this step
    new_shares: float = 0.0
    issue_price: float = 0.0
    dividends_paid: float = 0.0  # totals since the insurer opened
    capital_raised: float = 0.0
    value_created: float = 0.0  # market cap + dividends paid - capital raised - starting capital
    fired: bool = False


@dataclass
class Report:
    """What one insurer sees after one step. Money in rand; counts by channel."""

    step: int
    insurer: int
    in_force_start: np.ndarray = field(default_factory=_by_channel)
    new_business: np.ndarray = field(default_factory=_by_channel)
    new_by_age_band: dict[str, int] = field(default_factory=dict)  # 18-29, 30-39, 40-49, 50-64
    deaths: np.ndarray = field(default_factory=_by_channel)
    lapses: np.ndarray = field(default_factory=_by_channel)
    expiries: np.ndarray = field(default_factory=_by_channel)
    in_force_end: np.ndarray = field(default_factory=_by_channel)
    expected_deaths: np.ndarray = field(default_factory=_by_channel)
    expected_amount: np.ndarray = field(default_factory=_by_channel)
    claims_amount: np.ndarray = field(default_factory=_by_channel)
    ae_count: float = float("nan")
    ae_amount: float = float("nan")
    premiums: float = 0.0
    claims_paid: float = 0.0
    commission: float = 0.0
    expenses: float = 0.0
    overhead: float = 0.0
    investment_income: float = 0.0
    reinsurance_premium: float = 0.0
    reinsurance_recoveries: float = 0.0
    reinsurance_commission: float = 0.0
    commission_refund: float = 0.0  # initial commission brokers paid back on early lapses (income)
    eds: float = 0.0  # expected death strain this step (reserving basis)
    ads: float = 0.0  # actual death strain this step
    ledger: dict[str, float] = field(default_factory=dict)  # LEDGER_LINES
    unit_costs: dict[str, float] = field(default_factory=dict)  # I_hat, e_hat, f_hat, ...
    marketing_per_direct_policy: float = float("nan")
    lost_sales: int = 0  # turned away for lack of underwriter time
    declined: int = 0  # assessed and declined by underwriting
    over_retention: int = 0  # applicants turned away because the cover above the retention limit was not reinsured
    scr_gross: float = 0.0  # the SCR before reinsurance
    counterparty: float = 0.0  # the counterparty default charge inside the SCR
    rated: int = 0  # accepted at a higher premium (rating)
    awareness: float = 0.0  # brand awareness after this step
    capacity_use: dict[str, float] = field(default_factory=dict)  # underwriter and operations use, 0..
    projects_completed: list[str] = field(default_factory=list)
    projects_waiting: list[tuple[str, int]] = field(default_factory=list)  # (kind, steps waited)
    project_work: dict = field(default_factory=dict)  # actuarial teams: slots, used, year_end, done (operations.run_projects)
    reserves_start: float = 0.0
    reserves_end: float = 0.0
    free_assets_start: float = 0.0
    free_assets_end: float = 0.0
    assets: float = 0.0
    scr: float = 0.0
    cover_ratio: float = float("inf")
    status: str = "active"
    net_death_claims: float = 0.0  # death claims after reinsurance and claims recoveries
    expected_net_claims: float = 0.0  # what they were expected to be on the public best estimate (the forecast's)
    notable_claims: list[NotableClaim] = field(default_factory=list)
    market_share: float = 0.0
    rival_premiums: dict[str, dict[str, np.ndarray]] = field(default_factory=dict)  # rival -> product code -> published price list
    year_end: YearEnd | None = None
    shares: ShareReport = field(default_factory=ShareReport)


@dataclass
class DebugReport:
    """Hidden truth, for tests and research. Never shown to a player or exported."""

    step: int
    insurer: int
    true_mean_q: float = float("nan")
    true_ae_count: float = float("nan")
    true_ae_amount: float = float("nan")
    frailty_mean_book: float = float("nan")
    frailty_mean_population: float = float("nan")


@dataclass
class YearRecord:
    """One finished step: decisions, reports and debug reports by insurer name."""

    step: int
    decisions: dict[str, Decisions] = field(default_factory=dict)
    reports: dict[str, Report] = field(default_factory=dict)
    debug: dict[str, DebugReport] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


@dataclass
class State:
    """The whole game. `step` (sim.py) changes it in place; use copy() for an independent one."""

    config: GameConfig
    seed: int
    people: People
    policies: Policies
    insurers: dict[str, Insurer] = field(default_factory=dict)
    step: int = 0
    history: list[YearRecord] = field(default_factory=list)
    dot_sample: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int32))
    game_over: bool = False
    # reserved hooks (game-loop.md §2.1): unused in the demo, here so saves stay compatible
    short_rate: float | None = None
    brand: dict[str, float] = field(default_factory=dict)
    mortality_shock: float = 1.0
    event_log: list[str] = field(default_factory=list)
    world: "World | None" = None  # models and inputs fixed at the start (world.py), set by new_game
    start_step: int = 0  # step at which the player's game begins (after any bot warm-up)

    @property
    def year(self) -> int:
        return self.step // self.config.steps_per_year

    @property
    def t(self) -> float:
        """Time in years since game start."""
        return self.step * self.config.dt

    @property
    def is_year_end_step(self) -> bool:
        return (self.step + 1) % self.config.steps_per_year == 0

    def insurer_by_id(self, insurer_id: int) -> Insurer:
        for ins in self.insurers.values():
            if ins.id == insurer_id:
                return ins
        raise KeyError(f"no insurer with id {insurer_id}")

    def copy(self) -> "State":
        return copy.deepcopy(self)

    def check(self) -> None:
        """Raise ValueError (or TypeError from the tables) on any inconsistency."""
        self.people.check()
        self.policies.check()
        _need(self.step >= 0, "step must be >= 0")
        ids = [ins.id for ins in self.insurers.values()]
        _need(len(set(ids)) == len(ids), "insurer ids must be unique")
        _need(all(k == ins.name for k, ins in self.insurers.items()),
              "insurers must be keyed by their name")
        for ins in self.insurers.values():
            ins.check()
        if len(self.policies):
            _need(set(np.unique(self.policies.insurer).tolist()) <= set(ids),
                  "a policy belongs to an unknown insurer")
            _need(int(self.policies.person.max()) < len(self.people),
                  "a policy points past the end of People")
        _need(self.dot_sample.dtype == np.int32, "dot_sample must be int32")
        _need(self.mortality_shock > 0, "mortality_shock must be > 0")
        _need(len(self.history) <= self.step, "more history than steps taken")
