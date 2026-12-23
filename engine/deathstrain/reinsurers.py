"""reinsurers.py: who reinsures you, what they quote, and what a treaty does to your capital.

Claude-assisted (13 Dec 2026): written in the "Build research and reinsurance stages" thread, stage 1 of
docs/research-projects.md section 6. Logged in docs/AUTHORSHIP.md.

Three things live here.

1. Quotes. Three fictional reinsurers each price a treaty from THEIR OWN estimate of your book: the book's
   expected deaths on your pricing basis, times their house view of mortality, times a credibility-weighted
   look at your own A/E (the same Z the game already uses), plus their margin. The player no longer types a rate
   or a commission. A proportional treaty is quoted as a commission on the ceded premium that leaves the
   reinsurer its margin; an excess of loss as a rate on your premium equal to the expected layer loss plus margin.

2. Capital. The SCR is worked out net of reinsurance, as SAM does (the SCR is homogeneous in the sum at risk):
   proportional treaties scale each policy's DSAR by the share kept; surplus keeps min(1, retention / S);
   per-risk excess of loss takes the layer off the claim; an aggregate excess of loss takes its layer off the
   year's stress claim. A counterparty default charge (loss given default x the reinsurers' default
   probability x the sum at risk ceded) is added, so a weak reinsurer's cheap quote has a capital cost.

3. The retention limit. Cover above a limit on any one life must be reinsured, so a big applicant is only
   accepted when a treaty brings the amount you keep back under the limit.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass

import numpy as np

from deathstrain.capital import SCR_Z, scr_proxy
from deathstrain.game_state import PROPORTIONAL_KINDS, SAVINGS, Treaty
from deathstrain.state import assumption


@dataclass(frozen=True)
class ReinsAssumptions:
    expense_load: float = assumption(0.03, "A-REINS-EXPENSE", "Reinsurer's expense load, as a share of the ceded premium")
    default_lr: float = assumption(0.60, "A-REINS-LR", "Claims ratio a reinsurer assumes for a book it has no policies of yet (before its house view)")
    prior: float = assumption(1.0, "A-REINS-PRIOR", "Reinsurer's starting view of how your pricing basis compares with true mortality (1 = it trusts your basis until your own A/E is credible)")
    comm_cap: float = assumption(0.65, "A-REINS-COMMCAP", "Highest reinsurance commission a reinsurer will pay on ceded premium")
    xol_min_rate: float = assumption(0.005, "A-REINS-XOLMIN", "Smallest excess-of-loss rate a reinsurer quotes (share of your premium)")
    event_rate: float = assumption(0.002, "A-REINS-EVENT", "Rate for per-event cover, which pays nothing in the game yet")
    lgd: float = assumption(0.5, "A-REINS-LGD", "Counterparty default: loss given default on the sum at risk ceded")
    retention_floor: float = assumption(3_000_000.0, "A-REINS-RETFLOOR", "Most cover you may keep on one life without more capital (rand): the lowest the retention limit goes")
    retention_share: float = assumption(0.03, "A-REINS-RETSHARE", "Retention limit as a share of your own funds (assets less reserves); the limit is the larger of this and the floor")
    scr_level: float = assumption(0.15, "A-SCR-LEVEL", "SCR mortality level stress: a lasting rise in death rates (the standard formula's 15%)")
    scr_level_years: float = assumption(5.0, "A-SCR-LEVELYEARS", "Years of expected claims the level stress is charged on")
    scr_cat: float = assumption(0.0015, "A-SCR-CAT", "SCR pandemic stress: extra deaths as a share of the sum at risk (1.5 per 1,000, the European figure; South African standard not checked)")
    fin_advance: float = assumption(0.80, "A-REINS-FINADV", "Financing quota share: first-year allowance as a share of the ceded first-year premium")
    fin_spread: float = assumption(0.04, "A-REINS-FINSPREAD", "Financing quota share: interest charged on the unrecouped allowance, over prime")
    fin_term: int = assumption(20, "A-REINS-FINTERM", "Financing quota share: term in steps (five years); the balance left at the end is repaid in cash")
    term: int = assumption(8, "A-REINS-TERM", "Term in steps (two years) of the other treaties a reinsurer quotes")
    usual_sums: tuple = assumption((250e3, 500e3, 1e6, 2e6, 5e6), "A-REINS-MIX", "Sums insured a reinsurer expects of an insurer that has no book yet")
    usual_weights: tuple = assumption((0.40, 0.35, 0.19, 0.05, 0.01), "A-REINS-MIXW", "Share of policies at each of those sums")
    # name, house view of mortality (1 = your basis), margin on expected claims, one-year default probability
    panel: tuple = assumption(
        (("Cape Mutual Re", 1.04, 0.10, 0.0003), ("Highveld Re", 1.00, 0.13, 0.0005), ("Karoo Re", 0.96, 0.08, 0.0025)),
        "A-REINS-PANEL", "The reinsurers: name, house view of mortality, margin on expected claims, one-year default probability. Karoo Re is cheap but the weakest credit")


RA = ReinsAssumptions()
PANEL = tuple(r[0] for r in RA.panel)
DESCRIPTIONS = {
    "Cape Mutual Re": "Large and prudent. Assumes mortality a little above your basis, charges a modest margin, very safe.",
    "Highveld Re": "Mid-sized. Takes your basis at face value, charges the fullest margin, safe.",
    "Karoo Re": "A newer challenger. Assumes lighter mortality and charges the least, but its credit is the weakest, so the counterparty charge on your capital is higher.",
}


def _row(name: str, ra: ReinsAssumptions = RA) -> tuple:
    for r in ra.panel:
        if r[0] == name:
            return r
    raise ValueError(f"unknown reinsurer {name!r}; choose from {PANEL} or 'best'")


# ---------------------------------------------------------------------------
# The book a reinsurer looks at
# ---------------------------------------------------------------------------


@dataclass
class Book:
    """The insurer's policies in force: sum insured, annual premium, annual probability of death on its pricing
    basis (for this reinsurance year), and product index. product_codes maps index to code."""

    S: np.ndarray
    premium: np.ndarray
    q_year: np.ndarray
    product: np.ndarray
    product_codes: tuple[str, ...]
    first_year_share: float = 0.0  # share of the in-force premium written in the last year (financing)

    @property
    def empty(self) -> bool:
        return self.S.size == 0 or float(self.premium.sum()) <= 0


def _cover(tr: Treaty, product: np.ndarray, codes: tuple[str, ...]) -> np.ndarray:
    if not tr.products:
        return ~np.isin(product, [codes.index(c) for c in SAVINGS if c in codes])
    return np.isin(product, [codes.index(c) for c in tr.products if c in codes])


def view_of(reinsurer: str, ins, ra: ReinsAssumptions = RA) -> float:
    """The reinsurer's mortality estimate for this insurer's book, as a multiple of the insurer's pricing basis:
    house view x (Z x own A/E + (1 - Z) x prior)."""
    _, house, _, _ = _row(reinsurer, ra)
    ae = ins.exp_cum.ae_amount()
    z = ins.credibility if np.isfinite(ae) else 0.0
    return house * (z * (ae if np.isfinite(ae) else ra.prior) + (1.0 - z) * ra.prior)


def _norm_layer(mu: float, sigma: float, ret: float, lim: float) -> float:
    """Expected loss to the layer lim xs ret when the total is normal(mu, sigma)."""
    def stop(a: float) -> float:
        if sigma <= 0:
            return max(mu - a, 0.0)
        d = (mu - a) / sigma
        return (mu - a) * 0.5 * (1.0 + math.erf(d / math.sqrt(2.0))) + sigma * math.exp(-0.5 * d * d) / math.sqrt(2.0 * math.pi)
    return stop(ret) - stop(ret + lim)


def proportional_fraction(tr: Treaty, S: np.ndarray) -> np.ndarray:
    if tr.kind == "surplus":
        return np.clip((S - tr.retention) / np.maximum(S, 1.0), 0.0, 1.0)
    return np.full(S.size, tr.share)


def _new_book_rate(proto: Treaty, f: float, margin: float, ra: ReinsAssumptions) -> float:
    """An excess-of-loss rate before there is a book: the assumed claims ratio times the share of the usual mix of
    sums insured that falls in the layer (the retention and limit are per life, or per year for an aggregate cover)."""
    sums, weights = np.asarray(ra.usual_sums), np.asarray(ra.usual_weights)
    share = float((weights * np.minimum(np.maximum(sums - proto.retention, 0.0), proto.limit)).sum() / (weights * sums).sum())
    return ra.default_lr * share * f * (1.0 + margin)


def quote(proto: Treaty, reinsurer: str, book: Book, ins, prime: float, spy: int, ra: ReinsAssumptions = RA) -> Treaty:
    """The treaty as `reinsurer` would write it for `book`: rate or commission (and financing terms) filled in."""
    _, _, margin, _ = _row(reinsurer, ra)
    f = view_of(reinsurer, ins, ra)
    cov = _cover(proto, book.product, book.product_codes)
    S, prem, q = book.S[cov], book.premium[cov], book.q_year[cov]
    out = dataclasses.replace(proto, reinsurer=reinsurer, term_steps=proto.term_steps)
    if proto.kind in PROPORTIONAL_KINDS:
        frac = proportional_fraction(proto, S)
        ceded = float((frac * prem).sum())
        lr = float((frac * q * S).sum()) * f / ceded if ceded > 0 else ra.default_lr * f
        comm = min(max(1.0 - lr * (1.0 + margin) - ra.expense_load, 0.0), ra.comm_cap)
        out = dataclasses.replace(out, commission=comm, rate=0.0)
        if proto.kind == "financing_quota_share":
            out = dataclasses.replace(out, financing=ra.fin_advance, interest=prime + ra.fin_spread, term_steps=max(proto.term_steps, ra.fin_term))
        return out
    subject = float(prem.sum())
    if proto.kind == "xol_per_event":
        rate = ra.event_rate
    elif proto.kind == "xol_per_risk":
        layer = np.minimum(np.maximum(S - proto.retention, 0.0), proto.limit)
        rate = float((q * layer).sum()) * f * (1.0 + margin) / subject if subject > 0 else _new_book_rate(proto, f, margin, ra)
    else:  # aggregate_xol: the year's claims are about normal
        mu = float((q * S).sum()) * f
        sigma = math.sqrt(float((q * (1.0 - q) * S * S).sum())) * f
        rate = _norm_layer(mu, sigma, proto.retention, proto.limit) * (1.0 + margin) / subject if subject > 0 else _new_book_rate(proto, f, margin, ra)
    return dataclasses.replace(out, rate=min(max(rate, ra.xol_min_rate), 4.99), commission=0.0)


def quotes(proto: Treaty, book: Book, ins, prime: float, spy: int, ra: ReinsAssumptions = RA) -> list[Treaty]:
    return [quote(proto, name, book, ins, prime, spy, ra) for name in (r[0] for r in ra.panel)]


def best_quote(proto: Treaty, book: Book, ins, prime: float, spy: int, ra: ReinsAssumptions = RA) -> Treaty:
    """The cheapest quote: the highest commission for a proportional treaty, the lowest rate for an excess of loss."""
    qs = quotes(proto, book, ins, prime, spy, ra)
    return max(qs, key=lambda t: t.commission) if proto.kind in PROPORTIONAL_KINDS else min(qs, key=lambda t: t.rate)


def settle(proto: Treaty, book: Book, ins, prime: float, spy: int, step: int, ra: ReinsAssumptions = RA) -> Treaty:
    """The treaty the engine writes when `proto` names a reinsurer ("best" picks the cheapest)."""
    t = best_quote(proto, book, ins, prime, spy, ra) if proto.reinsurer == "best" else quote(proto, proto.reinsurer, book, ins, prime, spy, ra)
    return dataclasses.replace(t, start_step=max(proto.start_step, step))


# ---------------------------------------------------------------------------
# Capital net of reinsurance
# ---------------------------------------------------------------------------


def _active(treaties: list[Treaty], step: int) -> list[Treaty]:
    return [t for t in treaties if t.active_at(step)]


def kept_fraction(treaties: list[Treaty], step: int, S: np.ndarray, product: np.ndarray, codes: tuple[str, ...]) -> np.ndarray:
    """The share of each policy the insurer keeps after the proportional treaties."""
    p = np.ones(S.size)
    for tr in _active(treaties, step):
        if tr.kind in PROPORTIONAL_KINDS:
            c = _cover(tr, product, codes)
            p = np.where(c, p * (1.0 - proportional_fraction(tr, S)), p)
    return p


def retained_amount(treaties: list[Treaty], step: int, S: np.ndarray, product: np.ndarray, codes: tuple[str, ...]) -> np.ndarray:
    """What the insurer keeps of a claim on each policy: after the proportional treaties, less the per-risk layers."""
    kept = kept_fraction(treaties, step, S, product, codes) * S
    layer = np.zeros(S.size)
    for tr in _active(treaties, step):
        if tr.kind == "xol_per_risk":
            layer += np.where(_cover(tr, product, codes), np.minimum(np.maximum(kept - tr.retention, 0.0), tr.limit), 0.0)
    return np.maximum(kept - layer, 0.0)


def retention_limit(ins, ra: ReinsAssumptions = RA, index: float = 1.0) -> float:
    """The most cover the insurer may keep on one life (rand). The floor rises with the price level `index`."""
    return max(ra.retention_floor * index, ra.retention_share * max(ins.assets - ins.reserves, 0.0))


def life_scr(q_next: np.ndarray, dsar: np.ndarray, spy: int, ra: ReinsAssumptions = RA, weight: np.ndarray | None = None) -> float:
    """The life part of the SCR: one year's bad luck in the number of deaths, a lasting rise in death rates and a
    pandemic, added in quadrature. q_next and dsar are per policy for one step."""
    vol = math.sqrt(spy) * scr_proxy(q_next, dsar, weight)
    w = 1.0 if weight is None else weight
    level = ra.scr_level * ra.scr_level_years * spy * float((w * q_next * dsar).sum())
    cat = ra.scr_cat * float((w * dsar).sum())
    return math.sqrt(vol ** 2 + level ** 2 + cat ** 2)


def net_scr(treaties: list[Treaty], step: int, q_next: np.ndarray, S: np.ndarray, dsar: np.ndarray, product: np.ndarray,
            codes: tuple[str, ...], spy: int, ra: ReinsAssumptions = RA, weight: np.ndarray | None = None) -> dict:
    """The SCR net of reinsurance. Returns gross, net (before the counterparty charge), counterparty, scr (net + counterparty)."""
    w = 1.0 if weight is None else weight
    gross = life_scr(q_next, dsar, spy, ra, weight)
    act = _active(treaties, step)
    if not act or S.size == 0:
        return {"gross": gross, "net": gross, "counterparty": 0.0, "scr": gross}
    kept = kept_fraction(treaties, step, S, product, codes)
    claim = kept * S
    xol = np.zeros(S.size)
    for tr in act:
        if tr.kind == "xol_per_risk":
            xol += np.where(_cover(tr, product, codes), np.minimum(np.maximum(claim - tr.retention, 0.0), tr.limit), 0.0)
    net_dsar = np.maximum(kept * dsar - xol, 0.0)
    net = life_scr(q_next, net_dsar, spy, ra, weight)
    ceded = float((w * (dsar - net_dsar)).sum())
    for tr in act:  # a stop-loss takes its layer off the stress claim of the year (spread over the steps by sqrt(spy))
        if tr.kind == "aggregate_xol":
            cov = _cover(tr, product, codes)
            mu = spy * float((w * q_next * claim)[cov].sum())
            sd = math.sqrt(spy) * math.sqrt(float((w * q_next * (1.0 - q_next) * claim * claim)[cov].sum()))
            layer = lambda x: min(max(x - tr.retention, 0.0), tr.limit)  # noqa: E731
            credit = layer(mu + SCR_Z * sd) - layer(mu)
            credit = min(credit, net)
            net -= credit
            ceded += credit
    pds = [_row(t.reinsurer, ra)[3] for t in act if t.reinsurer in PANEL]
    pd = sum(pds) / len(pds) if pds else 0.0005
    cp = ra.lgd * pd * ceded
    return {"gross": gross, "net": net, "counterparty": cp, "scr": net + cp}
