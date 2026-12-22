"""lapses.py: who lets a policy go, and the paid lapse survey (spec §6).

Claude-assisted (13 Dec 2026): written in the "Build market, lapses and rival bots" thread to Devon's
answers (spec rates by duration and channel PLUS selective lapse; lapsed people rejoin the pool).
Logged in docs/AUTHORSHIP.md.

Annual lapse rate of policy i at duration d (policy years 0, 1, 2+), by channel:

    w_i = w_d(channel) * exp(lambda * gap_i - eta * r_i),     step probability 1 - (1 - w_i)^dt

gap_i = ln(rate paid / cheapest rate on the market today for the same sex, entry age and term),
clipped to [gap_min, gap_max]: a level premium never rises, so the price "rise" a policyholder feels
is a rival undercutting them. r_i = ln(q_i / q of the average person of that sex and age), so
eta > 0 makes healthier people lapse more (adverse lapse selection, spec §6 v2). Expiry comes first;
a lapsed person is uninsured again and can shop in a later step. Exits are dated step + 1.

The lapse survey reports what the whole industry saw over the last year. It reads the policy table
directly (all insurers), so it is the same for everyone who buys it and tells a small insurer more
than its own book can.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from deathstrain.policies import CHANNELS, EXIT_REASONS, Policies
from deathstrain.state import assumption
from deathstrain.valuation import age_index, term_index


@dataclass(frozen=True)
class LapseAssumptions:
    w_broker: tuple = assumption((0.15, 0.10, 0.06), "A-LAP-WB", "Broker annual lapse rate in policy years 1, 2 and 3+")
    w_direct: tuple = assumption((0.25, 0.15, 0.08), "A-LAP-WD", "Direct annual lapse rate in policy years 1, 2 and 3+")
    w_funeral: tuple = assumption((0.30, 0.20, 0.10), "A-LAP-WF", "Funeral cover annual lapse rate in policy years 1, 2 and 3+, either channel")
    price_sensitivity: float = assumption(1.5, "A-LAP-LAMBDA", "lambda: lapse multiplier exponent on ln(rate paid / best market rate)")
    health_eta: float = assumption(0.3, "A-LAP-ETA", "eta: healthier people lapse more, w * exp(-eta * r)")
    gap_min: float = assumption(-0.5, "A-LAP-GAPMIN", "Lowest price gap counted (cheaper than the market)")
    gap_max: float = assumption(1.0, "A-LAP-GAPMAX", "Highest price gap counted")
    survey_fee: float = assumption(400_000.0, "A-LAP-FEE", "Price of the lapse survey (rand)")

    def __post_init__(self) -> None:
        for name in ("w_broker", "w_direct", "w_funeral"):
            row = getattr(self, name)
            if len(row) != 3 or not all(0 <= x <= 1 for x in row):
                raise ValueError(f"{name} needs three rates between 0 and 1")
        if self.price_sensitivity < 0 or self.health_eta < 0 or self.gap_min > self.gap_max or self.survey_fee < 0:
            raise ValueError("price_sensitivity, health_eta and survey_fee must be >= 0 and gap_min <= gap_max")


def funeral_mask(pol: Policies, insurers) -> np.ndarray:
    """Which policies are funeral cover (a policy's product is its index in its insurer's product list)."""
    out = np.zeros(len(pol), bool)
    for ins in insurers:
        codes = list(ins.products)
        if "funeral" in codes:
            out |= (pol.insurer == ins.id) & (pol.product == codes.index("funeral"))
    return out


def base_rates(la: LapseAssumptions, channel: np.ndarray, duration_years: np.ndarray, funeral: np.ndarray | None = None) -> np.ndarray:
    """w_d for each policy: spec §6 table by channel and duration (0, 1, 2+); funeral cover has its own row."""
    table = np.array([la.w_broker, la.w_direct])  # row by CHANNELS code: broker = 0, direct = 1
    assert CHANNELS["broker"] == 0 and CHANNELS["direct"] == 1
    w = table[channel.astype(int), np.minimum(duration_years, 2)]
    if funeral is not None:
        w = np.where(funeral, np.asarray(la.w_funeral)[np.minimum(duration_years, 2)], w)
    return w


def best_market_rates(insurers, code: str = "level_term") -> np.ndarray:
    """Cheapest rate per R1,000 for [sex, age, term] over open insurers' live lines of one product (NaN if none)."""
    lists = [line.price_list for ins in insurers if ins.status == "active"
             for line in ins.products.values() if line.status == "live" and line.code == code]
    if not lists:
        return np.full_like(next(iter(next(iter(insurers)).products.values())).price_list, np.nan)
    with np.errstate(all="ignore"):
        return np.nanmin(np.stack(lists), axis=0)


def lapse_probabilities(pol: Policies, k: int, dt: float, spy: int, la: LapseAssumptions,
                        risk: np.ndarray, best: np.ndarray, retention: np.ndarray | None = None,
                        ret_cut: float = 0.0, ret_eta: float = 0.0, others: list | None = None,
                        funeral: np.ndarray | None = None) -> np.ndarray:
    """Chance each policy lapses in this step if it is still in force (0 for the rest).

    `retention` marks the policies of insurers that run a retention programme (indexed by policy): in policy years 1
    and 2 their lapse rate falls by ret_cut, and the healthy-leave-first effect eta falls by the share ret_eta."""
    p = np.zeros(len(pol))
    live = np.flatnonzero(pol.in_force)
    if not live.size:
        return p
    dur = (k - pol.entry_q[live].astype(int)) // spy
    w = base_rates(la, pol.channel[live], dur, funeral[live] if funeral is not None else None)
    sx, ai = pol.sex[live].astype(int), age_index(pol.entry_age[live])
    ti = term_index(pol.term_q[live], spy)
    paid = pol.premium[live].astype(float) / pol.sum_insured[live].astype(float) * 1000.0
    ref = best[sx, ai, ti]
    for mask, best_o in others or ():  # decreasing term and endowment policies are compared with the cheapest of their own product
        ref = np.where(mask[live], best_o[sx, ai, ti], ref)
    with np.errstate(invalid="ignore", divide="ignore"):
        gap = np.where(np.isnan(ref), 0.0, np.log(paid / ref))
    gap = np.clip(np.nan_to_num(gap), la.gap_min, la.gap_max)
    eta = np.full(live.size, la.health_eta)
    if retention is not None:
        kept = retention[live].astype(bool)
        w = np.where(kept & (dur < 2), w * (1.0 - ret_cut), w)
        eta = np.where(kept, eta * (1.0 - ret_eta), eta)
    w = np.minimum(w * np.exp(la.price_sensitivity * gap - eta * risk[pol.person[live]]), 0.95)
    p[live] = 1 - (1 - w) ** dt
    return p


