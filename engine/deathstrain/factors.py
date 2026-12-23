"""The Cox model project and pricing by factor (research stage 4).

Your own policies are the data. For each one we know the age it was bought at, the age it ended at and whether
it ended in a death, and the traits an applicant declares on the form (smoker, build, income band, occupation)
or a medical finds (diagnosed conditions: only when the applicant was underwritten at full or simplified).
`cox.py` fits the hazard ratio of each factor level against a reference level. Pricing by factor then turns the
hazard ratios into premium loadings, shrunk towards 1 by how well each one is measured.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from deathstrain.cox import cox_fit
from deathstrain.findings import finding
from deathstrain.game_state import LOADING_MAX, LOADING_MIN
from deathstrain.policies import EXIT_REASONS
from deathstrain.state import CONDITION_FLAGS, assumption


@dataclass(frozen=True)
class CoxAssumptions:
    min_deaths: float = assumption(150.0, "A-COX-MINDEATHS", "Deaths on your own book needed before a Cox model can be built")
    deaths_per_term: float = assumption(10.0, "A-COX-EPV", "Deaths needed for each fitted term (a rule of thumb for a stable fit)")
    prior_sd: float = assumption(0.35, "A-COX-PRIORSD", "Spread of true log hazard ratios the loading shrinkage assumes (Z = prior variance / (prior variance + variance of the estimate))")
    refit_growth: float = assumption(0.25, "A-COX-REFIT", "A refit needs this much more deaths than the last model used")


CA = CoxAssumptions()

# factor key -> (name, what the underwriting collects, levels (value, label), where it is observed)
BMI_LABELS = ("under 18.5", "18.5 to 24.9", "25 to 29.9", "30 to 34.9", "35 and over")
FACTORS = {
    "smoker": {"name": "Smoker", "levels": [(0, "non-smoker"), (1, "smoker")], "form": True,
               "how": "Declared on the application form (any underwriting level)."},
    "bmi": {"name": "Build (BMI)", "levels": [(i + 1, b) for i, b in enumerate(BMI_LABELS)], "form": True,
            "how": "Height and weight declared on the application form."},
    "income": {"name": "Income band", "levels": [(i + 1, f"band {i + 1}") for i in range(5)], "form": True,
               "how": "Declared on the application form."},
    "occupation": {"name": "Occupation", "levels": [(1, "office"), (2, "light manual"), (3, "heavy manual"), (4, "hazardous")], "form": True,
                   "how": "Declared on the application form."},
    "conditions": {"name": "Diagnosed conditions", "levels": [(f, f.replace("_", " ")) for f in CONDITION_FLAGS], "form": False,
                   "how": "Only seen when the applicant was underwritten at full or simplified: a medical finds them."},
}


def factor_values(people, pol, rows: np.ndarray) -> dict[str, np.ndarray]:
    """For the policies `rows`: each factor's level codes. The conditions factor is a dict of 0/1 columns."""
    pid = pol.person[rows]
    return {"smoker": people.smoker[pid].astype(int), "bmi": people.bmi_band[pid].astype(int),
            "income": people.income_band[pid].astype(int), "occupation": people.occupation_class[pid].astype(int),
            "conditions": {f: ((people.conditions[pid] & np.uint8(bit)) != 0).astype(int) for f, bit in CONDITION_FLAGS.items()}}


def survival_rows(state, ins) -> dict:
    """Entry age, exit age and death flag of each of the insurer's policies, watched up to now (same rules as exposure.py)."""
    pol, k, dt = state.policies, state.step, state.config.dt
    keep = (pol.insurer == ins.id) & (pol.entry_q < k)
    rows = np.flatnonzero(keep)
    a0 = pol.entry_age[rows].astype(float)
    reason, exit_q = pol.exit_reason[rows], pol.exit_q[rows].astype(float)
    died = (reason == EXIT_REASONS["death"]) & (exit_q < k)
    left = (reason != EXIT_REASONS["in_force"]) & ~died & (exit_q <= k)
    t_exit = np.where(died, (exit_q + 0.5) * dt, np.where(left, exit_q * dt, k * dt))
    a1 = a0 + (t_exit - pol.entry_q[rows].astype(float) * dt)
    ok = a1 > a0
    return {"rows": rows[ok], "entry": a0[ok], "exit": a1[ok], "died": died[ok]}


def design(values: dict, medical: np.ndarray, chosen: list[str], reference: dict[str, int] | None = None):
    """Dummy columns for the chosen factors. Returns (X, terms, reference): terms is a list of (factor, level value, label); the
    reference level of each categorical factor is the most common one in the data unless `reference` names it."""
    cols, terms, ref_used = [], [], {}
    for f in chosen:
        spec = FACTORS[f]
        if f == "conditions":
            for flag, label in spec["levels"]:
                cols.append(values["conditions"][flag].astype(float))
                terms.append((f, flag, label))
            continue
        v = values[f]
        counts = {val: int((v == val).sum()) for val, _ in spec["levels"]}
        ref = (reference or {}).get(f)
        if ref is None:
            ref = max(counts, key=counts.get)
        ref_used[f] = ref
        for val, label in spec["levels"]:
            if val == ref or counts[val] == 0:
                continue
            cols.append((v == val).astype(float))
            terms.append((f, val, label))
    return (np.column_stack(cols) if cols else np.zeros((len(medical), 0))), terms, ref_used


