"""bots.py: rival insurers (spec §10) and the game set-up with incumbents and start-ups (growth.md §2).

Claude-assisted (13 Dec 2026): written in the "Build market, lapses and rival bots" thread to Devon's
answers (incumbents warmed up by running k years; naive and credibility strategies with varied
parameters; default 4 incumbents + 8 start-ups). Logged in docs/AUTHORSHIP.md.

A bot is a pure function of its own spec and the Reports it has been given: `decide(report, pricer)`
reads only that insurer's own Report (its own numbers, its A/E and credibility at year end, and the
rivals' published prices that every Report carries), never the State. `pricer(basis, margin)` is the
engine's starter pricing function, the same one a player's suggestion button uses.

  naive        m = 1 on its table forever, cost-plus with its margin (spec §10)
  credibility  after each year end moves m to the engine's limited-fluctuation m' = m (Z A/E + 1 - Z)
               when that differs from the current m by more than `reprice_band`, and reprices

Shareholders (shareholders.py), the same for every bot: after a year end it pays 40% of the year's profit after
tax as a dividend, cut so that SCR cover stays >= 2 and free assets >= 0; when cover falls below 1.3 it issues
shares to bring cover back to 1.8 (unless it is taking its sub loan that step).

Every bot can also tilt its rates by age band (a niche: cheap for the young, dear for the old) and switch
channels, so the market has gaps to find. Not here yet: incumbents' unit-cost advantage; every bot pays
the engine's flat costs for now.

Stage 5A (Claude-written, 23 Dec 2026): every rival has a style, a commission rate and a sales plan. After
each year end it compares the year with the plan and reacts in its own style (`Bot._review`), refreshing its
prices for inflation. Shareholders rescue it at most twice, and a start-up whose owners are unhappy for four
quarters in a row closes to new business (status run_off). Rivals with strong capital start programmes.
Start-ups' margin, multiplier and marketing vary a little from game to game.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from deathstrain import launches
from deathstrain.factors import bot_loadings
from deathstrain.game_state import BasisChoice, Decisions, ProductDecision, Report, State, Treaty
from deathstrain.reinsurers import RA
from deathstrain.shareholders import ISSUE_COSTS
from deathstrain.sim import add_insurer, new_game, new_product_line, reference_rates, starter_price_list, step
from deathstrain.state import GameConfig

BOT_PAYOUT = 0.40
BOT_DIVIDEND_COVER = 2.0
BOT_ISSUE_BELOW, BOT_ISSUE_TO = 1.3, 1.8

# Treaty buying (Devon, 13 Dec: bots get the player's options). A start-up cedes a quota share for capital, an incumbent buys
# per-risk excess of loss for its big lives; both take the cheapest quote and renew when the treaty ends.
BOT_QS_SHARE = 0.25
BOT_XOL = (2_000_000.0, 4_000_000.0)  # retention, limit: keeps at most R2m on a life, covers sums to R6m

REVIEW_RISE = 0.10  # a reviewable bot's premium increase after a year with a loss (the guarantee and one-a-year limits are the game's)

Pricer = Callable[..., np.ndarray]  # pricer(basis, margin, commission=0.5, product="level_term") -> price list

STYLES = ("hawk", "brand", "broker", "steady")  # chases price | spends on marketing | pays commission | holds its course

# Yearly review (all assumptions, stage 5 spec)
RETRENCH_COVER = 1.6
PUSH_BELOW, HARVEST_ABOVE = 0.85, 1.15  # sales against plan
PLAN_GROWTH, PLAN_RETRENCH, PLAN_FLOOR = 1.08, 0.80, 300.0
# Failing
MAX_RESCUES, RESCUE_PRICE = 2, 0.6  # market value needed, as a share of the money put in
WEAK_VALUE, WEAK_QUARTERS = 0.7, 4
WEAK_VALUE_YEARS = 4  # the value test applies from the year after these
# Same options as the player
LAUNCH_YEARS, LAUNCH_COVER = 3, 2.0  # start-ups launch from about year 4
PROGRAMME_COVER, PROGRAMME_GAP_YEARS = 2.5, 2
# Game-to-game variation of the start-ups
VARY_MARGIN, VARY_MULTIPLIER, VARY_MARKETING = 0.02, 0.05, 0.20


# Rivals offer the same underwriting menu the player has (Devon, 13 Dec): incumbents check properly and reward it, start-ups go light.
BOT_MENUS = {"incumbent": {"full": -0.08, "simplified": 0.0}, "startup": {"simplified": 0.0, "none": 0.12}}


@dataclass(frozen=True)
class BotSpec:
    name: str
    kind: str = "naive"  # naive | credibility
    entry: str = "startup"  # incumbent (warmed up) | startup (opens with the player)
    table: str = "SA85-90 light"
    multiplier: float = 1.0
    margin: float = 0.10
    broker: bool = True
    direct: bool = True
    marketing_age: tuple = ()  # share of direct marketing per age band (game_state.AGE_BANDS); () = spread evenly
    age_tilt: tuple = ()  # ((lo, hi, factor), ...) on rates at entry ages lo <= age < hi
    reprice_band: float = 0.03  # credibility bots reprice when m moves by more than this
    marketing_budget: float = 1_000_000.0  # rand per step (a quarter): 63% of full direct reach
    reinsure: bool = True  # buys treaties by rule (BOT_QS_SHARE, BOT_XOL)
    capital: float = 0.0  # A-SH-CAPINC: extra opening capital of an established insurer (rand)
    launch: tuple = ()  # advanced products (not every bot sells them): an incumbent has them already, a start-up launches them once it qualifies
    reviewable: bool = False  # sells on reviewable terms; raises in-force premiums by REVIEW_RISE after a loss-making year
    style: str = "steady"  # what it does when it sells less than planned (STYLES)
    commission: float = 0.50  # first-year commission it offers brokers (the legal cap still applies)
    first_plan: float = 1000.0  # policies it plans to sell in its first year

    def __post_init__(self) -> None:
        if self.kind not in ("naive", "credibility") or self.entry not in ("incumbent", "startup"):
            raise ValueError("kind is naive or credibility; entry is incumbent or startup")
        if not (self.broker or self.direct):
            raise ValueError("a bot needs at least one channel")
        if not -0.5 < self.margin < 5 or self.multiplier <= 0 or self.marketing_budget < 0:
            raise ValueError("bad margin, multiplier or marketing budget")
        if self.style not in STYLES or not 0 <= self.commission <= 1 or self.first_plan <= 0:
            raise ValueError("bad style, commission or sales plan")


@dataclass
class Bot:
    """A bot's own memory: what it has set for itself (multiplier, margin, marketing, commission, plan) and its own past."""

    spec: BotSpec
    m: float | None = None
    history: list = field(default_factory=list)  # its own Reports, newest last
    staff: dict = field(default_factory=lambda: {"underwriter": 1, "operations": 1})  # its own headcount
    arriving: dict = field(default_factory=lambda: {"underwriter": 0, "operations": 0})
    office: str = "small"
    borrowed: bool = False  # has taken its subordinated loan
    treaty_until: int | None = None  # step at which its treaty ends (None = not yet bought)
    margin: float | None = None
    marketing: float = 0.0  # a quarter's budget in first-day rand (indexed to prices when spent)
    commission: float = 0.5
    plan: float | None = None  # policies it expects to sell this year
    start_capital: float = 50e6  # what its owners put in when it opened
    rescues: int = 0  # share issues made because cover was low
    weak: int = 0  # quarters in a row its owners have been unhappy
    closed: bool = False
    programme_year: int | None = None  # the year it last started a programme
    log: list = field(default_factory=list)  # (step, what it did, ...), for tests and balance checks; never shown to players

    def _prices(self, pricer: Pricer, product: str = "level_term") -> np.ndarray:
        margin = self.spec.margin if self.margin is None else self.margin
        rates = pricer(BasisChoice(self.spec.table, self.m), margin, self.commission, product).copy()
        if product == "level_term":
            for lo, hi, factor in self.spec.age_tilt:
                rates[:, (PRICE_AGES >= lo) & (PRICE_AGES < hi), :] *= factor
        return rates

    def _product(self, pricer: Pricer, product: str = "level_term") -> ProductDecision:
        """A fresh price list, with the commission and margin it was priced on."""
        make = getattr(pricer, "assumptions", None)
        margin = self.spec.margin if self.margin is None else self.margin
        return ProductDecision(price_list=self._prices(pricer, product), assumptions=None if make is None else make(margin, self.commission))

    def _open(self) -> None:
        sp = self.spec
        self.m, self.margin, self.marketing, self.commission = sp.multiplier, sp.margin, sp.marketing_budget, sp.commission

    def _review(self, report: Report, dt: float) -> str:
        """Once a year: compare the year's sales with the plan and act in the company's own style. The first rule that fits wins."""
        sp, spy = self.spec, round(1 / dt)
        sales = float(sum(np.sum(x.new_business) for x in self.history[-spy:]))
        profit = report.year_end.profit_after_tax
        age = len(self.history) // spy
        act = "hold"
        if 0 < report.cover_ratio < RETRENCH_COVER or (age >= 3 and profit < 0):
            act = "retrench"
            self.margin = min(self.margin + 0.04, sp.margin + 0.16)
            self.marketing = min(self.marketing, max(0.6 * self.marketing, 3e5))
            self.commission = max(self.commission - 0.05, 0.30)
        elif self.plan is None and sp.entry == "incumbent":
            pass  # an established insurer's first year of the game's records only sets its plan
        elif sales < PUSH_BELOW * (self.plan or sp.first_plan):
            act = "push"
            if sp.style == "hawk":
                self.margin = min(self.margin, max(self.margin - 0.03, -0.02))
            elif sp.style == "brand":
                self.marketing = max(self.marketing, min(1.3 * self.marketing, 4e6))
            elif sp.style == "broker" and sp.broker:
                self.commission = max(self.commission, min(self.commission + 0.08, 0.65))
            else:
                self.margin = min(self.margin, max(self.margin - 0.015, 0.03))
        elif sales > HARVEST_ABOVE * (self.plan or sp.first_plan) and report.cover_ratio > 2:
            act = "harvest"
            self.margin = max(self.margin, min(self.margin + 0.015, sp.margin + 0.10))
        self.plan = max((PLAN_RETRENCH if act == "retrench" else PLAN_GROWTH) * sales, PLAN_FLOOR)
        self.log.append((report.step, act, round(sales), round(self.margin, 4), round(self.marketing), round(self.commission, 2)))
        return act

    def _programme(self, report: Report, own: dict, dt: float) -> str | None:
        """A well-capitalised rival starts one programme every other year, the one that answers its own problem."""
        spy = round(1 / dt)
        year = len(self.history) // spy
        if year < 2 or report.status != "active" or report.cover_ratio <= PROGRAMME_COVER:
            return None
        if self.programme_year is not None and year - self.programme_year < PROGRAMME_GAP_YEARS:
            return None
        if sum(x.lost_sales for x in self.history[-spy:]) > 0:
            want = "automated_uw"
        elif not self.spec.broker:
            want = "claims_management"
        else:
            want = "digital_platform"
        if want in own["programmes"]:
            return None
        self.programme_year = year
        self.log.append((report.step, want))
        return want

    def _failing(self, report: Report, dt: float) -> bool:
        """Count the quarters its owners have been unhappy; True when a start-up has had enough of them."""
        sh = report.shares
        unhappy = report.status == "supervision"
        if sh is not None and len(self.history) > WEAK_VALUE_YEARS * round(1 / dt):
            paid = sh.capital_raised + self.start_capital
            unhappy = unhappy or sh.market_cap + sh.dividends_paid < WEAK_VALUE * paid
        self.weak = self.weak + 1 if unhappy else 0
        return self.weak >= WEAK_QUARTERS and self.spec.entry == "startup"

    def _close(self, report: Report) -> Decisions:
        """Stop selling: channels and marketing off, staff down to one in each team, any launch dropped. Claims are still paid."""
        self.closed = True
        self.log.append((report.step, "closed"))
        fire = {r: self.staff[r] + self.arriving[r] - 1 for r in self.staff if self.staff[r] + self.arriving[r] > 1}
        for r, n in fire.items():
            self.staff[r], self.arriving[r] = self.staff[r] + self.arriving[r] - n, 0
        return Decisions(close=True, channels_on={"broker": False, "direct": False}, marketing_budget=0.0, fire=fire)

    def _staffing(self, report: Report, oa, dt: float) -> dict:
        """Staffing rule (growth.md §8): hire to the forecast volume + 10%, let go of surplus beyond one
        spare, move to the next office size when the desks run out. The forecast is last step's volume."""
        for r in self.staff:  # hires made last step have arrived
            self.staff[r] += self.arriving[r]
            self.arriving[r] = 0
        apps = float(report.new_business.sum() + report.lost_sales + report.declined)
        need = {"underwriter": max(1, math.ceil(1.1 * apps / (oa.uw_capacity * dt))),
                "operations": max(1, math.ceil(1.1 * float(report.in_force_end.sum()) / oa.ops_capacity))}
        room = oa.limits(self.office)[0]  # leaders a team may have in this office
        hire, fire, move = {}, {}, None
        for r, n in need.items():
            if self.staff[r] > n + 1:
                fire[r] = self.staff[r] - (n + 1)
                self.staff[r] -= fire[r]
            elif self.staff[r] + self.arriving[r] < n:
                want = n - self.staff[r] - self.arriving[r]
                got = min(want, max(room - self.staff[r] - self.arriving[r], 0))
                if got:
                    hire[r] = got
                    self.arriving[r] += got
                if got < want:
                    names = [o[0] for o in oa.offices]
                    if self.office != names[-1]:
                        move = names[names.index(self.office) + 1]
        out = {"hire": hire, "fire": fire}
        if (not self.borrowed and report.status == "active" and report.scr > 0 and report.cover_ratio < 1.3):
            out["borrow_sub_loan"] = 0.4 * report.scr  # growth.md §4.7.1: borrow when the cover ratio is under 1.3
            self.borrowed = True
        if move is not None and sum(hire.values()) == 0:
            self.office = move
            out["move_office_to"] = move
        return out

    def _treaty(self, report: Report | None, index: float = 1.0) -> tuple:
        """The treaty to take out now (a 1-tuple), or () while one is running. The engine quotes it."""
        if not self.spec.reinsure:
            return ()
        nxt = 0 if report is None else report.step + 1
        if self.treaty_until is not None and nxt < self.treaty_until:
            return ()
        self.treaty_until = nxt + RA.term
        if self.spec.entry == "incumbent":
            return (Treaty("xol_per_risk", retention=BOT_XOL[0] * index, limit=BOT_XOL[1] * index, reinsurer="best", term_steps=RA.term),)
        return (Treaty("quota_share", share=BOT_QS_SHARE, reinsurer="best", term_steps=RA.term),)

    def _capital(self, report: Report, borrowing: bool) -> dict:
        """Dividend after a year end; share issue when cover is low (module docstring)."""
        out = {}
        if report.status == "ruined":
            return out
        ye = report.year_end
        if ye is not None and report.status == "active" and ye.profit_after_tax > 0:
            room = min(report.free_assets_end, report.assets - report.reserves_end - BOT_DIVIDEND_COVER * report.scr)
            div = min(BOT_PAYOUT * ye.profit_after_tax, room)
            if div > 0:
                out["dividend"] = div
        sh = report.shares  # owners rescue at most twice, and only while the company still has some value to them
        worth_it = sh is None or sh.market_cap >= RESCUE_PRICE * (sh.capital_raised + self.start_capital)
        if not borrowing and report.scr > 0 and report.cover_ratio < BOT_ISSUE_BELOW and self.rescues < MAX_RESCUES and worth_it:
            self.rescues += 1
            need = BOT_ISSUE_TO * report.scr - (report.assets - report.reserves_end)
            out["issue_shares"] = need / (1.0 - ISSUE_COSTS)
        return out

    def _launching(self, own: dict, staffing: dict) -> None:
        """A start-up's launches, by the same rules as the player: hire a product actuary once it otherwise
        qualifies, start the launch, and put the product on sale when it is approved."""
        if own["ready"]:
            staffing["start_sales"] = own["ready"]
            return
        want = next((c for c in self.spec.launch if c not in own["have"]), None)
        if want is None or own["under_way"]:
            return
        missing = [q for q in own["requirements"][want] if not q["ok"]]
        if not missing:
            staffing["launches"] = (want,)
        elif all(q["key"] in launches.ROLE_NAMES for q in missing):
            need = {q["key"]: 1 for q in missing if not own["arriving"][q["key"]]}
            if need:
                staffing["hire"] = {**staffing.get("hire", {}), **need}

    def decide(self, report: Report | None, pricer: Pricer, oa=None, dt: float = 0.25, index: float = 1.0, own: dict | None = None) -> Decisions:
        """The bot's decisions for the coming step, from its own last Report (None at the start). `own` is what the company
        knows about itself beyond that report: its products, programmes and launches."""
        sp = self.spec
        if report is not None:
            self.history.append(report)
            if report.status == "ruined" or self.closed:
                return Decisions()
            if self.m is not None and self._failing(report, dt):
                return self._close(report)
        if self.m is None:  # open for business
            self._open()
            return Decisions(
                products={"level_term": self._product(pricer)},
                pricing_basis=BasisChoice(sp.table, self.m), reserving_basis=BasisChoice(sp.table, self.m),
                channels_on={"broker": sp.broker, "direct": sp.direct}, marketing_budget=sp.marketing_budget * index, marketing_age=sp.marketing_age or None,
                sign_broker=sp.broker, reviewable={"level_term": True} if sp.reviewable else {}, reinsure=self._treaty(None, index),
                retention_programme=True if sp.entry == "incumbent" and sp.reinsure else None)
        staffing = self._staffing(report, oa, dt) if report is not None and oa is not None else {}
        if report is not None and (t := self._treaty(report, index)):
            staffing["reinsure"] = t
        year = len(self.history) // round(1 / dt)
        if (report is not None and own is not None and sp.entry == "startup" and sp.launch and report.status == "active"
                and (own["ready"] or (year >= LAUNCH_YEARS and report.cover_ratio >= LAUNCH_COVER))):
            self._launching(own, staffing)
        if report is not None:
            staffing.update(self._capital(report, "borrow_sub_loan" in staffing))
            if sp.reviewable and report.year_end is not None and report.year_end.profit_after_tax < 0 and report.status == "active":
                staffing["review"] = {"level_term": REVIEW_RISE}
        if report is None or report.year_end is None:
            return Decisions(**staffing)
        # the year-end review: react to the year, refresh prices for inflation, maybe start a programme
        self._review(report, dt)
        if sp.kind == "credibility" and abs(report.year_end.suggested_m / self.m - 1) > sp.reprice_band:
            self.m = report.year_end.suggested_m
        live = ("level_term",) if own is None else tuple(c for c in own["live"] if c != "endowment")
        if own is not None and (want := self._programme(report, own, dt)):
            staffing["projects"] = (want,)
        return Decisions(products={c: self._product(pricer, c) for c in live}, pricing_basis=BasisChoice(sp.table, self.m),
                         marketing_budget=self.marketing * index, **staffing)