def lapse_and_expire(pol: Policies, k: int, dt: float, spy: int, rng: np.random.Generator,
                     la: LapseAssumptions, risk: np.ndarray, best: np.ndarray, retention: np.ndarray | None = None,
                     ret_cut: float = 0.0, ret_eta: float = 0.0, others: list | None = None,
                     funeral: np.ndarray | None = None) -> tuple[int, int]:
    """End-of-step exits for policies still in force after this step's deaths. Returns (lapses, expiries).

    Expiry first (entry + term reached), then lapses. One draw per policy slot."""
    u = rng.random(len(pol))
    live = pol.in_force
    expiring = live & (pol.entry_q + pol.term_q == k + 1)
    p = lapse_probabilities(pol, k, dt, spy, la, risk, best, retention, ret_cut, ret_eta, others, funeral)
    lapsing = live & ~expiring & (u < p)
    for mask, reason in ((expiring, "expiry"), (lapsing, "lapse")):
        pol.exit_q[mask] = k + 1
        pol.exit_reason[mask] = EXIT_REASONS[reason]
    return int(lapsing.sum()), int(expiring.sum())


def lapse_survey(pol: Policies, k: int, spy: int, risk: np.ndarray, funeral: np.ndarray | None = None) -> dict:
    """What the industry saw in the last year (the steps k-spy+1 .. k, fewer early in the game).

    Per channel and policy-year group (1, 2, 3+): life-years of exposure, lapses and the observed annual
    rate w_hat (1 - (1 - lapses per policy-step)^steps per year, as the engine converts). `assumed_w` blends the channels into three rates ready to use as
    the assumed lapse by policy year in the profit test. `lapser_risk` is the mean hidden risk r of those who lapsed
    (negative = the healthy leave first), against `holder_risk` for everyone exposed.

    Funeral cover (`funeral` marks its policies) lapses far more, so it is kept out of those figures and reported on
    its own as `funeral`: life-years, lapses and annual rate by policy year."""
    first = max(0, k - spy + 1)
    start = pol.entry_q.astype(int)
    exit_q = np.where(pol.in_force, 10 ** 9, pol.exit_q.astype(int))
    expo = np.zeros((2, 3))
    laps = np.zeros((2, 3))
    risk_sum = np.zeros(2)
    risk_n = np.zeros(2)
    fun = np.zeros(len(pol), bool) if funeral is None else funeral
    fun_expo, fun_laps = np.zeros(3), np.zeros(3)
    for j in range(first, k + 1):
        live = (start <= j) & (exit_q > j)  # in force at the start of step j
        f_live = live & fun
        if f_live.any():
            np.add.at(fun_expo, np.minimum((j - start[f_live]) // spy, 2), 1.0)
            f_hit = f_live & (exit_q == j + 1) & (pol.exit_reason == EXIT_REASONS["lapse"])
            np.add.at(fun_laps, np.minimum((j - start[f_hit]) // spy, 2), 1.0)
            live = live & ~fun
        if not live.any():
            continue
        dur = np.minimum((j - start[live]) // spy, 2)
        ch = pol.channel[live].astype(int)
        np.add.at(expo, (ch, dur), 1.0)
        risk_sum[0] += risk[pol.person[live]].sum()
        risk_n[0] += live.sum()
        hit = live & (exit_q == j + 1) & (pol.exit_reason == EXIT_REASONS["lapse"])
        if hit.any():
            d2 = np.minimum((j - start[hit]) // spy, 2)
            np.add.at(laps, (pol.channel[hit].astype(int), d2), 1.0)
            risk_sum[1] += risk[pol.person[hit]].sum()
            risk_n[1] += hit.sum()
    # expo counts policy-steps, so lapses / expo is the step probability; annualise it like the engine does
    def annual(l, e):
        return 1 - (1 - np.divide(l, e, out=np.full(l.shape, np.nan), where=e > 0)) ** spy

    w_hat = annual(laps, expo)
    assumed = annual(laps.sum(axis=0), expo.sum(axis=0))
    fun_hat = annual(fun_laps, fun_expo)
    expo = expo / spy  # life-years
    return {
        "window_steps": k - first + 1,
        "channels": ("broker", "direct"), "years": ("1", "2", "3+"),
        "exposure": expo.tolist(), "lapses": laps.tolist(), "w_hat": w_hat.tolist(),
        "assumed_w": assumed.tolist(),
        "funeral": {"exposure": (fun_expo / spy).tolist(), "lapses": fun_laps.tolist(), "w_hat": fun_hat.tolist()},
        "holder_risk": float(risk_sum[0] / risk_n[0]) if risk_n[0] else float("nan"),
        "lapser_risk": float(risk_sum[1] / risk_n[1]) if risk_n[1] else float("nan"),
    }
