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
channels, so the market has gaps to find. Not here yet: staffing and offices (operations.py) and
incumbents' unit-cost advantage; every bot pays the engine's flat costs for now.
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

Pricer = Callable[[BasisChoice, float], np.ndarray]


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

    def __post_init__(self) -> None:
        if self.kind not in ("naive", "credibility") or self.entry not in ("incumbent", "startup"):
            raise ValueError("kind is naive or credibility; entry is incumbent or startup")
        if not (self.broker or self.direct):
            raise ValueError("a bot needs at least one channel")
        if not -0.5 < self.margin < 5 or self.multiplier <= 0 or self.marketing_budget < 0:
            raise ValueError("bad margin, multiplier or marketing budget")


@dataclass
class Bot:
    """A bot's own memory is its current multiplier and whether it has opened. Nothing else."""

    spec: BotSpec
    m: float | None = None
    history: list = field(default_factory=list)  # its own Reports, newest last
    staff: dict = field(default_factory=lambda: {"underwriter": 1, "operations": 1})  # its own headcount
    arriving: dict = field(default_factory=lambda: {"underwriter": 0, "operations": 0})
    office: str = "small"
    borrowed: bool = False  # has taken its subordinated loan
    treaty_until: int | None = None  # step at which its treaty ends (None = not yet bought)

    def _prices(self, pricer: Pricer) -> np.ndarray:
        rates = pricer(BasisChoice(self.spec.table, self.m), self.spec.margin).copy()
        for lo, hi, factor in self.spec.age_tilt:
            rates[:, (PRICE_AGES >= lo) & (PRICE_AGES < hi), :] *= factor
        return rates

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
        if not borrowing and report.scr > 0 and report.cover_ratio < BOT_ISSUE_BELOW:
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
        """The bot's decisions for the coming step, from its own last Report (None at the start)."""
        if report is not None:
            self.history.append(report)
            if report.status == "ruined":
                return Decisions()
        sp = self.spec
        if self.m is None:  # open for business
            self.m = sp.multiplier
            return Decisions(
                products={"level_term": ProductDecision(price_list=self._prices(pricer))},
                pricing_basis=BasisChoice(sp.table, self.m), reserving_basis=BasisChoice(sp.table, self.m),
                channels_on={"broker": sp.broker, "direct": sp.direct}, marketing_budget=sp.marketing_budget, marketing_age=sp.marketing_age or None,
                sign_broker=sp.broker, reviewable={"level_term": True} if sp.reviewable else {}, reinsure=self._treaty(None, index),
                retention_programme=True if sp.entry == "incumbent" and sp.reinsure else None)
        staffing = self._staffing(report, oa, dt) if report is not None and oa is not None else {}
        if report is not None and (t := self._treaty(report, index)):
            staffing["reinsure"] = t
        if report is not None and own is not None and sp.entry == "startup" and sp.launch and report.status == "active":
            self._launching(own, staffing)
        if report is not None:
            staffing.update(self._capital(report, "borrow_sub_loan" in staffing))
            if sp.reviewable and report.year_end is not None and report.year_end.profit_after_tax < 0 and report.status == "active":
                staffing["review"] = {"level_term": REVIEW_RISE}
        if sp.kind == "credibility" and report is not None and report.year_end is not None:
            new_m = report.year_end.suggested_m
            if abs(new_m / self.m - 1) > sp.reprice_band:
                self.m = new_m
                return Decisions(products={"level_term": ProductDecision(price_list=self._prices(pricer))},
                                 pricing_basis=BasisChoice(sp.table, self.m), **staffing)
        return Decisions(**staffing)


from deathstrain.game_state import PRICE_AGES  # noqa: E402  (kept next to its only use)


