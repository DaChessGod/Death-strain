"""lapse_studies.py: the industry lapse study's findings card and your own lapse investigation.

Claude-assisted (13 Dec 2026): written in the "Build research and reinsurance stages" thread, stage 3 of
docs/research-projects.md sections 3 (R3) and 4 (item 3). Logged in docs/AUTHORSHIP.md.

Industry study (R3): the lapse survey's numbers, now shown as a findings card: lapse rate by channel and policy year with
a 95% range, whether the healthy leave first (the mean hidden risk of those who lapsed against everyone exposed is only
shown as "healthy lives leave first" or not), and what it means for the lapse rate in your profit test.

Own study (item 3, a pricing-team project): the same cut for your book, plus the price-gap effect. Lapses in the last year
are fitted with a one-parameter Poisson model, step lapse chance = base rate x exp(lambda x gap), where gap = ln(your
premium / the cheapest rival's rate for that life), by Newton's method on the likelihood. lambda says how much a price above
the market costs you in lapses (the engine's true value is A-LAP-LAMBDA, which the player does not see). The suggested lapse
rates blend your own with the industry's by credibility Z = min(1, sqrt(lapses / 1,082)) per policy year. A
"lapse-supported" check re-runs the profit test at a standard life with and without lapses and says how much of the value of
your price comes from lapses.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np

from deathstrain.experience import credibility, wilson_hilferty_interval
from deathstrain.findings import finding
from deathstrain.lapses import base_rates, funeral_mask
from deathstrain.policies import EXIT_REASONS
from deathstrain.profit_test import ModelPoint, metrics, project, setup_from_insurer
from deathstrain.products import PRODUCTS
from deathstrain.valuation import age_index, term_index

YEARS = ("year 1", "year 2", "year 3 and later")
CH = ("Broker", "Direct")
STD_POINT = (0, 35, 20, 500_000.0)  # sex, age, term, sum insured of the life the lapse-supported check uses


def _annual(lapses: float, expo_steps: float, spy: int) -> float:
    return 1.0 - (1.0 - lapses / expo_steps) ** spy if expo_steps > 0 else float("nan")


def _rate_cell(label: str, lapses: float, expo_steps: float, spy: int) -> list:
    if expo_steps <= 0:
        return [label, "0.0", "0", "no exposure", ""]
    lo_n, hi_n = wilson_hilferty_interval(lapses, 1.0)  # a 95% range for the count itself
    return [label, f"{expo_steps / spy:.0f}", f"{lapses:.0f}", f"{_annual(lapses, expo_steps, spy):.1%}",
            f"{_annual(lo_n, expo_steps, spy):.1%} to {_annual(hi_n, expo_steps, spy):.1%}"]


def rate_rows(raw: dict, spy: int) -> list[list]:
    """Rows from a lapse_survey-shaped dict: exposure in life-years, lapses, annual rate, 95% range, by channel and policy year, then all channels."""
    expo, laps = np.asarray(raw["exposure"]) * spy, np.asarray(raw["lapses"])
    rows = [_rate_cell(f"{CH[c]}, {YEARS[y]}", laps[c, y], expo[c, y], spy) for c in range(2) for y in range(3)]
    rows += [_rate_cell(f"All, {YEARS[y]}", laps[:, y].sum(), expo[:, y].sum(), spy) for y in range(3)]
    fun = raw.get("funeral")
    if fun and sum(fun["exposure"]) > 0:  # funeral cover is kept apart: it lapses far more than the rows above
        rows += [_rate_cell(f"Funeral cover, {YEARS[y]}", fun["lapses"][y], fun["exposure"][y] * spy, spy) for y in range(3)]
    return rows


def _industry_w(raw: dict, funeral: bool) -> list[float]:
    """The market's rates by policy year for the kind of product asked about."""
    return [float(x) for x in (raw["funeral"]["w_hat"] if funeral else raw["assumed_w"])]


