"""value.py: embedded value of an insurer, the "company value" headline (docs/ui-plan.md, stage 3).

Claude-written (13 Dec 2026), GUI overhaul thread. Placeholder for the market cap until the share price lands.

    EV = free assets + (1 - tax) x PVFP

PVFP, the present value of future profits on the business already in force, is the negative of the
gross premium reserve on a best-estimate basis, summed without the zero floor:
    PVFP = - sum over policies of V_gross(best-estimate tables, interest = what assets earn)
A book priced with a margin has a negative best-estimate reserve, so it adds value; a book priced below its
costs has a positive one, so it destroys value. Best-estimate mortality is the pricing table times the
credibility-weighted multiplier the insurer's own experience suggests (`suggested_m`, which is the pricing
multiplier until there is experience). Expense and commission assumptions are the insurer's own; lapses are not
allowed for, and there is no cost of capital yet. These simplifications are stated on screen.
"""
import numpy as np

from deathstrain.capital import TAX_RATE
from deathstrain.sim import basis_tables
from deathstrain.game_state import BasisChoice
from deathstrain.valuation import reserves


def embedded_value(state, name: str) -> dict:
    """{"ev", "free_assets", "pvfp_pretax", "pvfp", "multiplier"} for one insurer at the current step."""
    w, pol, ins = state.world, state.policies, state.insurers[name]
    if ins.status == "ruined":
        return {"ev": 0.0, "free_assets": float(ins.free_assets), "pvfp_pretax": 0.0, "pvfp": 0.0, "multiplier": ins.suggested_m}
    dt = state.config.dt
    pb = ins.pricing_basis
    be = BasisChoice(table=pb.table, multiplier=float(ins.suggested_m), interest=float(w.sim.asset_yield))
    tabs = basis_tables(w, be, dt)
    elapsed = state.step - pol.entry_q.astype(int)
    mine = pol.in_force & (pol.insurer == ins.id) & (elapsed < pol.term_q) & (elapsed >= 0)
    pvfp_pre = 0.0
    for pi, line in enumerate(ins.products.values()):
        sel = mine & (pol.product == pi)
        if not sel.any():
            continue
        a = line.assumptions
        V = reserves(tabs, "gross", False, sex=pol.sex[sel], entry_age=pol.entry_age[sel], term_steps=pol.term_q[sel],
                     elapsed=elapsed[sel], sum_insured=pol.sum_insured[sel].astype(float), premium=pol.premium[sel].astype(float),
                     claim_expense=a.claim_expense, renewal_expense=a.renewal_expense, commission_renewal=a.commission_renewal)
        pvfp_pre -= float(np.sum(V))
    pvfp = pvfp_pre * (1.0 - TAX_RATE)
    free = float(ins.free_assets)
    return {"ev": free + pvfp, "free_assets": free, "pvfp_pretax": pvfp_pre, "pvfp": pvfp, "multiplier": float(ins.suggested_m)}


def company_values(state) -> dict[str, float]:
    """Embedded value of every insurer, for the leaderboard (bots are valued the same way)."""
    return {n: embedded_value(state, n)["ev"] for n in state.insurers}