from deathstrain.game_state import PRICE_AGES  # noqa: E402  (kept next to its only use)


def default_rivals(n_incumbents: int = 4, n_startups: int = 8) -> list[BotSpec]:
    """Default market: 4 incumbents + 8 start-ups, all different (growth.md §2, spec §10). Counts are
    configurable; more than the 12 named here get numbered names with cycled parameters."""
    inc = [
        BotSpec("Karoo Life", "naive", "incumbent", style="brand", launch=("endowment", "funeral"), marketing_budget=2e6, capital=250e6, margin=0.10, reviewable=True),
        BotSpec("Highveld Mutual", "credibility", "incumbent", style="hawk", marketing_budget=2.5e6, capital=350e6, margin=0.12, launch=("decreasing_term", "endowment")),
        BotSpec("Jacaranda Assurance", "naive", "incumbent", style="broker", commission=0.60, launch=("funeral",), capital=100e6, margin=0.08, direct=False),
        BotSpec("Protea Life", "credibility", "incumbent", marketing_budget=2e6, capital=450e6, margin=0.15, launch=("endowment",), age_tilt=((18, 35, 0.9), (50, 66, 1.1)), marketing_age=(0.1, 0.2, 0.3, 0.4), reviewable=True),
    ]
    start = [
        BotSpec("Aloe Cover", "naive", style="hawk", margin=0.03, multiplier=0.75, broker=False, marketing_budget=1.2e6, first_plan=900, age_tilt=((18, 40, 0.85),), marketing_age=(0.5, 0.3, 0.1, 0.1)),
        BotSpec("Baobab Life", "credibility", margin=0.10, marketing_budget=1e6),
        BotSpec("Fynbos Assure", "naive", style="brand", margin=0.18, multiplier=1.1, commission=0.40, marketing_budget=2.2e6, first_plan=900),
        BotSpec("Marula Cover", "credibility", style="brand", margin=0.10, broker=False, marketing_budget=1.5e6, first_plan=700, launch=("funeral",)),
        BotSpec("Sabie Life", "naive", style="broker", margin=0.12, commission=0.60, direct=False, marketing_budget=2e5, first_plan=800, age_tilt=((40, 66, 0.9),), marketing_age=(0.1, 0.2, 0.35, 0.35)),
        BotSpec("Tsitsikamma Life", "credibility", style="broker", margin=0.15, multiplier=0.9, commission=0.55, marketing_budget=6e5, launch=("endowment",)),
        BotSpec("Umgeni Assurance", "naive", style="hawk", margin=0.03, multiplier=0.85, marketing_budget=8e5, first_plan=1400),
        BotSpec("Vaal Cover", "credibility", margin=0.10, marketing_budget=8e5, age_tilt=((18, 30, 1.1), (30, 50, 0.92)), marketing_age=(0.15, 0.4, 0.3, 0.15)),
    ]
    def pick(base: list[BotSpec], n: int, entry: str) -> list[BotSpec]:
        out = []
        for i in range(n):
            b = base[i % len(base)]
            out.append(b if i < len(base) else _renamed(b, f"{b.name} {i // len(base) + 1}"))
        return out
    return pick(inc, n_incumbents, "incumbent") + pick(start, n_startups, "startup")


