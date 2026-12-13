"""studies.py: mortality investigations of your own book and the external data you can buy to pool with it.

Claude-assisted (13 Dec 2026): written in the "Build research and reinsurance stages" thread, stage 2 of
docs/research-projects.md sections 3 (R2) and 4 (item 2). Logged in docs/AUTHORSHIP.md.

Everything is worked out from the policies that really exist in the game, on YOUR pricing basis, so an A/E of 1.10
means "deaths ran 10% above what your pricing table expects". Nothing is invented for the external data: an industry
pool is the other insurers' policies (two years old), a reinsurer pool is the other insurers that cede to the same
reinsurer, a rival block is one rival's book. Their mix (underwriting levels, ages) differs from yours, so their A/E
is a biased guide to yours: the card shows how alike the mix is (relevance) and widens the complement's range when it
is low. The player never sees the bias itself, only the relevance.

  m_suggested = m_pricing x [ Z x own A/E + (1 - Z) x complement A/E ]       Z = min(1, sqrt(expected deaths / 1,082))

Exposure convention follows the sim: a policy is exposed for the steps entry..exit-1 (a death in step k exposes
entry..k), at duration index (step - entry) on the select table for its entry age.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from deathstrain.experience import credibility, wilson_hilferty_interval
from deathstrain.findings import finding
from deathstrain.game_state import AGE_BANDS
from deathstrain.policies import EXIT_REASONS
from deathstrain.state import assumption
from deathstrain.valuation import age_index

UW_NAMES = ("Full underwriting", "Simplified", "No underwriting")


@dataclass(frozen=True)
class StudyAssumptions:
    industry_lag_years: int = assumption(2, "A-STUDY-LAG", "The industry pooled study is this many years old when it arrives")
    relevance_high: float = assumption(0.85, "A-STUDY-RELHI", "Mix similarity at or above this is graded High relevance")
    relevance_low: float = assumption(0.70, "A-STUDY-RELLO", "Mix similarity below this is graded Low relevance")
    min_deaths: float = assumption(50.0, "A-STUDY-MINDEATHS", "Expected deaths your own book needs before an own mortality investigation can run (below this there is nothing to study)")
    refit_growth: float = assumption(0.25, "A-STUDY-REFIT", "A repeat mortality investigation needs this much more expected deaths than the last one used (a refit is only worth it once the data has grown)")
    min_lapses: float = assumption(30.0, "A-STUDY-MINLAPSES", "Lapses in the last year your own book needs before an own lapse investigation can run")
    min_expected: float = assumption(5.0, "A-STUDY-MINE", "Smallest expected deaths in a cell before the study shows its A/E (below this the cell is too thin to read)")


SA = StudyAssumptions()


@dataclass
class Exposure:
    """Per-policy exposure and deaths to a date: steps exposed, expected deaths (count and amount), actual deaths, plus labels."""

    n: np.ndarray
    expected: np.ndarray
    actual: np.ndarray
    age_band: np.ndarray
    sex: np.ndarray
    channel: np.ndarray
    uw: np.ndarray
    S: np.ndarray
    year_exp: np.ndarray  # expected deaths by policy year 1, 2, 3, 4+ (n x 4)
    year_act: np.ndarray

    def subset(self, m: np.ndarray) -> "Exposure":
        return Exposure(*(getattr(self, f)[m] for f in ("n", "expected", "actual", "age_band", "sex", "channel", "uw", "S", "year_exp", "year_act")))

    @property
    def E(self) -> float:
        return float(self.expected.sum())

    @property
    def A(self) -> float:
        return float(self.actual.sum())


def mortality_gate(ins) -> dict:
    """Can an own mortality investigation run now? {ok, have, need, why}. It needs a minimum of expected deaths, and a repeat needs the data to have grown."""
    have = float(ins.exp_cum.expected_n.sum())
    prev = ins.research_findings.get("own_mortality_study")
    last = prev["summary"].get("expected") if isinstance(prev, dict) and "summary" in prev else None
    need = SA.min_deaths if last is None else max(SA.min_deaths, last * (1.0 + SA.refit_growth))
    ok = have >= need
    why = "" if ok else (f"needs {need:.0f} expected deaths, you have {have:.0f}" if last is None else
                         f"a refit needs {need:.0f} expected deaths (your last study used {last:.0f}), you have {have:.0f}")
    return {"ok": ok, "have": have, "need": need, "why": why}


def exposure(pol, mask: np.ndarray, q_step: np.ndarray, as_at: int, spy: int) -> Exposure:
    """Exposure of the policies in `mask` up to the start of step `as_at`, on the table q_step[sex, age index, duration]."""
    idx = np.flatnonzero(mask & (pol.entry_q < as_at))
    entry = pol.entry_q[idx].astype(int)
    reason, ex = pol.exit_reason[idx], pol.exit_q[idx].astype(int)
    dead = (reason == EXIT_REASONS["death"]) & (ex < as_at)
    gone = (reason != EXIT_REASONS["in_force"]) & ~dead & (ex <= as_at)
    n = np.where(dead, ex - entry + 1, np.where(gone, ex - entry, as_at - entry))
    kmax = q_step.shape[2]
    n = np.clip(n, 0, kmax)
    cum = np.concatenate([np.zeros(q_step.shape[:2] + (1,)), np.cumsum(q_step, axis=2)], axis=2)  # cum[..., j] = sum of the first j steps
    sx, ai = pol.sex[idx].astype(int), age_index(pol.entry_age[idx])
    expected = cum[sx, ai, n]
    years = []
    for y in range(4):
        lo, hi = y * spy, (y + 1) * spy if y < 3 else kmax
        years.append(cum[sx, ai, np.clip(n, 0, hi)] - cum[sx, ai, np.clip(n, 0, lo)])
    year_exp = np.stack(years, axis=1)
    dur_death = np.where(dead, ex - entry, -1)
    year_act = np.stack([(dead & (dur_death >= y * spy) & ((dur_death < (y + 1) * spy) if y < 3 else True)).astype(float) for y in range(4)], axis=1)
    ea = pol.entry_age[idx]
    band = np.full(idx.size, len(AGE_BANDS) - 1)
    for b, (lo, hi) in enumerate(AGE_BANDS):
        band[(ea >= lo) & (ea < hi)] = b
    return Exposure(n, expected, dead.astype(float), band, pol.sex[idx].astype(int), pol.channel[idx].astype(int), pol.uw[idx].astype(int),
                    pol.sum_insured[idx].astype(float), year_exp, year_act)


def _cell(label: str, e: Exposure, actual=None, expected=None) -> list | None:
    A = e.A if actual is None else actual
    E = e.E if expected is None else expected
    if E < SA.min_expected:
        return [label, f"{A:.0f}", f"{E:.1f}", "too few deaths", ""]
    lo, hi = wilson_hilferty_interval(A, E)
    return [label, f"{A:.0f}", f"{E:.1f}", f"{A / E:.2f}", f"{lo:.2f} to {hi:.2f}"]


def breakdown_rows(e: Exposure) -> list[list]:
    """A/E for the whole book and by age band, sex, channel, underwriting level and policy year."""
    rows = [_cell("All policies", e)]
    for b, (lo, hi) in enumerate(AGE_BANDS):
        rows.append(_cell(f"Entry age {lo}-{hi - 1}", e.subset(e.age_band == b)))
    for s, nm in enumerate(("Male", "Female")):
        rows.append(_cell(nm, e.subset(e.sex == s)))
    for c, nm in enumerate(("Broker", "Direct")):
        rows.append(_cell(f"{nm} channel", e.subset(e.channel == c)))
    for u, nm in enumerate(UW_NAMES):
        rows.append(_cell(nm, e.subset(e.uw == u)))
    for y, nm in enumerate(("Policy year 1", "Policy year 2", "Policy year 3", "Policy year 4 and later")):
        rows.append(_cell(nm, e, actual=float(e.year_act[:, y].sum()), expected=float(e.year_exp[:, y].sum())))
    return rows


def mix(e: Exposure) -> np.ndarray:
    """Shares of expected deaths by underwriting level and entry age band: what the book is made of."""
    out = np.zeros(len(UW_NAMES) + len(AGE_BANDS))
    tot = max(e.E, 1e-12)
    for u in range(len(UW_NAMES)):
        out[u] = e.expected[e.uw == u].sum() / tot
    for b in range(len(AGE_BANDS)):
        out[len(UW_NAMES) + b] = e.expected[e.age_band == b].sum() / tot
    return out


def relevance(own: Exposure, other: Exposure) -> float:
    """1 minus half the distance between the two books' mixes (0 = nothing alike, 1 = the same mix)."""
    if own.E <= 0 or other.E <= 0:
        return 0.0
    d = np.abs(mix(own) - mix(other))
    return float(max(0.0, 1.0 - 0.25 * d.sum()))  # two sets of shares each adding to 1: half the total distance, averaged over the two


