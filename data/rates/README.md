# South African interest rates (for the CIR fit)

Claude-assisted (13 Dec 2026). `sa_rates_monthly.csv`, monthly, Jan 2000 to Oct 2026, percent a year:

| column | FRED / OECD series | what it is |
|---|---|---|
| interbank_3m_pct | IR3TIB01ZAM156N | 3-month interbank rate (JIBAR-type); the series the CIR model is fitted to |
| policy_rate_pct | IRSTCI01ZAM156N | SARB repo (policy) rate |
| govt_long_pct | IRLTLT01ZAM156N | long-term government bond yield |

Source: FRED (St. Louis Fed), which republishes the OECD Main Economic Indicators for South Africa. Retrieved 13 Dec 2026.

## Fit (`scripts/fit_cir.py`, needs scipy: `uv run --with scipy python scripts/fit_cir.py`)

Exact maximum likelihood on quarter-end observations (dt = 0.25), using the CIR noncentral chi-square transition density.

| period | kappa | theta | sigma |
|---|---|---|---|
| **2000Q1-2026Q3 (inflation targeting) - used** | **0.221** | **6.80%** | **0.0452** |
| 2009Q1-2026Q3 (post-crisis) | 0.330 | 6.02% | 0.0398 |
| 2000Q1-2019Q4 (pre-Covid) | 0.237 | 7.10% | 0.0419 |

The game uses kappa 0.22, theta 6.8%, sigma 0.045. Before 2000 SA rates were 15-20% in a different monetary regime (no inflation target), so they are left out.

## Spreads (monthly, 2000-2026)
- 3-month interbank minus repo: -0.18 points on average, so prime (repo + 3.5, the SA convention) = short rate + 3.68.
- Long government yield minus 3-month: +2.1 points. Assets are part cash, part bonds, so the asset spread stays at the judgement value 1.25 points (A-RATE-ASSETSPREAD).