def default_rivals(n_incumbents: int = 4, n_startups: int = 8) -> list[BotSpec]:
    """Default market: 4 incumbents + 8 start-ups, all different (growth.md §2, spec §10). Counts are
    configurable; more than the 12 named here get numbered names with cycled parameters."""
    inc = [
        BotSpec("Karoo Life", "naive", "incumbent", launch=("endowment",), marketing_budget=2e6, capital=250e6, margin=0.10, reviewable=True),
        BotSpec("Highveld Mutual", "credibility", "incumbent", marketing_budget=2.5e6, capital=350e6, margin=0.12, launch=("decreasing_term", "endowment")),
        BotSpec("Jacaranda Assurance", "naive", "incumbent", capital=100e6, margin=0.08, direct=False),
        BotSpec("Protea Life", "credibility", "incumbent", marketing_budget=2e6, capital=450e6, margin=0.15, launch=("endowment",), age_tilt=((18, 35, 0.9), (50, 66, 1.1)), marketing_age=(0.1, 0.2, 0.3, 0.4), reviewable=True),
    ]
    start = [
        BotSpec("Aloe Cover", "naive", margin=0.05, broker=False, age_tilt=((18, 40, 0.85),), marketing_age=(0.5, 0.3, 0.1, 0.1)),
        BotSpec("Baobab Life", "credibility", margin=0.10),
        BotSpec("Fynbos Assure", "naive", margin=0.20, multiplier=1.1),
        BotSpec("Marula Cover", "credibility", margin=0.07, broker=False, launch=("funeral",)),
        BotSpec("Sabie Life", "naive", margin=0.12, direct=False, age_tilt=((40, 66, 0.9),), marketing_age=(0.1, 0.2, 0.35, 0.35)),
        BotSpec("Tsitsikamma Life", "credibility", margin=0.15, multiplier=0.9),
        BotSpec("Umgeni Assurance", "naive", margin=0.03, multiplier=0.95),
        BotSpec("Vaal Cover", "credibility", margin=0.10, age_tilt=((18, 30, 1.1), (30, 50, 0.92)), marketing_age=(0.15, 0.4, 0.3, 0.15)),
    ]
    def pick(base: list[BotSpec], n: int, entry: str) -> list[BotSpec]:
        out = []
        for i in range(n):
            b = base[i % len(base)]
            out.append(b if i < len(base) else _renamed(b, f"{b.name} {i // len(base) + 1}"))
        return out
    return pick(inc, n_incumbents, "incumbent") + pick(start, n_startups, "startup")


def _renamed(b: BotSpec, name: str) -> BotSpec:
    from dataclasses import replace
    return replace(b, name=name)


def make_pricer(state: State) -> Pricer:
    """The engine's starter pricing function on this game's world: what a suggestion button would fill in."""
    from dataclasses import replace
    from deathstrain.game_state import PricingAssumptions
    w, dt = state.world, state.config.dt

    def pricer(basis: BasisChoice, margin: float) -> np.ndarray:
        from deathstrain import rates
        s = w.sim
        ix = rates.price_index(state)  # costs have risen with inflation, so a fresh price list does too
        pa = PricingAssumptions(initial_expense=s.initial_expense * ix, renewal_expense=s.renewal_expense * ix,
                                claim_expense=s.claim_expense * ix, commission_initial=0.5, commission_renewal=0.05,
                                margin=margin)
        return starter_price_list(w, basis, pa, dt)
    return pricer


def _own_launches(state: State, ins, spec: BotSpec) -> dict | None:
    """What a start-up knows about its own launches (None for bots that launch nothing themselves)."""
    if spec.entry != "startup" or not spec.launch:
        return None
    ready = tuple(c for c, ln in ins.products.items() if ln.status == "ready")
    return {"ready": ready, "have": set(ins.products) | set(ins.launches), "under_way": launches.under_way(ins) is not None,
            "arriving": ins.operations.hires_arriving,
            "requirements": {c: launches.requirements(state, ins, c, state.step) for c in spec.launch}}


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
                                 _own_launches(self.state, self.state.insurers[n], b.spec)) for n, b in self.bots.items()
                     if n in self.state.insurers}
        for n, b in self.bots.items():  # credibility bots price by factor once their own book has the deaths for it (the same data gate as the player)
            if b.spec.kind == "credibility" and n in decisions and n in self.state.insurers and (ld := bot_loadings(self.state, self.state.insurers[n])):
                decisions[n] = dataclasses.replace(decisions[n], factor_loadings=ld)
        decisions.update(human or {})
        _, self.last_reports = step(self.state, decisions)
        return self.last_reports


def new_market_game(config: GameConfig, seed: int, inputs, players: tuple[str, ...] = ("You",),
                    rivals: list[BotSpec] | None = None, warmup_years: int = 3) -> Market:
    """Incumbents run for `warmup_years` alone so they have books; then the start-ups and the players open.

    The game clock includes the warm-up (config.horizon_years is extended by it); State.start_step says where
    the players' game begins. With no incumbents there is no warm-up. Players have no bot."""
    rivals = default_rivals() if rivals is None else list(rivals)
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
    market = Market(state, {r.name: Bot(r) for r in rivals if r.name in state.insurers})
    for _ in range(warm * cfg.steps_per_year):
        market.play()
    state.start_step = state.step
    for r in rivals:
        if r.name not in state.insurers:
            add_insurer(state, r.name, "naive_bot")
            state.insurers[r.name].operations.uw_menu = dict(BOT_MENUS[r.entry])
            market.bots[r.name] = Bot(r)
    for p in players:
        if p not in state.insurers:
            add_insurer(state, p, "human")
    return market