def cox_gate(state, ins, chosen: list[str] | None = None) -> dict:
    """Can a Cox model be built now? It needs the own mortality study done first (so the player has seen the A/E), enough deaths for the
    number of terms, and for a repeat, a book with more deaths than the last model used."""
    pol, k = state.policies, state.step
    mine = (pol.insurer == ins.id) & (pol.exit_reason == EXIT_REASONS["death"])
    have = float(mine.sum())
    chosen = chosen or ["smoker"]
    terms = sum(len(FACTORS[f]["levels"]) - (0 if f == "conditions" else 1) for f in chosen)
    prev = ins.research_findings.get("cox_model")
    last = prev["summary"].get("deaths") if isinstance(prev, dict) and "summary" in prev else None
    need = max(CA.min_deaths, CA.deaths_per_term * terms)
    if last is not None:
        need = max(need, last * (1.0 + CA.refit_growth))
    if "own_mortality_study" not in ins.research_findings:
        return {"ok": False, "have": have, "need": need, "why": "run your own mortality investigation first (it shows whether your prices are right overall)"}
    ok = have >= need
    why = "" if ok else (f"needs {need:.0f} deaths on your book for {terms} terms, you have {have:.0f}" if last is None else
                         f"a refit needs {need:.0f} deaths (your last model used {last:.0f}), you have {have:.0f}")
    return {"ok": ok, "have": have, "need": need, "why": why, "terms": terms}


def shrink(beta: np.ndarray, se: np.ndarray) -> np.ndarray:
    """Z for each estimate: how much of the fitted log hazard ratio to believe (the rest is pulled to zero)."""
    var = CA.prior_sd ** 2
    with np.errstate(invalid="ignore", divide="ignore"):
        z = var / (var + se ** 2)
    return np.where(np.isfinite(z), z, 0.0)


def _p_text(p: float) -> str:
    return "–" if not np.isfinite(p) else ("<0.001" if p < 0.001 else f"{p:.3f}")


def cox_study(state, ins, chosen: list[str]) -> dict:
    """Fit the Cox model on the insurer's own policies. Returns {finding, summary}: summary holds the fitted terms and suggested loadings."""
    pol = state.policies
    data = survival_rows(state, ins)
    rows = data["rows"]
    k = state.step
    values = factor_values(state.people, pol, rows)
    medical = np.isin(pol.uw[rows], (0, 1))  # full or simplified: conditions are seen
    if "conditions" in chosen:  # a condition is only known where a medical was done: fit on those policies for every term
        keep = medical
        values = {f: ({c: a[keep] for c, a in v.items()} if f == "conditions" else v[keep]) for f, v in values.items()}
        data = {c: v[keep] for c, v in data.items()}
        medical = medical[keep]
    x, terms, ref = design(values, medical, chosen)
    if x.shape[1] == 0 or data["died"].sum() < 5:
        return {"finding": finding("cox_model", "Cox model", k, ["Factor", "Level", "Hazard ratio", "95% range", "p"], [],
                                   "There are not enough deaths on your book to fit a model yet.", None), "terms": [], "deaths": float(data["died"].sum())}
    fit = cox_fit(data["entry"], data["exit"], data["died"], x)
    lo, hi = fit.hr_range()
    p = fit.p_value
    z = shrink(fit.beta, fit.se)
    loadings: dict[str, dict] = {}
    rows_out, out_terms = [], []
    for i, (f, val, label) in enumerate(terms):
        # A thin group (few deaths) can fit a very large or small ratio. A loading outside the allowed range refused the whole quarter
        # when a rival adopted it, so hold it to the range here, for rivals and for the player's suggestion alike.
        load = min(LOADING_MAX, max(LOADING_MIN, float(math.exp(z[i] * fit.beta[i]))))
        loadings.setdefault(f, {})[str(val)] = round(load, 3)
        out_terms.append({"factor": f, "value": val, "label": label, "hr": float(fit.hr[i]), "lo": float(lo[i]), "hi": float(hi[i]), "p": float(p[i]), "loading": round(load, 3), "z": float(z[i])})
        rows_out.append([FACTORS[f]["name"], label + ("" if f == "conditions" else f" (vs {dict(FACTORS[f]['levels'])[ref[f]]})"),
                         f"{fit.hr[i]:.2f}", f"{lo[i]:.2f} to {hi[i]:.2f}", _p_text(p[i])])
    deaths = float(data["died"].sum())
    clear = [t for t in out_terms if t["p"] < 0.05]
    clear_txt = ", ".join(f"{t['label']} ({t['hr']:.2f}x)" for t in clear) or "none yet"
    means = (f"On {deaths:.0f} deaths in your own book, the factors that clearly move mortality are: {clear_txt}. A hazard ratio of 1.5 means that group dies 50% faster at the same age than the reference group, "
             f"after allowing for all the other factors you ticked. Ranges that include 1 are not yet distinguishable from no effect. "
             f"The suggested loadings pull each ratio towards 1 in proportion to how wide its range is, so a weak measurement gets a small loading. "
             + ("Pricing smokers more will send them to rivals who do not: expect rivals' A/E to worsen and yours to improve." if any(t["factor"] == "smoker" and t["loading"] > 1.05 for t in out_terms) else ""))
    if not fit.converged:
        means += " The fit did not fully converge: treat it with care."
    use = {"label": "Price by these loadings", "decision": "factors", "prefill": {"loadings": loadings}}
    card = finding("cox_model", "Cox model of your own mortality", k, ["Factor", "Level", "Hazard ratio", "95% range", "p"], rows_out, means, use,
                   ["Cox proportional hazards: the death rate at age t is a baseline for that age times exp(sum of the factor effects). Age is the time scale and each policy is watched from the age it was bought at, so the baseline cancels and only the factors are fitted (Newton-Raphson on the partial likelihood).",
                    "Factors are the traits underwriting collects. Diagnosed conditions are only known for applicants who had a medical, so the model is fitted on those policies when you tick them.",
                    "Loading = exp(Z x log hazard ratio), Z = prior variance / (prior variance + variance of the estimate): this is how credibility works on a ratio. It keeps noisy estimates from moving your price much."],
                   stale_after=8)
    return {"finding": card, "terms": out_terms, "deaths": deaths, "chosen": chosen, "loadings": loadings, "converged": fit.converged,
            "loglik": fit.loglik, "loglik0": fit.loglik0, "reference": {f: int(v) for f, v in ref.items()}}


