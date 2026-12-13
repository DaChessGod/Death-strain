"""Where do the M_sel values come from? Select / ultimate ratios in our own published tables.

Claude-assisted (13 Dec 2026). Run:  uv run python scripts/selection_evidence.py
For each table and entry-age band: mean of q_select(duration k) / q_ultimate(attained age),
the implied cut d_k = 1 - ratio, and tau from the fade d_0 / d_1 = exp(1/tau) (durations 0 and 1
are policy years, mid-points s = 0.5 and 1.5, so tau = 1 / ln(d_0 / d_1)).
Sources: SA85-90 (ASSA, local insured lives), AM92 / AF92 (CMI, UK assured lives).
"""

from pathlib import Path

import numpy as np

T = Path(__file__).resolve().parents[1] / "data" / "tables"
print(f"{'table':16s}{'ages':8s}{'d0':>7s}{'d1':>7s}{'d2':>7s}{'tau':>7s}")
for name in ("sa8590_light", "sa8590_heavy", "am92", "af92"):
    sel = np.loadtxt(T / f"{name}_select.csv", delimiter=",", skiprows=1)
    ult = {int(a): q for a, q in np.loadtxt(T / f"{name}_ultimate.csv", delimiter=",", skiprows=1)[:, :2]}
    for lo, hi in ((20, 30), (30, 40), (40, 50), (50, 60)):
        d = []
        for k in range(sel.shape[1] - 1):
            r = [row[1 + k] / ult[int(row[0]) + k] for row in sel if lo <= row[0] < hi and int(row[0]) + k in ult]
            d.append(1 - float(np.mean(r)))
        d += [float("nan")] * (3 - len(d))
        tau = 1 / np.log(d[0] / d[1]) if d[0] > d[1] > 0 else float("nan")
        print(f"{name:16s}{lo}-{hi:<5d}{d[0]:7.2f}{d[1]:7.2f}{d[2]:7.2f}{tau:7.2f}")
