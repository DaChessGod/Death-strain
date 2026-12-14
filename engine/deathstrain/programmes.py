"""Operations projects and the reinsurance market survey (research stage 8): automated underwriting (P9), claims management (P14), a digital
direct platform (P15), a brand campaign (P12), experience-rated treaty renegotiation (P10) and the reinsurance market survey (R7).

The three programmes (P9, P14, P15) cost a one-off build when you start them, take an actuary-quarter, and then carry a running cost every year
for as long as you keep them. The campaign is a one-off. Claude-assisted (14 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass

import numpy as np

from deathstrain.findings import finding
from deathstrain.state import assumption


@dataclass(frozen=True)
class ProgAssumptions:
    uw_build: float = assumption(2_000_000.0, "A-PROG-UWBUILD", "Automated underwriting: one-off build (rand)")
    uw_run: float = assumption(300_000.0, "A-PROG-UWRUN", "Automated underwriting: running cost, rand a year (rules engine licences and upkeep)")
    uw_cut: float = assumption(0.30, "A-PROG-UWCUT", "Automated underwriting: cut in underwriter time on full-underwriting applications (simplified applications need none)")
    claims_build: float = assumption(500_000.0, "A-PROG-CLMBUILD", "Claims management: one-off set-up (rand)")
    claims_run: float = assumption(600_000.0, "A-PROG-CLMRUN", "Claims management: running cost, rand a year (investigators)")
    claims_recover: float = assumption(0.03, "A-PROG-CLMREC", "Claims management: share of early-duration claims recovered (non-disclosure)")
    claims_years: float = assumption(2.0, "A-PROG-CLMYRS", "Claims management: only claims in the first this-many policy years are investigated")
    claims_rep: float = assumption(0.05, "A-PROG-CLMREP", "Claims management: yearly fading of brand awareness while it runs (repudiations upset brokers)")
    digital_build: float = assumption(3_000_000.0, "A-PROG-DIGBUILD", "Digital direct platform: one-off build (rand)")
    digital_run: float = assumption(500_000.0, "A-PROG-DIGRUN", "Digital direct platform: running cost, rand a year (hosting, support)")
    digital_reach: float = assumption(0.25, "A-PROG-DIGREACH", "Digital direct platform: rise in direct reach among people under the age below")
    digital_age: float = assumption(40.0, "A-PROG-DIGAGE", "Digital direct platform: reach rises for people younger than this")
    campaign_min: float = assumption(1_000_000.0, "A-PROG-CAMPMIN", "Brand campaign: smallest spend (rand)")
    campaign_max: float = assumption(5_000_000.0, "A-PROG-CAMPMAX", "Brand campaign: largest spend (rand)")
    campaign_b0: float = assumption(6_000_000.0, "A-PROG-CAMPB0", "Brand campaign: the spend that closes 63% of the gap between awareness and 100% (rand)")


PA = ProgAssumptions()
# name -> (label, build cost, running cost a year); the player starts them as projects
PROGRAMMES = {
    "automated_uw": ("Automated underwriting", PA.uw_build, PA.uw_run),
    "claims_management": ("Claims management", PA.claims_build, PA.claims_run),
    "digital_platform": ("Digital direct platform", PA.digital_build, PA.digital_run),
}


def live(ins, name: str) -> bool:
    return name in ins.operations.programmes


def running_cost(ins, dt: float, idx: float) -> float:
    """The step's running cost of every live programme (indexed to inflation like other costs)."""
    return sum(PROGRAMMES[n][2] for n in ins.operations.programmes) * dt * idx


def uw_units(units: np.ndarray, level_of: np.ndarray, ins) -> np.ndarray:
    """Underwriter time per application once automated underwriting is live."""
    if not live(ins, "automated_uw"):
        return units
    return np.where(level_of == "simplified", 0.0, units * (1.0 - PA.uw_cut))


def brand_jump(awareness: float, spend: float) -> float:
    """Awareness after a campaign: closes a share 1 - exp(-spend / b0) of the gap to 1 (then it fades like any awareness)."""
    return float(awareness + (1.0 - awareness) * (1.0 - math.exp(-spend / PA.campaign_b0)))


def _fmt(x: float) -> str:
    return f"R{x / 1e6:,.1f}m" if abs(x) >= 1e6 else f"R{x / 1e3:,.0f}k"