def vary_startups(rivals: list[BotSpec], seed: int) -> list[BotSpec]:
    """Each game's start-ups differ a little (margin, multiplier, marketing), so no player can learn who always fails.
    A random stream of its own, so nothing else in the game moves."""
    rng = np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(0, 101)))
    new = [i for i, r in enumerate(rivals) if r.entry == "startup"]
    styles = rng.permutation([STYLE_ORDER[i % len(STYLE_ORDER)] for i in range(len(new))])
    out = list(rivals)
    for i, style in zip(new, styles):
        h = HABITS[str(style)]
        learns = bool(rng.random() < 0.6)
        u = lambda lo_hi: float(rng.uniform(*lo_hi))  # noqa: E731
        margin, marketing, commission, mult, plan = u(h["margin"]), u(h["marketing"]), u(h["commission"]), u((0.85, 1.10) if learns else (0.75, 1.10)), u(h["plan"])
        c, l_ = rng.random(2)
        broker, direct = (True, bool(c > 0.4)) if style == "broker" else (bool(c > 0.2), True)
        launch = ("funeral",) if l_ < 0.25 else ("endowment",) if l_ < 0.45 else ("decreasing_term",) if l_ < 0.60 else ()
        out[i] = dataclasses.replace(rivals[i], kind="credibility" if learns else "naive", style=str(style), margin=margin, multiplier=mult, commission=commission,
                                     marketing_budget=marketing, first_plan=plan, broker=broker, direct=direct, launch=launch)
    return out


