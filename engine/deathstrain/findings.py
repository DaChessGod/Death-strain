"""findings.py: the findings card every report, study and quote uses.

Claude-assisted (13 Dec 2026): written in the "Build research and reinsurance stages" thread, stage 1 of
docs/research-projects.md section 2. Logged in docs/AUTHORSHIP.md.

A finding has three parts, so that nothing the player buys is just a number:
  found   what we found: a table of numbers (with intervals and the data behind them where they exist)
  means   what it means for you: one or two sentences worked out from the player's own position
  use     a button that PRE-FILLS the related decision (it never applies anything by itself) and pins the
          finding beside that decision: {"label", "decision": section, "prefill": {...}}
`as_at` is the step the finding was made; the page shows "as at Y2 Q3" and fades it after a year (`stale_after`).
"""

from __future__ import annotations

import dataclasses

import numpy as np

from deathstrain.game_state import PROPORTIONAL_KINDS, Treaty
from deathstrain.reinsurers import DESCRIPTIONS, RA, Book, net_scr, quotes, retention_limit


def finding(key: str, title: str, as_at: int, cols: list[str], rows: list[list], means: str, use: dict | None = None,
            notes: list[str] | None = None, stale_after: int = 4) -> dict:
    """The shared shape. rows hold strings (already formatted) or numbers."""
    return {"key": key, "title": title, "as_at": as_at, "stale_after": stale_after,
            "found": {"cols": cols, "rows": rows}, "means": means, "use": use, "notes": notes or []}


def _pct(x: float, d: int = 0) -> str:
    return f"{100 * x:.{d}f}%"


def _rand(x: float) -> str:
    sign = "−" if x < 0 else ""
    x = abs(x)
    if x < 500:
        return "R0"
    return f"{sign}R{x / 1e6:,.1f}m" if x >= 1e6 else f"{sign}R{x / 1e3:,.0f}k"


def reinsurance_quotes(state, ins, proto: Treaty, book: Book, prime: float, floor: float) -> dict:
    """The quotes for `proto` as a findings card, with what each does to the SCR and what it costs a year."""
    spy = state.config.steps_per_year
    qs = quotes(proto, book, ins, prime, spy)
    cache = ins.scr_cache
    base = None
    if cache:
        base = net_scr(ins.treaties, cache["step"], cache["q_next"], cache["S"], cache["dsar"], cache["product"], cache["codes"], spy)
    premium = float(book.premium.sum())
    rows, best = [], None
    for t in qs:
        if base is not None:
            with_t = net_scr(ins.treaties + [dataclasses.replace(t, start_step=cache["step"])], cache["step"], cache["q_next"], cache["S"],
                             cache["dsar"], cache["product"], cache["codes"], spy)
            scr_now, scr_after = max(base["scr"], floor), max(with_t["scr"], floor)
        else:
            with_t, scr_now, scr_after = None, floor, floor
        cost = _yearly_cost(t, book)
        terms = (f"{_pct(t.commission, 1)} commission" + (f", {_pct(t.financing)} first-year allowance at {_pct(t.interest, 1)}" if t.financing else "")
                 if t.kind in PROPORTIONAL_KINDS else f"{_pct(t.rate, 2)} of premium")
        rows.append([t.reinsurer, terms, _rand(scr_now - scr_after), _rand(with_t["counterparty"] - (base["counterparty"] if base else 0)) if with_t else "–",
                     _rand(cost)])
        score = (t.commission if t.kind in PROPORTIONAL_KINDS else -t.rate)
        if best is None or score > best[0]:
            best = (score, t, scr_now, scr_after, cost)
    _, bt, scr_now, scr_after, cost = best
    gross_note = (f"Your SCR is {_rand(scr_now)}; the minimum is {_rand(floor)}. " if base is not None else "")
    if base is not None and base["gross"] < floor:
        gross_note += (f"Your own book needs only {_rand(base['gross'])}, so you sit on the minimum and reinsurance frees no capital yet. "
                       "It starts to when your book needs more than the minimum. ")
    elif base is not None:
        gross_note += f"With the best quote it falls to {_rand(scr_after)}, freeing {_rand(scr_now - scr_after)} of capital. "
    if proto.kind == "financing_quota_share":
        means = (gross_note + "A financing quota share pays you most of the first-year premium you cede as an allowance now, to cover the cost of writing "
                 f"new business. You pay it back, with interest, out of the ceded profit. It costs about {_rand(cost)} a year on your book. "
                 "Whatever is still owed when the treaty ends is repaid in cash.")
    elif proto.kind in PROPORTIONAL_KINDS:
        means = (gross_note + f"Ceding costs about {_rand(cost)} a year in expected profit on your book (the reinsurer's margin and expenses, on your own view of mortality), "
                 "in return for lower risk and, once your book is large enough, less capital.")
    else:
        means = (gross_note + f"The cover costs about {_rand(cost)} a year more than it is expected to pay back. It protects you from one big claim, "
                 f"and lets you accept sums above your retention limit of {_rand(retention_limit(ins))}.")
    use = {"label": f"Use the {bt.reinsurer} quote", "decision": "reinsurance",
           "prefill": {"kind": proto.kind, "share": proto.share, "retention": proto.retention, "limit": proto.limit if np.isfinite(proto.limit) else None,
                       "reinsurer": bt.reinsurer}}
    notes = [f"{r[0]}: {DESCRIPTIONS[r[0]]}" for r in RA.panel]
    notes.append("Quotes are fixed when the quarter runs, from your book at that time. Best means the cheapest quote; the counterparty column is the extra capital "
                 "a reinsurer's chance of default costs you.")
    return finding("reinsurance_quotes", f"Reinsurance quotes: {proto.kind.replace('_', ' ')}", state.step,
                   ["Reinsurer", "Terms", "Capital freed", "Counterparty charge", "Cost a year"], rows, means, use, notes)


def _yearly_cost(t: Treaty, book: Book) -> float:
    """Expected yearly cost of the treaty on the player's own view (their pricing basis): what is paid out to the reinsurer
    (net of commission) less what is expected back."""
    if book.empty:
        return 0.0
    cov = np.ones(book.S.size, bool) if not t.products else np.isin(book.product, [book.product_codes.index(c) for c in t.products if c in book.product_codes])
    S, prem, q = book.S[cov], book.premium[cov], book.q_year[cov]
    if t.kind in PROPORTIONAL_KINDS:
        frac = np.clip((S - t.retention) / np.maximum(S, 1.0), 0, 1) if t.kind == "surplus" else np.full(S.size, t.share)
        return float((frac * prem).sum() * (1.0 - t.commission) - (frac * q * S).sum())
    expect = float((q * np.minimum(np.maximum(S - t.retention, 0.0), t.limit)).sum()) if t.kind == "xol_per_risk" else 0.0
    return float(t.rate * prem.sum()) - expect