def grade(rel: float) -> str:
    return "High" if rel >= SA.relevance_high else "Low" if rel < SA.relevance_low else "Medium"


# ---------------------------------------------------------------------------
# External data
# ---------------------------------------------------------------------------

SOURCES = {
    "mortality_study": ("Industry pooled study", "Every other insurer's policies, two years old. Large, but its mix is the market's, not yours."),
    "mortality_data_reinsurer": ("Reinsurer pool", "The books of the other insurers that cede to your reinsurer, up to last quarter. Close to your mix, and free with a treaty."),
    "mortality_data_rival": ("Rival block", "One rival's whole book, up to last quarter, through a consultant. Current, but only as like yours as that rival is."),
}


def external_pool(state, ins, source: str, q_step: np.ndarray, own: Exposure) -> dict:
    """Pool the bought source: returns {source, name, as_at, actual, expected, ae, relevance, grade, rows} or {"empty": reason}."""
    pol, k, spy = state.policies, state.step, state.config.steps_per_year
    others = [i for i in state.insurers.values() if i.id != ins.id]
    if source == "mortality_study":
        as_at = k - SA.industry_lag_years * spy
        chosen = others
    elif source == "mortality_data_reinsurer":
        names = {t.reinsurer for t in ins.treaties if t.reinsurer}
        as_at = k
        chosen = [i for i in others if names & {t.reinsurer for t in i.treaties if t.reinsurer}]
    else:
        as_at = k
        sizes = {i.id: int((pol.in_force & (pol.insurer == i.id)).sum()) for i in others}
        chosen = [max(others, key=lambda i: sizes[i.id])] if others and max(sizes.values()) > 0 else []
    if as_at <= 0 or not chosen:
        return {"source": source, "empty": "No data yet: " + ("the industry has no book two years old" if source == "mortality_study" else "no other insurer shares your reinsurer" if source == "mortality_data_reinsurer" else "no rival has a book")}
    mask = np.isin(pol.insurer, [i.id for i in chosen])
    ext = exposure(pol, mask, q_step, as_at, spy)
    if ext.E <= 0:
        return {"source": source, "empty": "The data is too thin to pool yet"}
    rel = relevance(own, ext)
    ae = ext.A / ext.E
    lo, hi = wilson_hilferty_interval(ext.A, ext.E)
    widen = 1.0 / max(rel, 0.25)  # a poorly matched source has a wider range: it is a worse guide to your book
    return {"source": source, "name": SOURCES[source][0], "as_at": as_at, "bought_at": k, "actual": ext.A, "expected": ext.E, "ae": ae,
            "range": (max(ae - (ae - lo) * widen, 0.0), ae + (hi - ae) * widen), "relevance": rel, "grade": grade(rel), "rows": breakdown_rows(ext)}


