"""graduation.py: the in-app graduation tests (spec §8.4, CMI / A212): an uploaded table against the
player's own deaths and central exposure. Claude-assisted (13 Dec 2026): written in the "Build market,
lapses and rival bots" thread to Devon's list (chi-square, standardised deviations, signs, cumulative
deviations, grouping of signs, serial correlation, plain-English verdicts). Logged in docs/AUTHORSHIP.md.

The engine has no scipy: the chi-square tail is Wilson-Hilferty, normal tails use math.erf, the signs test
is the exact binomial.

Expected deaths at rate age x are E_x = Ec_x * mu_x with mu_x = -ln(1 - q_x), the constant force that
gives the table's q_x over the year. Adjacent ages are pooled until each group expects at least
`min_expected` deaths (the usual rule for the chi-square to be trustworthy). z_g = (A_g - E_g) / sqrt(E_g).

  chi-square          sum z^2 against chi-square with (groups - n_fitted) degrees of freedom; one-sided
                      upper tail (a poor fit)
  standardised devs   how many |z| exceed 1 and 2 against what a good table gives; fails on a |z| > 3
                      or too many beyond 2 (binomial)
  signs               number of groups with more deaths than expected, exact binomial(n, 1/2), two-sided
  cumulative devs     sum(A - E) / sqrt(sum E) against N(0, 1), two-sided: overall bias
  grouping of signs   runs of equal signs against the Wald-Wolfowitz mean and variance; too few runs
                      means the table's shape misses the data's (lower tail)
  serial correlation  lag-1 correlation of the z's times sqrt(n) against N(0, 1), upper tail

Each test fails at `alpha` (default 5%). A table that really is the truth should fail each test in about
5% of data sets (the signs test is exact but discrete, so it fails a little less).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from deathstrain.exposure import Exposure


def normal_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def chi2_upper_tail(x: float, df: float) -> float:
    """P(chi-square_df > x) by Wilson-Hilferty: ((x/df)^(1/3) - (1 - 2/(9df))) / sqrt(2/(9df)) is ~ N(0, 1)."""
    if df <= 0:
        return float("nan")
    if x <= 0:
        return 1.0
    s = 2.0 / (9.0 * df)
    return 1.0 - normal_cdf(((x / df) ** (1.0 / 3.0) - (1.0 - s)) / math.sqrt(s))


def binomial_two_sided(k: int, n: int) -> float:
    """Exact two-sided p of k successes in n fair trials: 2 min(P(X <= k), P(X >= k)), capped at 1."""
    if n == 0:
        return float("nan")
    lower = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    upper = sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n
    return min(1.0, 2.0 * min(lower, upper))


@dataclass
class TestResult:
    name: str
    statistic: float
    p_value: float
    failed: bool
    note: str = ""


@dataclass
class Group:
    age_lo: int
    age_hi: int  # inclusive
    actual: float
    expected: float

    @property
    def z(self) -> float:
        return (self.actual - self.expected) / math.sqrt(self.expected)


@dataclass
class GraduationResult:
    groups: list[Group]
    tests: list[TestResult]
    verdicts: list[str] = field(default_factory=list)
    overall_ae: float = float("nan")

    def test(self, name: str) -> TestResult:
        return next(t for t in self.tests if t.name == name)


def _pool(ages: np.ndarray, actual: np.ndarray, expected: np.ndarray, min_expected: float) -> list[Group]:
    groups: list[Group] = []
    lo, a, e = None, 0.0, 0.0
    for age, d, ex in zip(ages, actual, expected):
        if ex <= 0:
            continue  # nothing observed at this age
        lo = age if lo is None else lo
        a, e = a + d, e + ex
        if e >= min_expected:
            groups.append(Group(int(lo), int(age), a, e))
            lo, a, e = None, 0.0, 0.0
    if lo is not None and e > 0:  # a thin tail joins the last group
        if groups:
            g = groups[-1]
            groups[-1] = Group(g.age_lo, int(ages[-1]), g.actual + a, g.expected + e)
        else:
            groups.append(Group(int(lo), int(ages[-1]), a, e))
    return groups


def graduation_tests(exp: Exposure, q_table: np.ndarray, first_age: int = 18, *, min_expected: float = 5.0,
                     n_fitted: int = 0, alpha: float = 0.05) -> GraduationResult:
    """Run the six tests of the table (q_x from age first_age up, one per age) on the exposure."""
    q = np.asarray(q_table, dtype=float)
    if not ((q >= 0) & (q <= 1)).all():
        raise ValueError("q_x must be between 0 and 1")
    idx = exp.ages - first_age
    if exp.ages.size and (idx.min() < 0 or idx.max() >= q.size):
        raise ValueError("the table must cover every age in the exposure")
    with np.errstate(divide="ignore"):
        mu = -np.log1p(-np.minimum(q[idx], 1 - 1e-12))
    groups = _pool(exp.ages, exp.deaths, exp.central * mu, min_expected)
    n = len(groups)
    if n < 3:
        raise ValueError("fewer than 3 groups: not enough data to test a table")
    z = np.array([g.z for g in groups])
    total_a, total_e = sum(g.actual for g in groups), sum(g.expected for g in groups)
    tests: list[TestResult] = []

    chi2 = float((z ** 2).sum())
    df = n - n_fitted
    p = chi2_upper_tail(chi2, df)
    tests.append(TestResult("chi-square", chi2, p, p < alpha, f"{df} degrees of freedom"))

    n1, n2, n3 = int((np.abs(z) > 1).sum()), int((np.abs(z) > 2).sum()), int((np.abs(z) > 3).sum())
    p2 = 1.0 - _binom_cdf(n2 - 1, n, 0.0455) if n2 else 1.0  # P(X >= n2), 4.55% expected beyond 2
    cmax = _two_sided_critical((1 - (1 - alpha / 2) ** (1.0 / n)))  # the largest |z| of n beats this in alpha/2 of data sets
    tests.append(TestResult("standardised deviations", float(np.abs(z).max()), p2, bool(np.abs(z).max() > cmax) or p2 < alpha / 2,
                            f"{n1} of {n} beyond 1 (about {0.3173 * n:.1f} expected), {n2} beyond 2 "
                            f"(about {0.0455 * n:.1f}), {n3} beyond 3; the largest is {np.abs(z).max():.1f}"))

    pos = int((z > 0).sum())
    p = binomial_two_sided(pos, n)
    tests.append(TestResult("signs", float(pos), p, p < alpha, f"{pos} of {n} groups have more deaths than the table"))

    cum = (total_a - total_e) / math.sqrt(total_e)
    p = 2.0 * (1.0 - normal_cdf(abs(cum)))
    tests.append(TestResult("cumulative deviations", cum, p, p < alpha, f"actual {total_a:.0f} against {total_e:.1f} expected"))

    signs = z > 0
    runs = 1 + int((signs[1:] != signs[:-1]).sum())
    npos, nneg = int(signs.sum()), int((~signs).sum())
    if npos == 0 or nneg == 0:
        p, stat = 0.0, float("-inf")  # one sign throughout: as grouped as it gets
    else:
        mean = 2 * npos * nneg / n + 1
        var = 2 * npos * nneg * (2 * npos * nneg - n) / (n ** 2 * (n - 1))
        stat = (runs - mean) / math.sqrt(var) if var > 0 else 0.0
        p = normal_cdf(stat)
    tests.append(TestResult("grouping of signs", stat, p, p < alpha, f"{runs} runs of equal signs"))

    zc = z - z.mean()
    denom = float((zc ** 2).sum())
    r = float((zc[:-1] * zc[1:]).sum() / denom) if denom > 0 else 0.0
    stat = r * math.sqrt(n)
    p = 1.0 - normal_cdf(stat)
    tests.append(TestResult("serial correlation", stat, p, p < alpha, f"lag-1 correlation {r:+.2f}"))

    res = GraduationResult(groups, tests, overall_ae=total_a / total_e)
    res.verdicts = _verdicts(res, alpha)
    return res


def _two_sided_critical(p_each: float) -> float:
    """c with P(|N(0, 1)| > c) = p_each, by bisection."""
    lo, hi = 0.0, 12.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if 2.0 * (1.0 - normal_cdf(mid)) > p_each:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _binom_cdf(k: int, n: int, p: float) -> float:
    if k < 0:
        return 0.0
    return float(sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(0, min(k, n) + 1)))


def _biased_stretch(groups: list[Group]) -> tuple[int, int, float] | None:
    """The run of same-signed groups with the strongest combined deviation, if beyond 2."""
    best = None
    i = 0
    while i < len(groups):
        j = i
        while j + 1 < len(groups) and (groups[j + 1].z > 0) == (groups[i].z > 0):
            j += 1
        if j > i:  # at least two groups in a row
            a = sum(g.actual for g in groups[i:j + 1])
            e = sum(g.expected for g in groups[i:j + 1])
            s = (a - e) / math.sqrt(e)
            if abs(s) > 2 and (best is None or abs(s) > abs(best[2])):
                best = (groups[i].age_lo, groups[j].age_hi, s)
        i = j + 1
    return best


def _verdicts(res: GraduationResult, alpha: float) -> list[str]:
    t = {x.name: x for x in res.tests}
    out: list[str] = []
    if t["cumulative deviations"].failed:
        if res.overall_ae > 1:
            out.append(f"The table is too light overall: you saw {res.overall_ae:.2f} times its expected deaths. "
                       f"A higher multiplier m may fix it.")
        else:
            out.append(f"The table is too heavy overall: you saw only {res.overall_ae:.2f} times its expected deaths. "
                       f"A lower multiplier m may fix it.")
    stretch = _biased_stretch(res.groups) if any(x.failed for x in res.tests) else None
    if stretch and not t["cumulative deviations"].failed:
        lo, hi, s = stretch
        out.append(f"The table is {'too light' if s > 0 else 'too heavy'} at ages {lo}-{hi}: more "
                   f"{'deaths' if s > 0 else 'survivors'} than it allows for in a stretch of ages.")
    elif stretch:
        lo, hi, s = stretch
        out.append(f"The bias is strongest at ages {lo}-{hi}.")
    if t["grouping of signs"].failed or t["serial correlation"].failed:
        out.append("The table is too smooth: its shape misses the shape of your data (the deviations run in "
                   "streaks). Try a table with a different slope, not just a different level.")
    if t["chi-square"].failed and not out:
        out.append("The fit is poor with no single pattern: deaths scatter further from the table than chance allows.")
    if t["standardised deviations"].failed and not out:
        out.append("A few ages are far from the table (a standardised deviation beyond 3, or too many beyond 2).")
    if not out:
        out.append("The table is consistent with your data on every test. That is not proof it is right: "
                   "with few deaths, many tables would pass.")
    return out