def loading_factor(people, who: np.ndarray, loadings: dict, medical: np.ndarray | None = None) -> np.ndarray:
    """Premium multiplier of each person in `who` under a loadings table: the product of the loading at their level of each factor.
    Condition loadings count only where `medical` (an array over `who`) is true; None means they are left out."""
    out = np.ones(who.size)
    for f, table in loadings.items():
        if not table:
            continue
        if f == "conditions":
            if medical is None:
                continue
            for flag, bit in CONDITION_FLAGS.items():
                load = table.get(flag)
                if load is not None:
                    out = np.where(medical & ((people.conditions[who] & np.uint8(bit)) != 0), out * float(load), out)
            continue
        col = {"smoker": people.smoker[who].astype(int), "bmi": people.bmi_band[who].astype(int),
               "income": people.income_band[who].astype(int), "occupation": people.occupation_class[who].astype(int)}[f]
        for val, load in table.items():
            out = np.where(col == int(val), out * float(load), out)
    return out


def neutral_norm(state, ins, loadings: dict) -> float:
    """The average loading across the insurer's policies in force, so adopting loadings moves prices around without raising the book average."""
    pol = state.policies
    rows = np.flatnonzero((pol.insurer == ins.id) & pol.in_force)
    if not rows.size:
        return 1.0
    who = pol.person[rows]
    f = loading_factor(state.people, who, loadings, np.isin(pol.uw[rows], (0, 1)))
    return float(f.mean())


BOT_FACTORS = ["smoker", "bmi", "income", "occupation"]


def bot_loadings(state, ins) -> dict | None:
    """Loadings a credibility bot adopts at a year start: it faces the same data gate (deaths for the terms, growth for a refit) but
    fits straight away instead of queueing the project. Returns the loadings to price by, or None when it is not due."""
    spy = state.config.steps_per_year
    if state.step % spy != 0 or ins.status != "active" or any(k in ins.operations.project_queue for k in ("factor_pricing", "reprice")):
        return None
    terms = sum(len(FACTORS[f]["levels"]) - 1 for f in BOT_FACTORS)
    pol = state.policies
    have = float(((pol.insurer == ins.id) & (pol.exit_reason == EXIT_REASONS["death"])).sum())
    prev = ins.research_findings.get("cox_model")
    need = max(CA.min_deaths, CA.deaths_per_term * terms)
    if prev is not None:
        need = max(need, prev["summary"]["deaths"] * (1.0 + CA.refit_growth))
    if have < need:
        return None
    res = cox_study(state, ins, BOT_FACTORS)
    if not res.get("loadings"):
        return None
    ins.research_findings["cox_model"] = {"card": res["finding"], "summary": {k: v for k, v in res.items() if k != "finding"}}
    return res["loadings"]
