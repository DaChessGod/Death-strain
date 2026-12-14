"""reinsurance.py: what each treaty costs and pays in one step.

Claude-assisted (13 Dec 2026): written in the "Merge batch and build the game loop" thread to the
treaty kinds in game_state.py. Logged in docs/AUTHORSHIP.md.

Timing: ceded premium is paid at the start of the step with the other premiums; recoveries come at
the end of the step with the claims. All treaties work on one insurer's policies in force at the
start of the step. Rules:
  quota_share          cede `share` of the premium and of every claim
  surplus              cede (S - retention) / S of each policy (0 below the line), premium and claim
  xol_per_risk         recover min(max(S - retention, 0), limit) on each claim; premium
                       `rate` x subject premium
  xol_per_event        costs `rate` x subject premium but pays nothing yet: no event is ever
                       generated before mortality shocks arrive (v1.1; Devon, 13 Dec 2026)
  aggregate_xol        recover the part of the year's gross claims above `retention`, up to `limit`
                       (one year-to-date total per treaty, reset each year)
  aggregate_quota_share  a quota share whose recoveries stop at `limit` in a year
  financing_quota_share  a quota share that also pays `financing` x the ceded first-year premium up front (the
                       allowance); the allowance plus interest sits in an account that the reinsurer recoups from
                       the ceded profit, step by step, and whatever is left when the treaty ends is repaid in cash
Proportional kinds pay `commission` back on the ceded premium. Subject premium is the premium of
the covered products in the step.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from deathstrain.game_state import SAVINGS, Treaty


@dataclass
class ReinsuranceResult:
    premium: float = 0.0
    commission: float = 0.0
    recoveries: float = 0.0
    by_treaty: list[tuple[int, float, float, float]] = field(default_factory=list)  # index, prem, comm, recov


def _layer(x: float, retention: float, limit: float) -> float:
    return min(max(x - retention, 0.0), limit)


def apply_treaties(
    treaties: list[Treaty], ytd: dict[int, float], step: int, *, sum_insured: np.ndarray,
    step_premium: np.ndarray, product: np.ndarray, died: np.ndarray, product_codes: tuple[str, ...],
    first_year: np.ndarray | None = None, acct: dict[int, float] | None = None, dt: float = 0.25,
) -> ReinsuranceResult:
    """Cost and recoveries of every treaty active at this step. ytd (year-to-date totals per
    treaty index) is updated in place; the caller resets it at the start of each year. first_year marks the
    policies in their first year and acct holds each financing treaty's unrecouped allowance (both for
    financing_quota_share only)."""
    out = ReinsuranceResult()
    for idx, tr in enumerate(treaties):
        if not tr.active_at(step):
            continue
        cover = (~np.isin(product, [product_codes.index(c) for c in SAVINGS if c in product_codes]) if not tr.products
                 else np.isin(product, [product_codes.index(c) for c in tr.products if c in product_codes]))
        S, prem, dead = sum_insured[cover], step_premium[cover], died[cover]
        claims = S[dead]
        subject = float(prem.sum())
        if tr.kind in ("quota_share", "surplus", "financing_quota_share"):
            frac = (np.clip((S - tr.retention) / np.maximum(S, 1.0), 0.0, 1.0) if tr.kind == "surplus"
                    else np.full(S.size, tr.share))
            c_prem = float((frac * prem).sum())
            recov = float((frac[dead] * claims).sum())
            comm = tr.commission * c_prem
            if tr.kind == "financing_quota_share" and acct is not None:
                new = float(prem[first_year[cover]].sum()) if first_year is not None else 0.0
                advance = tr.financing * tr.share * new
                bal = acct.get(idx, 0.0) * (1.0 + tr.interest) ** dt + advance
                repay = min(bal, max(c_prem - comm - recov, 0.0))  # the reinsurer keeps the ceded profit until it is repaid
                if step == tr.start_step + tr.term_steps - 1:  # last step: whatever is left is repaid in cash
                    repay = bal
                acct[idx] = bal - repay
                comm += advance - repay
        elif tr.kind == "aggregate_quota_share":
            c_prem = tr.share * subject
            y0 = ytd.get(idx, 0.0)
            y1 = min(y0 + tr.share * float(claims.sum()), tr.limit)
            recov, ytd[idx] = y1 - min(y0, tr.limit), y1
            comm = tr.commission * c_prem
        else:  # excess of loss
            c_prem, comm = tr.rate * subject, 0.0
            if tr.kind == "xol_per_risk":
                recov = float(np.minimum(np.maximum(claims - tr.retention, 0.0), tr.limit).sum())
            elif tr.kind == "aggregate_xol":
                y0 = ytd.get(idx, 0.0)
                y1 = y0 + float(claims.sum())
                recov = _layer(y1, tr.retention, tr.limit) - _layer(y0, tr.retention, tr.limit)
                ytd[idx] = y1
            else:  # xol_per_event
                recov = 0.0
        out.premium += c_prem
        out.commission += comm
        out.recoveries += recov
        out.by_treaty.append((idx, c_prem, comm, recov))
    return out