STYLE_ORDER = ("hawk", "brand", "broker", "steady")
HABITS = {
    "hawk": dict(margin=(0.02, 0.07), marketing=(0.7e6, 1.3e6), commission=(0.45, 0.55), plan=(900, 1400)),
    "brand": dict(margin=(0.10, 0.20), marketing=(1.4e6, 2.4e6), commission=(0.40, 0.50), plan=(700, 1000)),
    "broker": dict(margin=(0.10, 0.16), marketing=(0.2e6, 0.7e6), commission=(0.55, 0.65), plan=(700, 1000)),
    "steady": dict(margin=(0.08, 0.13), marketing=(0.7e6, 1.2e6), commission=(0.45, 0.55), plan=(800, 1100)),
}


def _renamed(b: BotSpec, name: str) -> BotSpec:
    from dataclasses import replace
    return replace(b, name=name)


def make_pricer(state: State) -> Pricer:
    """The engine's starter pricing function on this game's world: what a suggestion button would fill in."""
    from dataclasses import replace
    from deathstrain.game_state import PricingAssumptions
    w, dt = state.world, state.config.dt

    def assumptions(margin: float, commission: float = 0.5) -> PricingAssumptions:
        from deathstrain import rates
        s = w.sim
        ix = rates.price_index(state)  # costs have risen with inflation, so a fresh price list does too
        return PricingAssumptions(initial_expense=s.initial_expense * ix, renewal_expense=s.renewal_expense * ix,
                                  claim_expense=s.claim_expense * ix, commission_initial=commission, commission_renewal=0.05,
                                  margin=margin)

    def pricer(basis: BasisChoice, margin: float, commission: float = 0.5, product: str = "level_term") -> np.ndarray:
        return starter_price_list(w, basis, assumptions(margin, commission), dt, product)
    pricer.assumptions = assumptions
    return pricer


