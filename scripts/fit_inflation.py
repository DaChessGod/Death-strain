"""fit_inflation.py: fit inflation = a + b x short rate + u (u an AR(1)/Ornstein-Uhlenbeck shock) to South African data.

Claude-assisted (13 Dec 2026). Inflation: World Bank annual CPI inflation (FP.CPI.TOTL.ZG) for South Africa, from
https://raw.githubusercontent.com/datasets/inflation/main/data/inflation-consumer.csv (pass the downloaded path).
Rate: annual average of the 3-month interbank rate in data/rates/sa_rates_monthly.csv. Years 2000-2025.
Run: python scripts/fit_inflation.py /path/to/inflation-consumer.csv
"""
import csv, sys
from pathlib import Path
import numpy as np

cpi = {int(r["Year"]): float(r["Inflation"]) / 100 for r in csv.DictReader(open(sys.argv[1])) if r["Country Code"] == "ZAF"}
rows = list(csv.DictReader(open(Path(__file__).resolve().parent.parent / "data" / "rates" / "sa_rates_monthly.csv")))
ann: dict = {}
for r in rows:
    ann.setdefault(int(r["month"][:4]), []).append(float(r["interbank_3m_pct"]) / 100)
ys = range(2000, 2026)
pi = np.array([cpi[y] for y in ys]); r = np.array([np.mean(ann[y]) for y in ys])
b, a = np.polyfit(r, pi, 1); u = pi - (a + b * r)
phi = (u[:-1] @ u[1:]) / (u[:-1] @ u[:-1]); res = u[1:] - phi * u[:-1]
k = -np.log(phi); sigma = res.std(ddof=1) * np.sqrt(2 * k / (1 - phi ** 2))
print(f"a={a:.4f} b={b:.3f} kappa={k:.3f} sigma={sigma:.4f} (AR1 phi={phi:.3f}, mean CPI {pi.mean():.4f}, corr(pi,r)={np.corrcoef(pi, r)[0,1]:.2f})")
