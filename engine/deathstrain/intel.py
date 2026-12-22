"""Market research reports (research stage 5): the broker survey (R4), competitor intelligence (R1) and the price-sensitivity study (R6).

Each is a findings card: what was found, what it means for a decision, and where it is surveyed rather than known exactly the card
shows the range. The broker survey and the price-sensitivity study estimate the engine's own choice model (broker reach rises with
commission relative to the market; sales fall with price) with noise that shrinks with the evidence behind it.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from deathstrain.findings import finding
from deathstrain.game_state import AGE_BANDS
from deathstrain.operations import broker_open
from deathstrain.policies import CHANNELS
from deathstrain.state import assumption


@dataclass(frozen=True)
class IntelAssumptions:
    n_brokers: float = assumption(40.0, "A-INTEL-BROKERS", "Brokers a broker survey reaches")
    broker_noise: float = assumption(1.5, "A-INTEL-BNOISE", "Spread (on the log scale) of one broker's stated response to commission: the survey's estimate has this over the square root of the brokers asked")
    price_noise: float = assumption(3.0, "A-INTEL-PNOISE", "Spread (log scale) of one of your own sales as evidence of price sensitivity: the estimate has this over the square root of your sales in the age band")


IA = IntelAssumptions()
BAND_NAMES = tuple(f"{lo}-{hi - 1}" for lo, hi in AGE_BANDS)


def _band(age: np.ndarray) -> np.ndarray:
    return np.searchsorted([hi for _, hi in AGE_BANDS], age, side="right").clip(0, len(AGE_BANDS) - 1)


def _last_year(state):
    """The policies written in the last year (up to and including the step just played)."""
    pol, k, spy = state.policies, state.step, state.config.steps_per_year
    return np.flatnonzero((pol.entry_q >= k - spy) & (pol.entry_q < k))


def _commission(ins) -> float:
    line = next(iter(ins.products.values()), None)
    return float(line.assumptions.commission_initial) if line is not None else 0.0


def _noisy(rng, true: float, s: float) -> tuple[float, float, float]:
    """An estimate with log-normal noise of spread s, and its 95% range."""
    est = true * math.exp(rng.normal(0.0, s) - 0.5 * s * s)
    return est, est * math.exp(-1.96 * s), est * math.exp(1.96 * s)


def broker_survey(state, ins, k: int) -> dict:
    """R4: how brokers rank insurers, and the estimated sales gain from a higher commission (surveyed, so noisy)."""
    ma = state.world.market
    rows_ix = _last_year(state)
    pol = state.policies
    broker = pol.channel[rows_ix] == CHANNELS["broker"]
    live = [i for i in state.insurers.values() if i.status == "active" and i.products]
    open_ = [i for i in live if broker_open(i, k)]
    ref = float(np.mean([_commission(i) for i in open_])) if open_ else 0.0
    rows, mine, sold = [], 0.0, {}
    for i in sorted(open_, key=lambda x: -_commission(x)):
        n = int(((pol.insurer[rows_ix] == i.id) & broker).sum())
        sold[i.id] = n
        rows.append([i.name if i.id != ins.id else f"{i.name} (you)", f"{_commission(i):.0%}", f"{n:,}"])
    if not open_:
        return {"finding": finding("broker_survey", "Broker survey", k, ["Insurer", "First-year commission", "Broker policies last year"], [], "No insurer has a broker agreement yet, so there is nothing to survey.", None), "empty": True}
    rng = np.random.default_rng([state.seed, k, ins.id, 101])
    s = IA.broker_noise / math.sqrt(IA.n_brokers)
    beta, blo, bhi = _noisy(rng, ma.beta_commission, s)
    my_c, my_n = _commission(ins), sold.get(ins.id, 0)
    gain = lambda b: (1.1 ** b - 1.0)  # reach (and so broker sales, to a first approximation) after +10% commission
    prem = float(pol.premium[rows_ix][(pol.insurer[rows_ix] == ins.id) & broker].astype(float).sum())
    cost = 0.1 * my_c * prem
    extra = my_n * gain(beta)
    cols = ["Insurer", "First-year commission", "Broker policies last year"]
    pos = f"Brokers send business to whoever pays more: asked, they say +10% commission relative to the market wins about {gain(beta):.0%} more of their clients (range {gain(blo):.0%} to {gain(bhi):.0%})."
    means = (f"{pos} The market pays {ref:.0%} on average; you pay {my_c:.0%}. "
             + (f"For you, a rise of 10% (to {my_c * 1.1:.1%}) would cost about R{cost:,.0f} a year more on the broker business you wrote last year, and would bring in about {extra:.0f} more broker policies (more if it also ends the gap to the best payer). "
                f"Weigh that against what each new policy earns in your profit test." if my_n else
                "You wrote no broker business last year, so there is no cost to set against it yet; the effect still applies to anything you write.")
             + " Commission is also in your price (it is an assumption in the pricing), so raising it raises your premiums unless you take it out of margin.")
    use = ({"label": f"Match the market commission ({ref:.0%})", "decision": "pricing", "prefill": {"commission_initial": round(ref, 3)}}
           if my_c < ref - 0.005 else None)
    return {"finding": finding("broker_survey", "Broker survey", k, cols, rows, means, use,
                               [f"A survey of about {IA.n_brokers:.0f} brokers: what they say is itself noisy, so the effect is a range, and the range is wide at this sample size.",
                                "Brokers rank on commission, price and how easy underwriting is: only commission is surveyed here. The law caps first-year commission at 3.25% a year of policy term and never above 85%; anything offered above that is not paid."],
                               ), "beta": beta, "range": (blo, bhi), "market_commission": ref}


def competitor_intel(state, ins, k: int) -> dict:
    """R1: where each rival sells, their underwriting menu, commission and factor loadings; the thinnest age band (a gap in the market)."""
    pol = state.policies
    rows_ix = _last_year(state)
    rivals = [i for i in state.insurers.values() if i.id != ins.id and i.status == "active"]
    band = _band(pol.entry_age[rows_ix].astype(float))
    cols = ["Rival", "Sold last year", "Broker share", *BAND_NAMES, "Underwriting menu", "Commission", "Factor loadings"]
    rows, band_total = [], np.zeros(len(AGE_BANDS))
    for i in sorted(rivals, key=lambda x: x.name):
        mask = pol.insurer[rows_ix] == i.id
        n = int(mask.sum())
        by = np.bincount(band[mask], minlength=len(AGE_BANDS))
        band_total += by
        br = float((pol.channel[rows_ix][mask] == CHANNELS["broker"]).mean()) if n else 0.0
        menu = ", ".join(f"{lv} {adj:+.0%}" for lv, adj in i.operations.uw_menu.items())
        fp = i.factor_pricing
        loads = "; ".join(f"{f}: " + ", ".join(f"{lv}×{x:.2f}" for lv, x in t.items() if abs(x - 1) > 0.04) for f, t in fp["loadings"].items() if any(abs(x - 1) > 0.04 for x in t.values())) if fp else "none"
        rows.append([i.name, f"{n:,}", f"{br:.0%}", *[f"{int(x):,}" for x in by], menu or "n/a", f"{_commission(i):.0%}", loads or "none"])
    if not rivals:
        return {"finding": finding("competitor_intel", "Competitor intelligence", k, cols, [], "There are no rivals to study.", None), "empty": True}
    age = state.people.age(state.t)
    adults = state.people.alive & (age >= 18) & (age < 66)
    uninsured = pol.count_by_person(len(state.people)) == 0
    pool = np.bincount(_band(age[adults & uninsured]), minlength=len(AGE_BANDS)).astype(float)
    per_k = np.divide(band_total, pool, out=np.zeros(len(pool)), where=pool > 0) * 1000.0
    gap = int(np.argmin(per_k))
    busiest = int(np.argmax(band_total))
    means = (f"Rivals sold {int(band_total.sum()):,} policies last year; most in the {BAND_NAMES[busiest]} band. Counting uninsured adults in each band, the thinnest served band is {BAND_NAMES[gap]} "
             f"({per_k[gap]:.1f} rival policies per 1,000 uninsured adults against {per_k.max():.1f} in the most served). That band is where a rival-free niche is most likely, but check that its customers can afford cover "
             f"(see the Market page). Their underwriting menus show how much they trade price for easy underwriting, and any factor loadings show who has built a Cox model: a rival that loads smokers will send them to you, so watch your own A/E.")
    return {"finding": finding("competitor_intel", "Competitor intelligence", k, cols, rows, means, None,
                               ["Sales are counted from policies written in the last year. Only the standard rate is public; underwriting menus, commissions and factor loadings are what this report adds.",
                                "A rival's declined or rated applicants are not shown: they never became policies."]), "gap_band": gap, "per_thousand": per_k.tolist()}


def price_sensitivity(state, ins, k: int) -> dict:
    """R6: how your sales respond to price in each age band (elasticity), from your own sales and the market's choice model."""
    ma = state.world.market
    pol = state.policies
    rows_ix = _last_year(state)
    band = _band(pol.entry_age[rows_ix].astype(float))
    insurer = pol.insurer[rows_ix]
    rng = np.random.default_rng([state.seed, k, ins.id, 102])
    cols = ["Age band", "Your sales", "Your share of sales", "Price elasticity", "95% range"]
    rows, est = [], []
    for b, name in enumerate(BAND_NAMES):
        n_all = int((band == b).sum())
        n_me = int(((band == b) & (insurer == ins.id)).sum())
        if n_me < 3:
            rows.append([name, f"{n_me}", "–", "too few sales", ""])
            est.append(None)
            continue
        share = n_me / max(n_all, 1)
        true = -ma.beta_price * (1.0 - share)  # d ln(your sales) / d ln(your price) in the engine's choice model
        e, lo, hi = _noisy(rng, abs(true), IA.price_noise / math.sqrt(n_me))
        est.append(-e)
        rows.append([name, f"{n_me:,}", f"{share:.0%}", f"{-e:.2f}", f"{-hi:.2f} to {-lo:.2f}"])
    got = [(BAND_NAMES[b], e) for b, e in enumerate(est) if e is not None]
    if not got:
        means = "You have too few sales in any age band to measure how they respond to price. Keep selling, then run the study again."
        return {"finding": finding("price_sensitivity", "Price-sensitivity study", k, cols, rows, means, None), "elasticity": est}
    name, e = max(got, key=lambda x: x[1])
    name2, e2 = min(got, key=lambda x: x[1])
    means = (f"An elasticity of {e2:.2f} means a 10% price rise loses about {abs(e2) * 10:.0f}% of that band's sales (and a cut wins the same). In the {name2} band you are most sensitive ({e2:.2f}); in {name} you are least ({e:.2f}). "
             f"Where the elasticity is below -1 a price rise loses more in volume than it gains per policy, so cut or hold; where it is nearer 0 you can charge more for each policy sold. "
             f"The ranges are wide where you sell little: they narrow as your sales in the band grow.")
    return {"finding": finding("price_sensitivity", "Price-sensitivity study", k, cols, rows, means, None,
                               ["Elasticity is measured against the whole market's choice behaviour: shoppers compare your price with every rival's, so it is higher (more negative) where you share the band with many rivals.",
                                "This is the effect on sales volume only. Whether a cut pays also depends on what each new policy earns (the profit test)."]), "elasticity": est}