def _own(state: State, ins, spec: BotSpec) -> dict:
    """What a company knows about itself beyond its quarterly report."""
    launches_ = spec.entry == "startup" and spec.launch
    return {"live": tuple(c for c, ln in ins.products.items() if ln.status == "live"),
            "programmes": set(ins.operations.programmes) | set(ins.operations.project_queue),
            "ready": tuple(c for c, ln in ins.products.items() if ln.status == "ready") if launches_ else (),
            "have": set(ins.products) | set(ins.launches), "under_way": launches.under_way(ins) is not None,
            "arriving": ins.operations.hires_arriving,
            "requirements": {c: launches.requirements(state, ins, c, state.step) for c in spec.launch} if launches_ else {}}


@dataclass
class Market:
    """A game plus the bots that play in it. `play` advances one step with the bots' own decisions
    and any decisions given for human players; reports of the last step are kept for the next call."""

    state: State
    bots: dict[str, Bot]
    last_reports: dict[str, Report] = field(default_factory=dict)

    def play(self, human: dict[str, Decisions] | None = None) -> dict[str, Report]:
        from deathstrain import rates
        pricer = make_pricer(self.state)
        decisions = {n: b.decide(self.last_reports.get(n), pricer, self.state.world.ops, self.state.config.dt, rates.price_index(self.state),
                                 _own(self.state, self.state.insurers[n], b.spec)) for n, b in self.bots.items()
                     if n in self.state.insurers}
        for n, b in self.bots.items():  # credibility bots price by factor once their own book has the deaths for it (the same data gate as the player)
            if b.spec.kind == "credibility" and n in decisions and n in self.state.insurers and (ld := bot_loadings(self.state, self.state.insurers[n])):
                decisions[n] = dataclasses.replace(decisions[n], factor_loadings=ld)
        decisions.update(human or {})
        _, self.last_reports = step(self.state, decisions)
        return self.last_reports