def external_card(pool: dict, own: Exposure, step: int) -> dict:
    """The findings card for a bought external source."""
    if "empty" in pool:
        return finding("ext_" + pool["source"], SOURCES[pool["source"]][0], step, ["Result"], [[pool["empty"]]],
                       "Nothing to pool yet. Buy it again later, when the data exists.", None)
    name, why = SOURCES[pool["source"]]
    own_ae = own.A / own.E if own.E > 0 else float("nan")
    means = (f"On your pricing basis this book's A/E is {pool['ae']:.2f} (range {pool['range'][0]:.2f} to {pool['range'][1]:.2f}, widened because its mix is "
             f"a {pool['grade'].lower()} match for yours). " + (f"Yours so far is {own_ae:.2f} on {own.E:.0f} expected deaths. " if np.isfinite(own_ae) else "You have no deaths of your own to compare yet. ")
             + "It stays in your file: your own mortality study pools it with your data, weighting it less the less your mix matches.")
    return finding("ext_" + pool["source"], f"{name}: A/E on your basis", step, ["Cut", "Deaths", "Expected", "A/E", "95% range"], pool["rows"], means, None,
                   [why, f"Relevance of this data to your book: {pool['relevance']:.0%} ({pool['grade']}). Based on how alike the underwriting-level and age mixes are."], stale_after=8)