def _selection_note(raw: dict) -> str:
    h, l = raw.get("holder_risk"), raw.get("lapser_risk")
    if h is None or l is None or not (np.isfinite(h) and np.isfinite(l)):
        return ""
    return (" Healthy lives are leaving first (those who lapse are healthier than the book), so your deaths will run worse than expected as a book ages."
            if l < h - 0.01 else " The lapses are not skewed towards the healthy.")


def _funeral_note(raw: dict, funeral: bool) -> str:
    w = _industry_w(raw, True) if raw.get("funeral") else []
    if funeral or not w or not np.isfinite(w[0]):
        return ""
    return f" Funeral cover is different: about {w[0]:.0%} of it lapses in year 1, so allow for that before you launch it."


def industry_card(raw: dict, ins, line, step: int, spy: int, key: str = "lapse_study") -> dict:
    """The findings card for the industry lapse study (all insurers, the last year)."""
    funeral = line.code == "funeral"
    assumed = _industry_w(raw, funeral)
    now = tuple(line.lapse_w)
    ok = all(np.isfinite(assumed))
    diff = max(abs(a - b) for a, b in zip(assumed, now)) if ok else 0.0
    means = (f"Across the market, about {assumed[0]:.0%} of {'funeral ' if funeral else ''}policies lapse in year 1, {assumed[1]:.0%} in year 2 and {assumed[2]:.0%} after that. "
             f"Your profit test assumes {now[0]:.0%}, {now[1]:.0%} and {now[2]:.0%}"
             f"{' and does not use them (lapses are off in your pricing)' if not line.lapses_in_pricing else ''}. "
             + ("These are close to yours." if diff < 0.02 else "A gap this size moves your profit test, so it is worth updating.")
             + _funeral_note(raw, funeral) + _selection_note(raw) + f" The data covers the last {raw['window_steps']} quarters, and it ages: buy it again for a fresh edition.") if ok else \
        "Not enough policies in force yet to measure lapses."
    use = ({"label": "Use these lapse rates", "decision": "lapses", "prefill": {"lapse_w": [round(a, 3) for a in assumed]}} if ok else None)
    return finding(key, "Industry lapse study", step, ["Group", "Life-years", "Lapses", "Annual rate", "95% range"], rate_rows(raw, spy), means, use,
                   ["Rates are lapses divided by exposure, turned into an annual probability the way the engine does it.",
                    "Lapses are not all the same: they happen more at price gaps, and the healthy leave first. Your own study tests the price effect on your own book."], stale_after=8)


def fit_lambda(gap: np.ndarray, base: np.ndarray, lapsed: np.ndarray) -> tuple[float, float]:
    """Poisson maximum likelihood for lambda in mu = base x exp(lambda x gap), by Newton's method. Returns (lambda, standard error)."""
    lam = 0.0
    for _ in range(25):
        mu = base * np.exp(lam * gap)
        score, info = float((gap * (lapsed - mu)).sum()), float((gap * gap * mu).sum())
        if info <= 1e-12:
            return float("nan"), float("nan")
        step = score / info
        lam += step
        if abs(step) < 1e-10:
            break
    mu = base * np.exp(lam * gap)
    info = float((gap * gap * mu).sum())
    return lam, 1.0 / math.sqrt(info) if info > 0 else float("nan")