def new_market_game(config: GameConfig, seed: int, inputs, players: tuple[str, ...] = ("You",),
                    rivals: list[BotSpec] | None = None, warmup_years: int = 3, vary: bool = True) -> Market:
    """Incumbents run for `warmup_years` alone so they have books; then the start-ups and the players open.

    The game clock includes the warm-up (config.horizon_years is extended by it); State.start_step says where
    the players' game begins. With no incumbents there is no warm-up. Players have no bot."""
    rivals = default_rivals() if rivals is None else list(rivals)
    if vary:
        rivals = vary_startups(rivals, seed)
    names = [r.name for r in rivals]
    if len(set(names)) != len(names) or set(names) & set(players):
        raise ValueError("insurer names must be unique")
    inc = [r for r in rivals if r.entry == "incumbent"]
    warm = warmup_years if inc else 0
    cfg = dataclasses.replace(config, horizon_years=config.horizon_years + warm)
    first = tuple(r.name for r in inc) or tuple(players) or (rivals[0].name,)
    state = new_game(cfg, seed, inputs, first)
    for ins in state.insurers.values():
        ins.kind = "naive_bot" if ins.name in names else "human"
    for r in rivals:
        if r.name in state.insurers:
            i_ = state.insurers[r.name]
            i_.operations.uw_menu = dict(BOT_MENUS[r.entry])
            i_.assets += r.capital
            if r.entry == "incumbent":
                i_.opened_step = -round(state.world.ops.incumbent_years / cfg.dt)
                for code in r.launch:  # the established insurers have these approved and on sale already
                    i_.products[code] = new_product_line(state, i_, code)
                    i_.products[code].status = "live"
            i_.shareholding.price = i_.assets / i_.shareholding.shares
            i_.shareholding.ev_history, i_.shareholding.spare_history = [i_.assets], [i_.assets]
    # an insurer that is not open yet must not sell: only incumbents exist during the warm-up
    opening = lambda r: Bot(r, start_capital=state.world.sim.start_capital + r.capital)  # noqa: E731
    market = Market(state, {r.name: opening(r) for r in rivals if r.name in state.insurers})
    for _ in range(warm * cfg.steps_per_year):
        market.play()
    state.start_step = state.step
    for r in rivals:
        if r.name not in state.insurers:
            add_insurer(state, r.name, "naive_bot")
            state.insurers[r.name].operations.uw_menu = dict(BOT_MENUS[r.entry])
            market.bots[r.name] = opening(r)
    for p in players:
        if p not in state.insurers:
            add_insurer(state, p, "human")
    return market
