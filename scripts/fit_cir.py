"""fit_cir.py: fit the CIR short-rate parameters (kappa, theta, sigma) and the spreads to South African rate data.

Claude-assisted (13 Dec 2026). Data: data/rates/sa_rates_monthly.csv (FRED, OECD Main Economic Indicators series for
South Africa: IR3TIB01ZAM156N 3-month interbank, IRSTCI01ZAM156N policy (repo) rate, IRLTLT01ZAM156N long government yield).
Method: exact maximum likelihood on quarter-end observations using the CIR transition density (noncentral chi-square),
dt = 0.25. Run: python scripts/fit_cir.py
"""
from __future__ import annotations
import csv, sys
from pathlib import Path
import numpy as np
from scipy.optimize import minimize
from scipy.stats import ncx2

DATA = Path(__file__).resolve().parent.parent / "data" / "rates" / "sa_rates_monthly.csv"


def load():
    rows = list(csv.DictReader(open(DATA)))
    return rows


def quarterly(rows, col, start="2000-01"):
    """Quarter-end values (Mar, Jun, Sep, Dec) from start."""
    return np.array([float(r[col]) / 100 for r in rows if r["month"] >= start and r["month"][5:] in ("03", "06", "09", "12")])


def nll(p, r, dt):
    kappa, theta, sigma = np.exp(p)
    c = sigma ** 2 * (1 - np.exp(-kappa * dt)) / (4 * kappa)
    d = 4 * kappa * theta / sigma ** 2
    lam = r[:-1] * np.exp(-kappa * dt) / c
    ll = ncx2.logpdf(r[1:] / c, d, lam) - np.log(c)
    return -np.sum(ll)


def fit_cir(r, dt=0.25):
    best = None
    for k0 in (0.2, 0.5, 1.0):
        x0 = np.log([k0, r.mean(), 0.07])
        res = minimize(nll, x0, args=(r, dt), method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-8, "maxiter": 4000})
        if best is None or res.fun < best.fun:
            best = res
    return np.exp(best.x), -best.fun


if __name__ == "__main__":
    rows = load()
    for label, start in (("2000Q1-2026Q3 (inflation targeting)", "2000-01"), ("2009Q1-2026Q3 (post-crisis)", "2009-01"), ("2000Q1-2019Q4 (pre-Covid)", None)):
        if start is None:
            r = quarterly([x for x in rows if x["month"] <= "2019-12"], "interbank_3m_pct", "2000-01")
        else:
            r = quarterly(rows, "interbank_3m_pct", start)
        (k, th, sg), ll = fit_cir(r)
        print(f"{label}: n={len(r)-1} kappa={k:.3f} theta={th:.4f} sigma={sg:.4f} loglik={ll:.1f} mean={r.mean():.4f} last={r[-1]:.4f}")
    # spreads, monthly, 2000 on
    m = [x for x in rows if x["month"] >= "2000-01"]
    s3 = np.array([float(x["interbank_3m_pct"]) for x in m]) / 100
    rp = np.array([float(x["policy_rate_pct"]) for x in m]) / 100
    lg = np.array([float(x["govt_long_pct"]) for x in m]) / 100
    print(f"mean 3m interbank - repo: {np.mean(s3-rp):+.4f} (sd {np.std(s3-rp):.4f})")
    print(f"mean long govt - 3m: {np.mean(lg-s3):+.4f}; long govt - repo {np.mean(lg-rp):+.4f}")
    print(f"mean 3m: {s3.mean():.4f}  mean repo {rp.mean():.4f}")
