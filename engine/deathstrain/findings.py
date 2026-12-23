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
import math

import numpy as np

from deathstrain.game_state import PROPORTIONAL_KINDS, Treaty
from deathstrain.capital import scr_total
from deathstrain.rates import price_index
from deathstrain.reinsurers import DESCRIPTIONS, RA, Book, _norm_layer, net_scr, quotes, retention_limit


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
    """The quotes for `proto` as a findings card. `quotes` holds, for each reinsurer, everything the page compares side by side:
    the terms, what is ceded and paid back, expected recoveries and net cost a year, and the SCR and cover before and after."""
    spy = state.config.steps_per_year
    qs = quotes(proto, book, ins, prime, spy)
    cache = ins.scr_cache
    base = None
    if cache:
        base = net_scr(ins.treaties, cache["step"], cache["q_next"], cache["S"], cache["dsar"], cache["product"], cache["codes"], spy)
    own_funds = ins.assets - ins.reserves
    parts = {"minimum": floor, **ins.scr_parts}  # the rest of the SCR does not change with a treaty
    scr_now = scr_total(base["scr"], parts) if base is not None else parts["minimum"]
    items, best = [], None
    for t in qs:
        with_t = (net_scr(ins.treaties + [dataclasses.replace(t, start_step=cache["step"])], cache["step"], cache["q_next"], cache["S"],
                          cache["dsar"], cache["product"], cache["codes"], spy) if base is not None else None)
        scr_after = scr_total(with_t["scr"], parts) if with_t else parts["minimum"]
        ceded, comm, recov, cession = _expected(t, book)
        items.append({
            "reinsurer": t.reinsurer, "rate": t.rate, "commission": t.commission, "financing": t.financing, "interest": t.interest, "cession": cession,
            "ceded_premium": ceded, "commission_back": comm, "expected_recoveries": recov, "net_cost": ceded - comm - recov,
            "need_before": base["scr"] if base else 0.0, "need_after": with_t["scr"] if with_t else 0.0,
            "scr_before": scr_now, "scr_after": scr_after, "capital_freed": scr_now - scr_after,
            "cover_before": own_funds / scr_now if scr_now > 0 else None, "cover_after": own_funds / scr_after if scr_after > 0 else None,
            "counterparty": (with_t["counterparty"] - (base["counterparty"] if base else 0.0)) if with_t else 0.0})
        score = (t.commission if t.kind in PROPORTIONAL_KINDS else -t.rate)
        if best is None or score > best[0]:
            best = (score, t, items[-1])
    _, bt, bi = best
    gross_note = (f"Your SCR is {_rand(scr_now)}; the minimum is {_rand(parts['minimum'])}. " if base is not None else "")
    if base is not None and base["gross"] < floor:
        gross_note += (f"Your own book needs only {_rand(base['gross'])}, so you sit on the minimum and reinsurance frees no capital yet: look at the "
                       "requirement from your book, which does fall. It starts to free capital when your book needs more than the minimum. ")
    elif base is not None:
        gross_note += f"With the best quote it falls to {_rand(bi['scr_after'])}, freeing {_rand(bi['capital_freed'])} of capital. "
    cost = bi["net_cost"]
    if proto.kind == "financing_quota_share":
        means = (gross_note + "A financing quota share pays you most of the first-year premium you cede as an allowance now, to cover the cost of writing "
                 f"new business. You pay it back, with interest, out of the ceded profit. It costs about {_rand(cost)} a year on your book. "
                 "Whatever is still owed when the treaty ends is repaid in cash.")
    elif proto.kind in PROPORTIONAL_KINDS:
        means = (gross_note + f"Ceding costs about {_rand(cost)} a year in expected profit on your book (the reinsurer's margin and expenses, on your own view of mortality), "
                 "in return for lower risk and, once your book is large enough, less capital.")
    else:
        means = (gross_note + f"The cover costs about {_rand(cost)} a year more than it is expected to pay back. It protects you from one big claim, "
                 f"and lets you accept sums above your retention limit of {_rand(retention_limit(ins, index=price_index(state)))}.")
    rows = [[i["reinsurer"], (f"{_pct(i['commission'], 1)} commission" + (f", {_pct(i['financing'])} first-year allowance at {_pct(i['interest'], 1)}" if i["financing"] else "")
                              if proto.kind in PROPORTIONAL_KINDS else f"{_pct(i['rate'], 2)} of premium"),
             _rand(i["capital_freed"]), _rand(i["counterparty"]), _rand(i["net_cost"])] for i in items]
    use = {"label": f"Use the {bt.reinsurer} quote", "decision": "reinsurance",
           "prefill": {"kind": proto.kind, "share": proto.share, "retention": proto.retention, "limit": proto.limit if np.isfinite(proto.limit) else None,
                       "reinsurer": bt.reinsurer}}
    notes = [f"{r[0]}: {DESCRIPTIONS[r[0]]}" for r in RA.panel]
    notes.append("Quotes are fixed when the quarter runs, from your book at that time. Cheapest means the best terms for you; the counterparty charge is the extra capital "
                 "a reinsurer's chance of default costs you. Costs are on your own view of mortality.")
    f = finding("reinsurance_quotes", f"Reinsurance quotes: {proto.kind.replace('_', ' ')}", state.step,
                ["Reinsurer", "Terms", "Capital freed", "Counterparty charge", "Cost a year"], rows, means, use, notes)
    f["quotes"], f["best"], f["kind"], f["proportional"] = items, bt.reinsurer, proto.kind, proto.kind in PROPORTIONAL_KINDS
    return f


def _expected(t: Treaty, book: Book) -> tuple[float, float, float, float]:
    """On the player's own view (their pricing basis): ceded premium a year, commission paid back, expected recoveries, and the cession
    (share of the premium ceded, for a proportional treaty; share of the sum at risk in the layer otherwise)."""
    if book.empty:
        return 0.0, 0.0, 0.0, t.share if t.kind in PROPORTIONAL_KINDS else 0.0
    cov = np.ones(book.S.size, bool) if not t.products else np.isin(book.product, [book.product_codes.index(c) for c in t.products if c in book.product_codes])
    S, prem, q = book.S[cov], book.premium[cov], book.q_year[cov]
    if t.kind in PROPORTIONAL_KINDS:
        frac = np.clip((S - t.retention) / np.maximum(S, 1.0), 0, 1) if t.kind == "surplus" else np.full(S.size, t.share)
        ceded = float((frac * prem).sum())
        return ceded, t.commission * ceded, float((frac * q * S).sum()), ceded / float(prem.sum()) if prem.sum() > 0 else 0.0
    ceded = float(t.rate * prem.sum())
    if t.kind == "aggregate_xol":
        mu, sd = float((q * S).sum()), math.sqrt(float((q * (1.0 - q) * S * S).sum()))
        return ceded, 0.0, _norm_layer(mu, sd, t.retention, t.limit), 0.0
    layer = np.minimum(np.maximum(S - t.retention, 0.0), t.limit) if t.kind == "xol_per_risk" else np.zeros(S.size)
    exp_layer = float((q * layer).sum())
    return ceded, 0.0, exp_layer, float(layer.sum() / S.sum()) if S.sum() > 0 else 0.0