def window_data(pol, mask: np.ndarray, k: int, spy: int, la, best: np.ndarray, dt: float, funeral: np.ndarray | None = None) -> dict:
    """Per policy-step exposure in the last year for the policies in `mask`: duration year, channel, price gap now, lapsed flag, base step chance."""
    first = max(0, k - spy + 1)
    start = pol.entry_q.astype(int)
    exit_q = np.where(pol.in_force, 10 ** 9, pol.exit_q.astype(int))
    sx, ai = pol.sex.astype(int), age_index(pol.entry_age)
    ti = term_index(pol.term_q, spy)
    paid = pol.premium.astype(float) / pol.sum_insured.astype(float) * 1000.0
    ref = best[sx, ai, ti]
    with np.errstate(invalid="ignore", divide="ignore"):
        gap = np.clip(np.nan_to_num(np.where(np.isnan(ref), 0.0, np.log(paid / ref))), la.gap_min, la.gap_max)
    cols = {c: [] for c in ("dur", "ch", "gap", "lapsed", "base")}
    for j in range(first, k + 1):
        live = mask & (start <= j) & (exit_q > j)
        if not live.any():
            continue
        dur = (j - start[live]) // spy
        ch = pol.channel[live].astype(int)
        w = base_rates(la, ch, dur, funeral[live] if funeral is not None else None)
        cols["dur"].append(np.minimum(dur, 2)); cols["ch"].append(ch); cols["gap"].append(gap[live])
        cols["lapsed"].append(((exit_q[live] == j + 1) & (pol.exit_reason[live] == EXIT_REASONS["lapse"])).astype(float))
        cols["base"].append(1.0 - (1.0 - w) ** dt)
    return {c: (np.concatenate(v) if v else np.zeros(0)) for c, v in cols.items()}


def lapse_gate(state, ins) -> dict:
    """Can an own lapse investigation run now? It needs a minimum of lapses in the last year, and a repeat needs more data than the last one used."""
    from deathstrain.studies import SA
    pol, k, spy = state.policies, state.step, state.config.steps_per_year
    have = float(((pol.insurer == ins.id) & (pol.exit_reason == EXIT_REASONS["lapse"]) & (pol.exit_q > k - spy)).sum())
    prev = ins.research_findings.get("own_lapse_study")
    last = prev["summary"].get("lapses") if isinstance(prev, dict) and "summary" in prev else None
    need = SA.min_lapses if last is None else max(SA.min_lapses, last * (1.0 + SA.refit_growth))
    ok = have >= need
    why = "" if ok else (f"needs {need:.0f} lapses in the last year, you have {have:.0f}" if last is None else
                         f"a refit needs {need:.0f} lapses in the last year (your last study used {last:.0f}), you have {have:.0f}")
    return {"ok": ok, "have": have, "need": need, "why": why}


def lapse_supported(state, ins, w: tuple, code: str = "level_term") -> dict:
    """Profit-test NPV at a standard life with no lapses and with the given lapse rates, at your own price."""
    line = ins.products[code]
    sex, age, term, S = STD_POINT
    rate = float(line.price_list[sex, age - 18, (10, 15, 20).index(term)])
    if rate != rate:
        return {}
    mp = ModelPoint(PRODUCTS[code], sex, age, term, S, rate * S / 1000.0)
    setup = setup_from_insurer(state.world, ins, code)
    a0 = setup.assumptions(sex, age, term)
    # the by-year vector from the three policy-year rates; the last year-end has no lapse
    a1 = dataclasses.replace(a0, lapse=np.array([w[min(t, 2)] for t in range(term)], dtype=float))
    a1.lapse[-1] = 0.0
    n0, n1 = metrics(project(mp, a0), line.criterion.rdr).npv, metrics(project(mp, a1), line.criterion.rdr).npv
    return {"npv_none": n0, "npv_lapses": n1, "per": f"male 35, 20-year term, R{S:,.0f}"}