# default treaties the survey prices: (kind, label, prototype fields)
def _protos(RA):
    from deathstrain.game_state import Treaty
    return [("quota_share", "Quota share 30%", Treaty("quota_share", share=0.3, term_steps=RA.term)),
            ("surplus", "Surplus, keep R1m", Treaty("surplus", retention=1_000_000.0, term_steps=RA.term)),
            ("xol_per_risk", "Excess of loss, R4m over R2m", Treaty("xol_per_risk", retention=2_000_000.0, limit=4_000_000.0, term_steps=RA.term)),
            ("aggregate_xol", "Stop loss, R10m over R5m", Treaty("aggregate_xol", retention=5_000_000.0, limit=10_000_000.0, term_steps=RA.term))]


def reinsurance_survey(state, ins, k: int, quote_book, prime: float) -> dict:
    """R7: each reinsurer's quote for the main treaty types, beside the fair price on your own best estimate of your claims."""
    from deathstrain import reinsurers as R
    from deathstrain.game_state import PROPORTIONAL_KINDS
    RA, spy = R.RA, state.config.steps_per_year
    book = quote_book(state, ins, k)
    fair_ra = dataclasses.replace(RA, panel=(("Fair", 1.0, 0.0, 0.0),))
    rows, best = [], []
    names = [r[0] for r in RA.panel]
    for kind, label, proto in _protos(RA):
        if book.S.size == 0:
            rows.append([label] + ["no book yet"] * (len(names) + 1))
            continue
        fair = R.quote(proto, "Fair", book, ins, prime, spy, fair_ra)
        qs = {n: R.quote(proto, n, book, ins, prime, spy, RA) for n in names}
        prop = kind in PROPORTIONAL_KINDS
        show = (lambda t: f"{t.commission:.1%} commission") if prop else (lambda t: f"{t.rate:.2%} of premium")
        rows.append([label, *[show(qs[n]) for n in names], show(fair)])
        pick = max(qs.items(), key=lambda x: x[1].commission) if prop else min(qs.items(), key=lambda x: x[1].rate)
        gap = (fair.commission - pick[1].commission) if prop else (pick[1].rate - fair.rate)
        best.append((label, pick[0], gap))
    means = ("; ".join(f"{lab}: best from {n}, {max(g, 0):.1%} of premium over the fair price" for lab, n, g in best)
             + ". Fair is what the cover would cost at your own view of your claims with no margin: the gap is what you pay for the reinsurer's margin and caution. Karoo Re is cheapest but the weakest credit."
             if best else "You have no book yet, so there is nothing to quote.")
    return {"finding": finding("reinsurance_survey", "Reinsurance market survey", k, ["Treaty", *names, "Fair price"], rows, means, None,
                               ["Quotes use your book today, the same method as the live quotes on the Reinsurance tab, so they move when your book does.",
                                "Fair = the reinsurer's formula with a view equal to your own experience-blended estimate and no margin."])}


def renegotiate(state, ins, k: int, quote_book, prime: float) -> dict:
    """P10: reprice each running reinsurer treaty from today's credible experience (a quote from the same reinsurer on today's book)."""
    from deathstrain import reinsurers as R
    from deathstrain.game_state import PROPORTIONAL_KINDS
    spy = state.config.steps_per_year
    book = quote_book(state, ins, k)
    rows, new = [], []
    changed = False
    for t in ins.treaties:
        if not t.reinsurer or not t.active_at(k) or book.S.size == 0:
            new.append(t)
            continue
        q = R.quote(dataclasses.replace(t, rate=0.0, commission=0.0), t.reinsurer, book, ins, prime, spy)
        prop = t.kind in PROPORTIONAL_KINDS
        nt = dataclasses.replace(t, commission=q.commission) if prop else dataclasses.replace(t, rate=q.rate)
        if t.kind == "financing_quota_share":
            nt = t
        old, now = (t.commission, nt.commission) if prop else (t.rate, nt.rate)
        rows.append([f"{t.kind.replace('_', ' ')} ({t.reinsurer})", f"{old:.2%}", f"{now:.2%}", "better for you" if (now > old if prop else now < old) else ("worse for you" if now != old else "unchanged")])
        changed = changed or now != old
        new.append(nt)
    ins.treaties = new
    ae = ins.exp_cum.ae_amount()
    means = (f"Your deaths are running at {ae:.2f} times your pricing basis (credibility {ins.credibility:.0%}). " if np.isfinite(ae) else "") + \
            ("The reinsurers re-quoted your running treaties from that experience: where your underwriting is better than they assumed the price falls, where it is worse it rises. The new terms apply from this quarter."
             if rows else "You have no running treaty with a reinsurer to renegotiate.")
    return {"finding": finding("treaty_renegotiation", "Treaty renegotiation", k, ["Treaty", "Old terms", "New terms", "For you"], rows, means, None,
                               ["Terms are the commission (proportional treaties) or the rate (excess of loss) on today's book and experience, the same formula as a new quote. It can go either way."],
                               stale_after=4), "changed": changed}