# ---------------------------------------------------------------------------
# Own study
# ---------------------------------------------------------------------------


def own_study(state, ins, q_step: np.ndarray, current_m: float, expected_per_step: float) -> dict:
    """The own mortality investigation: A/E cuts, credibility, the complement from pooled external data, and the suggested multiplier."""
    pol, k, spy = state.policies, state.step, state.config.steps_per_year
    own = exposure(pol, pol.insurer == ins.id, q_step, k, spy)
    z = credibility(own.E)
    own_ae = own.A / own.E if own.E > 0 else float("nan")
    pools = [v["data"] for v in ins.research_findings.values() if isinstance(v, dict) and "data" in v and "empty" not in v["data"]]
    w = [p["expected"] * p["relevance"] for p in pools]
    comp = sum(wi * p["ae"] for wi, p in zip(w, pools)) / sum(w) if pools and sum(w) > 0 else 1.0
    blended = (z * own_ae + (1 - z) * comp) if np.isfinite(own_ae) else comp
    to_half = None
    if z < 0.5 and expected_per_step > 0:
        to_half = max(math.ceil((0.25 * 1082 - own.E) / expected_per_step), 1)
    lo, hi = wilson_hilferty_interval(own.A, own.E)
    rows = breakdown_rows(own)
    rows.append(["Credibility Z", "", f"{own.E:.0f} of 1,082", f"{z:.0%}", ""])
    for p in pools:
        rows.append([f"Pooled: {p['name']}", f"{p['actual']:.0f}", f"{p['expected']:.0f}", f"{p['ae']:.2f}", f"relevance {p['grade']}"])
    m_new = current_m * blended
    src = "no external data (your pricing basis)" if not pools else ", ".join(p["name"] for p in pools)
    means = (f"Your deaths are running at {own_ae:.2f} times your pricing table on {own.E:.0f} expected deaths, so your own data carries a weight of {z:.0%}. "
             if np.isfinite(own_ae) else "You have no expected deaths yet, so there is nothing of your own to weigh. ")
    means += (f"The rest comes from {src} (A/E {comp:.2f}). Blended, mortality is {blended:.2f} times your table: a multiplier of {m_new:.3f} against {current_m:.3f} now. ")
    if to_half:
        means += f"At your current volume you reach 50% credibility in about {to_half} quarters; until then the answer leans on the pooled data, and buying better matched data helps."
    elif z >= 0.5:
        means += "Your own data now outweighs the pooled data."
    use = {"label": f"Use multiplier {m_new:.3f}", "decision": "pricing", "prefill": {"multiplier": round(m_new, 3)}}
    return {"finding": finding("own_mortality_study", "Own mortality investigation", k, ["Cut", "Deaths", "Expected", "A/E", "95% range"], rows, means, use,
                               ["A/E is actual over expected deaths on your pricing basis. The range is 95%, treating deaths as Poisson. Credibility Z = min(1, sqrt(expected deaths / 1,082)).",
                                "A multiplier above your current one means prices are too light for the deaths you see. Changing the pricing basis is a pricing project."]),
            "expected": own.E, "ae": own_ae, "z": z, "complement": comp, "blended": blended, "m_suggested": m_new, "range": (lo, hi)}