def own_lapse_study(state, ins, best: np.ndarray, industry: dict | None) -> dict:
    """Your own lapse investigation. `industry` is the industry lapse survey dict (or None). Returns {finding, summary}."""
    pol, k, spy, dt = state.policies, state.step, state.config.steps_per_year, state.config.dt
    la = state.world.lapse
    line = next(iter(ins.products.values()))
    d = window_data(pol, pol.insurer == ins.id, k, spy, la, best, dt, funeral_mask(pol, state.insurers.values()))
    expo, laps = np.zeros((2, 3)), np.zeros((2, 3))
    if d["dur"].size:
        np.add.at(expo, (d["ch"], d["dur"].astype(int)), 1.0)
        np.add.at(laps, (d["ch"], d["dur"].astype(int)), d["lapsed"])
    raw = {"exposure": (expo / spy).tolist(), "lapses": laps.tolist()}
    rows = rate_rows(raw, spy)
    n_lapses = float(laps.sum())
    lam, se = fit_lambda(d["gap"], d["base"], d["lapsed"]) if n_lapses >= 10 and d["gap"].std() > 1e-9 else (float("nan"), float("nan"))
    rows.append(["Price effect (lambda)", "", f"{n_lapses:.0f}", "too few lapses" if not np.isfinite(lam) else f"{lam:.2f}",
                 "" if not np.isfinite(lam) else f"{lam - 1.96 * se:.2f} to {lam + 1.96 * se:.2f}"])
    market_w = _industry_w(industry, line.code == "funeral") if industry else []
    prior = tuple(market_w) if market_w and all(np.isfinite(market_w)) else tuple(line.lapse_w)
    own_w = [_annual(laps[:, y].sum(), expo[:, y].sum(), spy) for y in range(3)]
    zs = [credibility(laps[:, y].sum()) for y in range(3)]
    sug = [round(z * o + (1 - z) * p, 3) if np.isfinite(o) else p for o, p, z in zip(own_w, prior, zs)]
    rows.append(["Credibility Z (year 1, 2, 3+)", "", "", " / ".join(f"{z:.0%}" for z in zs), ""])
    rows.append(["Suggested lapse rates", "", "", " / ".join(f"{x:.1%}" for x in sug), "own blended with " + ("the industry study" if industry else "your current assumption")])
    ls = lapse_supported(state, ins, tuple(sug))
    means = (f"Your own lapses so far are {n_lapses:.0f} in the last year, so your data carries a weight of {zs[0]:.0%} in year 1. "
             f"Blended with {'the industry study' if industry else 'your current assumption (buy the industry lapse study for a better anchor)'}, "
             f"the suggested rates are {sug[0]:.1%}, {sug[1]:.1%} and {sug[2]:.1%}. ")
    if np.isfinite(lam):
        means += (f"Each 10% you sit above the cheapest rival multiplies lapses by about {math.exp(lam * math.log(1.1)):.2f} (lambda {lam:.2f}, range {lam - 1.96 * se:.2f} to {lam + 1.96 * se:.2f}): "
                  + ("price sensitivity is significant, so price cuts hold business." if lam - 1.96 * se > 0 else "the data cannot yet tell you whether price drives your lapses."))
    if ls and ls["npv_none"] != 0:
        share = (ls["npv_lapses"] - ls["npv_none"]) / abs(ls["npv_lapses"]) if ls["npv_lapses"] else float("nan")
        means += (f" Lapse check on a {ls['per']}: the profit test NPV is R{ls['npv_lapses']:,.0f} with these lapses and R{ls['npv_none']:,.0f} with none."
                  + (f" Lapses supply {share:.0%} of that value, so your price leans on policyholders leaving: be careful." if share > 0.25 else " Your price does not lean on lapses."))
    use = {"label": "Use the suggested lapse rates", "decision": "lapses", "prefill": {"lapse_w": sug}}
    return {"finding": finding("own_lapse_study", "Own lapse investigation", k, ["Group", "Life-years", "Lapses", "Annual rate", "95% range"], rows, means, use,
                               ["Lambda is how much lapses rise with the price gap: step chance = base rate x exp(lambda x gap), gap = ln(your premium / cheapest rival rate), fitted by Poisson maximum likelihood on the last year.",
                                "Early on there are few lapses, so the answer leans on the industry study or your own assumption."]),
            "lambda": lam, "se": se, "suggested": sug, "z": zs, "lapses": n_lapses}
